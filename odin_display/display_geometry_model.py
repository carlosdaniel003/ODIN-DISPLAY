"""Offline V4/V5 segment geometry atlas; never changes recipe masks or verdicts."""
from dataclasses import dataclass
import math

import cv2
import numpy as np

from .alignment_consensus import apply, fit, limits, residuals, select_model
from .mask_alignment import Alignment, _rect, _value, mask_polygons
from .segment_extraction import Segment, extract_landmarks

IDENTITY=np.array([[1.,0.,0.],[0.,1.,0.]])
RADIUS=18.
MATCH_RADIUS=3.0


@dataclass(frozen=True)
class Atlas:
    shape: tuple
    ids: tuple
    centers: tuple
    descriptors: tuple
    reference_reports: tuple
    extractor_version: int = 4

    @property
    def learned(self):
        return sum(d is not None for d in self.descriptors)


def angle_distance(a,b):
    return abs((a-b+90.)%180.-90.)


def components(image):
    """Find independent bright cores; reject merged or threshold-unstable blobs."""
    v=_value(image)
    result=[]
    for threshold in (210,240):
        binary=np.uint8(v>=threshold)
        n,labels,stats,centroids=cv2.connectedComponentsWithStats(binary,8)
        found=[]
        for i in range(1,n):
            x,y,w,h,area=map(int,stats[i])
            if area<8 or area>2000 or min(w,h)<2 or max(w,h)>65:
                continue
            # Fit an oriented rectangle to the actual luminous pixels.
            yy,xx=np.nonzero(labels[y:y+h,x:x+w]==i)
            points=np.column_stack((xx+x,yy+y)).astype(np.float32)
            _,(a,b),angle=cv2.minAreaRect(points)
            length,width=max(a,b)+1.,min(a,b)+1.
            if length/width>10 or area/(length*width)<.55:
                continue
            if a<b:
                angle+=90.
            found.append(Segment(tuple(map(float,centroids[i])),length,width,float(angle%180)))
        result.append(found)
    # Two thresholds must agree on location and shape. Ambiguous merged cores
    # do not yield multiple votes. These are landmarks, not ON/OFF decisions.
    low,high=result
    if not low or not high:
        return ()
    d=np.linalg.norm(np.array([s.center for s in low])[:,None,:]-
                     np.array([s.center for s in high])[None,:,:],axis=2)
    out=[]
    for i,j in enumerate(d.argmin(axis=1)):
        a,b=low[i],high[j]
        if (d[i,j]>2.5 or int(d[:,j].argmin())!=i
                or np.count_nonzero(d[i]<=2.5)!=1
                or np.count_nonzero(d[:,j]<=2.5)!=1
                or b.length/a.length<.65 or b.width/a.width<.45
                or (a.length/a.width>=1.7 and angle_distance(a.angle,b.angle)>15)):
            continue
        out.append(b)
    return tuple(out)


def nominal(masks,shape):
    h,w=shape
    ids=tuple(m["id"] for m in masks)
    if not 5<=len(ids)<=64 or len(set(ids))!=len(ids):
        raise ValueError("IDs ou quantidade de máscaras inválidos.")
    rects=[_rect(m,w,h) for m in masks]
    centers=np.array([((l+r-1)/2,(t+b-1)/2) for l,t,r,b in rects])
    hints=[]
    for l,t,r,b in rects:
        a,bb=r-l,b-t
        hints.append(Segment((0.,0.),max(a,bb),min(a,bb),0. if a>=bb else 90.))
    return ids,centers,tuple(hints)


def compatible(a,b,learned):
    if learned:
        if not (.60<=b.length/a.length<=1.55 and .45<=b.width/a.width<=1.8):
            return False
    elif not (.55<=b.length/a.length<=2.4 and .45<=b.width/a.width<=3.):
        return False
    if a.length/a.width>=1.6 and (b.length/b.width<1.35 or angle_distance(a.angle,b.angle)>25):
        return False
    if a.length/a.width<1.45 and b.length/b.width>2.2:
        return False
    return True


