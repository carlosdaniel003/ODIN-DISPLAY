import json
import tempfile
import unittest
from pathlib import Path

from odin_display.checks import new_plan
from odin_display.recipe_store import RecipeStore, from_debug, structure_signature, debug_geometry
from odin_display.reference_store import ReferenceStore


def recipe():
    p=new_plan()
    p["masks"]=[{"id":"MASK_001","roi":[.1,.2,.1,.1],"manual":{"on":[220,255],"off":[0,10]}}]
    p["checks"]=[{"name":"HI","states":{"MASK_001":"on"},"stable_ms":300,"reference":{"MASK_001":[220,255]}}]
    p["next_mask"]=2
    return p


class RecipeStoreTests(unittest.TestCase):
    def test_geometry_change_preserves_structure_and_blocks_calibration(self):
        with tempfile.TemporaryDirectory() as tmp:
            s=RecipeStore(tmp)
            p=recipe()
            s.save(p,{},"old",{"rotation":180})
            recovered,_,mismatch=s.load("new")
            self.assertTrue(mismatch)
            self.assertEqual(structure_signature(p),structure_signature(recovered))
            self.assertEqual(recovered["masks"][0]["manual"],{})
            self.assertEqual(recovered["checks"][0]["reference"],{})
            self.assertEqual(s.load("old")[0]["masks"][0]["manual"],p["masks"][0]["manual"])

    def test_invalidation_preserves_recipe_and_backup(self):
        with tempfile.TemporaryDirectory() as tmp:
            s=RecipeStore(tmp)
            s.save(recipe(),{},"a")
            s.invalidate("a")
            p,_,mismatch=s.load("a")
            self.assertFalse(mismatch)
            self.assertEqual(p["checks"][0]["name"],"HI")
            self.assertEqual(p["masks"][0]["manual"],{})
            backup=list(s.backups.glob("*.zip"))
            self.assertEqual(len(backup),1)
            self.assertTrue(ReferenceStore(backup[0]).load()[0]["masks"][0]["manual"])

    def test_migrate_different_geometry_keeps_old_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"checks"/"abc.zip"
            ReferenceStore(path).save(recipe(),{})
            s=RecipeStore(tmp)
            candidates,errors=s.legacy_candidates({})
            self.assertFalse(errors)
            s.migrate(candidates[0],"inspection/new",{})
            p,_,mismatch=s.load("inspection/new")
            self.assertTrue(mismatch)
            self.assertEqual(len(p["masks"]),1)
            self.assertTrue(path.exists())

    def test_debug_import_recovers_coordinates_not_calibration(self):
        p=recipe()
        data={"schema":"odin-display-check-debug-v1",
              "masks":[{"mask_id":"MASK_001","roi":p["masks"][0]["roi"],"samples":{"on":[255]}}],
              "checks":p["checks"]}
        restored=from_debug(data)
        self.assertEqual(structure_signature(p),structure_signature(restored))
        self.assertEqual(restored["masks"][0]["manual"],{})
        self.assertEqual(restored["checks"][0]["reference"],{})
        self.assertEqual(restored["next_mask"],2)

    def test_legacy_settings_recover_when_archive_absent(self):
        with tempfile.TemporaryDirectory() as tmp:
            s=RecipeStore(tmp)
            candidates,errors=s.legacy_candidates({"inspection/abc":json.dumps(recipe())})
            self.assertFalse(errors)
            s.migrate(candidates[0],"inspection/abc",{})
            self.assertFalse(s.load("inspection/abc")[2])


    def test_focus_adjustment_in_other_geometry_cannot_reactivate_old_evidence(self):
        with tempfile.TemporaryDirectory() as tmp:
            s=RecipeStore(tmp)
            s.save(recipe(),{},"old")
            s.invalidate("new")
            self.assertEqual(s.load("old")[0]["masks"][0]["manual"],{})
            self.assertTrue(s.load("new")[2])

    def test_debug_geometry_recovery(self):
        d={"schema":"odin-display-check-debug-v1","context":{"rotation":180,"roi":[.1,.2,.5,.6]}}
        self.assertEqual(debug_geometry(d),{"rotation":180,"roi":[.1,.2,.5,.6]})
        d["context"]["rotation"]=45
        with self.assertRaises(ValueError):
            debug_geometry(d)
