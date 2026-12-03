"""Experimental offline registration: one rigid transform, no verdicts."""
from dataclasses import dataclass
import math

import cv2
import numpy as np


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


def _rigid(src,dst):
    a,b=src.mean(axis=0),dst.mean(axis=0)
    u,_,vt=np.linalg.svd((src-a).T@(dst-b))
    rot=vt.T@u.T
    if np.linalg.det(rot)<0:
        vt[-1]*=-1
        rot=vt.T@u.T
    return np.column_stack((rot,b-rot@a))


def _apply(matrix,points):
    return points@matrix[:,:2].T+matrix[:,2]


def _match(ref,current,rect,radius):
    x,y,x2,y2=rect
    h,w=ref.shape
    # Small native-pixel neighborhoods, one vote at most per mask.
    cx,cy=(x+x2)//2,(y+y2)//2
    hx,hy=min(22,max(8,(x2-x)//2+5)),min(22,max(8,(y2-y)//2+5))
    l,t,r,b=cx-hx,cy-hy,cx+hx+1,cy+hy+1
    if l-radius<0 or t-radius<0 or r+radius>w or b+radius>h:
        return False,None
    patch=ref[t:b,l:r]
    if float(patch.std())<12:
        return False,None
    scores=cv2.matchTemplate(current[t-radius:b+radius,l-radius:r+radius],patch,cv2.TM_CCOEFF_NORMED)
    if not np.isfinite(scores).all():
        return True,None
    _,peak,_,(px,py)=cv2.minMaxLoc(scores)
    second=scores.copy()
    second[max(0,py-3):py+4,max(0,px-3):px+4]=-1
    if peak<.80 or peak-float(second.max())<.035 or px in (0,2*radius) or py in (0,2*radius):
        return True,None
    return True,((cx,cy),(cx+px-radius,cy+py-radius))


def estimate_alignment(reference,current,masks):
    """Same-phase diagnostic only. Returns reference-to-current transform.

    Neither expected states nor segment verdicts enter the score. No stored
    geometry changes. Refuse weak, ambiguous or excessive transformations.
    """
    ref,cur=_value(reference),_value(current)
    if ref.shape!=cur.shape or min(ref.shape)<48:
        return Alignment(None,"geometry_mismatch")
    h,w=ref.shape
    radius=12
    anchors=0
    ids,src,dst=[],[],[]
    rects=[]
    seen=set()
    if not 5<=len(masks)<=64:
        return Alignment(None,"unsupported_mask_count")
    for m in masks:
        rect=_rect(m,w,h)
        rects.append(rect)
        if m["id"] in seen:
            raise ValueError("ID de máscara duplicado.")
        seen.add(m["id"])
        usable,match=_match(ref,cur,rect,radius)
        anchors+=usable
        if match is not None:
            ids.append(m["id"])
            src.append(match[0]); dst.append(match[1])
    if len(ids)<5:
        return Alignment(None,"insufficient_matches",anchors,len(ids))
    src,dst=np.asarray(src,dtype=float),np.asarray(dst,dtype=float)
    # Bounded deterministic two-point consensus; do not fit scale or shear.
    candidates=[]
    seen_consensus=set()
    for i in range(len(src)):
        for j in range(i+1,len(src)):
            if np.linalg.norm(src[i]-src[j])<25:
                continue
            matrix=_rigid(src[[i,j]],dst[[i,j]])
            err=np.linalg.norm(_apply(matrix,src)-dst,axis=1)
            good=err<=1.8
            key=good.tobytes()
            if int(good.sum())<5 or key in seen_consensus:
                continue
            seen_consensus.add(key)
            matrix=_rigid(src[good],dst[good])
            err=np.linalg.norm(_apply(matrix,src)-dst,axis=1)
            good=err<=1.8
            if int(good.sum())>=5:
                candidates.append((int(good.sum()),float(err[good].sum()),matrix,good))
    if not candidates:
        return Alignment(None,"insufficient_distribution",anchors,len(ids))
    candidates.sort(key=lambda c:(-c[0],c[1]))
    n,_,matrix,good=candidates[0]
    if n<5 or n<.70*len(ids) or n<.50*anchors:
        return Alignment(None,"weak_consensus",anchors,len(ids))
    # Reject competing, spatially distinct consensus (repeated digits).
    center=np.array([[w/2,h/2]])
    corners=np.array([[0,0],[w-1,0],[0,h-1],[w-1,h-1]],dtype=float)
    for count,_,alternative,_ in candidates[1:]:
        if count<n-1:
            break
        if np.max(np.linalg.norm(_apply(matrix,src)-_apply(alternative,src),axis=1))>4:
            return Alignment(None,"ambiguous_consensus",anchors,len(ids))
    matrix=_rigid(src[good],dst[good])
    err=np.linalg.norm(_apply(matrix,src)-dst,axis=1)
    good=err<=1.8
    n=int(good.sum())
    if n<5 or n<.70*len(ids) or n<.50*anchors:
        return Alignment(None,"weak_consensus",anchors,len(ids))
    points=src[good]
    if np.ptp(points[:,0])<max(25,.12*w) or np.ptp(points[:,1])<max(12,.10*h):
        return Alignment(None,"insufficient_distribution",anchors,len(ids))
    angle=math.degrees(math.atan2(matrix[1,0],matrix[0,0]))
    shift=float(np.linalg.norm(_apply(matrix,center)-center))
    rms=float(np.sqrt(np.mean(err[good]**2)))
    matched=tuple(mid for mid,ok in zip(ids,good) if ok)
    if abs(angle)>2 or shift>8 or np.max(np.linalg.norm(_apply(matrix,corners)-corners,axis=1))>14 or rms>1.3:
        return Alignment(None,"outside_limits",anchors,len(ids),matched,rms,angle,shift)
    # Every mask must remain wholly within the original crop.
    for l,t,r,b in rects:
        mapped=_apply(matrix,np.array([[l,t],[r-1,t],[l,b-1],[r-1,b-1]]))
        if (mapped<0).any() or (mapped[:,0]>w-1).any() or (mapped[:,1]>h-1).any():
            return Alignment(None,"mask_outside_crop",anchors,len(ids),matched,rms,angle,shift)
    return Alignment(tuple(tuple(float(v) for v in row) for row in matrix),"accepted",anchors,len(ids),matched,rms,angle,shift)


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
