"""Permanent local display recipe, independent of capture configuration.

A geometry change never creates an empty recipe. Photometric evidence is
usable only in the geometry in which it was captured. Legacy files are
read-only migration sources, and every replacement has a local backup.
"""
from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import shutil
from uuid import uuid4

from .checks import ON, OFF, new_plan, valid_rect
from .reference_store import ReferenceStore


def check_structure(plan):
    if not isinstance(plan,dict) or plan.get("version") != 1:
        raise ValueError("Versão da receita inválida.")
    masks,checks = plan.get("masks"),plan.get("checks")
    if not isinstance(masks,list) or not isinstance(checks,list):
        raise ValueError("Receita inválida.")
    ids = set()
    for m in masks:
        if (not isinstance(m,dict) or not isinstance(m.get("id"),str)
                or m["id"] in ids or not valid_rect(m.get("roi"))):
            raise ValueError("Máscara inválida na receita.")
        ids.add(m["id"])
    names = set()
    for c in checks:
        if (not isinstance(c,dict) or not isinstance(c.get("name"),str)
                or not c["name"].strip() or c["name"].casefold() in names
                or not isinstance(c.get("states"),dict)
                or any(mid not in ids or state not in (ON,OFF) for mid,state in c["states"].items())
                or ("blinking" in c and type(c["blinking"]) is not bool)
                or type(c.get("stable_ms")) is not int or not 200 <= c["stable_ms"] <= 5000):
            raise ValueError("CHECK inválido na receita.")
        names.add(c["name"].casefold())
    next_mask = plan.get("next_mask")
    if type(next_mask) is not int or next_mask < 1:
        raise ValueError("Contador de máscaras inválido.")
    if any(f"MASK_{next_mask:03d}" == mid for mid in ids):
        raise ValueError("Contador de máscaras duplicado.")
    return plan


def without_calibration(plan):
    """Keep all editable structural data; clear only optical evidence."""
    p = deepcopy(check_structure(plan))
    for m in p["masks"]:
        m["manual"] = {}
    for c in p["checks"]:
        c["reference"] = {}
        c.pop("reference_image",None)
    p.pop("board_off",None)
    p.pop("board_off_image",None)
    return p


def structure_signature(plan):
    p = without_calibration(plan)
    p.pop("recipe_geometry_key",None)
    p.pop("recipe_geometry",None)
    return hashlib.sha256(json.dumps(p,sort_keys=True,ensure_ascii=False).encode()).hexdigest()


def clean_empty_recipe(plan):
    """A recipe without CHECKS cannot retain masks or optical evidence."""
    check_structure(plan)
    return deepcopy(plan) if plan["checks"] else new_plan()


def remove_check(plan, index):
    """Masks are shared until the last CHECK is explicitly removed."""
    p = deepcopy(check_structure(plan))
    if not 0 <= index < len(p["checks"]):
        raise IndexError("CHECK inexistente.")
    del p["checks"][index]
    return clean_empty_recipe(p)


def from_debug(data):
    """Recover structure only, never treat diagnostic statistics as calibration."""
    if not isinstance(data,dict) or data.get("schema") != "odin-display-check-debug-v1":
        raise ValueError("Arquivo não é um debug CHECKS compatível.")
    p = new_plan()
    p["masks"] = [{"id":m["mask_id"],"roi":m["roi"],"manual":{}} for m in data["masks"]]
    p["checks"] = [{"name":c["name"],"states":c["states"],"stable_ms":c["stable_ms"],
                    "reference":{}, **({"blinking":c["blinking"]} if "blinking" in c else {})} for c in data["checks"]]
    numbers = [int(m["id"].split("_")[-1]) for m in p["masks"]
               if re.fullmatch(r"MASK_\d+",m["id"])]
    p["next_mask"] = max(numbers,default=0)+1
    if not p["checks"]:
        raise ValueError("Debug não contém uma receita.")
    return check_structure(p)


class RecipeStore:
    def __init__(self, root):
        self.root = Path(root)
        self.archive = ReferenceStore(self.root/"recipe.zip")
        self.backups = self.root/"recipe_backups"

    def load(self, key, include_images=False):
        plan,images = self.archive.load(include_images)
        if plan is None:
            return None,{},False
        plan = clean_empty_recipe(plan)
        if not plan["checks"]:
            return plan,{},False
        mismatch = bool(plan["checks"]) and plan.get("recipe_geometry_key") != key
        if mismatch:
            return without_calibration(plan),{},True
        return plan,images,False

    def save(self, plan, images, key, geometry=None):
        p = clean_empty_recipe(plan)
        p["recipe_geometry_key"] = key
        p["recipe_geometry"] = geometry
        if self.archive.path.exists():
            # Never replace the current recipe if making its backup fails.
            self.backups.mkdir(parents=True,exist_ok=True)
            stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S_%f")
            backup = self.backups/f"{stamp}_{uuid4().hex[:8]}.zip"
            shutil.copy2(self.archive.path,backup)
        self.archive.save(p,images)

    def invalidate(self, key):
        plan,_ = self.archive.load()
        if plan is None:
            return
        # Invalidate even when the current geometry differs. A later return
        # to the old geometry must not reactivate pre-adjustment evidence.
        cleared = without_calibration(plan)
        if cleared != plan:
            self.save(cleared,{},plan.get("recipe_geometry_key"),plan.get("recipe_geometry"))

    def legacy_candidates(self, settings_plans):
        """Return nonempty plans, archive preferred over same-key QSettings."""
        candidates, archived, errors = [], set(), []
        for path in sorted((self.root/"checks").glob("*.zip")):
            key = "inspection/"+path.stem
            try:
                plan,_ = ReferenceStore(path).load()
                check_structure(plan)
                archived.add(key)
                if plan["masks"] or plan["checks"]:
                    candidates.append((key,plan,path))
            except (OSError,ValueError,KeyError,TypeError,AttributeError):
                errors.append(path.name)
        for key,raw in settings_plans.items():
            if key in archived:
                continue
            try:
                plan = check_structure(json.loads(str(raw)))
                if plan["masks"] or plan["checks"]:
                    candidates.append((key,plan,None))
            except (ValueError,KeyError,TypeError,AttributeError):
                errors.append(key)
        return candidates,errors

    def migrate(self, candidate, active_key, geometry):
        key,plan,path = candidate
        if key == active_key:
            images = ReferenceStore(path).load(True)[1] if path else {}
            self.save(plan,images,key,geometry)
        else:
            # Preserve the old file, but never activate foreign calibration.
            self.save(without_calibration(plan),{},key,None)
