"""Offline annotation interface with automatic and manual local persistence."""
import sys
from copy import deepcopy
from pathlib import Path
import sqlite3

import numpy as np
from PyQt6.QtCore import QThread, pyqtSignal
from PyQt6.QtGui import QImage
from PyQt6.QtWidgets import (QApplication,QCheckBox,QComboBox,QDialog,QHBoxLayout,
    QLabel,QListWidget,QMessageBox,QPushButton,QVBoxLayout)
from .neural_inference import value_plane
from .segment_annotation import list_crops,initial_draft,NAMES
from .segment_annotation_canvas import AnnotationCanvas
from .segment_annotation_store import AnnotationStore, DEFAULT_DB, generate_all, load_crop, write_summary

ROOT=Path(__file__).resolve().parents[1]
LABELS=(("lit","Aceso normal"),("missing","NG — deveria estar aceso"),
        ("extra","NG — aceso indevidamente"),("off","Apagado normal"),
        ("visible","Aceso — esperado desconhecido"),("dark","Apagado — esperado desconhecido"),
        ("unknown","Indeterminado / não anotado"))


class BatchWorker(QThread):
    progress = pyqtSignal(int,int)
    completed = pyqtSignal(object)
    failed = pyqtSignal(str)

    def __init__(self,store,parent=None):
        super().__init__(parent)
        self.store=store

    def run(self):
        try:
            result=generate_all(self.store,self.progress.emit)
            try:
                result["report"]=str(write_summary(self.store,result))
            except (OSError,ValueError) as exc:
                result["report_error"]=str(exc)
            self.completed.emit(result)
        except Exception as exc:
            self.failed.emit(str(exc))


