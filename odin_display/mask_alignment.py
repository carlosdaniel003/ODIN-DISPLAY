"""Offline registration: one bounded global transform, no verdicts."""
from dataclasses import dataclass
import math

import cv2
import numpy as np

from .alignment_consensus import apply as _apply, select_model, residuals


@dataclass(frozen=True)
class Alignment:
    matrix: tuple | None
    reason: str
    anchors: int = 0
    matches: int = 0
    inliers: tuple = ()
    rms_px: float | None = None
    angle_deg: float | None = None
    center_shift_px: float | None = None
    method: str = "segment_neighborhoods"
    model: str | None = None
    scale: float | None = None
    regional_rms_px: float | None = None
    contour_matches: int = 0
    contour_inliers: int = 0
    conflicting_matches: int = 0

    @property
    def accepted(self):
        return self.matrix is not None


def _value(image):
    if not isinstance(image, np.ndarray) or image.dtype != np.uint8:
        raise ValueError("Imagem deve conter pixels uint8.")
    if image.ndim == 2:
        return image
    if image.ndim == 3 and image.shape[2] == 3:
        return image.max(axis=2)
    raise ValueError("Imagem deve ser cinza ou RGB/BGR de três canais.")


def _rect(mask, w, h):
    x, y, rw, rh = map(float, mask["roi"])
    if not all(math.isfinite(v) for v in (x,y,rw,rh)) or min(x,y)<0 or min(rw,rh)<=0 or x+rw>1.000001 or y+rh>1.000001:
        raise ValueError("ROI de máscara inválida.")
    return (math.floor(x*w+1e-8),math.floor(y*h+1e-8),
            min(w,math.ceil((x+rw)*w-1e-8)),min(h,math.ceil((y+rh)*h-1e-8)))


SEARCH_RADIUS = 18


def _peak(scores, radius, threshold=.80, margin=.035):
    if not np.isfinite(scores).all():
        return None
    _,peak,_,(px,py)=cv2.minMaxLoc(scores)
    second=scores.copy()
    second[max(0,py-3):py+4,max(0,px-3):px+4]=-1
    if peak<threshold or peak-float(second.max())<margin or px in (0,2*radius) or py in (0,2*radius):
        return None
    # Quadratic interpolation of the peak; do not extrapolate outside it.
    def offset(a,b,c):
        denominator=a-2*b+c
        return float(np.clip(.5*(a-c)/denominator,-.5,.5)) if denominator < -1e-6 else 0.
    dx=offset(float(scores[py,px-1]),peak,float(scores[py,px+1]))
    dy=offset(float(scores[py-1,px]),peak,float(scores[py+1,px]))
    return px-radius+dx,py-radius+dy


def _local_match(ref,current,cx,cy,hx,hy,radius,min_texture,threshold,margin):
    h,w=ref.shape
    l,t,r,b=cx-hx,cy-hy,cx+hx+1,cy+hy+1
    if l-radius<0 or t-radius<0 or r+radius>w or b+radius>h:
        return False,None
    patch=ref[t:b,l:r]
    if float(patch.std())<min_texture:
        return False,None
    search=current[t-radius:b+radius,l-radius:r+radius]
    delta=_peak(cv2.matchTemplate(search,patch,cv2.TM_CCOEFF_NORMED),radius,threshold,margin)
    if delta is None:
        return True,None
    dx,dy=delta
    # Reciprocal registration at the integer destination. A repeated or
    # missing segment must not create a one-direction-only correspondence.
    ix,iy=round(dx),round(dy)
    candidate=current[t+iy:b+iy,l+ix:r+ix]
    if float(candidate.std())<min_texture:
        return True,None
    back=_peak(cv2.matchTemplate(ref[t-radius:b+radius,l-radius:r+radius],candidate,
                                cv2.TM_CCOEFF_NORMED),radius,threshold,margin)
    if back is None or math.hypot(*back)>1.25:
        return True,None
    return True,((cx,cy),(cx+dx,cy+dy))


