"""FM-specific regression tests for the shared training pipeline."""
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import cv2
import numpy as np

from odin_display.neural_contract import HI_SPEC, BT_SPEC, USB_SPEC, FM_SPEC
from odin_display.neural_dataset import label_for, scan, validate_training
from odin_display.expert_registry import ExpertRegistry
from odin_display.train_fm import main


class FMTests(unittest.TestCase):
    def write(self, root, folder, value, name="crop.png", shape=(24,80)):
        path = root / folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(cv2.imencode(".png", np.full(shape, value, np.uint8))[1].tobytes())

    def populate(self, root):
        for folder, value in (("01_OK_FM",100), ("01_OK_HI",50), ("01_OK_BT",80),
                              ("01_OK_USB",120), ("01_OK_AUX",150), ("01_OK_OFF",5),
                              ("02_NG_FM",220), ("02_NG_BT",200), ("02_NG_USB",240)):
            self.write(root, folder, value)

    def test_labels_and_runtime_order(self):
        expected = {"01_OK_FM":0, "01_ok_fm":0, "01_OK_HI":1,
                    "01_OK_BT":1, "01_OK_USB":1, "01_OK_AUX":1,
                    "01_OK_OTHER":1, "01_OK_OFF":3, "02_NG_FM":2,
                    "02_NG_BT":2, "02_NG_USB":2, "02_NG_HI":2, "02_NG_AUX":2}
        for folder, label in expected.items():
            with self.subTest(folder=folder):
                self.assertEqual(label_for(folder, spec=FM_SPEC), label)
        self.assertEqual(FM_SPEC.classes, ("FM","OUTRO_OK","DEFEITO","OFF"))
        self.assertIsNone(label_for("08_DEFEITOS_INEDITOS", spec=FM_SPEC))
        for spec in (HI_SPEC,BT_SPEC,USB_SPEC):
            self.assertEqual(label_for("01_OK_FM", spec=spec),1)
            self.assertNotEqual(spec.architecture, FM_SPEC.architecture)
            self.assertNotEqual(spec.output_dir, FM_SPEC.output_dir)
        self.assertEqual(FM_SPEC.output_dir,"reports/fm_v1")
        self.assertEqual(FM_SPEC.model_filename,"fm_expert.pt")
        self.assertEqual(ExpertRegistry().available_checks, ("HI","BT","USB","FM","AUX"))

    def test_cli_requires_goal(self):
        argv=["--epochs","100"]
        with patch("odin_display.train_fm.train_main",return_value=1) as run:
            self.assertEqual(main(argv),1)
            run.assert_called_once_with(argv,spec=FM_SPEC,skip_originals=True,require_goal=True)

    def test_audit_and_conflicts(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            self.populate(root)
            self.write(root,"01_OK_FM",100,"copy.png")
            self.write(root,"01_OK_FM",30,"capture_ORIGINAL.png",(40,100))
            samples,unique,audit=scan(root,spec=FM_SPEC,skip_originals=True)
            validate_training(audit,spec=FM_SPEC)
            self.assertEqual((len(samples),len(unique)),(10,9))
            self.assertEqual(audit["counts_by_class"],
                             {"FM":2,"OUTRO_OK":4,"DEFEITO":3,"OFF":1})
            self.assertEqual(audit["skipped_originals"],["01_OK_FM/capture_ORIGINAL.png"])
            self.write(root,"02_NG_FM",100,"conflict.png")
            with self.assertRaisesRegex(ValueError,"conflitantes"):
                scan(root,spec=FM_SPEC,skip_originals=True)

    def test_required_classes(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            self.write(root,"01_OK_HI",50)
            self.write(root,"02_NG_FM",220)
            with self.assertRaisesRegex(ValueError,"FM, OFF"):
                validate_training(scan(root,spec=FM_SPEC)[2],spec=FM_SPEC)

    @unittest.skipUnless(importlib.util.find_spec("torch"),"optional PyTorch")
    def test_checkpoint_and_output_protection(self):
        import torch
        from odin_display.neural_model import DisplayExpert
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            dataset=root/"dataset"
            dataset.mkdir()
            self.populate(dataset)
            output=root/"fm"
            argv=["--dataset",str(dataset),"--output",str(output),"--epochs","1"]
            status=main(argv)
            report=json.loads((output/"report.json").read_text(encoding="utf-8"))
            self.assertEqual(status,0 if report["all_folders_display_100_percent"] else 1)
            self.assertEqual(report["schema"],FM_SPEC.report_schema)
            self.assertEqual(report["classes"],list(FM_SPEC.classes))
            self.assertEqual(len(report["images"]),9)
            self.assertFalse(report["production_approved"])
            self.assertFalse(report["independent_test"])
            path=output/FM_SPEC.model_filename
            before=path.read_bytes()
            ckpt=torch.load(path,map_location="cpu",weights_only=True)
            self.assertEqual(ckpt["architecture"],FM_SPEC.architecture)
            self.assertEqual(tuple(ckpt["classes"]),FM_SPEC.classes)
            self.assertEqual(ckpt["input_size"],[24,80])
            self.assertTrue(ckpt["experimental_only"])
            model=DisplayExpert(len(FM_SPEC.classes))
            model.load_state_dict(ckpt["state_dict"],strict=True)
            self.assertEqual(tuple(model(torch.zeros(1,1,24,80)).shape),(1,4))
            for spec in (HI_SPEC,BT_SPEC,USB_SPEC):
                self.assertFalse((output/spec.model_filename).exists())
            self.assertEqual(main(argv),2)
            self.assertEqual(path.read_bytes(),before)

    def test_active_fm_path_and_label(self):
        from odin_display.expert_registry import MODEL_NAMES
        from odin_display.neural_inference import DEFAULT_FM_MODEL, ExpertPredictor
        self.assertEqual(MODEL_NAMES["FM"],"FM V1")
        self.assertEqual(DEFAULT_FM_MODEL,Path(__file__).resolve().parents[1]/
                         "reports"/"fm_v1"/"fm_expert.pt")
        with patch.object(ExpertPredictor,"__init__",return_value=None) as init:
            ExpertRegistry().load("FM")
            init.assert_called_once_with(DEFAULT_FM_MODEL,spec=FM_SPEC)

    @unittest.skipUnless(importlib.util.find_spec("torch"),"optional PyTorch")
    def test_fm_predictor_checkpoint_isolation(self):
        import torch
        from PyQt6.QtGui import QImage, QColor
        from odin_display.neural_model import DisplayExpert
        from odin_display.neural_inference import HiPredictor, BtPredictor, UsbPredictor, FmPredictor
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"expert.pt"
            model=DisplayExpert()
            image=QImage(80,24,QImage.Format.Format_RGB888)
            image.fill(QColor(0,0,0))
            for spec in (HI_SPEC,BT_SPEC,USB_SPEC,FM_SPEC):
                torch.save({"architecture":spec.architecture,"classes":spec.classes,
                            "state_dict":model.state_dict(),"input_size":[24,80],
                            "experimental_only":True},path)
                if spec==FM_SPEC:
                    result=FmPredictor(path).predict(image)
                    self.assertEqual(len(result.scores),4)
                    self.assertIn(result.label,(*FM_SPEC.classes,"INCERTO"))
                    for other in (HiPredictor,BtPredictor,UsbPredictor):
                        with self.assertRaises(ValueError):
                            other(path)
                else:
                    with self.assertRaisesRegex(ValueError,"FM V1"):
                        FmPredictor(path)
