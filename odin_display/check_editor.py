"""Local, explicit configuration of mask geometry, expectations and references."""
from copy import deepcopy

from PyQt6.QtCore import QPointF, QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QPainter, QPen
from PyQt6.QtWidgets import (
    QComboBox, QDialog, QHBoxLayout, QInputDialog, QLabel, QMessageBox,
    QPushButton, QSpinBox, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
    QHeaderView, QAbstractItemView,
)

from .checks import ON, OFF, bounds, overlap, validate, valid_sample
from .segment_reader import read_segments
from .view_geometry import fit_rect, selection_roi


class MaskCanvas(QWidget):
    added = pyqtSignal(object)

    def __init__(self, image, parent=None):
        super().__init__(parent)
        self.image = image
        self.masks = []
        self.selected = None
        self.start = self.end = None
        self.fitted = QRectF()
        self.setMinimumSize(320, 220)
        self.setCursor(Qt.CursorShape.CrossCursor)

    def paintEvent(self, event):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor("#020617"))
        self.fitted = fit_rect(self.image.size(), QRectF(self.rect()))
        p.drawImage(self.fitted, self.image)
        for mask in self.masks:
            x,y,w,h = mask["roi"]
            r = QRectF(self.fitted.x()+x*self.fitted.width(),
                       self.fitted.y()+y*self.fitted.height(),
                       w*self.fitted.width(), h*self.fitted.height())
            color = QColor("#fbbf24" if mask["id"] == self.selected else "#22d3ee")
            p.setPen(QPen(color, 2))
            p.drawRect(r)
            p.drawText(QPointF(r.x(), max(12., r.y()-3)), mask["id"])
        if self.start is not None and self.end is not None:
            p.setPen(QPen(QColor("#fbbf24"), 2))
            p.drawRect(QRectF(self.start, self.end).normalized().intersected(self.fitted))

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self.fitted.contains(event.position()):
            self.start = self.end = event.position()
            self.update()

    def mouseMoveEvent(self, event):
        if self.start is not None:
            self.end = event.position()
            self.update()

    def mouseReleaseEvent(self, event):
        if self.start is None or event.button() != Qt.MouseButton.LeftButton:
            return
        roi = selection_roi(QRectF(self.start, event.position()), self.fitted, self.image.size())
        self.start = self.end = None
        if roi is not None:
            self.added.emit(roi)
        self.update()


