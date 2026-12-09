import tempfile
import unittest
from copy import deepcopy

from PyQt6.QtCore import QByteArray, QBuffer, QIODevice, QSize
from PyQt6.QtGui import QImage, QColor, QPainter

from odin_display.checks import new_plan, reference_gaps, validate, bounds
from odin_display.mask_edit import move_mask, toggle_state
from odin_display.reference_store import image_key
from odin_display.recipe_store import RecipeStore
from odin_display.reference_recovery import recover_samples
from odin_display.segment_reader import read_segments


def photo(value_a, value_b):
    image = QImage(100,100,QImage.Format.Format_RGB888)
    image.fill(QColor(0,0,0))
    painter = QPainter(image)
    painter.fillRect(10,10,25,25,QColor(value_a,value_a,value_a))
    painter.fillRect(60,10,25,25,QColor(value_b,value_b,value_b))
    painter.end()
    data = QByteArray()
    buffer = QBuffer(data)
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    assert image.save(buffer,"PNG")
    buffer.close()
    raw = bytes(data)
    return image, {"sha256":image_key(raw)}, raw


def fixture():
    plan = new_plan()
    plan["masks"] = [{"id":"A","roi":[.1,.1,.2,.2],"manual":{}},
                     {"id":"B","roi":[.6,.1,.2,.2],"manual":{}}]
    images = {}
    for name, a, b, states in [("HI",100,255,{"A":"off","B":"on"}),
                               ("AUX",255,0,{"A":"on","B":"off"})]:
        image, meta, data = photo(a,b)
        images[meta["sha256"]] = data
        plan["checks"].append({"name":name,"states":states,"stable_ms":300,
            "reference":read_segments(image,plan["masks"]),"reference_image":meta})
    image,meta,data = photo(0,0)
    images[meta["sha256"]] = data
    plan["board_off_image"] = meta
    plan["board_off"] = read_segments(image,plan["masks"])
    return plan,images


class RecoveryTests(unittest.TestCase):
    def test_missing_phase_sample_blocks_even_with_valid_global_bounds(self):
        p,images=fixture()
        del p["checks"][0]["reference"]["A"]
        self.assertIsNotNone(bounds(p,p["masks"][0]))
        self.assertEqual(reference_gaps(p),{0:("A",)})
        self.assertTrue(any("amostra(s)" in e for e in validate(p)))
        old=deepcopy(p)
        self.assertEqual(recover_samples(p,images,0,QSize(100,100)),())
        self.assertEqual(p,old)
        self.assertEqual(recover_samples(p,images,0,QSize(100,100),confirmed=True),("A",))
        self.assertEqual(p["checks"][0]["reference"]["A"],[100,100])
        self.assertEqual(p["checks"][0]["reference"]["B"],old["checks"][0]["reference"]["B"])
        self.assertEqual(validate(p),[])
        self.assertGreater(bounds(p,p["masks"][0])[0],75.9)

    def test_move_recovers_same_photos_without_replacing_other_samples(self):
        p,images=fixture()
        old=deepcopy(p)
        self.assertTrue(move_mask(p,"A",[.12,.12,.2,.2]))
        self.assertEqual(reference_gaps(p),{-1:("A",),0:("A",),1:("A",)})
        for i in list(reference_gaps(p)):
            recover_samples(p,images,i,QSize(100,100),confirmed=True)
        self.assertFalse(reference_gaps(p))
        self.assertEqual(p["checks"][0]["reference"]["B"],old["checks"][0]["reference"]["B"])
        self.assertEqual(p["checks"][0]["states"],old["checks"][0]["states"])

    def test_state_edit_requires_review(self):
        p,images=fixture()
        toggle_state(p,0,"A")
        before=deepcopy(p)
        self.assertEqual(recover_samples(p,images,0,QSize(100,100)),())
        self.assertEqual(p,before)
        self.assertIn(0,reference_gaps(p))

    def test_wrong_size_corruption_and_inconsistent_existing_are_atomic(self):
        p,images=fixture()
        del p["checks"][0]["reference"]["A"]
        old=deepcopy(p)
        with self.assertRaises(ValueError):
            recover_samples(p,images,0,QSize(101,100),confirmed=True)
        with self.assertRaises(ValueError):
            recover_samples(p,{},0,QSize(100,100),confirmed=True)
        self.assertEqual(p,old)
        p["checks"][0]["reference"]["B"]=[100,100]
        old=deepcopy(p)
        with self.assertRaises(ValueError):
            recover_samples(p,images,0,QSize(100,100),confirmed=True)
        self.assertEqual(p,old)

    def test_persistence_and_no_repeated_recovery(self):
        p,images=fixture()
        del p["checks"][0]["reference"]["A"]
        with tempfile.TemporaryDirectory() as tmp:
            store=RecipeStore(tmp)
            store.save(p,images,"same")
            p,images,_=store.load("same",True)
            recover_samples(p,images,0,QSize(100,100),confirmed=True)
            store.save(p,images,"same")
            restored,photos,mismatch=store.load("same",True)
            self.assertFalse(mismatch)
            self.assertFalse(reference_gaps(restored))
            self.assertEqual(restored["checks"][0]["reference"]["A"],[100,100])
            self.assertEqual(len(list(store.backups.glob("*.zip"))),1)
            self.assertEqual(photos,images)
            foreign,_,mismatch=store.load("other",True)
            self.assertTrue(mismatch)
            self.assertFalse(foreign["checks"][0].get("reference_image"))