def associate(centers,descriptors,observations,shape,all_centers,*,learned):
    """Search global shifts, reciprocal one-to-one matches and robust fit.

    No expected ON/OFF vector is accepted by this function. The reference
    compiler may restrict candidate landmarks using labelled reference ONs,
    but current-image association sees every learned landmark.
    """
    if len(centers)<5 or len(observations)<5:
        return None,(), "insufficient_components",{}
    obs=np.array([o.center for o in observations])
    compat=np.array([[compatible(a,b,learned) for b in observations] for a in descriptors])
    delta=obs[None,:,:]-centers[:,None,:]
    allowed=compat & (np.linalg.norm(delta,axis=2)<=RADIUS)
    offsets=delta[allowed]
    if not len(offsets):
        return None,(),"no_compatible_components",{}
    # Bounded unique integer translations, then reciprocal nearest
    # assignment. Use one observation per landmark and vice versa.
    shifts=np.unique(np.vstack((np.zeros((1,2)),np.rint(offsets))),axis=0)
    candidates=[]
    seen=set()
    for shift in shifts:
        distances=np.linalg.norm(delta-shift,axis=2)
        distances[~allowed]=np.inf
        row=distances.argmin(axis=1)
        col=distances.argmin(axis=0)
        pairs=tuple((i,int(j)) for i,j in enumerate(row)
                    if col[j]==i and distances[i,j]<=MATCH_RADIUS)
        if len(pairs)<5 or pairs in seen:
            continue
        seen.add(pairs)
        ii,jj=np.array(pairs).T
        a,b=centers[ii],obs[jj]
        matrix=fit(a,b)
        error=residuals(matrix,a,b)
        if np.sqrt(np.mean(error**2))>2.5:
            continue
        candidates.append((len(pairs),float(np.mean(error**2)),pairs,matrix))
    if not candidates:
        return None,(),"insufficient_global_matches",{}
    candidates.sort(key=lambda v:(-v[0],v[1]))
    count,_,pairs,initial=candidates[0]
    for n,_,other,alternative in candidates[1:]:
        if n<count-1:
            break
        if np.max(np.linalg.norm(apply(initial,all_centers)-apply(alternative,all_centers),axis=1))>3:
            return None,(),"ambiguous_geometry",{"candidate_matches":count}
    ii,jj=np.array(pairs).T
    a,b=centers[ii],obs[jj]
    # All detected components that could plausibly belong to this display
    # are counted, not all unlit atlas landmarks. An absent segment must
    # not count as a mismatch in registration.
    visible=int(allowed.any(axis=0).sum())
    if count<.70*visible:
        return None,(),"weak_component_coverage",{"candidate_matches":count,"visible_candidates":visible}
    matrix,good,reason,info=select_model(a,b,shape,5,visible,all_centers,allow_scale=True)
    if matrix is None:
        return None,(),reason,info
    accepted=tuple(p for p,ok in zip(pairs,good) if ok)
    if len(accepted)<.70*visible:
        return None,(),"weak_component_coverage",info
    # Recheck identity at the final pose, not merely the initial translation.
    distance=np.linalg.norm(apply(matrix,centers)[:,None,:]-obs[None,:,:],axis=2)
    distance[~allowed]=np.inf
    for i,j in accepted:
        if distance[i,j]>1.8 or distance[i,j]>distance[i].min()+1e-8 or distance[i,j]>distance[:,j].min()+1e-8:
            return None,(),"identity_conflict",info
        alternatives=np.delete(distance[i],j)
        if alternatives.size and alternatives.min()-distance[i,j]<2:
            return None,(),"identity_conflict",info
    info={**info,"visible_candidates":visible,"candidate_matches":count,
          "rms_px":float(np.sqrt(np.mean(residuals(matrix,a,b)[good]**2)))}
    return matrix,accepted,"accepted",info


def _extract(image,version):
    if version==5:
        return extract_landmarks(_value(image))
    if version==4:
        observations=components(image)
        return observations,{"landmarks":len(observations)}
    raise ValueError("Versão de extração desconhecida.")