class CheckEditor(QDialog):
    def __init__(self, plan, snapshot, image, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Configurar CHECKS e segmentos")
        self.resize(1140, 720)
        self.plan = deepcopy(plan)
        self.snapshot = snapshot
        self._building = False
        layout = QVBoxLayout(self)
        note = QLabel("Desenhe uma máscara dentro do núcleo de CADA segmento, inclusive os normalmente apagados. "
                      "Use uma placa correta e imóvel para calibrar. As máscaras são comuns a todos os CHECKS.")
        note.setWordWrap(True)
        layout.addWidget(note)
        top = QHBoxLayout()
        self.selector = QComboBox()
        self.selector.currentIndexChanged.connect(self._refresh_table)
        top.addWidget(QLabel("CHECK:"))
        top.addWidget(self.selector, 1)
        for label, fn in (("Adicionar", self._add_check), ("Renomear", self._rename),
                          ("Subir", lambda: self._move(-1)), ("Descer", lambda: self._move(1)),
                          ("Excluir CHECK", self._delete_check)):
            b = QPushButton(label)
            b.clicked.connect(fn)
            top.addWidget(b)
        self.stable = QSpinBox()
        self.stable.setRange(200, 5000)
        self.stable.setSingleStep(100)
        self.stable.setSuffix(" ms")
        self.stable.valueChanged.connect(self._set_stable)
        top.addWidget(QLabel("Estabilidade:"))
        top.addWidget(self.stable)
        layout.addLayout(top)
        middle = QHBoxLayout()
        self.canvas = MaskCanvas(image)
        self.canvas.added.connect(self._add_mask)
        middle.addWidget(self.canvas, 3)
        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["Segmento", "Estado esperado", "Calibração"])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.itemSelectionChanged.connect(self._select_mask)
        middle.addWidget(self.table, 2)
        layout.addLayout(middle, 1)
        actions = QHBoxLayout()
        for label, fn in (("Atualizar imagem", self._refresh_image),
                          ("Excluir máscara", self._delete_mask),
                          ("Capturar referência CHECK", self._capture_check),
                          ("Calibrar máscara ACESA", lambda: self._capture_mask(ON)),
                          ("Calibrar máscara APAGADA", lambda: self._capture_mask(OFF))):
            b = QPushButton(label)
            b.clicked.connect(fn)
            actions.addWidget(b)
        layout.addLayout(actions)
        self.summary = QLabel()
        self.summary.setWordWrap(True)
        layout.addWidget(self.summary)
        bottom = QHBoxLayout()
        bottom.addStretch()
        cancel = QPushButton("Cancelar")
        cancel.clicked.connect(self.reject)
        save = QPushButton("Salvar configuração")
        save.clicked.connect(self.accept)
        bottom.addWidget(cancel)
        bottom.addWidget(save)
        layout.addLayout(bottom)
        self._refresh_checks(0)

    def _current(self):
        i = self.selector.currentIndex()
        return self.plan["checks"][i] if 0 <= i < len(self.plan["checks"]) else None

    def _refresh_checks(self, index):
        self.selector.blockSignals(True)
        self.selector.clear()
        for i,c in enumerate(self.plan["checks"]):
            self.selector.addItem(f"{i+1:02d} — {c['name']}")
        self.selector.setCurrentIndex(min(max(0,index), len(self.plan["checks"])-1))
        self.selector.blockSignals(False)
        self._refresh_table()

    def _add_check(self):
        name, ok = QInputDialog.getText(self, "Novo CHECK", "Nome (ex.: HI, BLUE, USB, FM, AUX):")
        name = name.strip()
        if ok and name and not any(c["name"].casefold() == name.casefold() for c in self.plan["checks"]):
            self.plan["checks"].append({"name": name, "states": {}, "reference": {}, "stable_ms": 300})
            self._refresh_checks(len(self.plan["checks"])-1)

    def _rename(self):
        c = self._current()
        if c is None:
            return
        name, ok = QInputDialog.getText(self, "Renomear", "Nome:", text=c["name"])
        name = name.strip()
        if ok and name and not any(x is not c and x["name"].casefold() == name.casefold() for x in self.plan["checks"]):
            c["name"] = name
            self._refresh_checks(self.selector.currentIndex())

    def _move(self, step):
        i = self.selector.currentIndex()
        j = i+step
        checks = self.plan["checks"]
        if 0 <= i < len(checks) and 0 <= j < len(checks):
            checks[i], checks[j] = checks[j], checks[i]
            self._refresh_checks(j)

    def _delete_check(self):
        i = self.selector.currentIndex()
        if i >= 0 and QMessageBox.question(self, "Excluir", "Excluir este CHECK e suas referências?") == QMessageBox.StandardButton.Yes:
            del self.plan["checks"][i]
            self._refresh_checks(i)

    def _set_stable(self, ms):
        if not self._building and self._current():
            self._current()["stable_ms"] = ms

    def _add_mask(self, roi):
        if any(overlap(m["roi"], roi) for m in self.plan["masks"]):
            QMessageBox.warning(self, "Máscara", "As máscaras não podem se sobrepor.")
            return
        n = self.plan["next_mask"]
        self.plan["next_mask"] = n+1
        self.plan["masks"].append({"id": f"MASK_{n:03d}", "roi": list(roi), "manual": {}})
        self._refresh_table(len(self.plan["masks"])-1, select_row=True)

    def _selected_mask(self):
        i = self.table.currentRow()
        return self.plan["masks"][i] if 0 <= i < len(self.plan["masks"]) else None

    def _select_mask(self):
        m = self._selected_mask()
        self.canvas.selected = m["id"] if m else None
        self.canvas.update()

    def _delete_mask(self):
        m = self._selected_mask()
        if m is None or QMessageBox.question(self, "Excluir", "Excluir a máscara de TODOS os CHECKS e calibrações?") != QMessageBox.StandardButton.Yes:
            return
        mid = m["id"]
        self.plan["masks"].remove(m)
        for c in self.plan["checks"]:
            c["states"].pop(mid, None)
            c["reference"].pop(mid, None)
        self._refresh_table()

    def _refresh_table(self, row=-1, select_row=False):
        self._building = True
        c = self._current()
        self.stable.setEnabled(c is not None)
        self.stable.setValue(c.get("stable_ms",300) if c else 300)
        self.table.setRowCount(len(self.plan["masks"]))
        for i,m in enumerate(self.plan["masks"]):
            mid = m["id"]
            self.table.setItem(i,0,QTableWidgetItem(mid))
            combo = QComboBox()
            for label,value in (("Não definido",""),("ACESO",ON),("APAGADO",OFF)):
                combo.addItem(label,value)
            combo.setEnabled(c is not None)
            combo.setCurrentIndex(max(0,combo.findData(c["states"].get(mid,"") if c else "")))
            combo.currentIndexChanged.connect(lambda _, box=combo, mask_id=mid: self._set_state(mask_id,box.currentData()))
            self.table.setCellWidget(i,1,combo)
            self.table.setItem(i,2,QTableWidgetItem("ON/OFF OK" if bounds(self.plan,m) else "Pendente"))
        self.canvas.masks = self.plan["masks"]
        self._building = False
        if select_row and row >= 0:
            self.table.selectRow(row)
        self._select_mask()
        self._summary()

    def _set_state(self, mid, value):
        if self._building or self._current() is None:
            return
        c = self._current()
        if c["states"].get(mid) == value:
            return
        if value:
            c["states"][mid] = value
        else:
            c["states"].pop(mid,None)
        c["reference"].pop(mid,None)
        for i,m in enumerate(self.plan["masks"]):
            if m["id"] == mid:
                self.table.setItem(i,2,QTableWidgetItem("ON/OFF OK" if bounds(self.plan,m) else "Pendente"))
        self._summary()

    def _summary(self):
        errors = validate(self.plan)
        self.summary.setText("Configuração pronta para iniciar." if not errors else
                             f"Rascunho — {len(errors)} pendências. " + " | ".join(errors[:4]))

    def _refresh_image(self):
        image = self.snapshot()
        if image is None:
            QMessageBox.warning(self, "Imagem", "Sem frame recente ou geometria alterada.")
            return None
        self.canvas.image = image
        self.canvas.update()
        return image

    def _capture_check(self):
        c = self._current()
        if c is None or not self.plan["masks"] or any(c["states"].get(m["id"]) not in (ON, OFF) for m in self.plan["masks"]):
            QMessageBox.warning(self, "Referência", "Configure todos os estados deste CHECK.")
            return
        if QMessageBox.question(self, "Referência", f"Confirma que a placa está no CHECK {c['name']} e TODOS os segmentos estão corretos?") != QMessageBox.StandardButton.Yes:
            return
        image = self._refresh_image()
        if image is None:
            return
        measured = read_segments(image,self.plan["masks"])
        if not all(valid_sample(v) for v in measured.values()):
            QMessageBox.warning(self, "Referência", "Há máscaras pequenas demais ou inválidas.")
            return
        c["reference"] = measured
        self._refresh_table()

    def _capture_mask(self, state):
        m = self._selected_mask()
        if m is None:
            return
        label = "ACESO" if state == ON else "APAGADO"
        if QMessageBox.question(self, "Referência", f"Confirma que {m['id']} está fisicamente {label}?") != QMessageBox.StandardButton.Yes:
            return
        image = self._refresh_image()
        if image is None:
            return
        sample = read_segments(image,[m])[m["id"]]
        if valid_sample(sample):
            m["manual"][state] = sample
            self._refresh_table()
        else:
            QMessageBox.warning(self,"Referência","Máscara inválida.")
