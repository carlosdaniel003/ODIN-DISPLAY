"""Local, explicit configuration of mask geometry, expectations and references."""
from datetime import datetime, timezone
import json

from PyQt6.QtCore import QByteArray, QBuffer, QIODevice, QPointF, QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QImage, QPainter, QPen
from PyQt6.QtWidgets import (
    QComboBox, QDialog, QHBoxLayout, QInputDialog, QLabel, QMessageBox,
    QPushButton, QSpinBox, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
    QHeaderView, QAbstractItemView, QFileDialog,
)

from .checks import ON, OFF, calibration_details, overlap, validate, valid_sample
from .reference_store import image_key, referenced_images
from .recipe_store import from_debug, clean_empty_recipe, remove_check
from .check_debug import build_debug, show_debug
from .segment_reader import read_segments, prepare_hybrid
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
    def __init__(self, plan, snapshot, image, parent=None, images=None, debug_context=None, geometry_changed=False):
        super().__init__(parent)
        self.setWindowTitle("Configurar CHECKS e segmentos")
        self.resize(1140, 720)
        self.plan = clean_empty_recipe(plan)
        self.snapshot = snapshot
        self.images = {key:data for key,data in (images or {}).items() if key in referenced_images(self.plan)}
        self.debug_context = debug_context or {}
        self.fallback_image = image
        self._building = False
        self.imported_recipe = False
        layout = QVBoxLayout(self)
        note = QLabel("Crie um CHECK antes de desenhar máscaras dentro do núcleo de CADA segmento. "
                      "Use uma placa correta e imóvel para calibrar. As máscaras são comuns a todos os CHECKS.")
        note.setWordWrap(True)
        layout.addWidget(note)
        if geometry_changed:
            warning = QLabel("RECEITA PRESERVADA — geometria diferente. Confira o alinhamento das máscaras antes de capturar referências.")
            warning.setWordWrap(True)
            warning.setStyleSheet("color:#fbbf24;font-weight:700")
            layout.addWidget(warning)
        top = QHBoxLayout()
        self.selector = QComboBox()
        self.selector.currentIndexChanged.connect(self._switch_check)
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
        self.reference_label = QLabel()
        self.reference_label.setWordWrap(True)
        layout.addWidget(self.reference_label)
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
        for label, fn in (("Ver imagem ao vivo", self._refresh_image),
                          ("Ver referência salva", self._show_reference),
                          ("Excluir máscara", self._delete_mask)):
            b = QPushButton(label)
            b.clicked.connect(fn)
            actions.addWidget(b)
        self.capture_button = QPushButton("Capturar referência CHECK")
        self.capture_button.clicked.connect(self._capture_check)
        actions.addWidget(self.capture_button)
        layout.addLayout(actions)
        calibration = QHBoxLayout()
        for label, fn in (("Capturar placa OFF", self._capture_board_off),
                          ("Ver referência OFF", self._show_board_off),
                          ("Calibrar máscara ACESA", lambda: self._capture_mask(ON)),
                          ("Calibrar máscara APAGADA", lambda: self._capture_mask(OFF)),
                          ("Copiar debug / verificar calibração", self._debug)):
            b = QPushButton(label)
            b.clicked.connect(fn)
            calibration.addWidget(b)
        layout.addLayout(calibration)
        self.summary = QLabel()
        self.summary.setWordWrap(True)
        layout.addWidget(self.summary)
        bottom = QHBoxLayout()
        recover = QPushButton("Recuperar receita pelo debug")
        recover.clicked.connect(self._import_debug)
        bottom.addWidget(recover)
        bottom.addStretch()
        cancel = QPushButton("Cancelar")
        cancel.clicked.connect(self.reject)
        save = QPushButton("Salvar configuração")
        save.clicked.connect(self.accept)
        bottom.addWidget(cancel)
        bottom.addWidget(save)
        layout.addLayout(bottom)
        self._refresh_checks(0)

    def _import_debug(self):
        path,_ = QFileDialog.getOpenFileName(self,"Recuperar receita por debug","","Debug CHECKS (*.json *.txt);;Todos os arquivos (*)")
        if not path:
            return
        try:
            with open(path,encoding="utf-8-sig") as source:
                plan = from_debug(json.load(source))
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
            QMessageBox.warning(self,"Recuperar receita",f"Arquivo inválido: {exc}")
            return
        if QMessageBox.question(self,"Recuperar receita",
                f"Recuperar {len(plan['masks'])} máscaras e {len(plan['checks'])} CHECKS deste debug? "
                "A configuração atual será substituída no editor. Ao salvar, o arquivo anterior terá backup. "
                "Confira o alinhamento e recapture as fotos; o debug não inclui fotografias.") != QMessageBox.StandardButton.Yes:
            return
        self.plan = plan
        self.images = {}
        self.imported_recipe = True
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
        self._switch_check()

    def _switch_check(self, *_):
        self._refresh_table()
        self._show_reference()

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
        if i < 0:
            return
        last = len(self.plan["checks"]) == 1
        message = ("Excluir o último CHECK? Todas as máscaras, estados e referências da receita serão limpos. "
                   "Ao salvar, a receita anterior ficará somente no backup."
                   if last else "Excluir este CHECK e suas referências? As máscaras dos demais CHECKS serão mantidas.")
        if QMessageBox.question(self, "Excluir CHECK", message) != QMessageBox.StandardButton.Yes:
            return
        self.plan = remove_check(self.plan, i)
        keys = referenced_images(self.plan)
        self.images = {key:data for key,data in self.images.items() if key in keys}
        self.canvas.start = self.canvas.end = None
        self._refresh_checks(i)

    def _set_stable(self, ms):
        if not self._building and self._current():
            self._current()["stable_ms"] = ms

    def _add_mask(self, roi):
        if self._current() is None:
            return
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
        self.plan.get("board_off", {}).pop(mid, None)
        for c in self.plan["checks"]:
            c["states"].pop(mid, None)
            c["reference"].pop(mid, None)
        self._refresh_table()

    def _refresh_table(self, row=-1, select_row=False):
        self._building = True
        self._hybrid = prepare_hybrid(self.plan,self.images)
        c = self._current()
        self.capture_button.setEnabled(c is not None)
        self.capture_button.setText(f"Capturar referência {c['name']}" if c else "Capturar referência CHECK")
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
            self.table.setItem(i,2,QTableWidgetItem(self._calibration_label(m)))
        self.canvas.masks = self.plan["masks"]
        self.canvas.setEnabled(c is not None)
        self._building = False
        if select_row and row >= 0:
            self.table.selectRow(row)
        self._select_mask()
        self._summary()
        self._update_reference_label()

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
        self._hybrid = prepare_hybrid(self.plan,self.images)
        for i,m in enumerate(self.plan["masks"]):
            self.table.setItem(i,2,QTableWidgetItem(self._calibration_label(m)))
        self._summary()
        self._update_reference_label()

    def _calibration_label(self, mask):
        model = self._hybrid.get(mask["id"])
        if model is None:
            return calibration_details(self.plan,mask)["label"]
        if not all(t["safe"] for t in model["templates"].values()):
            return "Híbrido — referência ambígua"
        return "Híbrido experimental"

    def _summary(self):
        if not self.plan["checks"]:
            self.summary.setText("Nenhum CHECK cadastrado. Adicione o primeiro CHECK para criar novas máscaras.")
            return
        errors = validate(self.plan,self._hybrid)
        self.summary.setText(("Configuração pronta para teste supervisionado." if self._hybrid else "Configuração pronta para iniciar.") if not errors else
                             f"Rascunho — {len(errors)} pendências. " + " | ".join(errors[:4]))

    def _set_image(self, image, mode):
        self.canvas.image = image
        self._image_mode = mode
        self.canvas.update()
        self._update_reference_label()

    def _update_reference_label(self):
        c = self._current()
        mode = getattr(self, "_image_mode", "preview")
        if mode == "board_off":
            meta = self.plan.get("board_off_image") or {}
            text = f"REFERÊNCIA PLACA OFF | {meta.get('captured_at', '')} | {len(self.plan.get('board_off', {}))}/{len(self.plan['masks'])} amostras"
        elif mode == "saved" and c is not None:
            meta = c.get("reference_image") or {}
            text = f"REFERÊNCIA {c['name']} | {meta.get('captured_at', '')} | {len(c.get('reference', {}))}/{len(self.plan['masks'])} amostras válidas"
        else:
            name = c["name"] if c else "CHECK"
            text = f"PRÉVIA NÃO SALVA | {name}"
            if c and c.get("reference") and not c.get("reference_image"):
                text += " | calibração antiga sem foto: recapture para visualizar."
            elif c and not c.get("reference_image"):
                text += " | nenhuma foto de referência salva."
        self.reference_label.setText(text)

    def _decode(self, meta):
        data = self.images.get((meta or {}).get("sha256"))
        if data:
            image = QImage.fromData(data, "PNG")
            if not image.isNull():
                return image
        return None

    def _show_reference(self):
        c = self._current()
        image = self._decode(c.get("reference_image")) if c else None
        if image is not None:
            self._set_image(image, "saved")
        else:
            self._set_image(self.fallback_image, "preview")

    def _show_board_off(self):
        image = self._decode(self.plan.get("board_off_image"))
        if image is None:
            QMessageBox.warning(self, "Placa OFF", "Nenhuma foto OFF salva.")
            return
        self._set_image(image, "board_off")

    def _refresh_image(self):
        image = self.snapshot()
        if image is None:
            QMessageBox.warning(self, "Imagem", "Sem frame recente ou geometria alterada.")
            return None
        # This is a frozen preview, not a new calibration.
        self._set_image(image.copy(), "preview")
        return self.canvas.image

    def _encode_reference(self, image, captured_at):
        data = QByteArray()
        buffer = QBuffer(data)
        if not buffer.open(QIODevice.OpenModeFlag.WriteOnly):
            raise ValueError("Não foi possível preparar a imagem.")
        try:
            if not image.save(buffer, "PNG"):
                raise ValueError("Falha ao codificar referência PNG.")
        finally:
            buffer.close()
        raw = bytes(data)
        key = image_key(raw)
        self.images[key] = raw
        return {"sha256": key, "captured_at": captured_at}

    def _capture_all(self, mode):
        if not self.plan["masks"]:
            QMessageBox.warning(self, "Referência", "Cadastre as máscaras primeiro.")
            return
        c = self._current() if mode == "check" else None
        if mode == "check" and (c is None or any(c["states"].get(m["id"]) not in (ON, OFF) for m in self.plan["masks"])):
            QMessageBox.warning(self, "Referência", "Configure todos os estados deste CHECK.")
            return
        # Freeze before confirmation: the photo on screen and the measurements
        # are from the same capture, even when the physical phase changes.
        image = self._refresh_image()
        if image is None:
            return
        captured_at = datetime.now(timezone.utc).isoformat()
        name = c["name"] if c else "PLACA OFF"
        question = (f"A foto congelada mostra {name} e TODOS os segmentos estão corretos?"
                    if c else "A foto congelada mostra a placa posicionada com TODOS os segmentos realmente APAGADOS?")
        if QMessageBox.question(self, "Confirmar referência", question) != QMessageBox.StandardButton.Yes:
            self._show_reference()
            return
        measured = read_segments(image, self.plan["masks"])
        invalid = [mid for mid, sample in measured.items() if not valid_sample(sample)]
        if invalid:
            QMessageBox.warning(self, "Referência", "Máscaras inválidas ou pequenas: " + ", ".join(invalid))
            return
        try:
            meta = self._encode_reference(image, captured_at)
        except ValueError as exc:
            QMessageBox.warning(self, "Referência", str(exc))
            return
        if c is not None:
            c["reference"] = measured
            c["reference_image"] = meta
            self._set_image(image, "saved")
        else:
            self.plan["board_off"] = measured
            self.plan["board_off_image"] = meta
            self._set_image(image, "board_off")
        self._refresh_table()

    def _capture_check(self):
        self._capture_all("check")

    def _capture_board_off(self):
        self._capture_all("off")

    def _capture_mask(self, state):
        m = self._selected_mask()
        if m is None:
            return
        image = self._refresh_image()
        if image is None:
            return
        label = "ACESO" if state == ON else "APAGADO"
        if QMessageBox.question(self, "Referência", f"Na foto congelada, {m['id']} está fisicamente {label}?") != QMessageBox.StandardButton.Yes:
            self._show_reference()
            return
        sample = read_segments(image,[m])[m["id"]]
        if valid_sample(sample):
            m["manual"][state] = sample
            self._refresh_table()
            self._show_reference()
        else:
            QMessageBox.warning(self,"Referência","Máscara inválida.")

    def _debug(self):
        show_debug(self, "Diagnóstico da calibração",
                   "Confira os valores ON/OFF e copie o relatório para suporte.",
                   build_debug(self.plan, self.debug_context, hybrid=prepare_hybrid(self.plan,self.images)))
