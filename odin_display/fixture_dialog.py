"""Calibrate support from original context, without changing judgment geometry."""
from PyQt6.QtCore import QRectF,Qt
from PyQt6.QtGui import QColor,QPainter,QPen
from PyQt6.QtWidgets import QDialog,QVBoxLayout,QHBoxLayout,QLabel,QPushButton,QMessageBox,QWidget
from .view_geometry import fit_rect
from .fixture_reader import read_fixture
from .fixture_model import FixtureModel,presence_config


class CropPreview(QWidget):
    def __init__(self,image,roi):
        super().__init__()
        self.image=image
        self.roi=tuple(roi)
        self.setMinimumSize(320,180)

    def paintEvent(self,event):
        p=QPainter(self)
        p.fillRect(self.rect(),QColor("#020617"))
        fitted=fit_rect(self.image.size(),QRectF(self.rect()))
        p.drawImage(fitted,self.image)
        x,y,w,h=self.roi
        rect=QRectF(fitted.x()+x*fitted.width(),fitted.y()+y*fitted.height(),w*fitted.width(),h*fitted.height())
        p.setPen(QPen(QColor("#38bdf8"),2,Qt.PenStyle.DashLine))
        p.drawRect(rect)


class FixtureDialog(QDialog):
    def __init__(self,snapshot,image,roi,config=None,parent=None,save_draft=None):
        super().__init__(parent)
        self.setWindowTitle("Configurar presença da placa")
        self.resize(960,600)
        self.snapshot=snapshot
        self.config=presence_config(config,roi)
        self.save_draft=save_draft
        layout=QVBoxLayout(self)
        note=QLabel("IMAGEM ORIGINAL — presença física analisada automaticamente fora do recorte azul dos CHECKS. "
                    "O recorte e as máscaras atuais não serão alterados. "
                    "Cada captura é salva localmente ao confirmar, inclusive se a calibração estiver incompleta. "
                    "Depois de validar as três condições, salve e marque Ciclo automático.")
        note.setWordWrap(True)
        layout.addWidget(note)
        refresh=QPushButton("Atualizar imagem")
        refresh.clicked.connect(self._refresh)
        layout.addWidget(refresh)
        self.canvas=CropPreview(image,roi)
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
        self.save=QPushButton("Salvar configuração do suporte")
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

    def _capture(self,state):
        image=self.snapshot()
        if image is None:
            QMessageBox.warning(self,"Suporte","Sem frame recente da câmera.")
            return
        self.canvas.image=image
        self.canvas.update()
        text={"empty":"O suporte está realmente vazio?",
              "off":"A placa está corretamente encaixada e sem alimentação?",
              "on":"A placa está encaixada e o HI está visível?"}[state]
        if QMessageBox.question(self,"Confirmar referência",text)!=QMessageBox.StandardButton.Yes:
            return
        values=read_fixture(image)
        if values is None:
            QMessageBox.warning(self,"Suporte","Imagem original inválida ou demasiado pequena.")
            return
        previous=self.config["samples"].get(state)
        self.config["samples"][state]=list(values)
        try:
            if self.save_draft is not None:
                self.save_draft(self.config)
        except (OSError,ValueError,TypeError,KeyError) as exc:
            if previous is None:
                self.config["samples"].pop(state,None)
            else:
                self.config["samples"][state]=previous
            QMessageBox.warning(self,"Suporte",f"Captura não salva: {exc}")
        self._status()

    def _status(self):
        for state,(button,title) in self.capture.items():
            button.setText(title+(" — SALVO" if state in self.config["samples"] else ""))
            button.setEnabled(bool(self.config["excluded"]))
        try:
            model=FixtureModel(self.config)
        except (ValueError,TypeError,KeyError) as exc:
            self.status.setText(str(exc))
            self.save.setEnabled(False)
        else:
            self.status.setText(f"{len(model.cells)} detalhes físicos estáveis fora dos CHECKS | contraste: {model.presence_gap:.1f} | variação com HI: {model.presence_variation:.1f}. Referências salvas. Validação física necessária.")
            self.save.setEnabled(True)
