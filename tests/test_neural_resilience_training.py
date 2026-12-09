"""Stage 3 review, isolation, and candidate-only training policy."""
from collections import Counter
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import cv2
import numpy as np

from odin_display.expert_registry import ExpertRegistry, MODEL_NAMES
from odin_display.generate_defects import digest
from odin_display.neural_dataset import scan
from odin_display.neural_evaluation import summarize
from odin_display.neural_training import balanced_order
from odin_display.resilience_training_data import partition, reviewed_entries, screen_candidates, prepare
from odin_display.train_resilience import run, verify_baseline, plan_models
from odin_display.segment_geometry import SEGMENTS, SIZE, bounds, read_segments
from odin_display.neural_dataset import Sample
from odin_display.synthetic_defects import Reference, Fault, render


class ResilienceTrainingTests(unittest.TestCase):
    def setUp(self):
        import json
        temp=TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name)
        self.dataset=self.root/"dataset"
        self.batch=self.root/"reports"/"synthetic_defects"/"lot"
        self.registry=ExpertRegistry()
        self.entries=[]
        self.active={}
        for i,mode in enumerate(self.registry.available_checks):
            for j in range(2):
                source=f"01_OK_{mode}/{j}.png"
                file=f"02_NG_{mode}/{j}.png"
                before=[0]*30
                before[15]=before[16]=1
                after=before.copy()
                after[15]=after[16]=0
                self.entries.append({"file":file,"mode":mode,"kind":"character_missing",
                    "source":source,"source_pixel_sha256":self.png(self.dataset/source,10+i*2+j),
                    "pixel_sha256":self.png(self.batch/file,100+i*2+j),
                    "source_states":before,"observed_states":after,"segments":["3B","3C"],
                    "donor":None,"donor_pixel_sha256":None,"review_required":True})
        self.png(self.dataset/"01_OK_OFF/off.png",1)
        self.png(self.dataset/"02_NG_USB/real.png",220)
        m={"schema":"odin-synthetic-defects-v1","synthetic_only":True,"training_authorized":False,
           "independent_test":False,"dataset":str(self.dataset),"size":[660,200],
           "segment_order":[s.name for s in SEGMENTS],"images":self.entries,"generated":len(self.entries),
           "by_mode":dict(Counter(r["mode"] for r in self.entries)),
           "by_kind":{"character_missing":len(self.entries)}}
        path=self.batch/"manifest.json"
        path.write_text(json.dumps(m),encoding="utf-8")
        self.hash=sha256(path.read_bytes()).hexdigest()
        self.review={"schema":"odin-synthetic-review-v1","manifest_sha256":self.hash,
                     "decisions":{r["file"]:"ACEITAR" for r in self.entries}}
        self.audit={"schema":"odin-resilience-audit-v1","manifest_sha256":self.hash,
                    "dataset":str(self.dataset),"batch":str(self.batch),"display_threshold":.9,
                    "candidates":10,"completed_predictions":50,"final_errors":[],"models":[]}
        self.baseline={"schema":"odin-expert-retraining-v1","dataset":str(self.dataset),
                       "final_errors":[],"models":[]}
        for check in self.registry.available_checks:
            spec=self.registry.spec(check)
            active=self.root/spec.output_dir/spec.model_filename
            active.parent.mkdir(parents=True)
            active.write_bytes(check.encode())
            self.active[check]=active
            weight_hash=sha256(active.read_bytes()).hexdigest()
            self.audit["models"].append({"check":check,"model":MODEL_NAMES[check],
                "model_path":str(active),"model_sha256":weight_hash,"technical_error":None,
                "images":[{"file":r["file"],"pixel_sha256":r["pixel_sha256"],"expected":"DEFEITO",
                           "displayed":spec.classes[0]} for r in self.entries]})
            real=scan(self.dataset,skip_originals=True,spec=spec)[0]
            self.baseline["models"].append({"check":check,"status":"CANDIDATO_VALIDADO",
                "candidate_sha256":weight_hash,"evaluation":self.evaluation(real,spec)})

    @staticmethod
    def png(path,value):
        path.parent.mkdir(parents=True,exist_ok=True)
        im=np.full(SIZE,value,np.uint8)
        path.write_bytes(cv2.imencode(".png",im)[1].tobytes())
        return digest(im)

    @staticmethod
    def evaluation(samples,spec):
        return summarize([{"file":s.path,"folder":s.folder,"pixel_sha256":s.digest,
                           "expected":spec.classes[s.label],"displayed":spec.classes[s.label]}
                          for s in samples],spec=spec)

    def test_review_rejects_pending_and_wrong_manifest(self):
        self.review["decisions"].pop(self.entries[0]["file"])
        with self.assertRaisesRegex(ValueError,"Revise todos"):
            reviewed_entries(self.entries,self.review,self.hash)
        self.review["manifest_sha256"]="wrong"
        with self.assertRaisesRegex(ValueError,"manifesto"):
            reviewed_entries(self.entries,self.review,self.hash)

    def test_split_excludes_cross_donors(self):
        checks=self.registry.available_checks
        hold,train,val,_=partition(self.entries,self.entries,checks)
        cross=dict(train[0],file="cross.png",donor_pixel_sha256=next(iter(hold)))
        other=dict(val[0],file="cross2.png",donor_pixel_sha256=train[0]["source_pixel_sha256"])
        _,a,b,c=partition(self.entries,self.entries+[cross,other],checks)
        self.assertEqual(len(a),5)
        self.assertEqual(len(b),5)
        self.assertEqual({r["file"] for r in c},{"cross.png","cross2.png"})
        self.assertFalse({r["source_pixel_sha256"] for r in a}&hold)

    def test_balanced_order(self):
        labels=np.array([0,1,2,2,2,2,2,2,3])
        order=balanced_order(labels,np.random.default_rng(42),range(4))
        self.assertEqual(Counter(labels[order]),{0:3,1:3,2:3,3:3})
        for start in range(0,len(order),4):
            self.assertEqual(set(labels[order[start:start+4]]),set(range(4)))

    def test_missing_previous_real_or_changed_active_blocks(self):
        samples=scan(self.dataset,skip_originals=True)[0]
        with self.assertRaisesRegex(ValueError,"previamente validada"):
            verify_baseline(self.baseline,self.audit,self.dataset,samples[:-1])
        self.active["HI"].write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError,"peso ativo mudou"):
            plan_models(self.audit,self.batch,self.dataset,self.hash,self.entries,
                        set(self.review["decisions"]),self.registry,self.root)

    def test_batch_isolated_and_never_activates(self):
        hold,_,_,_=partition(self.entries,self.entries,self.registry.available_checks)
        before={p:p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
        def training(samples,unique,info,output,epochs,seed,batch_size,*,spec,balanced):
            self.assertTrue(balanced)
            self.assertFalse({s.digest for s in samples}&hold)
            self.assertEqual(len(samples),12)
            output.mkdir()
            (output/spec.model_filename).write_bytes(b"candidate")
            (output/"report.json").write_text("{}",encoding="utf-8")
            return {"epochs_run":5,"best_epoch":4,"all_folders_display_100_percent":True}
        def evaluation(path,spec,dataset,real,batch,synthetic,split):
            return {"real_regression":self.evaluation(real,spec),
                    "real_holdout":self.evaluation([s for s in real if s.digest in hold],spec),
                    "synthetic_train":self.evaluation([synthetic[n] for n in split["train"]],spec),
                    "synthetic_holdout":self.evaluation([synthetic[n] for n in split["validation"]],spec)}
        with patch("odin_display.train_resilience.train",side_effect=training) as fit, \
             patch("odin_display.train_resilience.candidate_evaluation",side_effect=evaluation):
            report=run(self.audit,self.review,self.baseline,self.dataset,self.batch,
                       registry=self.registry,root=self.root)
        self.assertEqual(fit.call_count,5)
        self.assertFalse(report["activated"])
        self.assertEqual(report["previous_real_count"],12)
        self.assertEqual(report["final_errors"],[])
        self.assertTrue(all(r["status"]=="CANDIDATO_VALIDADO" for r in report["models"]))
        self.assertEqual(report["models"][0]["candidate_model"],"HI V4")
        self.assertEqual(before,{p:p.read_bytes() for p in before})

    def test_holdout_failure_prevents_candidate_validation(self):
        def training(samples,unique,info,output,epochs,seed,batch_size,*,spec,balanced):
            output.mkdir()
            (output/spec.model_filename).write_bytes(b"candidate")
            return {"epochs_run":5,"best_epoch":4,"all_folders_display_100_percent":True}
        def evaluation(*args):
            return {"synthetic_holdout":{"all_correct":False}}
        with patch("odin_display.train_resilience.train",side_effect=training), \
             patch("odin_display.train_resilience.candidate_evaluation",side_effect=evaluation):
            report=run(self.audit,self.review,self.baseline,self.dataset,self.batch,
                       registry=self.registry,root=self.root)
        self.assertTrue(all(r["status"]=="META_NAO_ATINGIDA" for r in report["models"]))

    def test_automatic_screening_reads_actual_pixels(self):
        original=np.full(SIZE,12,np.uint8)
        states=tuple(int(c in glyph) for glyph in ("","BCEFG","BC","") for c in "ABCDEFG")+(0,0)
        for seg,state in zip(SEGMENTS,states):
            x,y,w,h=bounds(seg)
            if state:
                original[y:y+h,x:x+w]=240
        ref=Reference("01_OK_HI/ok.png","HI",digest(original),original,*read_segments(original))
        rendered,reason=render(ref,Fault("character_missing",(15,16)),[ref])
        self.assertEqual(reason,"accepted")
        values,after,_=rendered
        source=Sample(ref.path,"01_OK_HI",0,ref.digest,original)
        candidate=Sample("02_NG_HI/valid.png","02_NG_HI",2,digest(values),values)
        row={"file":candidate.path,"source":source.path,"source_states":states,
             "observed_states":after,"segments":["3B","3C"],"kind":"character_missing","donor":None}
        wrong=Sample("02_NG_HI/wrong.png","02_NG_HI",2,digest(original),original)
        bad=dict(row,file=wrong.path)
        accepted,rejected=screen_candidates([candidate,wrong],[row,bad],[source],("HI",))
        self.assertEqual(accepted,[row])
        self.assertEqual(rejected,[{"file":wrong.path,"reason":"leitura_incompativel"}])

    def test_prepare_without_manual_review_uses_screening(self):
        with patch("odin_display.resilience_training_data.screen_candidates",
                   return_value=(self.entries,[])) as screen:
            split,_,_=prepare(self.batch,self.dataset,None,self.registry.available_checks)
        screen.assert_called_once()
        self.assertEqual(split["selection_method"],"automatic_structural_screening")
        self.assertFalse(split["human_reviewed"])
        self.assertEqual(split["accepted"],10)
        self.assertEqual(split["rejected_candidates"],[])