def _match(ref,current,rect,radius,*,contour=False):
    x,y,x2,y2=rect
    cx,cy=(x+x2)//2,(y+y2)//2
    hx,hy=min(22,max(8,(x2-x)//2+5)),min(22,max(8,(y2-y)//2+5))
    return _local_match(ref,current,cx,cy,hx,hy,radius,
                        8. if contour else 12.,.78 if contour else .80,.035)


def _contour_image(values):
    """Gradient magnitude, not a binary expected-ON silhouette."""
    blurred=cv2.GaussianBlur(values.astype(np.float32),(3,3),.65)
    gx=cv2.Sobel(blurred,cv2.CV_32F,1,0,ksize=3)
    gy=cv2.Sobel(blurred,cv2.CV_32F,0,1,ksize=3)
    return cv2.magnitude(gx,gy)*.25


def _physical_matches(ref,cur,rects):
    """OFF-only low-contrast candidate correspondences near the display.

    No use of fixed whole-frame background or synthetic ON pixels. Corners
    must be visible in both captures. Physical attachment is not proven by
    imagery alone; this is still an offline diagnostic.
    """
    radius=SEARCH_RADIUS
    half=9
    h,w=ref.shape
    mask=np.zeros_like(ref)
    for l,t,r,b in rects:
        mask[max(0,t-10):min(h,b+10),max(0,l-10):min(w,r+10)]=255
    pad=radius+half+1
    mask[:pad]=0; mask[-pad:]=0
    mask[:,:pad]=0; mask[:,-pad:]=0
    # Do not turn an energized/bright patch into an OFF landmark.
    bright=cv2.dilate((ref>100).astype(np.uint8),np.ones((2*half+1,2*half+1),np.uint8))
    mask[bright>0]=0
    # Require actual raw contrast before extracting low-amplitude structure.
    # Float high-pass removes slow illumination changes without fabricating pixels.
    def highpass(v):
        v=v.astype(np.float32)
        return v-cv2.GaussianBlur(v,(0,0),2.)
    rhi,chi=highpass(ref),highpass(cur)
    corners=cv2.goodFeaturesToTrack(ref,maxCorners=40,qualityLevel=.025,
                                   minDistance=20,mask=mask,blockSize=5)
    ids,src,dst=[],[],[]
    anchors=0
    if corners is not None:
        for point in corners.reshape(-1,2):
            x,y=map(int,np.rint(point))
            usable,match=_local_match(rhi,chi,x,y,half,half,radius,1.5,.85,.05)
            anchors+=usable
            if match is None:
                continue
            qx,qy=map(round,match[1])
            if int(cur[qy-half:qy+half+1,qx-half:qx+half+1].max())>100:
                continue
            ids.append(f"physical:{x}:{y}")
            src.append(match[0]); dst.append(match[1])
    return anchors,ids,src,dst


def estimate_alignment(reference,current,masks,*,off=False):
    """Same-phase diagnostic only. Returns reference-to-current transform.

    Neither expected states nor segment verdicts enter the score. No stored
    geometry changes. Refuse weak, ambiguous or excessive transformations.
    """
    ref,cur=_value(reference),_value(current)
    if ref.shape!=cur.shape or min(ref.shape)<48:
        return Alignment(None,"geometry_mismatch")
    h,w=ref.shape
    radius=SEARCH_RADIUS
    anchors=0
    ids,src,dst=[],[],[]
    rects=[]
    contour_src,contour_dst=[],[]
    conflicts=0
    seen=set()
    if not 5<=len(masks)<=64:
        return Alignment(None,"unsupported_mask_count")
    if not off:
        ref_edges,cur_edges=_contour_image(ref),_contour_image(cur)
    for m in masks:
        rect=_rect(m,w,h)
        rects.append(rect)
        if m["id"] in seen:
            raise ValueError("ID de máscara duplicado.")
        seen.add(m["id"])
        if not off:
            usable,raw=_match(ref,cur,rect,radius)
            edge_usable,edge=_match(ref_edges,cur_edges,rect,radius,contour=True)
            anchors+=usable or edge_usable
            if edge is not None:
                contour_src.append(edge[0]); contour_dst.append(edge[1])
            if raw is not None and edge is not None:
                if np.linalg.norm(np.asarray(raw[1])-edge[1])>1.8:
                    conflicts+=1
                    continue
                match=(raw[0],tuple((np.asarray(raw[1])+edge[1])/2))
            else:
                match=raw if raw is not None else edge
            if match is not None:
                ids.append(m["id"])
                src.append(match[0]); dst.append(match[1])
    method="off_physical" if off else "segment_and_contour"
    minimum=8 if off else 5
    if off:
        anchors,ids,src,dst=_physical_matches(ref,cur,rects)
    extra={"contour_matches":len(contour_src),"contour_inliers":0,"conflicting_matches":conflicts}
    def result(matrix,reason,*args,**details):
        return Alignment(matrix,reason,*args,method=method,**(extra|details))
    if len(ids)<minimum:
        return result(None,"insufficient_matches",anchors,len(ids))
    src,dst=np.asarray(src,dtype=float),np.asarray(dst,dtype=float)
    centers=np.asarray([((l+r-1)/2,(t+b-1)/2) for l,t,r,b in rects])
    matrix,good,reason,info=select_model(src,dst,ref.shape,minimum,anchors,centers,allow_scale=not off)
    if matrix is None:
        return result(None,reason,anchors,len(ids),**info)
    err=residuals(matrix,src,dst)
    angle=math.degrees(math.atan2(matrix[1,0],matrix[0,0]))
    center=np.array([[w/2,h/2]])
    shift=float(np.linalg.norm(_apply(matrix,center)-center))
    rms=float(np.sqrt(np.mean(err[good]**2)))
    matched=tuple(mid for mid,ok in zip(ids,good) if ok)
    if not off:
        if len(contour_src)<3:
            return result(None,"insufficient_contour_evidence",anchors,len(ids),matched,rms,angle,shift,**info)
        edge_src=np.asarray(contour_src,dtype=float)
        edge_dst=np.asarray(contour_dst,dtype=float)
        edge_good=residuals(matrix,edge_src,edge_dst)<=2.
        count=int(edge_good.sum())
        extra["contour_inliers"]=count
        if (count<3 or count<.70*len(edge_src)
                or np.ptp(edge_src[edge_good,0])<max(40,.10*w)
                or np.ptp(edge_src[edge_good,1])<10):
            return result(None,"contour_conflict",anchors,len(ids),matched,rms,angle,shift,**info)
    # Every mask must remain wholly within the original crop.
    for l,t,r,b in rects:
        mapped=_apply(matrix,np.array([[l,t],[r-1,t],[l,b-1],[r-1,b-1]]))
        if (mapped<0).any() or (mapped[:,0]>w-1).any() or (mapped[:,1]>h-1).any():
            return result(None,"mask_outside_crop",anchors,len(ids),matched,rms,angle,shift,**info)
    return result(tuple(tuple(float(v) for v in row) for row in matrix),"accepted",anchors,len(ids),matched,rms,angle,shift,**info)


def mask_polygons(masks,shape,alignment):
    """Diagnostic polygons in current-frame pixels, without editing ROIs."""
    if not alignment.accepted:
        raise ValueError("Alinhamento não confirmado.")
    h,w=shape[:2]
    matrix=np.asarray(alignment.matrix)
    polygons={}
    for m in masks:
        l,t,r,b=_rect(m,w,h)
        points=np.array([[l,t],[r-1,t],[r-1,b-1],[l,b-1]],dtype=float)
        polygons[m["id"]]=_apply(matrix,points)
    return polygons
