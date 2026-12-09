import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
from PyQt6.QtWidgets import QApplication
from odin_display.neural_inference import experimental_prediction
from odin_display.neural_result_panel import NeuralResultPanel


class NeuralResultPanelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=QApplication.instance() or QApplication([])

    def test_all_neural_labels_and_scores(self):
        panel=NeuralResultPanel()
        try:
            for index,message in enumerate(("HI IDENTIFICADO","AGUARDANDO HI",
                                            "INDÍCIO DE DEFEITO","PLACA DESLIGADA")):
                scores=[.01]*4
                scores[index]=.97
                panel.show_prediction(5,experimental_prediction(scores,2.5))
                self.assertEqual(panel.result.text(),message)
                self.assertEqual(list(panel.bars.values())[index].format(),"97.00%")
                self.assertIn("2.50 ms",panel.timing.text())
            panel.show_prediction(6,experimental_prediction((.4,.3,.2,.1),3))
            self.assertEqual(panel.result.text(),"CLASSIFICAÇÃO INCERTA")
        finally:
            panel.close()

    def test_clear_invalidates_all_scores(self):
        panel=NeuralResultPanel()
        try:
            panel.show_prediction(5,experimental_prediction((.97,.01,.01,.01),2))
            panel.clear_reading("SEM FRAME")
            self.assertEqual(panel.result.text(),"SEM FRAME")
            self.assertTrue(all(b.format()=="—" and b.value()==0 for b in panel.bars.values()))
            self.assertEqual(panel.timing.text(),"Inferência: —")
        finally:
            panel.close()

    def test_visual_cards_and_persistent_event(self):
        panel=NeuralResultPanel()
        try:
            panel.set_check("BT",("HI",))
            self.assertEqual(panel.check_cards["HI"].text(),"HI\nAPROVADO")
            self.assertEqual(panel.check_cards["BT"].text(),"BT\nATUAL")
            self.assertEqual(panel.check_cards["USB"].text(),"USB\nPENDENTE")
            panel.set_event("CHECK HI APROVADO", "OK")
            panel.clear_reading("AGUARDANDO FRAME")
            self.assertEqual(panel.event.text(),"CHECK HI APROVADO")
            panel.set_check("BT",("HI",),rejected=True)
            self.assertEqual(panel.check_cards["BT"].text(),"BT\nREPROVADO")
            self.assertEqual(panel.progress.text(),"1/5 CHECKS APROVADOS")
        finally:
            panel.close()
