"""USB-specific training contract; exercise the existing shared pipeline."""
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import cv2
import numpy as np

from odin_display.neural_contract import HI_SPEC, BT_SPEC, USB_SPEC
from odin_display.neural_dataset import label_for, scan, validate_training
from odin_display.expert_registry import ExpertRegistry
from odin_display.train_usb import main


class USBTests(unittest.TestCase):
    def write(self, root, folder, value, name="crop.png", shape=(24,80)):
        path = root / folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(cv2.imencode(".png", np.full(shape, value, np.uint8))[1].tobytes())

    def populate(self, root):
        for folder, value in (("01_OK_USB",120), ("01_OK_HI",50), ("01_OK_BT",80),
                              ("01_OK_FM",100), ("01_OK_AUX",150), ("01_OK_OFF",5),
                              ("02_NG_USB",240), ("02_NG_BT",200), ("02_NG_FM",220)):
            self.write(root, folder, value)

    def test_labels_and_runtime_order(self):
        expected = {"01_OK_USB":0, "01_ok_usb":0, "01_OK_HI":1,
                    "01_OK_BT":1, "01_OK_FM":1, "01_OK_AUX":1,
                    "01_OK_OTHER":1, "01_OK_OFF":3, "02_NG_USB":2,
                    "02_NG_BT":2, "02_NG_FM":2, "02_NG_HI":2, "02_NG_AUX":2}
        for folder, label in expected.items():
            with self.subTest(folder=folder):
                self.assertEqual(label_for(folder, spec=USB_SPEC), label)
        self.assertEqual(USB_SPEC.classes, ("USB","OUTRO_OK","DEFEITO","OFF"))
        self.assertIsNone(label_for("08_DEFEITOS_INEDITOS", spec=USB_SPEC))
        self.assertEqual(label_for("01_OK_USB", spec=HI_SPEC),1)
        self.assertEqual(label_for("01_OK_USB", spec=BT_SPEC),1)
        self.assertEqual(len({s.architecture for s in (HI_SPEC,BT_SPEC,USB_SPEC)}),3)
        self.assertEqual(len({s.output_dir for s in (HI_SPEC,BT_SPEC,USB_SPEC)}),3)
        self.assertEqual(ExpertRegistry().available_checks, ("HI","BT","USB","FM","AUX"))

    def test_cli_uses_usb_spec_and_requires_goal(self):
        argv=["--epochs","100"]
        with patch("odin_display.train_usb.train_main",return_value=1) as run:
            self.assertEqual(main(argv),1)
            run.assert_called_once_with(argv,spec=USB_SPEC,skip_originals=True,require_goal=True)

    def test_audit_and_conflicts(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            self.populate(root)
            self.write(root,"01_OK_USB",120,"copy.png")
            self.write(root,"01_OK_USB",30,"capture_ORIGINAL.png",(40,100))
            samples,unique,audit=scan(root,spec=USB_SPEC,skip_originals=True)
            validate_training(audit,spec=USB_SPEC)
            self.assertEqual((len(samples),len(unique)),(10,9))
            self.assertEqual(audit["counts_by_class"],
                             {"USB":2,"OUTRO_OK":4,"DEFEITO":3,"OFF":1})
            self.assertEqual(audit["skipped_originals"],["01_OK_USB/capture_ORIGINAL.png"])
            self.write(root,"02_NG_USB",120,"conflict.png")
            with self.assertRaisesRegex(ValueError,"conflitantes"):
                scan(root,spec=USB_SPEC,skip_originals=True)

    def test_required_classes(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            self.write(root,"01_OK_HI",50)
            self.write(root,"02_NG_USB",240)
            with self.assertRaisesRegex(ValueError,"USB, OFF"):
                validate_training(scan(root,spec=USB_SPEC)[2],spec=USB_SPEC)

    @unittest.skipUnless(importlib.util.find_spec("torch"),"optional PyTorch")
    def test_checkpoint_and_output_protection(self):
        import torch
        from odin_display.neural_model import DisplayExpert
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            dataset=root/"dataset"
            dataset.mkdir()
            self.populate(dataset)
            output=root/"usb"
            argv=["--dataset",str(dataset),"--output",str(output),"--epochs","1"]
            status=main(argv)
            report=json.loads((output/"report.json").read_text(encoding="utf-8"))
            self.assertEqual(status,0 if report["all_folders_display_100_percent"] else 1)
            self.assertEqual(report["schema"],USB_SPEC.report_schema)
            self.assertEqual(report["classes"],list(USB_SPEC.classes))
            self.assertEqual(len(report["images"]),9)
            self.assertFalse(report["production_approved"])
            self.assertFalse(report["independent_test"])
            path=output/USB_SPEC.model_filename
            before=path.read_bytes()
            ckpt=torch.load(path,map_location="cpu",weights_only=True)
            self.assertEqual(ckpt["architecture"],USB_SPEC.architecture)
            self.assertEqual(tuple(ckpt["classes"]),USB_SPEC.classes)
            self.assertEqual(ckpt["input_size"],[24,80])
            self.assertTrue(ckpt["experimental_only"])
            model=DisplayExpert(len(USB_SPEC.classes))
            model.load_state_dict(ckpt["state_dict"],strict=True)
            self.assertEqual(tuple(model(torch.zeros(1,1,24,80)).shape),(1,4))
            self.assertFalse((output/HI_SPEC.model_filename).exists())
            self.assertFalse((output/BT_SPEC.model_filename).exists())
            self.assertEqual(main(argv),2)
            self.assertEqual(path.read_bytes(),before)

    @unittest.skipUnless(importlib.util.find_spec("torch"),"optional PyTorch")
    def test_usb_predictor_checkpoint_isolation(self):
        import torch
        from PyQt6.QtGui import QImage, QColor
        from odin_display.neural_model import DisplayExpert
        from odin_display.neural_inference import HiPredictor, BtPredictor, UsbPredictor
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"expert.pt"
            model=DisplayExpert()
            image=QImage(80,24,QImage.Format.Format_RGB888)
            image.fill(QColor(0,0,0))
            for spec in (HI_SPEC,BT_SPEC,USB_SPEC):
                torch.save({"architecture":spec.architecture,"classes":spec.classes,
                            "state_dict":model.state_dict(),"input_size":[24,80],
                            "experimental_only":True},path)
                if spec==USB_SPEC:
                    result=UsbPredictor(path).predict(image)
                    self.assertEqual(len(result.scores),4)
                    self.assertIn(result.label,(*USB_SPEC.classes,"INCERTO"))
                    for other in (HiPredictor,BtPredictor):
                        with self.assertRaises(ValueError):
                            other(path)
                else:
                    with self.assertRaisesRegex(ValueError,"USB V3"):
                        UsbPredictor(path)

    def test_active_usb_v3_path_and_label(self):
        from odin_display.expert_registry import MODEL_NAMES
        from odin_display.neural_inference import DEFAULT_USB_MODEL, ExpertPredictor, UsbPredictor
        self.assertEqual(USB_SPEC.output_dir,"reports/usb_v3")
        self.assertEqual(USB_SPEC.architecture,"UsbExpertV1")
        self.assertEqual(USB_SPEC.report_schema,"odin-usb-expert-v1")
        self.assertEqual(MODEL_NAMES["USB"],"USB V3")
        self.assertEqual(DEFAULT_USB_MODEL,Path(__file__).resolve().parents[1]/
                         "reports"/"usb_v3"/"usb_expert.pt")
        with patch.object(ExpertPredictor,"__init__",return_value=None) as init:
            ExpertRegistry().load("USB")
            init.assert_called_once_with(DEFAULT_USB_MODEL,spec=USB_SPEC)
