"""Frame-bound neural presentation and rendering, without model weights."""
import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
from PyQt6.QtWidgets import QApplication
from odin_display.defect_detail import Detail,Region
from odin_display.display_patterns import HI_EXPECTED,NAMES
from odin_display.check_segment_guard import assess_check
from odin_display.segment_view import SegmentView
from odin_display.segment_view_panel import SegmentViewPanel


class SegmentViewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=QApplication.instance() or QApplication([])

    def test_guard_carries_actual_states_not_expected_pattern(self):
        observed=list(HI_EXPECTED)
        observed[NAMES.index("3B")]=0
        observed[NAMES.index("3C")]=None
        result=assess_check("HI",observed)
        self.assertEqual(result.observed,tuple(observed))
        view=SegmentView(12,result.observed)
        self.assertEqual(view.counts,(5,24,1))
        self.assertEqual(view.style_for("3B"),"off")
        self.assertEqual(view.style_for("3C"),"uncertain")
        self.assertEqual(view.style_for("2B"),"on")

    def test_frozen_detail_and_counts(self):
        panel=SegmentViewPanel()
        self.addCleanup(panel.close)
        observed=list(HI_EXPECTED)
        observed[NAMES.index("3B")]=0
        observed[NAMES.index("4G")]=1
        detail=Detail("diagnóstico",(Region("missing",0,0,1,1,"3B"),
                                     Region("extra",0,0,1,1,"4G")),observed=tuple(observed))
        panel.set_reading(SegmentView(42,None,True))
        panel.apply_diagnostic(Detail("pendente"))
        self.assertIsNone(panel.reading.observed)
        panel.apply_diagnostic(detail)
        self.assertEqual(panel.reading.counts,(7,23,0))
        self.assertEqual(panel.reading.style_for("3B"),"missing")
        self.assertEqual(panel.reading.style_for("4G"),"extra")
        self.assertIn("Frame 42",panel.summary.text())
        self.assertIn("NG CONGELADO",panel.summary.text())
        self.assertIn("Divergências destacadas: 2",panel.summary.text())
        panel.resize(560,190)
        self.assertFalse(panel.grab().isNull())
        panel.set_reading(None)
        panel.apply_diagnostic(detail)
        self.assertIsNone(panel.reading)
        self.assertIn("SEM LEITURA",panel.summary.text())

    def test_live_reading_ignores_diagnostic_and_unknown_is_not_off(self):
        view=SegmentView(8,(None,)*30)
        detail=Detail("outro frame",observed=HI_EXPECTED)
        self.assertIs(view.with_detail(detail),view)
        self.assertEqual(view.counts,(0,0,30))
        self.assertEqual(view.style_for("FM"),"uncertain")
        self.assertEqual(SegmentView(8).style_for("FM"),"unavailable")
        with self.assertRaises(ValueError):
            SegmentView(8,(0,)*29)
