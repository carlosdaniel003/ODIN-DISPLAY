"""Offline annotation interface. Stage 1: drafts remain in memory only."""
import sys
from pathlib import Path
from PyQt6.QtGui import QImage
from PyQt6.QtWidgets import (QApplication,QCheckBox,QComboBox,QDialog,QHBoxLayout,
    QLabel,QListWidget,QMessageBox,QPushButton,QVBoxLayout)
from .neural_inference import value_plane
from .segment_annotation import list_crops,initial_draft,NAMES
from .segment_annotation_canvas import AnnotationCanvas

ROOT=Path(__file__).resolve().parents[1]
LABELS=(("lit","Aceso normal"),("missing","NG — deveria estar aceso"),
        ("extra","NG — aceso indevidamente"),("off","Apagado normal"),
        ("visible","Aceso — esperado desconhecido"),("dark","Apagado — esperado desconhecido"),
        ("unknown","Indeterminado / não anotado"))


class SegmentAnnotationDialog(QDialog):
    def __init__(self,dataset=ROOT/"dataset",parent=None):
        super().__init__(parent)
        self.dataset=Path(dataset).resolve()
        self.paths=list_crops(self.dataset)
        self.drafts={}
        self.draft=None
        self.setWindowTitle("ODIN DISPLAY — Treinamento de segmentos")
        self.resize(1200,740)
        self.setStyleSheet("""
            QDialog,QWidget {background:#0b1220;color:#e2e8f0;font-size:13px;}
            QPushButton,QComboBox {background:#17263a;border:1px solid #34465d;
                border-radius:5px;padding:8px;}
            QPushButton:hover {background:#243b53;}
            QPushButton:disabled {color:#64748b;}
            QListWidget {background:#101827;border:1px solid #34465d;}
            QListWidget::item:selected {background:#075985;}
        """)
        layout=QVBoxLayout(self)
        title=QLabel("TREINAMENTO DE SEGMENTOS  |  ETAPA 1 — PROTÓTIPO")
        title.setStyleSheet("font-size:20px;font-weight:bold;color:#67e8f9;")
        layout.addWidget(title)
        note=QLabel("Anotações temporárias nesta sessão. Ao fechar, serão descartadas. "
                    "Nenhum treino ou alteração de fotos/inspeção.")
        note.setWordWrap(True)
        layout.addWidget(note)
        body=QHBoxLayout()
        self.photos=QListWidget()
        self.photos.setMinimumWidth(210)
        self.photos.setMaximumWidth(330)
        for path in self.paths:
            self.photos.addItem(path.relative_to(self.dataset).as_posix())
        body.addWidget(self.photos)
        workspace=QVBoxLayout()
        self.heading=QLabel("Selecione uma fotografia")
        self.heading.setWordWrap(True)
        workspace.addWidget(self.heading)
        self.canvas=AnnotationCanvas()
        self.canvas.drawn.connect(self._draw)
        self.canvas.picked.connect(self._pick)
        workspace.addWidget(self.canvas,1)
        self.hint=QLabel()
        self.hint.setWordWrap(True)
        workspace.addWidget(self.hint)
        controls=QHBoxLayout()
        controls.addWidget(QLabel("Segmento"))
        self.segment=QComboBox()
        self.segment.addItems(NAMES)
        controls.addWidget(self.segment)
        controls.addWidget(QLabel("Estado"))
        self.state=QComboBox()
        for value,label in LABELS:
            self.state.addItem(label,value)
        controls.addWidget(self.state,1)
        self.segment.currentTextChanged.connect(self._select)
        self.apply_button=QPushButton("Aplicar estado")
        self.apply_button.clicked.connect(self._apply)
        controls.addWidget(self.apply_button)
        workspace.addLayout(controls)
        self.all_boxes=QCheckBox("Mostrar segmentos apagados e indeterminados")
        self.all_boxes.setChecked(True)
        self.all_boxes.toggled.connect(self._visibility)
        workspace.addWidget(self.all_boxes)
        actions=QHBoxLayout()
        self.none_button=QPushButton("Nenhum segmento aceso")
        self.none_button.clicked.connect(lambda:self._none(False))
        self.off_button=QPushButton("OFF normal")
        self.off_button.clicked.connect(lambda:self._none(True))
        self.undo_button=QPushButton("Desfazer")
        self.undo_button.clicked.connect(self._undo)
        self.confirm_button=QPushButton("Confirmar (sessão)")
        self.confirm_button.clicked.connect(self._confirm)
        for button in (self.none_button,self.off_button,self.undo_button,self.confirm_button):
            actions.addWidget(button)
        workspace.addLayout(actions)
        nav=QHBoxLayout()
        previous=QPushButton("Anterior")
        previous.clicked.connect(lambda:self._navigate(-1))
        following=QPushButton("Próxima")
        following.clicked.connect(lambda:self._navigate(1))
        self.progress=QLabel()
        nav.addWidget(previous)
        nav.addWidget(following)
        nav.addWidget(self.progress,1)
        workspace.addLayout(nav)
        body.addLayout(workspace,1)
        layout.addLayout(body,1)
        self.photos.currentRowChanged.connect(self._load)
        self._refresh()
        if self.paths:
            self.photos.setCurrentRow(0)
        else:
            self.heading.setText("Nenhum PNG RECORTE encontrado em "+str(self.dataset))

    def _load(self,index):
        self.draft=None
        self.canvas.set_photo(None,None)
        if not 0<=index<len(self.paths):
            self._refresh()
            return
        path=self.paths[index]
        image=QImage(str(path))
        relative=path.relative_to(self.dataset).as_posix()
        self.heading.setText(f"{index+1}/{len(self.paths)} — {relative}")
        try:
            values=value_plane(image)
            if path not in self.drafts:
                self.drafts[path]=initial_draft(values,relative,self.dataset)
            self.draft,registered=self.drafts[path]
            self.canvas.set_photo(image,self.draft)
            self.hint.setText(("Sugestões disponíveis; tracejado = não confirmado. "
                               if registered else "Sem registro confiável; posições nominais, corrija manualmente. ")
                              +"Selecione o ID e estado; arraste para desenhar ou clique para selecionar.")
            self._select(self.segment.currentText())
        except (OSError,ValueError,RuntimeError) as exc:
            self.heading.setText(relative+" — "+str(exc))
        self._refresh()

    def _select(self,name):
        self.canvas.selected=name
        if self.draft is not None:
            self.state.setCurrentIndex(self.state.findData(self.draft.marks[name].state))
        self.canvas.update()

    def _pick(self,name):
        self.segment.setCurrentText(name)
        self._select(name)

    def _visibility(self,checked):
        self.canvas.show_all=checked
        self.canvas.update()

    def _draw(self,rect):
        if self.draft is not None:
            self.draft.set_mark(self.segment.currentText(),self.state.currentData(),rect)
            self._refresh()

    def _apply(self):
        if self.draft is not None:
            self.draft.set_mark(self.segment.currentText(),self.state.currentData())
            self._refresh()

    def _none(self,normal):
        if self.draft is not None:
            self.draft.none_lit(normal)
            self._select(self.segment.currentText())
            self._refresh()

    def _undo(self):
        if self.draft is not None:
            self.draft.undo()
            self._select(self.segment.currentText())
            self._refresh()

    def _confirm(self):
        if self.draft is not None:
            self.draft.confirm()
            self._refresh()

    def _navigate(self,delta):
        target=self.photos.currentRow()+delta
        if 0<=target<len(self.paths):
            self.photos.setCurrentRow(target)

    def _refresh(self):
        active=self.draft is not None
        for widget in (self.segment,self.state,self.apply_button,self.none_button,
                       self.off_button,self.confirm_button,self.undo_button):
            widget.setEnabled(active)
        if active:
            self.undo_button.setEnabled(bool(self.draft.history))
        confirmed=sum(d.confirmed for d,_ in self.drafts.values())
        detail=(f" | Observados: {self.draft.observed_count}/30" if active else "")
        self.progress.setText(f"Confirmadas: {confirmed}/{len(self.paths)}"+detail)
        for i,path in enumerate(self.paths):
            record=self.drafts.get(path)
            prefix="[OK] " if record and record[0].confirmed else ""
            self.photos.item(i).setText(prefix+path.relative_to(self.dataset).as_posix())
        self.canvas.update()

    def done(self,result):
        if any(d.history for d,_ in self.drafts.values()):
            answer=QMessageBox.question(self,"Encerrar protótipo?",
                "As anotações desta etapa são temporárias. Descartar e fechar?",
                QMessageBox.StandardButton.Yes|QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No)
            if answer!=QMessageBox.StandardButton.Yes:
                return
        super().done(result)


def main():
    app=QApplication(sys.argv)
    dialog=SegmentAnnotationDialog()
    dialog.showMaximized()
    return app.exec()


if __name__=="__main__":
    raise SystemExit(main())
