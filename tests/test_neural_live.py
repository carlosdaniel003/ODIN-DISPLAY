import os
import threading
import unittest
from concurrent.futures import Future
from unittest.mock import Mock

os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
from PyQt6.QtGui import QImage, QColor
from PyQt6.QtWidgets import QApplication
from odin_display.neural_live import NeuralLiveController
from odin_display.check_segment_guard import SegmentValidation
from odin_display.display_patterns import HI_EXPECTED
from odin_display.expert_registry import ExpertRegistry
from odin_display.neural_contract import BT_SPEC, USB_SPEC, FM_SPEC, AUX_SPEC
from odin_display.neural_result_panel import NeuralResultPanel
from odin_display.neural_inference import experimental_prediction


class ControlledExecutor:
    """Deterministic completion without sleeping or pumping Qt events."""
    def __init__(self):
        self.pending = []
        self.submissions = 0
        self.closed = False

    def submit(self, fn, *args):
        if self.closed or self.pending:
            raise AssertionError("concurrent or closed submission")
        future = Future()
        self.pending.append((future, fn, args))
        self.submissions += 1
        return future

    def finish(self):
        future, fn, args = self.pending.pop()
        try:
            future.set_result(fn(*args))
        except Exception as exc:
            future.set_exception(exc)

    def shutdown(self, **kwargs):
        self.closed = True
        for future, _, _ in self.pending:
            future.cancel()
        self.pending.clear()


class NeuralLiveTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=QApplication.instance() or QApplication([])

    def setUp(self):
        self.panel=NeuralResultPanel()
        self.image=QImage(660,200,QImage.Format.Format_RGB888)
        self.image.fill(QColor(0,0,0))
        self.now=10.
        self.snapshot=Mock(return_value=(1,self.image,self.now))
        self.registry=Mock(wraps=ExpertRegistry())
        self.registry.available_checks=("HI", "BT", "USB", "FM", "AUX")
        self.predictor=Mock(input_size=(200,660))
        self.registry.load.return_value=self.predictor
        self.predictor.predict.return_value=experimental_prediction((.97,.01,.01,.01),5)
        self.executor=ControlledExecutor()
        self.segment_guard=Mock()
        self.segment_guard.validate.return_value=SegmentValidation("match")
        self.live=NeuralLiveController(self.registry,self.snapshot,self.panel,
                                      executor=self.executor,clock=lambda:self.now,segment_guard=self.segment_guard)
        self.addCleanup(self.panel.close)
        self.addCleanup(self.live.close)

    def frame(self, token, image=None):
        self.snapshot.return_value=(token,self.image if image is None else image,self.now)

    def start_and_read(self):
        self.live.start()
        self.live.sample()
        self.executor.finish()
        self.live.sample()
        self.predictor.predict.assert_not_called()
        self.frame(2)
        self.live.sample()
        self.executor.finish()
        self.live.sample()

    def test_automatic_load_once_and_distinct_frames(self):
        self.start_and_read()
        self.assertEqual(self.panel.result.text(),"HI IDENTIFICADO — SEGMENT V3 CONFIRMOU")
        self.live.sample()
        self.predictor.predict.assert_called_once()
        self.frame(3)
        self.live.sample()
        self.executor.finish()
        self.live.sample()
        self.assertEqual(self.predictor.predict.call_count,2)
        self.registry.load.assert_called_once_with("HI")

    def test_busy_does_not_decode_or_enqueue(self):
        self.live.start()
        self.live.sample()
        count=self.snapshot.call_count
        for token in range(2,30):
            self.frame(token)
            self.live.sample()
        self.assertEqual(self.snapshot.call_count,count)
        self.assertEqual(self.executor.submissions,1)
        self.executor.finish()
        self.live.sample()
        self.assertEqual(self.executor.submissions,2)
        self.executor.finish()
        self.live.sample()
        self.assertIn("Frame 29",self.panel.timing.text())

    def test_no_frame_does_not_load_and_clears_old_result(self):
        self.snapshot.return_value=None
        self.live.start()
        self.live.sample()
        self.assertEqual(self.executor.submissions,0)
        self.frame(1)
        self.start_and_read()
        self.snapshot.return_value=None
        self.live.sample()
        self.assertEqual(self.panel.result.text(),"AGUARDANDO FRAME RECENTE")
        self.assertEqual(self.panel.bars["HI"].format(),"—")

    def test_resume_discards_inflight_and_reuses_model(self):
        self.start_and_read()
        self.frame(3)
        self.live.sample()
        self.live.pause("AJUSTANDO")
        self.live.start(after_token=3)
        self.executor.finish()
        self.live.sample()
        self.assertEqual(self.panel.bars["HI"].format(),"—")
        self.frame(4)
        self.live.sample()
        self.executor.finish()
        self.live.sample()
        self.assertIn("Frame 4",self.panel.timing.text())
        self.registry.load.assert_called_once()

    def test_old_result_expires_while_worker_busy(self):
        self.start_and_read()
        self.frame(3)
        self.live.sample()
        self.now+=.51
        self.live.sample()
        self.assertEqual(self.panel.bars["HI"].format(),"—")
        self.executor.finish()
        self.live.sample()
        self.assertEqual(self.panel.bars["HI"].format(),"—")
        self.frame(4)
        self.live.sample()
        self.executor.finish()
        self.live.sample()
        self.assertIn("Frame 4",self.panel.timing.text())

    def test_bad_crop_recovers_without_reload(self):
        self.start_and_read()
        self.frame(3,QImage(661,200,QImage.Format.Format_RGB888))
        self.live.sample()
        self.assertIn("RECORTE INCOMPATÍVEL",self.panel.result.text())
        self.assertEqual(self.panel.bars["HI"].format(),"—")
        self.frame(4)
        self.live.sample()
        self.executor.finish()
        self.live.sample()
        self.assertEqual(self.panel.result.text(),"HI IDENTIFICADO — SEGMENT V3 CONFIRMOU")
        self.registry.load.assert_called_once()

    def test_missing_model_blocks_without_retry_loop(self):
        self.registry.load.side_effect=ValueError("modelo ausente")
        self.live.start()
        self.live.sample()
        self.executor.finish()
        self.live.sample()
        self.live.sample()
        self.registry.load.assert_called_once()
        self.assertFalse(self.live.timer.isActive())
        self.assertIn("modelo ausente",self.panel.result.text())
        self.assertIn("INDISPONÍVEL",self.panel.model_status.text())

    def test_prediction_error_and_close(self):
        self.start_and_read()
        self.frame(3)
        self.predictor.predict.side_effect=RuntimeError("falha")
        self.live.sample()
        self.executor.finish()
        self.live.sample()
        self.assertFalse(self.live.timer.isActive())
        self.assertEqual(self.panel.bars["HI"].format(),"—")
        self.assertIn("falha",self.panel.result.text())
        self.live.close()
        self.assertIsNone(self.live.predictor)
        self.assertTrue(self.executor.closed)

    def test_real_worker_runs_outside_gui_thread(self):
        registry=Mock(wraps=ExpertRegistry())
        registry.available_checks=("HI", "BT", "USB", "FM", "AUX")
        gui=threading.get_ident()
        thread_ids=[]
        def load(check):
            thread_ids.append(threading.get_ident())
            return self.predictor
        def predict(image):
            thread_ids.append(threading.get_ident())
            return experimental_prediction((.97,.01,.01,.01),5)
        registry.load.side_effect=load
        self.predictor.predict.side_effect=predict
        real=NeuralLiveController(registry,self.snapshot,self.panel,clock=lambda:self.now,segment_guard=self.segment_guard)
        try:
            real.start()
            real.sample()
            real._job[0].result(timeout=5)
            real.sample()
            self.frame(2)
            real.sample()
            real._job[0].result(timeout=5)
            real.sample()
            self.assertEqual(self.panel.result.text(),"HI IDENTIFICADO — SEGMENT V3 CONFIRMOU")
            self.assertEqual(len(thread_ids),2)
            self.assertNotEqual(thread_ids[0],gui)
            self.assertEqual(thread_ids[0],thread_ids[1])
        finally:
            real.close()

    def advance_to_usb(self, bt, usb, fm=None, aux=None):
        models={"HI":self.predictor,"BT":bt,"USB":usb,"FM":fm,"AUX":aux}
        self.registry.load.side_effect=models.__getitem__
        self.start_and_read()
        for token in (3,4):
            self.now+=.11
            self.frame(token)
            self.live.sample()
            self.executor.finish()
            self.live.sample()
        self.assertEqual(self.live.sequence.current,"BT")
        self.assertEqual(self.live.sequence.confirmed,("HI",))
        self.assertEqual(self.panel.bars["BLUETOOTH"].format(),"—")
        self.assertEqual(self.registry.load.call_count,1)
        self.frame(5)
        self.live.sample()
        self.executor.finish()
        self.live.sample()
        bt.predict.assert_not_called()
        bt.predict.return_value=experimental_prediction((.01,.01,.01,.97),5,spec=BT_SPEC)
        self.frame(6)
        self.live.sample()
        self.executor.finish()
        self.live.sample()
        self.assertEqual(self.live.sequence.current,"BT")
        self.assertIn("DISPLAY APAGADO",self.panel.result.text())
        bt.predict.return_value=experimental_prediction((.97,.01,.01,.01),5,spec=BT_SPEC)
        for token in (7,8,9):
            self.now+=.11
            self.frame(token)
            self.live.sample()
            self.executor.finish()
            self.live.sample()
        self.assertEqual(self.live.sequence.confirmed,("HI","BT"))
        self.assertEqual(self.live.sequence.current,"USB")
        self.assertEqual(self.panel.result.text(),"BT CONFIRMADO — AGUARDANDO USB")
        self.assertEqual(self.panel.bars["USB"].format(),"—")
        self.assertEqual(self.registry.load.call_count,2)

    def advance_to_fm(self, bt, usb, fm, aux=None):
        usb.predict.return_value=experimental_prediction((.97,.01,.01,.01),5,spec=USB_SPEC)
        self.advance_to_usb(bt,usb,fm,aux)
        self.frame(10)
        self.live.sample()
        self.executor.finish()
        self.live.sample()
        usb.predict.assert_not_called()
        self.assertEqual(self.registry.load.call_args.args,("USB",))
        for token in (11,12,13):
            self.now+=.11
            self.frame(token)
            self.live.sample()
            self.executor.finish()
            self.live.sample()
        self.assertEqual(self.live.sequence.confirmed,("HI","BT","USB"))
        self.assertEqual(self.live.sequence.current,"FM")
        self.assertEqual(self.panel.result.text(),"USB CONFIRMADO — AGUARDANDO FM")
        self.assertEqual(self.panel.bars["FM"].format(),"—")
        self.assertEqual(self.predictor.predict.call_count,3)
        self.assertEqual(bt.predict.call_count,4)
        self.assertEqual(usb.predict.call_count,3)
        self.assertEqual(self.registry.load.call_count,3)

    def advance_to_aux(self, bt, usb, fm, aux):
        self.advance_to_fm(bt,usb,fm,aux)
        self.frame(14)
        self.live.sample()
        self.executor.finish()
        self.live.sample()
        fm.predict.assert_not_called()
        self.assertEqual(self.registry.load.call_args.args,("FM",))
        # Other valid mode, defect, OFF and uncertain do not confirm FM.
        for token,scores,message in (
            (15,(.01,.97,.01,.01),"AGUARDANDO FM"),
            (17,(.01,.01,.01,.97),"DISPLAY APAGADO — AGUARDANDO FM"),
            (18,(.4,.3,.2,.1),"CLASSIFICAÇÃO INCERTA")):
            self.now+=.11
            fm.predict.return_value=experimental_prediction(scores,5,spec=FM_SPEC)
            self.frame(token)
            self.live.sample()
            self.executor.finish()
            self.live.sample()
            self.assertEqual(self.panel.result.text(),message)
            self.assertEqual(self.live.sequence.confirmed,("HI","BT","USB"))
        fm.predict.return_value=experimental_prediction((.97,.01,.01,.01),5,spec=FM_SPEC)
        for token in (19,20,21):
            self.now+=.11
            self.frame(token)
            self.live.sample()
            self.executor.finish()
            self.live.sample()
        self.assertEqual(self.live.sequence.confirmed,("HI","BT","USB","FM"))
        self.assertEqual(self.live.sequence.current,"AUX")
        self.assertEqual(self.panel.result.text(),"FM CONFIRMADO — AGUARDANDO AUX")
        self.assertEqual(self.panel.bars["AUX"].format(),"—")
        self.assertEqual(fm.predict.call_count,6)
        self.assertEqual(usb.predict.call_count,3)
        self.assertEqual(self.registry.load.call_count,4)

    def test_full_sequence_only_after_stability_and_fresh_frames(self):
        bt=Mock(input_size=(200,660))
        usb=Mock(input_size=(200,660))
        fm=Mock(input_size=(200,660))
        aux=Mock(input_size=(200,660))
        self.advance_to_aux(bt,usb,fm,aux)
        self.frame(22)
        self.live.sample()
        self.executor.finish()
        self.live.sample()
        aux.predict.assert_not_called()
        self.assertEqual(self.registry.load.call_args.args,("AUX",))
        for token,scores,message in (
            (23,(.01,.97,.01,.01),"AGUARDANDO AUX"),
            (25,(.01,.01,.01,.97),"DISPLAY APAGADO — AGUARDANDO AUX"),
            (26,(.4,.3,.2,.1),"CLASSIFICAÇÃO INCERTA")):
            self.now+=.11
            aux.predict.return_value=experimental_prediction(scores,5,spec=AUX_SPEC)
            self.frame(token)
            self.live.sample()
            self.executor.finish()
            self.live.sample()
            self.assertEqual(self.panel.result.text(),message)
            self.assertEqual(self.live.sequence.confirmed,("HI","BT","USB","FM"))
        aux.predict.return_value=experimental_prediction((.97,.01,.01,.01),5,spec=AUX_SPEC)
        for token in (27,28,29):
            self.now+=.11
            self.frame(token)
            self.live.sample()
            self.executor.finish()
            self.live.sample()
            if token<29:
                self.assertEqual(self.live.sequence.confirmed,("HI","BT","USB","FM"))
        self.assertEqual(self.live.cycle.verdict,"OK")
        self.assertEqual(self.live.sequence.current,"AUX")
        self.assertEqual(self.live.sequence.confirmed,self.live.sequence.checks)
        self.assertEqual(self.panel.check_label.text(),"OFF")
        self.assertEqual(self.panel.result.text(),"AGUARDANDO PLACA DESLIGADA")
        self.assertIn("PLACA APROVADA — OK",self.panel.event.text())
        self.assertIn("5/5 CHECKS APROVADOS",self.panel.event.text())
        self.assertEqual(aux.predict.call_count,6)
        self.assertEqual(fm.predict.call_count,6)
        self.assertEqual(self.registry.load.call_count,5)
        # An approved board cannot become NG or advance before stable OFF.
        guard_calls=self.segment_guard.validate.call_count
        frozen=[]
        self.live.frozen_frame_changed.connect(frozen.append)
        self.live.start(after_token=29)
        for token,scores in ((30,(.01,.01,.97,.01)),
                             (31,(.01,.01,.01,.97)),
                             (32,(.97,.01,.01,.01))):
            self.now+=.11
            aux.predict.return_value=experimental_prediction(scores,5,spec=AUX_SPEC)
            self.frame(token)
            self.live.sample()
            self.executor.finish()
            self.live.sample()
            self.assertEqual(self.live.cycle.verdict,"OK")
        self.assertEqual(self.panel.check_cards["AUX"].text(),"AUX\nAPROVADO")
        self.assertEqual(self.panel.check_cards["HI"].text(),"HI\nAPROVADO")
        self.assertEqual(self.segment_guard.validate.call_count,guard_calls)
        aux.predict.return_value=experimental_prediction((.01,.01,.01,.97),5,spec=AUX_SPEC)
        for token in range(33,39):
            self.now+=.2
            self.frame(token)
            self.live.sample()
            self.executor.finish()
            self.live.sample()
            if token<38:
                self.assertEqual(self.live.cycle.verdict,"OK")
        self.assertIsNone(self.live.cycle.verdict)
        self.assertEqual(self.live.sequence.current,"HI")
        self.assertEqual(self.live.sequence.confirmed,())
        self.assertEqual(self.panel.check_label.text(),"HI")
        self.assertEqual(frozen,[])
        self.frame(39)
        self.live.sample()
        self.executor.finish()
        self.live.sample()
        self.assertEqual(self.predictor.predict.call_count,4)
        self.assertEqual(self.registry.load.call_count,5)

    def test_ng_freezes_exact_frame_and_releases_only_after_stable_off(self):
        bt=Mock(input_size=(200,660))
        usb=Mock(input_size=(200,660))
        fm=Mock(input_size=(200,660))
        self.advance_to_aux(bt,usb,fm,None)
        # Supply the AUX predictor only when the stage is reached.
        aux=Mock(input_size=(200,660))
        self.registry.load.side_effect=lambda check: aux
        self.frame(22)
        self.live.sample()
        self.executor.finish()
        self.live.sample()
        frozen=[]
        self.live.frozen_frame_changed.connect(frozen.append)
        defect=self.image.copy()
        defect.fill(QColor(123,45,67))
        aux.predict.return_value=experimental_prediction((.01,.01,.97,.01),5,spec=AUX_SPEC)
        for token in (23,24,25):
            self.now+=.11
            frame=defect if token==25 else self.image
            self.frame(token,frame)
            self.live.sample()
            self.executor.finish()
            self.live.sample()
            if token<25:
                self.assertFalse(self.live.cycle.rejected)
                self.assertEqual(frozen,[])
        self.assertTrue(self.live.cycle.rejected)
        self.assertEqual(len(frozen),1)
        self.assertEqual(frozen[0],defect)
        self.assertIn("PLACA REPROVADA — NG",self.panel.event.text())
        self.assertEqual(self.panel.check_cards["AUX"].text(),"AUX\nREPROVADO")
        self.assertEqual(self.panel.bars["DEFEITO"].format(),"97.00%")
        self.assertEqual(self.live.sequence.confirmed,("HI","BT","USB","FM"))
        # Frame loss and manual reset must not release a rejection.
        self.snapshot.return_value=None
        self.live.sample()
        self.live.pause("AGUARDANDO CÂMERA")
        self.live.start(after_token=25)
        self.assertTrue(self.live.cycle.rejected)
        self.assertEqual(len(frozen),1)
        # A short OFF flash followed by a normal display cannot release NG.
        for token,label in ((26,"OFF"),(27,"OFF"),(28,"AUX")):
            self.now+=.11
            scores=(.01,.01,.01,.97) if label=="OFF" else (.97,.01,.01,.01)
            aux.predict.return_value=experimental_prediction(scores,5,spec=AUX_SPEC)
            self.frame(token)
            self.live.sample()
            self.executor.finish()
            self.live.sample()
            self.assertTrue(self.live.cycle.rejected)
        self.assertEqual(len(frozen),1)
        self.assertEqual(self.panel.bars["DEFEITO"].format(),"97.00%")
        aux.predict.return_value=experimental_prediction((.01,.01,.01,.97),5,spec=AUX_SPEC)
        for token in range(29,35):
            self.now+=.2
            self.frame(token)
            self.live.sample()
            self.executor.finish()
            self.live.sample()
            if token<34:
                self.assertTrue(self.live.cycle.rejected)
        self.assertFalse(self.live.cycle.rejected)
        self.assertEqual(frozen,[defect,None])
        self.assertEqual(self.live.sequence.current,"HI")
        self.assertEqual(self.live.sequence.confirmed,())
        self.assertEqual(self.panel.result.text(),"AGUARDANDO HI")
        self.assertEqual(self.panel.check_cards["HI"].text(),"HI\nATUAL")
        self.assertEqual(self.registry.load.call_count,5)

    def test_defect_in_hi_rejects_after_temporal_confirmation(self):
        self.start_and_read()
        self.predictor.predict.return_value=experimental_prediction((.01,.01,.97,.01),5)
        frozen=[]
        self.live.frozen_frame_changed.connect(frozen.append)
        for token in (3,4,5):
            self.now+=.11
            self.frame(token)
            self.live.sample()
            self.executor.finish()
            self.live.sample()
            if token<5:
                self.assertFalse(self.live.cycle.rejected)
                self.assertIn("CONFIRMANDO",self.panel.result.text())
                self.assertEqual(frozen,[])
        self.assertTrue(self.live.cycle.rejected)
        self.assertEqual(self.panel.check_cards["HI"].text(),"HI\nREPROVADO")
        self.assertEqual(len(frozen),1)
        self.assertEqual(self.registry.load.call_count,1)

    def test_missing_aux_blocks_without_fallback(self):
        bt=Mock(input_size=(200,660))
        usb=Mock(input_size=(200,660))
        fm=Mock(input_size=(200,660))
        self.advance_to_aux(bt,usb,fm,None)
        self.registry.load.side_effect=ValueError("AUX ausente")
        self.frame(22)
        self.live.sample()
        self.executor.finish()
        self.live.sample()
        self.assertEqual(self.live.sequence.current,"AUX")
        self.assertEqual(self.live.sequence.confirmed,("HI","BT","USB","FM"))
        self.assertFalse(self.live.timer.isActive())
        self.assertIn("AUX ausente",self.panel.result.text())
        self.assertIn("AUX V2",self.panel.model_status.text())
        self.assertEqual(fm.predict.call_count,6)

    def test_missing_fm_blocks_without_fallback(self):
        bt=Mock(input_size=(200,660))
        usb=Mock(input_size=(200,660))
        self.advance_to_fm(bt,usb,None)
        self.registry.load.side_effect=ValueError("FM ausente")
        self.frame(14)
        self.live.sample()
        self.executor.finish()
        self.live.sample()
        self.assertEqual(self.live.sequence.current,"FM")
        self.assertEqual(self.live.sequence.confirmed,("HI","BT","USB"))
        self.assertFalse(self.live.timer.isActive())
        self.assertIn("FM ausente",self.panel.result.text())
        self.assertIn("FM V2",self.panel.model_status.text())
        self.assertEqual(usb.predict.call_count,3)

    def test_missing_usb_blocks_without_fallback(self):
        bt=Mock(input_size=(200,660))
        self.advance_to_usb(bt,None)
        self.registry.load.side_effect=ValueError("USB ausente")
        self.frame(10)
        self.live.sample()
        self.executor.finish()
        self.live.sample()
        self.assertEqual(self.live.sequence.current,"USB")
        self.assertEqual(self.live.sequence.confirmed,("HI","BT"))
        self.assertFalse(self.live.timer.isActive())
        self.assertIn("USB ausente",self.panel.result.text())
        self.assertIn("USB V3",self.panel.model_status.text())
        self.assertEqual(self.predictor.predict.call_count,3)
        self.assertEqual(bt.predict.call_count,4)

    def test_missing_bt_blocks_without_hi_fallback(self):
        def load(check):
            if check=="BT":
                raise ValueError("BT ausente")
            return self.predictor
        self.registry.load.side_effect=load
        self.start_and_read()
        for token in (3,4):
            self.now+=.11
            self.frame(token)
            self.live.sample()
            self.executor.finish()
            self.live.sample()
        self.frame(5)
        self.live.sample()
        self.executor.finish()
        self.live.sample()
        self.assertEqual(self.live.sequence.current,"BT")
        self.assertFalse(self.live.timer.isActive())
        self.assertIn("BT ausente",self.panel.result.text())
        self.assertIn("INDISPONÍVEL",self.panel.model_status.text())
        self.assertEqual(self.predictor.predict.call_count,3)
        self.assertEqual(self.registry.load.call_count,2)

    def test_loss_during_bt_resets_progress_and_reuses_hi(self):
        bt=Mock(input_size=(200,660))
        bt.predict.return_value=experimental_prediction((.97,.01,.01,.01),5,spec=BT_SPEC)
        self.registry.load.side_effect=lambda check: self.predictor if check=="HI" else bt
        self.start_and_read()
        for token in (3,4):
            self.now+=.11
            self.frame(token)
            self.live.sample()
            self.executor.finish()
            self.live.sample()
        self.assertEqual(self.live.sequence.current,"BT")
        self.snapshot.return_value=None
        self.live.sample()
        self.assertEqual(self.live.sequence.confirmed,())
        self.assertEqual(self.panel.check_label.text(),"HI")
        self.assertEqual(self.panel.result.text(),"AGUARDANDO FRAME RECENTE")
        self.frame(5)
        self.live.sample()
        self.executor.finish()
        self.live.sample()
        self.assertEqual(self.panel.result.text(),"HI IDENTIFICADO — SEGMENT V3 CONFIRMOU")
        self.registry.load.assert_called_once_with("HI")

    def test_hi_missing_i_blocks_then_rejects_exact_frame(self):
        self.segment_guard.validate.return_value=SegmentValidation("mismatch",missing=("3B","3C"))
        frozen=[]
        self.live.frozen_frame_changed.connect(frozen.append)
        self.start_and_read()
        self.assertEqual(self.live.sequence.confirmed,())
        self.assertIn("3B, 3C",self.panel.result.text())
        self.assertFalse(self.live.cycle.rejected)
        for token in (3,4):
            self.now+=.11
            image=self.image.copy()
            image.fill(QColor(token,45,67))
            self.frame(token,image)
            self.live.sample()
            self.executor.finish()
            self.live.sample()
        self.assertTrue(self.live.cycle.rejected)
        self.assertEqual(self.live.sequence.current,"HI")
        self.assertEqual(frozen,[image])
        self.assertEqual(self.registry.load.call_count,1)
        # Raw expert scores are preserved, not relabeled as fabricated DEFEITO.
        self.assertEqual(self.panel.bars["HI"].format(),"97.00%")
        self.assertIn("DEFEITO CONFIRMADO",self.panel.result.text())
        guard_calls=self.segment_guard.validate.call_count
        self.predictor.predict.return_value=experimental_prediction((.01,.01,.01,.97),5)
        for token in range(5,11):
            self.now+=.2
            self.frame(token)
            self.live.sample()
            self.executor.finish()
            self.live.sample()
        self.assertEqual(self.segment_guard.validate.call_count,guard_calls)
        self.assertFalse(self.live.cycle.rejected)
        self.assertEqual(frozen,[image,None])

    def test_uncertain_hi_does_not_confirm_or_reject(self):
        self.segment_guard.validate.return_value=SegmentValidation("uncertain",uncertain=("3C",))
        self.start_and_read()
        for token in (3,4,5):
            self.now+=.11
            self.frame(token)
            self.live.sample()
            self.executor.finish()
            self.live.sample()
        self.assertEqual(self.live.sequence.confirmed,())
        self.assertFalse(self.live.cycle.rejected)
        self.assertIn("HI BLOQUEADO",self.panel.result.text())

    def test_missing_segment_model_blocks_hi_without_fallback(self):
        self.segment_guard.validate.side_effect=ValueError("checkpoint ausente")
        self.start_and_read()
        self.assertFalse(self.live.timer.isActive())
        self.assertEqual(self.live.sequence.confirmed,())
        self.assertFalse(self.live.cycle.rejected)
        self.assertIn("ODIN SEGMENT V3 indisponível",self.panel.result.text())

    def test_no_guard_on_other_ok_or_off_or_primary_defect(self):
        self.predictor.predict.return_value=experimental_prediction((.01,.97,.01,.01),5)
        self.start_and_read()
        for token,scores in ((3,(.01,.01,.01,.97)),(4,(.01,.01,.97,.01)),
                             (5,(.01,.01,.97,.01)),(6,(.01,.01,.97,.01))):
            self.now+=.11
            self.predictor.predict.return_value=experimental_prediction(scores,5)
            self.frame(token)
            self.live.sample()
            self.executor.finish()
            self.live.sample()
        self.segment_guard.validate.assert_not_called()
        self.assertTrue(self.live.cycle.rejected)

    def test_other_checks_require_segment_confirmation(self):
        for check,spec in (("BT",BT_SPEC),("USB",USB_SPEC),("FM",FM_SPEC),("AUX",AUX_SPEC)):
            with self.subTest(check=check):
                self.live.start()
                self.live.sequence.index=self.live.sequence.checks.index(check)
                self.live._models[check]=self.predictor
                self.live._sync_stage()
                self.segment_guard.validate.return_value=SegmentValidation("uncertain",uncertain=("4D",))
                self.predictor.predict.return_value=experimental_prediction((.97,.01,.01,.01),5,spec=spec)
                for token in (1,2,3):
                    self.now+=.11
                    self.frame(token)
                    self.live.sample()
                    self.executor.finish()
                    self.live.sample()
                self.assertEqual(self.live.sequence.current,check)
                self.assertFalse(self.live.cycle.rejected)
                self.assertIn(check+" BLOQUEADO",self.panel.result.text())
                self.assertEqual(self.segment_guard.validate.call_args.args[0],check)
                self.live.pause("reset")

    def test_other_check_stable_missing_segment_rejects(self):
        self.live.start()
        self.live.sequence.index=1
        self.live._models["BT"]=self.predictor
        self.live._sync_stage()
        self.segment_guard.validate.return_value=SegmentValidation("mismatch",missing=("4D",))
        self.predictor.predict.return_value=experimental_prediction((.97,.01,.01,.01),5,spec=BT_SPEC)
        for token in (1,2,3):
            self.now+=.11
            self.frame(token)
            self.live.sample()
            self.executor.finish()
            self.live.sample()
        self.assertTrue(self.live.cycle.rejected)
        self.assertEqual(self.live.sequence.current,"BT")
        self.assertIn("4D",self.panel.result.text())

    def test_segment_view_reuses_validation_and_clears_on_non_target(self):
        readings=[]
        self.live.segment_view_changed.connect(readings.append)
        self.segment_guard.validate.return_value=SegmentValidation("match",observed=HI_EXPECTED)
        self.start_and_read()
        self.assertEqual(readings[-1].token,2)
        self.assertEqual(readings[-1].observed,HI_EXPECTED)
        self.assertFalse(readings[-1].frozen)
        self.segment_guard.validate.assert_called_once()
        self.predictor.predict.return_value=experimental_prediction((.01,.01,.01,.97),5)
        self.frame(3)
        self.live.sample()
        self.executor.finish()
        self.live.sample()
        self.assertIsNone(readings[-1])
        self.segment_guard.validate.assert_called_once()

    def test_segment_view_freezes_and_does_not_follow_off_monitor(self):
        readings=[]
        self.live.segment_view_changed.connect(readings.append)
        observed=tuple(0 if i in (15,16) else v for i,v in enumerate(HI_EXPECTED))
        self.segment_guard.validate.return_value=SegmentValidation(
            "mismatch",missing=("3B","3C"),observed=observed)
        self.start_and_read()
        for token in (3,4):
            self.now+=.11
            self.frame(token)
            self.live.sample()
            self.executor.finish()
            self.live.sample()
        frozen=readings[-1]
        self.assertTrue(frozen.frozen)
        self.assertEqual(frozen.token,4)
        self.assertEqual(frozen.observed,observed)
        self.assertEqual(frozen.missing,("3B","3C"))
        self.snapshot.return_value=None
        self.live.sample()
        self.assertIs(readings[-1],frozen)
        self.live.start(after_token=4)
        self.assertIs(readings[-1],frozen)
        self.predictor.predict.return_value=experimental_prediction((.01,.01,.01,.97),5)
        for token in range(5,11):
            self.now+=.2
            self.frame(token)
            self.live.sample()
            self.executor.finish()
            self.live.sample()
            if token<10:
                self.assertIs(readings[-1],frozen)
        self.assertFalse(self.live.cycle.rejected)
        self.assertIsNone(readings[-1])

    def test_segment_view_clears_on_stale_generation(self):
        readings=[]
        self.live.segment_view_changed.connect(readings.append)
        self.segment_guard.validate.return_value=SegmentValidation("match",observed=HI_EXPECTED)
        self.start_and_read()
        self.frame(3)
        self.live.sample()
        self.live.pause("AJUSTANDO")
        self.live.start(after_token=3)
        self.executor.finish()
        self.live.sample()
        self.assertIsNone(readings[-1])

    def test_bt_transition_defect_does_not_freeze_or_block_approval(self):
        self.live.start()
        self.live.sequence.index=1
        self.live._models["BT"]=self.predictor
        self.live._sync_stage()
        frozen=[]
        self.live.frozen_frame_changed.connect(frozen.append)
        for token,scores in ((1,(.001,.0111,.9879,0.)),
                             (2,(.97,.01,.01,.01)),
                             (3,(.97,.01,.01,.01)),
                             (4,(.97,.01,.01,.01))):
            self.now+=.11
            self.predictor.predict.return_value=experimental_prediction(scores,5,spec=BT_SPEC)
            self.frame(token)
            self.live.sample()
            self.executor.finish()
            self.live.sample()
            self.assertFalse(self.live.cycle.rejected)
            if token==1:
                self.assertIn("CONFIRMANDO",self.panel.result.text())
                self.assertEqual(self.panel.bars["DEFEITO"].format(),"98.79%")
        self.assertEqual(frozen,[])
        self.assertEqual(self.live.sequence.current,"USB")
        self.assertEqual(self.live.sequence.confirmed,("HI","BT"))
        self.assertEqual(self.segment_guard.validate.call_count,3)

    def test_initial_reading_warms_models_and_preserves_live_result(self):
        ready=[]
        self.live.initial_reading_ready.connect(ready.append)
        self.live.prepare_initial_reading()
        self.executor.finish()
        self.live.sample()
        self.segment_guard.prepare.assert_called_once_with()
        self.registry.load.assert_called_once_with("HI")
        self.frame(2)
        self.live.sample()
        self.executor.finish()
        self.live.sample()
        self.assertEqual(ready,[True])
        self.assertFalse(self.live.timer.isActive())
        self.assertEqual(self.live.sequence.count,0)
        self.assertIn("Frame 2",self.panel.timing.text())
        self.live.finish_initial_reading()
        self.assertTrue(self.live.timer.isActive())
        self.assertIn("Frame 2",self.panel.timing.text())
        self.now+=.11
        self.frame(3)
        self.live.sample()
        self.executor.finish()
        self.live.sample()
        self.assertEqual(self.live.sequence.count,1)
        self.registry.load.assert_called_once_with("HI")

    def test_initial_reading_failure_reports_without_retry(self):
        ready=[]
        self.live.initial_reading_ready.connect(ready.append)
        self.segment_guard.prepare.side_effect=ValueError("V3 ausente")
        self.live.prepare_initial_reading()
        self.executor.finish()
        self.live.sample()
        self.assertEqual(ready,[False])
        self.live.finish_initial_reading()
        self.assertFalse(self.live.timer.isActive())
        self.assertIn("V3 ausente",self.panel.result.text())
