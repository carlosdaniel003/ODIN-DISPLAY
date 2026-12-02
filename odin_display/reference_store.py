"""Atomic local archive; legacy QSettings plans remain readable by the caller."""
import hashlib
import json
import os
from pathlib import Path
import re
import tempfile
from zipfile import BadZipFile, ZIP_STORED, ZipFile


def image_key(data):
    return hashlib.sha256(data).hexdigest()


def referenced_images(plan):
    keys = set()
    for item in [*plan.get("checks", []), {"reference_image": plan.get("board_off_image")}]:
        meta = item.get("reference_image")
        if meta is None:
            continue
        key = meta.get("sha256") if isinstance(meta, dict) else None
        if not isinstance(key, str) or not re.fullmatch(r"[0-9a-f]{64}", key):
            raise ValueError("Identificador de foto inválido.")
        keys.add(key)
    return keys


class ReferenceStore:
    def __init__(self, path):
        self.path = Path(path)

    def load(self, include_images=False):
        if not self.path.exists():
            return None, {}
        try:
            with ZipFile(self.path, "r") as archive:
                plan = json.loads(archive.read("plan.json"))
                keys = referenced_images(plan)
                images = {}
                for key in keys:
                    name = f"images/{key}.png"
                    # Missing photo must not silently masquerade as a saved reference.
                    if name not in archive.namelist():
                        raise ValueError("Foto de referência ausente no arquivo local.")
                    if include_images:
                        data = archive.read(name)
                        if image_key(data) != key:
                            raise ValueError("Foto de referência corrompida.")
                        images[key] = data
        except (BadZipFile, KeyError, AttributeError) as exc:
            raise ValueError("Arquivo local de referências inválido.") from exc
        return plan, images

    def save(self, plan, images):
        keys = referenced_images(plan)
        for key in keys:
            if key not in images or image_key(images[key]) != key:
                raise ValueError("Foto de referência ausente ou inconsistente.")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = None
        try:
            with tempfile.NamedTemporaryFile(dir=self.path.parent, suffix=".tmp", delete=False) as file:
                tmp = Path(file.name)
            with ZipFile(tmp, "w", compression=ZIP_STORED) as archive:
                archive.writestr("plan.json", json.dumps(plan, ensure_ascii=False, allow_nan=False))
                for key in sorted(keys):
                    archive.writestr(f"images/{key}.png", images[key])
            os.replace(tmp, self.path)
        finally:
            if tmp is not None and tmp.exists():
                tmp.unlink()
