"""Tests of automatic annotation generation and append-only storage."""
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import sqlite3
import cv2
import numpy as np

from odin_display.segment_annotation import initial_draft
from odin_display.segment_annotation_store import AnnotationStore, generate_all, load_crop, encode, decode
from odin_display.segment_geometry import SEGMENTS,SIZE,bounds


class AnnotationStoreTests(unittest.TestCase):
    def setUp(self):
        temp=TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name)
        self.dataset=self.root/"dataset"
        self.db=self.root/"reports"/"annotations.sqlite3"
        self.store=AnnotationStore(self.dataset,self.db)
        self.relative="01_OK_HI/a.png"
        self.pixels=np.full(SIZE,12,np.uint8)
        for seg in SEGMENTS:
            if seg.name in ("2B","2C","2E","2F","2G","3B","3C"):
                x,y,w,h=bounds(seg)
                self.pixels[y:y+h,x:x+w]=240
        self.write(self.relative,self.pixels)
        self.write("01_OK_OFF/a.png",np.zeros(SIZE,np.uint8))

    def write(self,relative,values):
        p=self.dataset/relative
        p.parent.mkdir(parents=True,exist_ok=True)
        p.write_bytes(cv2.imencode(".png",values)[1].tobytes())

    def identity(self,relative=None):
        return load_crop(self.dataset/(relative or self.relative))[2:]

    def test_batch_idempotent_and_read_only(self):
        before={p:p.read_bytes() for p in self.dataset.rglob("*.png")}
        first=generate_all(self.store)
        self.assertEqual(first["generated"],2)
        self.assertEqual(first["errors"],[])
        self.assertEqual(first["observed"],60)
        self.assertEqual(first["human_reviewed"],0)
        self.assertEqual(first["unregistered"],1)
        second=generate_all(AnnotationStore(self.dataset,self.db))
        self.assertEqual(second["generated"],0)
        self.assertEqual(second["preserved"],2)
        self.assertEqual(before,{p:p.read_bytes() for p in before})

    def test_unknown_not_converted_to_off(self):
        self.write("02_NG_HI/dark.png",np.zeros(SIZE,np.uint8))
        self.write("01_OK_OFF/bright.png",np.full(SIZE,160,np.uint8))
        result=generate_all(self.store)
        self.assertEqual(result["unknown"],60)
        self.assertEqual(result["generated"],4)

    def test_manual_revision_preserved_and_conflict_detected(self):
        generate_all(self.store)
        digest,pixels=self.identity()
        rev,draft,registered=self.store.load(self.relative,digest,pixels)
        draft.set_mark("3B","missing")
        new=self.store.save(self.relative,digest,pixels,draft,registered,
                            expected_revision=rev,method="manual_edit")
        with self.assertRaisesRegex(ValueError,"outra sessão"):
            self.store.save(self.relative,digest,pixels,draft,registered,
                            expected_revision=rev,method="manual_edit")
        generate_all(self.store)
        actual,stored,_=self.store.load(self.relative,digest,pixels)
        self.assertEqual(actual,new)
        self.assertEqual(stored.marks["3B"].state,"missing")
        self.assertFalse(stored.confirmed)
        with closing(sqlite3.connect(self.db)) as con:
            self.assertEqual(con.execute("SELECT COUNT(*) FROM annotations").fetchone()[0],3)

    def test_replaced_photo_gets_new_identity(self):
        generate_all(self.store)
        old=self.identity()
        modified=self.pixels.copy()
        modified[0,0]=33
        self.write(self.relative,modified)
        new=self.identity()
        self.assertNotEqual(old,new)
        self.assertIsNone(self.store.load(self.relative,*new))
        self.assertEqual(generate_all(self.store)["generated"],1)
        self.assertIsNotNone(self.store.load(self.relative,*old))
        self.assertIsNotNone(self.store.load(self.relative,*new))

    def test_corrupt_photo_and_payload_rejected(self):
        (self.dataset/"01_OK_HI/bad.png").write_bytes(b"invalid")
        report=generate_all(self.store)
        self.assertEqual(len(report["errors"]),1)
        self.assertEqual(report["generated"],2)
        draft,registered=initial_draft(self.pixels,self.relative,self.dataset)
        payload=encode(draft,registered)
        payload["segments"][0]["observed"]=1-payload["segments"][0]["observed"]
        with self.assertRaises(ValueError):
            decode(payload)
