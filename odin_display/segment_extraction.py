"""Adaptive luminous landmarks for offline geometry; not a classifier."""
from dataclasses import dataclass
import cv2
import numpy as np


@dataclass(frozen=True)
class Segment:
    center: tuple
    length: float
    width: float
    angle: float


def _describe(points):
    if len(points)<8 or len(points)>2400:
        return None
    _,(a,b),angle=cv2.minAreaRect(points.astype(np.float32))
    length,width=max(a,b)+1.,min(a,b)+1.
    if width<2 or length>65 or length/width>10 or len(points)/(length*width)<.45:
        return None
    if a<b:
        angle+=90.
    return Segment(tuple(map(float,points.mean(axis=0))),length,width,float(angle%180))


def extract_landmarks(values):
    """Return descriptors and measured extraction diagnostics.

    Local background/peak set thresholds; distance seeds divide connected
    halos using watershed. Shape is measured only on actual high-core pixels.
    No mask positions or expected states guide the extraction.
    """
    if values.ndim!=2 or values.dtype!=np.uint8:
        raise ValueError('Expected native grayscale uint8 image.')
    smooth=cv2.GaussianBlur(values,(3,3),.55)
    bg=cv2.morphologyEx(smooth,cv2.MORPH_OPEN,cv2.getStructuringElement(cv2.MORPH_ELLIPSE,(45,45)))
    peak=cv2.dilate(smooth,cv2.getStructuringElement(cv2.MORPH_ELLIPSE,(43,43)))
    contrast=peak.astype(np.float32)-bg
    signal=smooth.astype(np.float32)-bg
    eligible=(peak>=110)&(contrast>=55)
    relative=signal/np.maximum(contrast,1.)
    support=np.uint8(eligible&(relative>=.65)&(smooth>=90))
    core=np.uint8(eligible&(relative>=.91)&(smooth>=105))
    support|=core
    # Erode only the high core by distance to its edge. Keep one connected
    # seed per surviving ridge, never create a seed at a nominal mask center.
    distance=cv2.distanceTransform(core,cv2.DIST_L2,5)
    seeds=np.uint8(distance>=2.)
    n,labels,stats,_=cv2.connectedComponentsWithStats(seeds,connectivity=8)
    markers=np.zeros(values.shape,np.int32)
    markers[support==0]=1
    seed_count=0
    for i in range(1,n):
        if stats[i,cv2.CC_STAT_AREA]<4:
            continue
        seed_count+=1
        markers[labels==i]=seed_count+1
    support_count=cv2.connectedComponents(support,connectivity=8)[0]-1
    info={'support_components':int(support_count),'distance_seeds':seed_count,'landmarks':0,'rejected_regions':0}
    if not seed_count or seed_count>128:
        return (),info
    # Watershed can separate lower-level halos, but may not manufacture
    # bright pixels in dark gaps. Core descriptors use only original core.
    elevation=cv2.cvtColor(255-smooth,cv2.COLOR_GRAY2BGR)
    cv2.watershed(elevation,markers)
    found=[]
    for label in range(2,seed_count+2):
        yy,xx=np.nonzero((markers==label)&(core>0))
        points=np.column_stack((xx,yy))
        s=_describe(points)
        if s is None:
            info['rejected_regions']+=1
            continue
        # Independent higher local threshold must retain a stable center.
        high=relative[yy,xx]>=.95
        tight=_describe(points[high])
        if tight is None or np.linalg.norm(np.asarray(s.center)-tight.center)>2.5 or tight.length/s.length<.60:
            info['rejected_regions']+=1
            continue
        found.append(s)
    info['landmarks']=len(found)
    return tuple(found),info
