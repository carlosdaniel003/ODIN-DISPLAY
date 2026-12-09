"""ODIN SEGMENT V1: shared local CNN, 30 independent observed-state logits."""
import torch
from torch import nn
from torch.nn import functional as F

from .segment_geometry import SEGMENTS,SIZE

ARCHITECTURE="OdinSegmentV1"
NAMES=tuple(s.name for s in SEGMENTS)
PATCH=64
# Native image windows only; no brightness rules, mode input or optical fallback.
KINDS=tuple(2 if s.name=="FM" else 3 if s.name=="PONTO"
            else 0 if s.name[-1] in "ADG" else 1 for s in SEGMENTS)


class SegmentNet(nn.Module):
    def __init__(self):
        super().__init__()
        self.features=nn.Sequential(
            nn.Conv2d(1,8,5,stride=2,padding=2),nn.ReLU(),
            nn.Conv2d(8,16,3,stride=2,padding=1),nn.ReLU(),
            nn.Conv2d(16,24,3,stride=2,padding=1),nn.ReLU(),
            nn.AdaptiveAvgPool2d((4,4)))
        self.head=nn.Sequential(nn.Linear(24*4*4+4,32),nn.ReLU(),nn.Linear(32,1))
        self.register_buffer("kinds",F.one_hot(torch.tensor(KINDS),4).float(),persistent=False)

    def forward(self,x):
        if x.ndim!=4 or tuple(x.shape[1:])!=(1,*SIZE):
            raise ValueError("Entrada deve ser N × 1 × 200 × 660.")
        pad=PATCH//2
        padded=F.pad(x,(pad,pad,pad,pad),mode="replicate")
        patches=torch.stack([padded[:,:,s.y:s.y+PATCH,s.x:s.x+PATCH]
                             for s in SEGMENTS],dim=1)
        features=self.features(patches.flatten(0,1)).flatten(1)
        kinds=self.kinds.repeat(x.shape[0],1)
        return self.head(torch.cat((features,kinds),dim=1)).reshape(x.shape[0],len(NAMES))


def label_tensor(samples):
    return torch.tensor([[float("nan") if v is None else float(v) for v in s.observed]
                         for s in samples],dtype=torch.float32)


def balanced_weights(labels):
    known=torch.isfinite(labels)
    on=(labels==1).sum(0)
    off=(labels==0).sum(0)
    total=on+off
    both=(on>0)&(off>0)
    positive=torch.where(both,total/(2*on.clamp_min(1)),1.)
    negative=torch.where(both,total/(2*off.clamp_min(1)),1.)
    return torch.where(known,torch.where(labels==1,positive,negative),0.)


def masked_bce(logits,labels,weights):
    known=torch.isfinite(labels)
    if not known.any():
        raise ValueError("Lote sem rótulos observados.")
    safe=torch.where(known,labels,0.)
    loss=F.binary_cross_entropy_with_logits(logits,safe,reduction="none")
    weights=torch.where(known,weights,0.)
    return (loss*weights).sum()/weights.sum()
