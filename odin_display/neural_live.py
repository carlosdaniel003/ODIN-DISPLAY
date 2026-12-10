"""Bounded latest-frame inference with a fixed supervised neural sequence."""
from concurrent.futures import ThreadPoolExecutor
import time
from dataclasses import replace

from PyQt6.QtCore import QObject, QTimer, pyqtSignal

from .expert_registry import MODEL_NAMES
from .board_cycle import BoardCycle
from .check_segment_guard import CheckSegmentGuard,SegmentFaultEvidence
from .segment_view import SegmentView

SAMPLE_INTERVAL_MS = 100
MAX_FRAME_AGE = .5


class NeuralLiveController(QObject):
    """One worker/job; All target candidates additionally require segment confirmation."""
    frozen_frame_changed = pyqtSignal(object)
    segment_view_changed = pyqtSignal(object)
    initial_reading_ready = pyqtSignal(bool)
    def __init__(self, registry, snapshot, panel, parent=None, *, executor=None,
                 clock=time.monotonic, segment_guard=None):
        super().__init__(parent)
        self.registry = registry
        self.snapshot = snapshot
        self.panel = panel
        self.cycle = BoardCycle(registry.available_checks)
        self.sequence = self.cycle.sequence
        self._segment_guard = CheckSegmentGuard() if segment_guard is None else segment_guard
        self._segment_fault = SegmentFaultEvidence()
        self._models = {}
        self.last_token = None
        self.min_token = None
        self._generation = 0
        self._job = None
        self._shown_at = None
        self._closed = False
        self._initial_reading = False
        self._initial_reading_done = False
        self._clock = clock
        self._executor = executor if executor is not None else ThreadPoolExecutor(
            max_workers=1, thread_name_prefix="odin-neural")
        self.timer = QTimer(self)
        self.timer.setInterval(SAMPLE_INTERVAL_MS)
        self.timer.timeout.connect(self.sample)

    @property
    def predictor(self):
        return self._models.get(self.sequence.current)

    def _status(self, message):
        self.panel.set_model_status(f"{MODEL_NAMES[self.sequence.current]} • {message}")

    def _clear(self, message):
        self._shown_at = None
        self.cycle.interrupt()
        self._segment_fault.reset()
        if self.cycle.rejected:
            self.panel.set_event("PLACA REPROVADA — NG\n" + message, "NG")
        else:
            self.panel.clear_reading(message)
            self.segment_view_changed.emit(None)

    def _sync_stage(self):
        self.panel.set_check(self.sequence.current, self.sequence.confirmed,
                             rejected=self.cycle.rejected,
                             waiting_off=self.cycle.verdict == "OK")
        self._status("MODELO CARREGADO" if self.predictor is not None else "MODELO NÃO CARREGADO")

    def _reset(self, message, after_token=None):
        self._generation += 1
        self.last_token = None
        self.min_token = after_token
        self.cycle.reset()
        self._sync_stage()
        if not self.cycle.waiting_off:
            self.panel.set_event("AGUARDANDO HI", "idle")
        self._clear(message)

    def start(self, after_token=None):
        if self._closed:
            return
        self.timer.stop()
        self._reset("AGUARDANDO FRAME RECENTE", after_token)
        self.timer.start()

    def prepare_initial_reading(self):
        """Warm the existing worker and display one real reading, without judging."""
        if self._closed or self._initial_reading:
            return
        self._initial_reading = True
        self._initial_reading_done = False
        self.start()
        self.sample()

    def finish_initial_reading(self, *, resume=True):
        if not self._initial_reading:
            return
        self._initial_reading = False
        if resume and self._initial_reading_done:
            self.timer.start()
        self._initial_reading_done = False

    def _load_initial_models(self, check):
        predictor = self.registry.load(check)
        self._segment_guard.prepare()
        return predictor

    def pause(self, message):
        self.timer.stop()
        self._reset(message)

    def close(self):
        if self._closed:
            return
        self._closed = True
        self.pause("ANÁLISE ENCERRADA")
        self._executor.shutdown(wait=False, cancel_futures=True)
        self._job = None
        self._models.clear()
        self.frozen_frame_changed.emit(None)
        self.segment_view_changed.emit(None)
        self._status("MODELO NÃO CARREGADO")

    def _block(self, message, *, loading=False):
        self.timer.stop()
        self._generation += 1
        self._clear("ANÁLISE BLOQUEADA: " + message)
        if loading:
            self._status("MODELO INDISPONÍVEL")
        if self._initial_reading:
            self.initial_reading_ready.emit(False)

    def _predict_frame(self,predictor,frame,check,expected,validate_segments):
        # Both CNNs process the same copied frame in the existing worker.
        start=time.perf_counter()
        prediction=predictor.predict(frame)
        validation=None
        if validate_segments and prediction.label==expected:
            try:
                validation=self._segment_guard.validate(check,frame)
            except Exception as exc:
                raise RuntimeError("ODIN SEGMENT V3 indisponível: "+str(exc)) from exc
            prediction=replace(prediction,elapsed_ms=(time.perf_counter()-start)*1000)
        return prediction,validation

    def _finish(self):
        future, kind, generation, check, token, received, frame = self._job
        self._job = None
        current = generation == self._generation and check == self.sequence.current
        try:
            value = future.result()
        except Exception as exc:
            if current:
                self._block(str(exc), loading=kind=="load")
            return
        if kind == "load":
            self._models[check] = value
            if check == self.sequence.current:
                self._sync_stage()
            if current:
                self.min_token = max(token, self.min_token if self.min_token is not None else token)
            return
        if not current:
            return
        if self._clock() - received > MAX_FRAME_AGE:
            self._reset("AGUARDANDO FRAME RECENTE", token)
            return
        was_rejected = self.cycle.rejected
        was_waiting_off = self.cycle.waiting_off
        prediction,validation=value
        label=prediction.label
        validation_message=None
        validation_color=None
        confirmed_fault=False
        if not was_waiting_off and label==self.registry.spec(check).classes[0]:
            # Fail closed if a target candidate somehow lacks its second reading.
            if validation is None or validation.status not in ("match","mismatch","uncertain"):
                self._block("validação SEGMENT V3 ausente ou inválida")
                return
            confirmed_fault=(not self._initial_reading and
                             self._segment_fault.observe(token,received,validation))
            if validation.status=="match":
                validation_message=f"{check} IDENTIFICADO — SEGMENT V3 CONFIRMOU"
                validation_color="#4ade80"
            else:
                label="DEFEITO" if confirmed_fault else "INCERTO"
                reason=validation.explanation
                validation_message=("DEFEITO CONFIRMADO — SEGMENT V3" if confirmed_fault else
                                    f"{check} BLOQUEADO — SEGMENT V3")
                if reason:
                    validation_message+="\n"+reason
                validation_color="#f87171" if confirmed_fault else "#fb923c"
        else:
            self._segment_fault.reset()
        event = None if self._initial_reading else self.cycle.observe(token, received, label,
                                   self.registry.spec(check).classes[0],
                                   confirmed_segment_fault=confirmed_fault)
        if not was_waiting_off and prediction.label == "DEFEITO":
            if event == "NG":
                validation_message = "DEFEITO CONFIRMADO"
                validation_color = "#efbec8"
            else:
                validation_message = "INDÍCIO DE DEFEITO — CONFIRMANDO"
                validation_color = "#fb923c"
        if was_waiting_off:
            if event == "RELEASE":
                self._generation += 1
                self.min_token = token
                self.last_token = None
                if was_rejected:
                    self.frozen_frame_changed.emit(None)
                self._sync_stage()
                self._clear("AGUARDANDO HI")
                self.panel.set_event("DISPLAY APAGADO — NOVO CICLO", "idle")
            elif was_rejected:
                self.panel.set_event("PLACA REPROVADA — NG\n"
                                     "AGUARDANDO DISPLAY APAGADO (OFF)", "NG")
            else:
                self.panel.show_prediction(token, prediction,
                    validation_message=("PLACA DESLIGADA — CONFIRMANDO" if label == "OFF"
                                        else "AGUARDANDO PLACA DESLIGADA"),
                    validation_color="#ffd84d")
                self._shown_at = received
            return
        self.panel.show_prediction(token, prediction,validation_message=validation_message,
                                   validation_color=validation_color)
        self._shown_at = received
        observed=None if validation is None else validation.observed
        if event=="NG":
            self.segment_view_changed.emit(SegmentView(token,observed,True,
                () if validation is None else validation.missing,
                () if validation is None else validation.extra))
        else:
            self.segment_view_changed.emit(None if observed is None else SegmentView(token,observed))
        if self._initial_reading:
            self._initial_reading_done = True
            self.timer.stop()
            self.initial_reading_ready.emit(True)
            return
        if event == "NG":
            self._shown_at = None
            self._generation += 1
            self.min_token = token
            self._sync_stage()
            self.panel.set_event(f"PLACA REPROVADA — NG\nDEFEITO NO CHECK {check}\n"
                                 "AGUARDANDO DISPLAY APAGADO (OFF)", "NG")
            self.frozen_frame_changed.emit(frame)
        elif event in ("ADVANCE", "OK"):
            self._generation += 1
            self.min_token = token
            self.last_token = None
            self._sync_stage()
            if event == "OK":
                self._clear("AGUARDANDO PLACA DESLIGADA")
                self.panel.set_event("PLACA APROVADA — OK\n5/5 CHECKS APROVADOS • AGUARDANDO OFF", "OK")
            else:
                message = f"{check} CONFIRMADO — AGUARDANDO {self.sequence.current}"
                self._clear(message)
                self.panel.set_event(f"CHECK {check} APROVADO\nPRÓXIMO: {self.sequence.current}", "OK")

    def sample(self):
        if not self.timer.isActive() or self._closed:
            return
        try:
            if self._shown_at is not None and self._clock() - self._shown_at > MAX_FRAME_AGE:
                self._clear("AGUARDANDO FRAME RECENTE")
            if self._job is not None:
                if not self._job[0].done():
                    return
                self._finish()
                if not self.timer.isActive():
                    return
            current = self.snapshot()
            if current is None:
                if self.cycle.waiting_off:
                    self._clear("SEM FRAME RECENTE — JULGAMENTO MANTIDO")
                elif self.sequence.confirmed:
                    self._reset("AGUARDANDO FRAME RECENTE", self.last_token)
                else:
                    self._clear("AGUARDANDO FRAME RECENTE")
                return
            token, image, received = current
            if self._clock() - received > MAX_FRAME_AGE:
                self._reset("AGUARDANDO FRAME RECENTE", token)
                return
            if self.min_token is not None and token <= self.min_token:
                return
            if token == self.last_token:
                return
            check = self.sequence.current
            predictor = self.predictor
            if predictor is None:
                self._status("CARREGANDO MODELO")
                loader = self._load_initial_models if self._initial_reading else self.registry.load
                self._job = (self._executor.submit(loader, check),
                             "load", self._generation, check, token, received, None)
                return
            self.last_token = token
            h, w = predictor.input_size
            if (image.height(), image.width()) != (h, w):
                self._clear(
                    f"RECORTE INCOMPATÍVEL: {image.width()} × {image.height()}. "
                    f"Modelo exige {w} × {h}.")
                if self._initial_reading:
                    self.initial_reading_ready.emit(False)
                return
            frame = image.copy()
            validate_segments = not self.cycle.waiting_off
            expected = self.registry.spec(check).classes[0]
            self._job = (self._executor.submit(self._predict_frame, predictor, frame, check, expected, validate_segments),
                         "predict", self._generation, check, token, received, frame)
        except Exception as exc:
            self._block(str(exc))
