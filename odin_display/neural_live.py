"""Bounded latest-frame inference with a fixed supervised neural sequence."""
from concurrent.futures import ThreadPoolExecutor
import time

from PyQt6.QtCore import QObject, QTimer

from .expert_registry import MODEL_NAMES
from .neural_sequence import NeuralSequence

SAMPLE_INTERVAL_MS = 100
MAX_FRAME_AGE = .5


class NeuralLiveController(QObject):
    """One worker and at most one job; only the current expert predicts."""
    def __init__(self, registry, snapshot, panel, parent=None, *, executor=None,
                 clock=time.monotonic):
        super().__init__(parent)
        self.registry = registry
        self.snapshot = snapshot
        self.panel = panel
        self.sequence = NeuralSequence(registry.available_checks)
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
        self.sequence.reset_candidate()
        self.panel.clear_reading(message)

    def _sync_stage(self):
        self.panel.set_check(self.sequence.current, self.sequence.confirmed)
        self._status("MODELO CARREGADO" if self.predictor is not None else "MODELO NÃO CARREGADO")

    def _reset(self, message, after_token=None):
        self._generation += 1
        self.last_token = None
        self.min_token = after_token
        self.sequence.reset()
        self._sync_stage()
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
        self._status("MODELO NÃO CARREGADO")

    def _block(self, message, *, loading=False):
        self.timer.stop()
        self._generation += 1
        self._clear("ANÁLISE BLOQUEADA: " + message)
        if loading:
            self._status("MODELO INDISPONÍVEL")

    def _finish(self):
        future, kind, generation, check, token, received = self._job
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
        self.panel.show_prediction(token, value)
        self._shown_at = received
        if self.sequence.observe(token, received, value.label, self.registry.spec(check).classes[0]):
            if self.sequence.current != check:
                self._generation += 1
                self.min_token = token
                self.last_token = None
                self._sync_stage()
                self._clear(f"{check} CONFIRMADO — AGUARDANDO {self.sequence.current}")
            else:
                self.panel.set_check(check, self.sequence.confirmed)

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
                if self.sequence.confirmed:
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
                             "load", self._generation, check, token, received)
                return
            self.last_token = token
            h, w = predictor.input_size
            if (image.height(), image.width()) != (h, w):
                self._clear(
                    f"RECORTE INCOMPATÍVEL: {image.width()} × {image.height()}. "
                    f"Modelo exige {w} × {h}.")
                return
            self._job = (self._executor.submit(predictor.predict, image.copy()),
                         "predict", self._generation, check, token, received)
        except Exception as exc:
            self._block(str(exc))
