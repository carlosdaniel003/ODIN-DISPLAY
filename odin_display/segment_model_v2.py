"""Experimental V2: shared orientation-normalized, narrower native crops."""
import torch
from torch import nn
from torch.nn import functional as F

from .segment_model import NAMES,KINDS
from .segment_geometry import SEGMENTS,SIZE

ARCHITECTURE="OdinSegmentV2"
LONG,SHORT=48,32


class SegmentNetV2(nn.Module):
    def __init__(self):
        super().__init__()
        self.features=nn.Sequential(
            nn.Conv2d(1,8,5,stride=2,padding=2),nn.ReLU(),
            nn.Conv2d(8,16,3,stride=2,padding=1),nn.ReLU(),
            nn.Conv2d(16,24,3,stride=2,padding=1),nn.ReLU(),
            nn.AdaptiveAvgPool2d((4,6)))
        self.head=nn.Sequential(nn.Linear(24*4*6+4,32),nn.ReLU(),nn.Linear(32,1))
        self.register_buffer("kinds",F.one_hot(torch.tensor(KINDS),4).float(),persistent=False)

    def patches(self,x):
        if x.ndim!=4 or tuple(x.shape[1:])!=(1,*SIZE):
            raise ValueError("Entrada deve ser N × 1 × 200 × 660.")
        pad=LONG//2
        padded=F.pad(x,(pad,pad,pad,pad),mode="replicate")
        regions=[]
        for s,kind in zip(SEGMENTS,KINDS):
            h,w=(LONG,SHORT) if kind==1 else (SHORT,LONG)
            y,x0=s.y+pad-h//2,s.x+pad-w//2
            patch=padded[:,:,y:y+h,x0:x0+w]
            regions.append(patch.transpose(-1,-2) if kind==1 else patch)
        return torch.stack(regions,dim=1)

    def forward(self,x):
        f=self.features(self.patches(x).flatten(0,1)).flatten(1)
        return self.head(torch.cat((f,self.kinds.repeat(x.shape[0],1)),dim=1)).reshape(x.shape[0],len(NAMES))


def focus_weights(logits,labels,weights):
    """Detached online hard-example emphasis; unknown labels remain masked."""
    with torch.no_grad():
        known=torch.isfinite(labels)
        safe=torch.where(known,labels,0.)
        probability=logits.sigmoid()
        p_true=torch.where(safe==1,probability,1-probability)
        return torch.where(known,weights*(1+2*(1-p_true)),0.)
