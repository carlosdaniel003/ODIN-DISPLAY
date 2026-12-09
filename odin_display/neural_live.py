"""Continuous experimental classification of the latest native crop."""
from PyQt6.QtCore import QObject, QTimer


class NeuralLiveController(QObject):
    """Owns one sampling timer and one lazily loaded expert, not the camera."""
    def __init__(self, registry, snapshot, panel, parent=None):
        super().__init__(parent)
        self.registry = registry
        self.snapshot = snapshot
        self.panel = panel
        self.predictor = None
        self.last_token = None
        self.min_token = None
        self.failed = False
        self.timer = QTimer(self)
        self.timer.setInterval(200)
        self.timer.timeout.connect(self.sample)

    def start(self, after_token=None):
        self.timer.stop()
        self.last_token = None
        self.min_token = after_token
        self.failed = False
        self.panel.clear_reading("AGUARDANDO FRAME RECENTE")
        self.timer.start()

    def pause(self, message):
        self.timer.stop()
        self.last_token = None
        self.min_token = None
        self.panel.clear_reading(message)

    def close(self):
        self.pause("ANÁLISE ENCERRADA")
        self.predictor = None
        self.panel.set_model_status("HI V2 • MODELO NÃO CARREGADO")

    def sample(self):
        if not self.timer.isActive() or self.failed:
            return
        try:
            current = self.snapshot()
            if current is None:
                self.last_token = None
                self.panel.clear_reading("AGUARDANDO FRAME RECENTE")
                return
            token, image = current
            if self.min_token is not None and token <= self.min_token:
                return
            if token == self.last_token:
                return
            if self.predictor is None:
                self.panel.set_model_status("HI V2 • CARREGANDO MODELO")
                try:
                    self.predictor = self.registry.load_active()
                except Exception as exc:
                    self.panel.set_model_status("HI V2 • MODELO INDISPONÍVEL")
                    self.failed = True
                    self.pause("ANÁLISE BLOQUEADA: " + str(exc))
                    return
                self.panel.set_model_status("HI V2 • MODELO CARREGADO")
                # Loading can take longer than the maximum frame age. Never
                # classify the sample that preceded loading.
                self.min_token = token
                return
            self.last_token = token
            h, w = self.predictor.input_size
            if (image.height(), image.width()) != (h, w):
                self.panel.clear_reading(
                    f"RECORTE INCOMPATÍVEL: {image.width()} × {image.height()}. "
                    f"Modelo exige {w} × {h}.")
                return
            prediction = self.predictor.predict(image)
            self.panel.show_prediction(token, prediction)
        except Exception as exc:
            self.failed = True
            self.pause("ANÁLISE BLOQUEADA: " + str(exc))
