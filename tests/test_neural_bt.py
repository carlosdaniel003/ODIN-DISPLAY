"""BT training contract and compatibility of the existing HI path."""
import importlib.util
import tempfile
from pathlib import Path
import unittest

import cv2
import numpy as np

from odin_display.neural_contract import BT_SPEC, HI_SPEC, CLASSES, ARCHITECTURE
from odin_display.neural_dataset import label_for, scan, validate_training
from odin_display.train_bt import main


class BTTests(unittest.TestCase):
    def write(self, root, folder, value, filename="crop.png", shape=(24,80)):
        path = root / folder / filename
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(cv2.imencode(".png", np.full(shape, value, np.uint8))[1].tobytes())

    def populate(self, root):
        for folder, value in (("01_OK_BT",80), ("01_OK_HI",50), ("01_OK_FM",100),
                              ("01_OK_USB",120), ("01_OK_AUX",150), ("01_OK_OFF",5),
                              ("02_NG_BT",200), ("02_NG_FM",220), ("02_NG_USB",240)):
            self.write(root, folder, value)

    def test_labels_and_hi_compatibility(self):
        for folder, label in (("01_OK_BT",0), ("01_OK_HI",1), ("01_OK_USB",1),
                              ("01_OK_FM",1), ("01_OK_AUX",1), ("01_OK_OFF",3),
                              ("02_NG_BT",2), ("02_NG_FM",2), ("02_NG_USB",2),
                              ("02_NG_HI",2)):
            with self.subTest(folder=folder):
                self.assertEqual(label_for(folder, spec=BT_SPEC), label)
        self.assertEqual(label_for("01_ok_bt", spec=BT_SPEC), 0)
        self.assertIsNone(label_for("08_DEFEITOS_INEDITOS", spec=BT_SPEC))
        self.assertEqual(CLASSES, ("HI","OUTRO_OK","DEFEITO","OFF"))
        self.assertEqual(ARCHITECTURE, "HiExpertV2")
        self.assertEqual(label_for("01_OK_BT"),1)
        self.assertEqual(label_for("01_OK_HI"),0)
        self.assertNotEqual(BT_SPEC.output_dir, HI_SPEC.output_dir)
        self.assertNotEqual(BT_SPEC.architecture, HI_SPEC.architecture)

    def test_audit_four_classes_and_original_exclusion(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            self.populate(root)
            self.write(root,"01_OK_BT",80,"copy.png")
            self.write(root,"01_OK_BT",40,"capture_ORIGINAL.png",(40,100))
            samples, unique, audit = scan(root, spec=BT_SPEC, skip_originals=True)
            validate_training(audit, spec=BT_SPEC)
            self.assertEqual((len(samples),len(unique)),(10,9))
            self.assertEqual(audit["counts_by_class"],
                             {"BLUETOOTH":2,"OUTRO_OK":4,"DEFEITO":3,"OFF":1})
            self.assertEqual(audit["skipped_originals"],["01_OK_BT/capture_ORIGINAL.png"])

    def test_missing_bt_and_conflicting_labels(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            self.write(root,"01_OK_HI",10)
            self.write(root,"01_OK_OFF",20)
            self.write(root,"02_NG_BT",30)
            with self.assertRaisesRegex(ValueError,"BLUETOOTH"):
                validate_training(scan(root,spec=BT_SPEC)[2],spec=BT_SPEC)
            self.write(root,"01_OK_BT",30)
            with self.assertRaisesRegex(ValueError,"conflitantes"):
                scan(root,spec=BT_SPEC)

    def test_existing_output_is_not_overwritten(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            dataset = root / "dataset"
            dataset.mkdir()
            self.populate(dataset)
            output = root / "existing"
            output.mkdir()
            marker = output / BT_SPEC.model_filename
            marker.write_bytes(b"keep")
            self.assertEqual(main(["--dataset",str(dataset),"--output",str(output),"--epochs","1"]),2)
            self.assertEqual(marker.read_bytes(),b"keep")

    @unittest.skipUnless(importlib.util.find_spec("torch"),"optional PyTorch")
    def test_training_writes_separate_bt_checkpoint(self):
        import json
        import torch
        from odin_display.neural_model import HiExpert, DisplayExpert
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            dataset = root / "dataset"
            dataset.mkdir()
            self.populate(dataset)
            output = root / "bt"
            status = main(["--dataset",str(dataset),"--output",str(output),"--epochs","1"])
            report = json.loads((output/"report.json").read_text(encoding="utf-8"))
            self.assertEqual(status,0 if report["all_folders_display_100_percent"] else 1)
            self.assertEqual(report["classes"],list(BT_SPEC.classes))
            self.assertEqual(report["schema"],BT_SPEC.report_schema)
            self.assertEqual(len(report["images"]),9)
            self.assertFalse(report["production_approved"])
            self.assertFalse(report["independent_test"])
            checkpoint = torch.load(output/BT_SPEC.model_filename,map_location="cpu",weights_only=True)
            self.assertEqual(checkpoint["architecture"],BT_SPEC.architecture)
            self.assertEqual(tuple(checkpoint["classes"]),BT_SPEC.classes)
            self.assertEqual(checkpoint["input_size"],[24,80])
            self.assertFalse((output/"hi_expert.pt").exists())
            model = DisplayExpert(len(BT_SPEC.classes))
            model.load_state_dict(checkpoint["state_dict"],strict=True)
            self.assertEqual(tuple(model(torch.zeros(1,1,24,80)).shape),(1,4))
            self.assertEqual(tuple(HiExpert().state_dict()),tuple(model.state_dict()))

    @unittest.skipUnless(importlib.util.find_spec("torch"),"optional PyTorch")
    def test_bt_predictor_rejects_hi_checkpoint(self):
        import torch
        from PyQt6.QtGui import QImage, QColor
        from odin_display.neural_model import DisplayExpert
        from odin_display.neural_inference import BtPredictor, HiPredictor
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"bt.pt"
            model=DisplayExpert()
            torch.save({"architecture":BT_SPEC.architecture,"classes":BT_SPEC.classes,
                        "state_dict":model.state_dict(),"input_size":[24,80],
                        "experimental_only":True},path)
            image=QImage(80,24,QImage.Format.Format_RGB888)
            image.fill(QColor(0,0,0))
            predictor=BtPredictor(path)
            self.assertEqual(len(predictor.predict(image).scores),4)
            with self.assertRaisesRegex(ValueError,"HI V3"):
                HiPredictor(path)
            path2=Path(d)/"hi.pt"
            torch.save({"architecture":HI_SPEC.architecture,"classes":HI_SPEC.classes,
                        "state_dict":model.state_dict(),"input_size":[24,80],
                        "experimental_only":True},path2)
            with self.assertRaisesRegex(ValueError,"BT V2"):
                BtPredictor(path2)
