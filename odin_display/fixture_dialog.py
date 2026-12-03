"""Operator calibration of physical presence on the full oriented frame."""
from PyQt6.QtCore import QRectF,Qt,pyqtSignal
from PyQt6.QtGui import QColor,QPainter,QPen
from PyQt6.QtWidgets import (QDialog,QVBoxLayout,QHBoxLayout,QLabel,QPushButton,
                             QMessageBox,QWidget)
from .view_geometry import fit_rect,selection_roi
from .fixture_reader import read_fixture
from .fixture_model import FixtureModel,presence_config


class RegionCanvas(QWidget):
    selected=pyqtSignal(object)
    def __init__(self,image):
        super().__init__()
        self.image=image
        self.rois={}
        self.start=self.end=None
        self.fitted=QRectF()
        self.setMinimumSize(500,250)
        self.setCursor(Qt.CursorShape.CrossCursor)

    def paintEvent(self,event):
        p=QPainter(self)
        p.fillRect(self.rect(),QColor("#020617"))
        self.fitted=fit_rect(self.image.size(),QRectF(self.rect()))
        p.drawImage(self.fitted,self.image)
        for key,roi in self.rois.items():
            x,y,w,h=roi
            r=QRectF(self.fitted.x()+x*self.fitted.width(),self.fitted.y()+y*self.fitted.height(),
                      w*self.fitted.width(),h*self.fitted.height())
            p.setPen(QPen(QColor("#22c55e"),2))
            p.drawRect(r)
            p.drawText(r.topLeft(), "PRESENÇA")
        if self.start is not None and self.end is not None:
            p.setPen(QPen(QColor("#fbbf24"),2))
            p.drawRect(QRectF(self.start,self.end).normalized().intersected(self.fitted))

    def mousePressEvent(self,e):
        if e.button()==Qt.MouseButton.LeftButton and self.fitted.contains(e.position()):
            self.start=self.end=e.position()
            self.update()

    def mouseMoveEvent(self,e):
        if self.start is not None:
            self.end=e.position()
            self.update()

    def mouseReleaseEvent(self,e):
        if self.start is None or e.button()!=Qt.MouseButton.LeftButton:
            return
        roi=selection_roi(QRectF(self.start,e.position()),self.fitted,self.image.size())
        self.start=self.end=None
        if roi:
            self.selected.emit(roi)
        self.update()


class FixtureDialog(QDialog):
    def __init__(self,snapshot,image,config=None,parent=None):
        super().__init__(parent)
        self.setWindowTitle("Configurar presença da placa")
        self.resize(960,650)
        self.snapshot=snapshot
        self.config=presence_config(config)
        layout=QVBoxLayout(self)
        note=QLabel("Marque uma região física fixa da placa que contraste com o suporte vazio, fora dos segmentos luminosos. "
                    "Capture as três condições para confirmar que a presença independe da iluminação. "
                    "A atividade elétrica será apenas inferida pela luz dos segmentos já cadastrados; não há região de energia.")
        note.setWordWrap(True)
        layout.addWidget(note)
        row=QHBoxLayout()
        row.addWidget(QLabel("Arraste para definir a região de PRESENÇA"),1)
        refresh=QPushButton("Atualizar imagem")
        refresh.clicked.connect(self._refresh)
        row.addWidget(refresh)
        layout.addLayout(row)
        self.canvas=RegionCanvas(image)
        self.canvas.rois=self.config["rois"]
        self.canvas.selected.connect(self._select)
        layout.addWidget(self.canvas,1)
        row=QHBoxLayout()
        self.capture={}
        for state,title in (("empty","Capturar suporte vazio"),("off","Capturar placa desligada"),("on","Capturar placa com HI aceso")):
            b=QPushButton(title)
            b.clicked.connect(lambda checked=False,s=state:self._capture(s))
            self.capture[state]=(b,title)
            row.addWidget(b)
        layout.addLayout(row)
        self.status=QLabel()
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        row=QHBoxLayout()
        self.save=QPushButton("Salvar e ativar ciclo automático")
        self.save.clicked.connect(self.accept)
        cancel=QPushButton("Cancelar")
        cancel.clicked.connect(self.reject)
        row.addStretch()
        row.addWidget(cancel)
        row.addWidget(self.save)
        layout.addLayout(row)
        self._status()

    def _refresh(self):
        image=self.snapshot()
        if image is None:
            QMessageBox.warning(self,"Suporte","Sem frame recente da câmera.")
            return
        self.canvas.image=image
        self.canvas.update()

    def _select(self,roi):
        self.config["rois"]["presence"]=list(roi)
        self.config["samples"].clear()
        self.canvas.update()
        self._status()

    def _capture(self,state):
        if set(self.config["rois"])!={"presence"}:
            return
        image=self.snapshot()
        if image is None:
            QMessageBox.warning(self,"Suporte","Sem frame recente da câmera.")
            return
        self.canvas.image=image
        self.canvas.update()
        text={"empty":"O suporte está realmente vazio?",
              "off":"A placa está corretamente encaixada e sem alimentação?",
              "on":"A placa está encaixada e o HI está visível? A região física de presença não deve mudar com a luz."}[state]
        if QMessageBox.question(self,"Confirmar referência",text)!=QMessageBox.StandardButton.Yes:
            return
        values=read_fixture(image,self.config["rois"])
        if any(v is None for v in values.values()):
            QMessageBox.warning(self,"Suporte","Região demasiado pequena.")
            return
        self.config["samples"][state]={k:list(v) for k,v in values.items()}
        self._status()

    def _status(self):
        for state,(button,title) in self.capture.items():
            button.setText(title+(" — OK" if state in self.config["samples"] else ""))
            button.setEnabled(set(self.config["rois"])=={"presence"})
        try:
            model=FixtureModel(self.config)
        except (ValueError,TypeError,KeyError) as exc:
            self.status.setText(str(exc))
            self.save.setEnabled(False)
        else:
            self.status.setText(f"Presença distinguível: {model.presence_gap:.1f} | variação com HI: {model.presence_variation:.1f}. Validação física necessária.")
            self.save.setEnabled(True)
