"""Ensure the approved weight versions reach every active predictor."""
from pathlib import Path
import unittest
from unittest.mock import patch

from odin_display.expert_registry import ExpertRegistry, MODEL_NAMES
from odin_display.neural_inference import ExpertPredictor, MODEL_LABELS


class ActiveVersionTests(unittest.TestCase):
    def test_all_active_versions_and_default_paths(self):
        registry = ExpertRegistry()
        expected = {"HI": ("HI V3", "hi_v3", "HiExpertV2"),
                    "BT": ("BT V2", "bt_v2", "BtExpertV1"),
                    "USB": ("USB V3", "usb_v3", "UsbExpertV1"),
                    "FM": ("FM V2", "fm_v2", "FmExpertV1"),
                    "AUX": ("AUX V2", "aux_v2", "AuxExpertV1")}
        self.assertEqual(registry.available_checks, tuple(expected))
        root = Path(__file__).resolve().parents[1]
        for check, (name, directory, architecture) in expected.items():
            with self.subTest(check=check):
                spec = registry.spec(check)
                self.assertEqual(spec.architecture, architecture)
                self.assertEqual(spec.output_dir, f"reports/{directory}")
                self.assertEqual(MODEL_NAMES[check], name)
                self.assertEqual(MODEL_LABELS[spec], name)
                path = root / "reports" / directory / f"{check.lower()}_expert.pt"
                with patch.object(ExpertPredictor, "__init__", return_value=None) as init:
                    registry.load(check)
                    init.assert_called_once_with(path, spec=spec)
