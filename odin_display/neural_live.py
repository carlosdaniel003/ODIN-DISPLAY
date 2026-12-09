"""Bounded latest-frame inference with a fixed supervised neural sequence."""
from concurrent.futures import ThreadPoolExecutor
import time

from PyQt6.QtCore import QObject, QTimer, pyqtSignal

from .expert_registry import MODEL_NAMES
from .board_cycle import BoardCycle

SAMPLE_INTERVAL_MS = 100
MAX_FRAME_AGE = .5


class NeuralLiveController(QObject):
    """One worker and at most one job; only the current expert predicts."""
    frozen_frame_changed = pyqtSignal(object)
    def __init__(self, registry, snapshot, panel, parent=None, *, executor=None,
                 clock=time.monotonic):
        super().__init__(parent)
        self.registry = registry
        self.snapshot = snapshot
        self.panel = panel
        self.cycle = BoardCycle(registry.available_checks)
        self.sequence = self.cycle.sequence
        self._models = {}
        self.last_token = None
        self.min_token = None
        self._generation = 0
        self._job = None
        self._shown_at = None
        self._closed = False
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
        if self.cycle.rejected:
            self.panel.set_event("PLACA REPROVADA — NG\n" + message, "NG")
        else:
            self.panel.clear_reading(message)

    def _sync_stage(self):
        self.panel.set_check(self.sequence.current, self.sequence.confirmed,
                             rejected=self.cycle.rejected)
        self._status("MODELO CARREGADO" if self.predictor is not None else "MODELO NÃO CARREGADO")

    def _reset(self, message, after_token=None):
        self._generation += 1
        self.last_token = None
        self.min_token = after_token
        self.cycle.reset()
        self._sync_stage()
        if not self.cycle.rejected:
            self.panel.set_event("AGUARDANDO HI", "idle")
        self._clear(message)

    def start(self, after_token=None):
        if self._closed:
            return
        self.timer.stop()
        self._reset("AGUARDANDO FRAME RECENTE", after_token)
        self.timer.start()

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
        self._status("MODELO NÃO CARREGADO")

    def _block(self, message, *, loading=False):
        self.timer.stop()
        self._generation += 1
        self._clear("ANÁLISE BLOQUEADA: " + message)
        if loading:
            self._status("MODELO INDISPONÍVEL")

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
        event = self.cycle.observe(token, received, value.label,
                                   self.registry.spec(check).classes[0])
        if was_rejected:
            if event == "RELEASE":
                self._generation += 1
                self.min_token = token
                self.last_token = None
                self.frozen_frame_changed.emit(None)
                self._sync_stage()
                self._clear("AGUARDANDO HI")
                self.panel.set_event("DISPLAY APAGADO — NOVO CICLO", "idle")
            else:
                self.panel.set_event("PLACA REPROVADA — NG\n"
                                     "AGUARDANDO DISPLAY APAGADO (OFF)", "NG")
            return
        self.panel.show_prediction(token, value)
        self._shown_at = received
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
                self._clear("AGUARDANDO HI")
                self.panel.set_event("PLACA APROVADA — OK\n5/5 CHECKS APROVADOS • AGUARDANDO HI", "OK")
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
                if self.cycle.rejected:
                    self._clear("SEM FRAME RECENTE — NG MANTIDO")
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
                self._job = (self._executor.submit(self.registry.load, check),
                             "load", self._generation, check, token, received, None)
                return
            self.last_token = token
            h, w = predictor.input_size
            if (image.height(), image.width()) != (h, w):
                self._clear(
                    f"RECORTE INCOMPATÍVEL: {image.width()} × {image.height()}. "
                    f"Modelo exige {w} × {h}.")
                return
            frame = image.copy()
            self._job = (self._executor.submit(predictor.predict, frame),
                         "predict", self._generation, check, token, received, frame)
        except Exception as exc:
            self._block(str(exc))
