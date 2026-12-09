"""Offline labelled crop dataset; no image writes or runtime dependency."""
from collections import Counter
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path

import cv2
import numpy as np

from .neural_contract import ARCHITECTURE, CLASSES, DISPLAY_THRESHOLD, HI_SPEC


def label_for(folder, *, spec=HI_SPEC):
    name = folder.upper()
    if name == "01_OK_OFF":
        return spec.classes.index("OFF")
    if name == spec.target_folder:
        return 0
    if name.startswith("01_OK_"):
        return 1
    if name.startswith("02_NG_"):
        return 2
    return None


@dataclass
class Sample:
    path: str
    folder: str
    label: int
    digest: str
    pixels: np.ndarray


def scan(root, *, skip_originals=False, spec=HI_SPEC):
    root = Path(root)
    if not root.is_dir():
        raise ValueError("Dataset inexistente: " + str(root))
    samples, sizes, seen, duplicates, ignored, empty = [], Counter(), {}, [], [], []
    skipped_originals = []
    for folder in sorted(root.iterdir()):
        if not folder.is_dir():
            continue
        label = label_for(folder.name, spec=spec)
        if label is None:
            ignored.append(folder.name)
            continue
        paths = sorted(p for p in folder.rglob("*") if p.is_file() and p.suffix.lower()==".png")
        if skip_originals:
            skipped_originals.extend(p.relative_to(root).as_posix() for p in paths
                                     if p.stem.upper().endswith("_ORIGINAL"))
            paths = [p for p in paths if not p.stem.upper().endswith("_ORIGINAL")]
        if not paths:
            empty.append(folder.name)
        for path in paths:
            raw = path.read_bytes()
            image = cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_COLOR)
            relative = path.relative_to(root).as_posix()
            if image is None or min(image.shape[:2]) < 16:
                raise ValueError("PNG inválido ou muito pequeno: " + relative)
            values = image.max(axis=2)
            digest = sha256(str(values.shape).encode()+values.tobytes()).hexdigest()
            sizes[f"{values.shape[1]}x{values.shape[0]}"] += 1
            if digest in seen:
                previous = seen[digest]
                if previous.label != label:
                    raise ValueError("Pixels idênticos com rótulos conflitantes: "+previous.path+" / "+relative)
                duplicates.append({"file":relative,"same_as":previous.path})
            sample = Sample(relative,folder.name,label,digest,values)
            seen.setdefault(digest,sample)
            samples.append(sample)
    audit = {"counts_by_folder":dict(Counter(s.folder for s in samples)),
             "counts_by_class":{name:sum(s.label==i for s in samples) for i,name in enumerate(spec.classes)},
             "unique_by_class":{name:sum(s.label==i for s in seen.values()) for i,name in enumerate(spec.classes)},
             "sizes":dict(sizes),"duplicates":duplicates,"ignored_folders":ignored,"empty_folders":empty}
    if skip_originals:
        audit["skipped_originals"] = skipped_originals
    return samples,list(seen.values()),audit


def validate_training(audit, *, spec=HI_SPEC):
    if len(audit["sizes"]) != 1:
        raise ValueError("Use exclusivamente RECORTES de uma dimensão/orientação. Confira sizes no audit.")
    missing = [name for name in spec.classes if audit["unique_by_class"].get(name, 0) == 0]
    if missing:
        raise ValueError("Classes sem imagens únicas: " + ", ".join(missing) + ". Adicione PNGs rotulados (OFF em 01_OK_OFF).")
    if audit["empty_folders"]:
        raise ValueError("Pastas rotuladas vazias: "+", ".join(audit["empty_folders"]))
