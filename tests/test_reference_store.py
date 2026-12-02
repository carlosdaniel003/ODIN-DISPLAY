import tempfile
import unittest
from pathlib import Path

from odin_display.reference_store import ReferenceStore, image_key
from odin_display.checks import new_plan, calibration_details, ON, OFF


class ReferenceStoreTests(unittest.TestCase):
    def test_round_trip_and_replacement(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = ReferenceStore(Path(tmp) / "profile.zip")
            self.assertEqual(store.load(), (None, {}))
            p = new_plan()
            data = b"test image payload"
            key = image_key(data)
            p["checks"] = [{"name":"H1","reference_image":{"sha256":key}}]
            store.save(p, {key:data})
            self.assertEqual(store.load(), (p, {}))
            self.assertEqual(store.load(True), (p, {key:data}))
            p["checks"].clear()
            store.save(p, {key:data})
            self.assertEqual(store.load(True), (p, {}))

    def test_failed_save_preserves_previous_archive(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = ReferenceStore(Path(tmp) / "profile.zip")
            p = new_plan()
            store.save(p, {})
            bad = new_plan()
            bad["checks"] = [{"reference_image":{"sha256":"a"*64}}]
            with self.assertRaises(ValueError):
                store.save(bad,{})
            self.assertEqual(store.load(), (p, {}))


class CalibrationDebugTests(unittest.TestCase):
    def test_missing_and_gap_are_distinct(self):
        p = new_plan()
        m = {"id":"A","manual":{ON:[230,250]}}
        d = calibration_details(p,m)
        self.assertEqual(d["missing"],[OFF])
        p["board_off"] = {"A":[210,220]}
        d = calibration_details(p,m)
        self.assertEqual(d["status"],"insufficient_gap")
        self.assertEqual(d["gap"],10)
        p["board_off"]["A"] = [5,20]
        d = calibration_details(p,m)
        self.assertEqual(d["status"],"ready")
        self.assertEqual(d["samples"][OFF][0]["source"],"placa OFF")

    def test_missing_on_still_blocks_after_board_off(self):
        p = new_plan()
        p["board_off"] = {"A":[5,20]}
        self.assertEqual(calibration_details(p,{"id":"A"})["missing"],[ON])
