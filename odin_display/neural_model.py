"""Small experimental CNN shared by training and live neural inference."""
import cv2
import numpy as np
import torch
from torch import nn

from .neural_contract import CLASSES


class DisplayExpert(nn.Module):
    def __init__(self, num_classes=len(CLASSES)):
        super().__init__()
        self.features = nn.Sequential(
            nn.Conv2d(1,8,5,stride=2,padding=2),nn.ReLU(),
            nn.Conv2d(8,16,3,stride=2,padding=1),nn.ReLU(),
            nn.Conv2d(16,24,3,stride=2,padding=1),nn.ReLU(),
            nn.Conv2d(24,32,3,padding=1),nn.ReLU(),
            nn.AdaptiveAvgPool2d((5,16)))
        self.classifier = nn.Sequential(nn.Flatten(),nn.Linear(32*5*16,64),nn.ReLU(),nn.Linear(64,num_classes))

    def forward(self,x):
        return self.classifier(self.features(x))


# Preserve the class used by HI V2 without duplicating layers or changing state_dict keys.
class HiExpert(DisplayExpert):
    def __init__(self):
        super().__init__(len(CLASSES))


def tensor(values, rng=None):
    """Native V plane, fixed scaling. No flip, cutout, or fake defects."""
    if rng is not None:
        h,w = values.shape
        # Conservative global translation only, retain edge content.
        dx,dy = rng.uniform(-.012,.012)*w,rng.uniform(-.018,.018)*h
        matrix = np.float32([[1,0,dx],[0,1,dy]])
        values = cv2.warpAffine(values,matrix,(w,h),borderMode=cv2.BORDER_REPLICATE)
        values = np.clip(values.astype(np.float32)*rng.uniform(.94,1.06),0,255)
    return torch.from_numpy(np.ascontiguousarray(values,dtype=np.float32)/255.).unsqueeze(0)