class SegmentAnnotationDialog(QDialog):
    def __init__(self,dataset=ROOT/"dataset",parent=None,*,db=DEFAULT_DB):
        super().__init__(parent)
        self.dataset=Path(dataset).resolve()
        self.paths=list_crops(self.dataset)
        self.store=AnnotationStore(self.dataset,db)
        self.drafts={}
        self.saved={}
        self.draft=None
        self.identity=None
        self.worker=None
        self.batch_result=None
        self.setWindowTitle("ODIN DISPLAY — Treinamento de segmentos")
        self.resize(1200,740)
        self.setStyleSheet("""
            QDialog,QWidget {background:#080909;color:#f4efdd;font-size:13px;}
            QPushButton,QComboBox {background:#221b0b;border:1px solid #806924;
                border-radius:5px;padding:8px;}
            QPushButton:hover {background:#3b2d10;}
            QPushButton:disabled {color:#8d846e;}
            QListWidget {background:#14120e;border:1px solid #806924;}
            QListWidget::item:selected {background:#67501a;}
        """)
        layout=QVBoxLayout(self)
        title=QLabel("TREINAMENTO DE SEGMENTOS  |  ETAPA 2 — ANOTAÇÕES")
        title.setStyleSheet("font-size:20px;font-weight:bold;color:#ffd84d;")
        layout.addWidget(title)
        note=QLabel("Gere as anotações automaticamente. Correções opcionais são salvas localmente. "
                    "Estados indeterminados permanecem desconhecidos; nenhum treinamento nesta etapa.")
        note.setWordWrap(True)
        layout.addWidget(note)
        batch_bar=QHBoxLayout()
        self.generate_button=QPushButton("Gerar anotações de todo o dataset")
        self.generate_button.setStyleSheet("background:#67501a;border-color:#ffd84d;font-weight:bold")
        self.generate_button.clicked.connect(self._generate)
        self.batch_status=QLabel("Banco: "+str(self.store.db))
        self.batch_status.setWordWrap(True)
        batch_bar.addWidget(self.generate_button)
        batch_bar.addWidget(self.batch_status,1)
        layout.addLayout(batch_bar)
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
        self.confirm_button=QPushButton("Confirmar revisão (opcional)")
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
        self._read_saved()
        self._refresh()
        if self.paths:
            self.photos.setCurrentRow(0)
        else:
            self.heading.setText("Nenhum PNG RECORTE encontrado em "+str(self.dataset))

    def _load(self,index):
        self.draft=None
        self.identity=None
        self.canvas.set_photo(None,None)
        if not 0<=index<len(self.paths):
            self._refresh()
            return
        path=self.paths[index]
        relative=path.relative_to(self.dataset).as_posix()
        self.heading.setText(f"{index+1}/{len(self.paths)} — {relative}")
        try:
            raw,values,digest,pixel_hash=load_crop(path)
            image=QImage.fromData(raw)
            if not np.array_equal(value_plane(image),values):
                raise ValueError("Decodificação Qt incompatível com o banco.")
            current=self.store.load(relative,digest,pixel_hash)
            revision=None if current is None else current[0]
            identity=(relative,digest,pixel_hash,revision)
            cached=self.drafts.get(path)
            if cached is not None and cached[0]==identity:
                self.draft,registered=cached[1:]
            elif current is None:
                self.draft,registered=initial_draft(values,relative,self.dataset)
            else:
                _,self.draft,registered=current
            self.identity=identity
            self.registered=registered
            self.drafts[path]=(identity,self.draft,registered)
            if current is not None:
                self.saved[path]=self.draft.confirmed
            else:
                self.saved.pop(path,None)
            self.canvas.set_photo(image,self.draft)
            self.hint.setText(("Sugestões disponíveis; tracejado = não confirmado. "
                               if registered else "Sem registro confiável; posições nominais, corrija manualmente. ")
                              +"Selecione o ID e estado; arraste para desenhar ou clique para selecionar.")
            self._select(self.segment.currentText())
        except (OSError,ValueError,RuntimeError,KeyError,TypeError,sqlite3.Error) as exc:
            self.draft=None
            self.identity=None
            self.saved.pop(path,None)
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

    def _edit(self,operation,method="manual_edit"):
        if self.draft is None or self.identity is None or self.worker is not None:
            return
        proposed=deepcopy(self.draft)
        relative,digest,pixel_hash,revision=self.identity
        try:
            operation(proposed)
            new_revision=self.store.save(relative,digest,pixel_hash,proposed,self.registered,
                expected_revision=revision,method=method)
        except (OSError,ValueError,sqlite3.Error) as exc:
            QMessageBox.warning(self,"Anotação não salva",str(exc))
            return
        self.identity=(relative,digest,pixel_hash,new_revision)
        self.draft=proposed
        path=self.dataset/relative
        self.drafts[path]=(self.identity,proposed,self.registered)
        self.saved[path]=proposed.confirmed
        self.canvas.draft=proposed
        self._select(self.segment.currentText())
        self._refresh()

    def _draw(self,rect):
        self._edit(lambda draft:draft.set_mark(self.segment.currentText(),self.state.currentData(),rect))

    def _apply(self):
        self._edit(lambda draft:draft.set_mark(self.segment.currentText(),self.state.currentData()))

    def _none(self,normal):
        self._edit(lambda draft:draft.none_lit(normal))

    def _undo(self):
        if self.draft is not None and self.draft.history:
            self._edit(lambda draft:draft.undo(),"undo")

    def _confirm(self):
        self._edit(lambda draft:draft.confirm(),"manual_confirmation")

    def _read_saved(self):
        self.saved={}
        for path in self.paths:
            try:
                _,_,digest,pixel_hash=load_crop(path)
                current=self.store.load(path.relative_to(self.dataset).as_posix(),digest,pixel_hash)
                if current is not None:
                    self.saved[path]=current[1].confirmed
            except (OSError,ValueError,KeyError,TypeError,sqlite3.Error):
                continue

    def _generate(self):
        if self.worker is not None:
            return
        self.worker=BatchWorker(self.store,self)
        self.worker.progress.connect(lambda done,total:self.batch_status.setText(
            f"Gerando anotações: {done}/{total}"))
        self.worker.completed.connect(self._batch_completed)
        self.worker.failed.connect(self._batch_failed)
        self.worker.finished.connect(self._batch_finished)
        self.batch_result=None
        self._refresh()
        self.worker.start()

    def _batch_completed(self,result):
        self.batch_result=result
        self.batch_status.setText(
            f"Geradas: {result['generated']} | Preservadas: {result['preserved']} | "
            f"Observados: {result['observed']} | Indeterminados: {result['unknown']} | "
            f"Faltando: {result['missing']} | Extras: {result['extra']} | Erros: {len(result['errors'])}")
        self.batch_status.setToolTip(result.get("report",result.get("report_error","")))
        if result.get("report_error"):
            QMessageBox.warning(self,"Relatório não salvo",
                                "Anotações persistidas; relatório indisponível: "+result["report_error"])
        if result["errors"]:
            QMessageBox.warning(self,"Fotos não processadas","\n".join(
                r["file"]+": "+r["error"] for r in result["errors"]))

    def _batch_failed(self,message):
        self.batch_status.setText("Falha na geração: "+message)

    def _batch_finished(self):
        worker=self.worker
        self.worker=None
        worker.deleteLater()
        self._read_saved()
        self._load(self.photos.currentRow())

    def _navigate(self,delta):
        if self.worker is not None:
            return
        target=self.photos.currentRow()+delta
        if 0<=target<len(self.paths):
            self.photos.setCurrentRow(target)

    def _refresh(self):
        busy=self.worker is not None
        active=self.draft is not None and not busy
        self.generate_button.setEnabled(bool(self.paths) and not busy)
        self.photos.setEnabled(not busy)
        self.canvas.setEnabled(not busy)
        for widget in (self.segment,self.state,self.apply_button,self.none_button,
                       self.off_button,self.confirm_button,self.undo_button):
            widget.setEnabled(active)
        if active:
            self.undo_button.setEnabled(bool(self.draft.history))
        confirmed=sum(self.saved.values())
        detail=(f" | Observados: {self.draft.observed_count}/30" if active else "")
        self.progress.setText(f"Salvas: {len(self.saved)}/{len(self.paths)} | Revisadas: {confirmed}"+detail)
        for i,path in enumerate(self.paths):
            prefix=("[REV] " if self.saved[path] else "[SALVA] ") if path in self.saved else ""
            self.photos.item(i).setText(prefix+path.relative_to(self.dataset).as_posix())
        self.canvas.update()

    def done(self,result):
        if self.worker is not None:
            QMessageBox.information(self,"Geração em andamento",
                                    "Aguarde a conclusão da geração para fechar.")
            return
        super().done(result)


def main():
    app=QApplication(sys.argv)
    try:
        dialog=SegmentAnnotationDialog()
    except (OSError,ValueError,sqlite3.Error) as exc:
        QMessageBox.critical(None,"Banco de anotações",str(exc))
        return 2
    dialog.showMaximized()
    return app.exec()


if __name__=="__main__":
    raise SystemExit(main())
