"""Bounded optional diagnostic job, independent of the neural cycle."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PyQt6.QtCore import QObject, QTimer, pyqtSignal

from .defect_detail import Detail
from .segment_defect_detail import SegmentDefectDetail,MODEL_LABEL


class DefectDetailController(QObject):
    ready = pyqtSignal(object)

    def __init__(self, parent=None, *, dataset=None, executor=None, inspect=None):
        super().__init__(parent)
        self.dataset = Path(dataset) if dataset is not None else Path(__file__).resolve().parents[1]/"dataset"
        self._executor = executor if executor is not None else ThreadPoolExecutor(
            max_workers=1, thread_name_prefix="odin-defect-detail")
        self._inspect = SegmentDefectDetail().inspect_crop if inspect is None else inspect
        self._generation = 0
        self._job = None
        self._closed = False
        self.timer = QTimer(self)
        self.timer.setInterval(50)
        self.timer.timeout.connect(self.poll)

    def request(self, image):
        if self._closed:
            return
        self._generation += 1
        if image is None:
            self.ready.emit(None)
            return
        if self._job is not None:
            # No queue; stale results can never annotate a later board.
            self.ready.emit(Detail("Localização indisponível: diagnóstico anterior em conclusão."))
            return
        self.ready.emit(Detail(MODEL_LABEL+" — comparando com referências OK…"))
        try:
            self._job = (self._generation,self._executor.submit(self._inspect,image.copy(),self.dataset))
            self.timer.start()
        except Exception:
            self.ready.emit(Detail(MODEL_LABEL+" — localização indisponível: falha no diagnóstico."))

    def poll(self):
        if self._job is None or not self._job[1].done():
            return
        generation, future = self._job
        self._job = None
        self.timer.stop()
        if self._closed or generation != self._generation:
            return
        try:
            result = future.result()
        except Exception:
            result = Detail("Localização indisponível: falha no diagnóstico.")
        self.ready.emit(result)

    def close(self):
        self._closed = True
        self._generation += 1
        self.timer.stop()
        self._job = None
        self._executor.shutdown(wait=False,cancel_futures=True)