def compile_atlas(masks,references,*,version=4):
    """Build in memory from labelled CHECK photos; no writes to recipe.

    Each reference must first fit the *original mask coordinate system*.
    Only shape descriptors are pooled: no per-mask offset is learned.
    """
    if not references:
        raise ValueError("Nenhuma referência CHECK disponível.")
    shape=_value(references[0][1]).shape
    ids,centers,hints=nominal(masks,shape)
    bank=[[] for _ in ids]
    reports=[]
    for name,image,states in references:
        if _value(image).shape!=shape:
            reports.append({"check":name,"accepted":False,"reason":"geometry_mismatch"})
            continue
        selected=[i for i,mid in enumerate(ids) if states.get(mid)=="on"]
        obs,extraction=_extract(image,version)
        matrix,pairs,reason,info=associate(centers[selected],[hints[i] for i in selected],obs,
                                           shape,centers,learned=False)
        reports.append({"check":name,"accepted":matrix is not None,"reason":reason,
                        "detected":len(obs),"matched":len(pairs),"extraction":extraction,**info})
        if matrix is None:
            continue
        scale=float(np.linalg.norm(matrix[:,0]))
        angle=math.degrees(math.atan2(matrix[1,0],matrix[0,0]))
        for i,j in pairs:
            s=obs[j]
            bank[selected[i]].append(Segment((0.,0.),s.length/scale,s.width/scale,(s.angle-angle)%180))
    descriptors=[]
    for items in bank:
        if not items:
            descriptors.append(None)
            continue
        length=float(np.median([v.length for v in items]))
        width=float(np.median([v.width for v in items]))
        # Circular mean modulo 180 degrees; reject inconsistent examples.
        angles=np.deg2rad([2*v.angle for v in items])
        angle=float(np.rad2deg(np.arctan2(np.sin(angles).mean(),np.cos(angles).mean()))/2%180)
        if any(not .65<=v.length/length<=1.5 or not .55<=v.width/width<=1.8
               or (length/width>=1.6 and angle_distance(v.angle,angle)>20) for v in items):
            descriptors.append(None)
        else:
            descriptors.append(Segment((0.,0.),length,width,angle))
    return Atlas(shape,ids,tuple(map(tuple,centers)),tuple(descriptors),tuple(reports),version)


def align_atlas(atlas,current,masks):
    """Return a single nominal-mask -> current-frame transform or refuse."""
    shape=_value(current).shape
    if shape!=atlas.shape or tuple(m["id"] for m in masks)!=atlas.ids:
        return Alignment(None,"geometry_mismatch",method="geometry_atlas"),{}
    _,centers,_=nominal(masks,shape)
    if not np.array_equal(centers,np.asarray(atlas.centers)):
        return Alignment(None,"geometry_mismatch",method="geometry_atlas"),{}
    accepted_refs=sum(r["accepted"] for r in atlas.reference_reports)
    details={"references":list(atlas.reference_reports),"learned_landmarks":atlas.learned,
             "unlearned_ids":[mid for mid,d in zip(atlas.ids,atlas.descriptors) if d is None]}
    obs,extraction=_extract(current,atlas.extractor_version)
    details["extractor_version"]=atlas.extractor_version
    details["extraction"]=extraction
    details["detected_components"]=len(obs)
    if accepted_refs<2 or atlas.learned<max(5,math.ceil(.60*len(atlas.ids))):
        return Alignment(None,"insufficient_atlas",method="geometry_atlas"),details
    indices=[i for i,d in enumerate(atlas.descriptors) if d is not None]
    matrix,pairs,reason,info=associate(centers[indices],[atlas.descriptors[i] for i in indices],
                                       obs,shape,centers,learned=True)
    details.update(info)
    if matrix is None:
        return Alignment(None,reason,atlas.learned,info.get("candidate_matches",0),method="geometry_atlas"),details
    h,w=shape
    matched=tuple(atlas.ids[indices[i]] for i,j in pairs)
    result=Alignment(tuple(map(tuple,matrix.tolist())),"accepted",atlas.learned,len(pairs),
                     matched,info["rms_px"],math.degrees(math.atan2(matrix[1,0],matrix[0,0])),
                     float(np.linalg.norm(apply(matrix,np.array([[w/2,h/2]]))-[w/2,h/2])),
                     method="geometry_atlas",model=info["model"],scale=info["scale"],
                     regional_rms_px=info["regional_rms_px"])
    for poly in mask_polygons(masks,shape,result).values():
        if (poly<0).any() or (poly[:,0]>w-1).any() or (poly[:,1]>h-1).any():
            return Alignment(None,"mask_outside_crop",method="geometry_atlas"),details
    details["observed_landmark_ids"]=list(matched)
    details["unobserved_mask_ids"]=[mid for mid in atlas.ids if mid not in matched]
    return result,details
