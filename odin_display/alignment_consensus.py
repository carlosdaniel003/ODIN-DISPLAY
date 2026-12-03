"""Bounded global similarity model selected only by geometric evidence."""
import math
from itertools import combinations
import numpy as np


def apply(matrix, points):
    return points @ matrix[:, :2].T + matrix[:, 2]


def fit(src, dst, similarity=False):
    a, b = src.mean(axis=0), dst.mean(axis=0)
    x, y = src-a, dst-b
    u, _, vt = np.linalg.svd(x.T @ y)
    rot = vt.T @ u.T
    if np.linalg.det(rot) < 0:
        vt[-1] *= -1
        rot = vt.T @ u.T
    scale = float(np.sum((x @ rot.T)*y)/np.sum(x*x)) if similarity else 1.
    linear = scale*rot
    return np.column_stack((linear, b-linear@a))


def scale_of(matrix):
    return float(np.linalg.norm(matrix[:, 0]))


def residuals(matrix, src, dst):
    return np.linalg.norm(apply(matrix, src)-dst, axis=1)


def distributed(points, width, height):
    return (len(points) >= 5 and np.ptp(points[:, 0]) >= max(25, .12*width)
            and np.ptp(points[:, 1]) >= max(12, .10*height))


def limits(matrix, shape):
    h, w = shape
    scale = scale_of(matrix)
    angle = math.degrees(math.atan2(matrix[1, 0], matrix[0, 0]))
    center = np.array([[w/2, h/2]])
    corners = np.array([[0,0],[w-1,0],[0,h-1],[w-1,h-1]], float)
    shift = float(np.linalg.norm(apply(matrix, center)-center))
    return (.98 <= scale <= 1.02 and abs(angle) <= 2 and shift <= 12
            and np.max(np.linalg.norm(apply(matrix,corners)-corners,axis=1)) <= 20)


def regional_error(src, dst, similarity):
    """Hold out left/right halves, each with independent x/y support."""
    order = np.argsort(src[:, 0], kind="stable")
    left, right = np.array_split(order, 2)
    errors = []
    for train, hold in ((left,right),(right,left)):
        if len(train)<3 or np.ptp(src[train,0])<20 or np.ptp(src[train,1])<10:
            return None
        predicted = fit(src[train],dst[train],similarity)
        errors.extend(residuals(predicted,src[hold],dst[hold]))
    return float(np.sqrt(np.mean(np.square(errors))))


def select_model(src, dst, shape, minimum, anchors, mask_centers, *, allow_scale):
    """Return matrix, inlier mask, reason, diagnostics; no brightness inputs."""
    h,w=shape
    candidates=[]
    seen=set()
    for i,j in combinations(range(len(src)),2):
        if np.linalg.norm(src[i]-src[j])<25:
            continue
        for similarity in ((False,True) if allow_scale else (False,)):
            matrix=fit(src[[i,j]],dst[[i,j]],similarity)
            if similarity and not .97 <= scale_of(matrix) <= 1.03:
                continue
            good=residuals(matrix,src,dst)<=1.8
            key=(similarity,good.tobytes())
            if good.sum()<minimum or key in seen:
                continue
            seen.add(key)
            matrix=fit(src[good],dst[good],similarity)
            err=residuals(matrix,src,dst)
            good=err<=1.8
            n=int(good.sum())
            if (n<minimum or n<.70*len(src) or n<.50*anchors
                    or not distributed(src[good],w,h)):
                continue
            rms=float(np.sqrt(np.mean(err[good]**2)))
            if rms>1.3:
                continue
            candidates.append((n,rms,similarity,matrix,good))
    if not candidates:
        return None,None,"no_bounded_consensus",{}
    candidates.sort(key=lambda x:(-x[0],x[1],x[2]))
    n,rms,similarity,matrix,good=candidates[0]
    # A stronger out-of-bounds model must never be silently replaced by an
    # alias within bounds. Reject the strongest geometry first.
    if not limits(matrix,shape):
        return None,None,"outside_limits",{}
    if similarity:
        rigid=fit(src[good],dst[good])
        rigid_rms=float(np.sqrt(np.mean(residuals(rigid,src[good],dst[good])**2)))
        rigid_cv=regional_error(src[good],dst[good],False)
        scale_cv=regional_error(src[good],dst[good],True)
        if (n<8 or np.ptp(src[good,0])<max(100,.25*w)
                or rigid_rms-rms<.20 or rms>.80*rigid_rms
                or scale_cv is None or rigid_cv is None
                or scale_cv>2.5 or scale_cv>.85*rigid_cv):
            rigid_candidates=[c for c in candidates if not c[2]]
            if not rigid_candidates:
                return None,None,"scale_not_validated",{}
            n,rms,similarity,matrix,good=rigid_candidates[0]
    # Compare competing hypotheses over ALL masks, including unlit masks.
    for count,_,_,alternative,_ in candidates:
        if count<n-1:
            break
        if np.max(np.linalg.norm(apply(matrix,mask_centers)-apply(alternative,mask_centers),axis=1))>3:
            return None,None,"ambiguous_consensus",{}
    matrix=fit(src[good],dst[good],similarity)
    err=residuals(matrix,src,dst)
    good=err<=1.8
    n=int(good.sum())
    if n<minimum or n<.70*len(src) or n<.50*anchors or not distributed(src[good],w,h):
        return None,None,"weak_consensus",{}
    rms=float(np.sqrt(np.mean(err[good]**2)))
    cv=regional_error(src[good],dst[good],similarity)
    if not limits(matrix,shape) or rms>1.3:
        return None,None,"outside_limits",{}
    if cv is not None and cv>2.5:
        return None,None,"regional_conflict",{"regional_rms_px":cv}
    if similarity and cv is None:
        return None,None,"scale_not_validated",{}
    return matrix,good,"accepted",{"model":"similarity" if similarity else "rigid",
        "scale":scale_of(matrix),"regional_rms_px":cv}
