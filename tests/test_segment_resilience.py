"""Synthetic segment metrics, real preflight and read-only evaluation."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch
import json
import unittest

import cv2
import numpy as np

from odin_display.audit_resilience import load_batch
from odin_display.audit_segment_resilience import evaluate_candidates, main, priority
from odin_display.generate_defects import generate
from odin_display.resilience_training_data import screen_candidates
from odin_display.neural_dataset import scan
from odin_display.segment_annotation import NAMES
from odin_display.segment_geometry import SEGMENTS,SIZE,bounds
from odin_display.segment_stress_metrics import score_case,summarize_cases,dim_summary,segment_counts


def case(kind,indices,after):
    before=[0]*30
    for i in indices:
        before[i]=0 if kind=="extra" else 1
    observed=before.copy()
    for i,value in zip(indices,after):
        observed[i]=value
    return {"file":"example.png","source":"original.png","mode":"HI","kind":kind,
            "segments":[NAMES[i] for i in indices],"source_states":before,"observed_states":observed}


class MetricsTests(unittest.TestCase):
    def test_missing_and_preserved_errors_separated(self):
        meta=case("character_missing",(15,16),(0,0))
        scores=[.01]*30
        scores[16]=.50
        scores[22]=.99
        source=[.99 if v else .01 for v in meta["source_states"]]
        row=score_case(meta,scores,source)
        result=summarize_cases([row])
        self.assertTrue(priority(meta))
        self.assertEqual(result["changed"]["correct"],1)
        self.assertEqual(result["changed"]["uncertain"],1)
        self.assertEqual(result["preserved"]["wrong"],1)
        self.assertEqual(result["all"]["known"],30)
        self.assertEqual(result["all"]["correct"],28)
        self.assertFalse(row["all_intended_changes_localized"])
        self.assertEqual(segment_counts([row])["3C"]["changed"]["uncertain"],1)

    def test_unknown_dim_is_not_correct_or_wrong(self):
        meta=case("dim",(15,),(None,))
        source=[.01]*30
        source[15]=.99
        scores=source.copy()
        scores[15]=.40
        row=score_case(meta,scores,source)
        result=summarize_cases([row])
        self.assertEqual(result["changed"]["known"],0)
        self.assertEqual(result["changed"]["unknown_reference"],1)
        self.assertEqual(result["changed"]["unknown_predicted_uncertain"],1)
        self.assertIsNone(result["changed"]["accuracy"])
        self.assertEqual(result["all"]["correct"],29)
        self.assertFalse(row["all_changed_known_correct"])
        self.assertAlmostEqual(dim_summary([row])["mean_score_reduction"],.59)

    def test_extra_at_unsupported_position_and_known_threshold(self):
        meta=case("extra",(0,),(1,))
        scores=[.1]*30
        scores[0]=.9
        row=score_case(meta,scores,[.01]*30)
        self.assertTrue(row["all_known_correct"])
        self.assertTrue(row["all_intended_changes_localized"])
        self.assertEqual(segment_counts([row])["1A"]["changed"]["correct_on"],1)
        with self.assertRaises(ValueError):
            score_case(meta,[float("nan")]*30,[.01]*30)

    def test_generated_batch_preflight_and_evaluation_read_only(self):
        with TemporaryDirectory() as d:
            root=Path(d)
            dataset=root/"dataset"
            for mode,glyphs in (("HI",("","BCEFG","BC","")),("BT",("CDEFG","DEF","BCDEF","ADEFG"))):
                values=np.full(SIZE,12,np.uint8)
                states=tuple(int(c in g) for g in glyphs for c in "ABCDEFG")+(0,0)
                for seg,v in zip(SEGMENTS,states):
                    if v:
                        x,y,w,h=bounds(seg)
                        values[y:y+h,x:x+w]=240
                path=dataset/f"01_OK_{mode}"/"crop.png"
                path.parent.mkdir(parents=True)
                path.write_bytes(cv2.imencode(".png",values)[1].tobytes())
            batch=root/"batch"
            manifest=generate(dataset,batch)
            before={p:p.read_bytes() for p in root.rglob("*") if p.is_file()}
            samples,entries,_=load_batch(batch,dataset)
            originals,_,_=scan(dataset,skip_originals=True)
            accepted,rejected=screen_candidates(samples,entries,originals,("HI","BT"))
            self.assertEqual(rejected,[])
            self.assertEqual(len(accepted),manifest["generated"])
            by_file={s.path:s for s in samples}
            scores={r["source"]:[.99 if v else .01 for v in r["source_states"]] for r in accepted}
            predictor=Mock()
            lookup={by_file[r["file"]].pixels.tobytes():tuple(.5 if v is None else .99 if v else .01
                    for v in r["observed_states"]) for r in accepted}
            predictor.predict.side_effect=lambda v:lookup[v.tobytes()]
            rows=evaluate_candidates(samples,accepted,predictor,scores)
            self.assertEqual(len(rows),len(accepted))
            self.assertEqual(predictor.predict.call_count,len(accepted))
            self.assertTrue(any(priority(r) for r in rows))
            summary=summarize_cases(rows)
            self.assertEqual(summary["all"]["total"],len(rows)*30)
            self.assertEqual(summary["all"]["correct"],summary["all"]["known"])
            self.assertEqual(before,{p:p.read_bytes() for p in before})

    def test_cli_refuses_existing_report_before_audit(self):
        with TemporaryDirectory() as d:
            root=Path(d)
            output=root/"reports"/"segment_resilience"/"existing.json"
            output.parent.mkdir(parents=True)
            output.write_text("original",encoding="utf-8")
            with patch("odin_display.audit_segment_resilience.ROOT",root), \
                 patch("odin_display.audit_segment_resilience.audit") as run:
                self.assertEqual(main(["--batch","batch","--audit","audit.json",
                                       "--report",str(output)]),2)
                run.assert_not_called()
            self.assertEqual(output.read_text(encoding="utf-8"),"original")
