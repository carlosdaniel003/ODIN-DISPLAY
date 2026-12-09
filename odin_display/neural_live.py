"""Bounded latest-frame inference; Qt presentation remains on the GUI thread."""
from concurrent.futures import ThreadPoolExecutor
import time

from PyQt6.QtCore import QObject, QTimer

SAMPLE_INTERVAL_MS = 100
MAX_FRAME_AGE = .5


class NeuralLiveController(QObject):
    """At most one pending/running job; no camera or widget access by the worker."""
    def __init__(self, registry, snapshot, panel, parent=None, *, executor=None,
                 clock=time.monotonic):
        super().__init__(parent)
        self.registry = registry
        self.snapshot = snapshot
        self.panel = panel
        self.predictor = None
        self.last_token = None
        self.min_token = None
        self._generation = 0
        self._job = None
        self._shown_at = None
        self._closed = False
        self._clock = clock
        self._executor = executor if executor is not None else ThreadPoolExecutor(
            max_workers=1, thread_name_prefix="odin-hi")
        self.timer = QTimer(self)
        self.timer.setInterval(SAMPLE_INTERVAL_MS)
        self.timer.timeout.connect(self.sample)

    def _clear(self, message):
        self._shown_at = None
        self.panel.clear_reading(message)

    def start(self, after_token=None):
        if self._closed:
            return
        self.timer.stop()
        self._generation += 1
        self.last_token = None
        self.min_token = after_token
        self._clear("AGUARDANDO FRAME RECENTE")
        self.timer.start()

    def pause(self, message):
        self.timer.stop()
        self._generation += 1
        self.last_token = None
        self.min_token = None
        self._clear(message)
        # A running job may finish, but its generation cannot publish results.

    def close(self):
        if self._closed:
            return
        self._closed = True
        self.pause("ANÁLISE ENCERRADA")
        self._executor.shutdown(wait=False, cancel_futures=True)
        self._job = None
        self.predictor = None
        self.panel.set_model_status("HI V2 • MODELO NÃO CARREGADO")

    def _block(self, message):
        self.pause("ANÁLISE BLOQUEADA: " + message)

    def _finish(self):
        future, kind, generation, token, received = self._job
        self._job = None
        try:
            value = future.result()
        except Exception as exc:
            if kind == "load":
                self.panel.set_model_status("HI V2 • MODELO INDISPONÍVEL")
            if generation == self._generation:
                self._block(str(exc))
            return
        if kind == "load":
            # Reuse successfully loaded weights even if camera geometry changed.
            self.predictor = value
            self.panel.set_model_status("HI V2 • MODELO CARREGADO")
            self.min_token = max(token, self.min_token if self.min_token is not None else token)
            return
        if generation != self._generation:
            return
        if self._clock() - received > MAX_FRAME_AGE:
            self._clear("AGUARDANDO FRAME RECENTE")
            return
        self.panel.show_prediction(token, value)
        self._shown_at = received

    def sample(self):
        if not self.timer.isActive() or self._closed:
            return
        try:
            if self._shown_at is not None and self._clock() - self._shown_at > MAX_FRAME_AGE:
                self._clear("AGUARDANDO FRAME RECENTE")
            if self._job is not None:
                if not self._job[0].done():
                    return  # Never submit or decode another frame while busy.
                self._finish()
                if not self.timer.isActive():
                    return
            current = self.snapshot()
            if current is None:
                self._clear("AGUARDANDO FRAME RECENTE")
                return
            token, image, received = current
            if self._clock() - received > MAX_FRAME_AGE:
                self._clear("AGUARDANDO FRAME RECENTE")
                return
            if self.min_token is not None and token <= self.min_token:
                return
            if token == self.last_token:
                return
            if self.predictor is None:
                self.panel.set_model_status("HI V2 • CARREGANDO MODELO")
                self._job = (self._executor.submit(self.registry.load_active),
                             "load", self._generation, token, received)
                return
            self.last_token = token
            h, w = self.predictor.input_size
            if (image.height(), image.width()) != (h, w):
                self._clear(
                    f"RECORTE INCOMPATÍVEL: {image.width()} × {image.height()}. "
                    f"Modelo exige {w} × {h}.")
                return
            # Own the pixel buffer across threads, never pass QVideoFrame or widgets.
            self._job = (self._executor.submit(self.predictor.predict, image.copy()),
                         "predict", self._generation, token, received)
        except Exception as exc:
            self._block(str(exc))
