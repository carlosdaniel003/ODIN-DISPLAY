"""Local, explicit configuration of mask geometry, expectations and references."""
from datetime import datetime, timezone
import json

from PyQt6.QtCore import QByteArray, QBuffer, QIODevice, Qt
from PyQt6.QtGui import QImage
from PyQt6.QtWidgets import (
    QCheckBox,
    QComboBox, QDialog, QHBoxLayout, QInputDialog, QLabel, QMessageBox,
    QPushButton, QSpinBox, QVBoxLayout, QFileDialog,
)

from .checks import ON, OFF, calibration_details, valid_sample, reference_gaps
from .blink_policy import is_blinking
from .check_diagnostics import diagnose
from .reference_store import image_key, referenced_images
from .recipe_store import from_debug, clean_empty_recipe, remove_check
from .check_debug import build_debug, show_debug
from .segment_reader import read_segments, prepare_hybrid
from .mask_canvas import MaskCanvas
from .reference_recovery import reference_source, recovery_image, recover_samples
from .mask_edit import add_mask, delete_mask, find_mask, move_mask, toggle_state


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
        note = QLabel("Clique na máscara para alternar ACESO/APAGADO. Arraste uma máscara para mover; "
                      "arraste uma área vazia para criar. Botão direito seleciona sem alterar o estado; Delete exclui. "
                      "Geometria compartilhada entre TODOS os CHECKS.")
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
        self.blinking = QCheckBox("Intermitente")
        self.blinking.setToolTip("Display pisca: valida NG em dois pulsos separados por OFF.")
        self.blinking.toggled.connect(self._set_blinking)
        top.addWidget(self.blinking)
        layout.addLayout(top)
        self.reference_label = QLabel()
        self.reference_label.setWordWrap(True)
        layout.addWidget(self.reference_label)
        self.canvas = MaskCanvas(image)
        self.canvas.added.connect(self._add_mask)
        self.canvas.toggled.connect(self._toggle_mask)
        self.canvas.selection_changed.connect(self._select_mask)
        self.canvas.moved.connect(self._move_mask)
        self.canvas.delete_requested.connect(self._delete_mask)
        layout.addWidget(self.canvas,1)
        status_row = QHBoxLayout()
        for text,color in (("ACESO","#22c55e"),("APAGADO","#ef4444"),("NÃO DEFINIDO","#fbbf24")):
            label = QLabel(text)
            label.setStyleSheet(f"color:{color};font-weight:700")
            status_row.addWidget(label)
        warning_legend = QLabel("! PENDÊNCIA | ? REVISAR")
        warning_legend.setStyleSheet("color:#fb923c;font-weight:700")
        status_row.addWidget(warning_legend)
        status_row.addStretch()
        self.counts = QLabel()
        status_row.addWidget(self.counts)
        layout.addLayout(status_row)
        self.selected_label = QLabel("Nenhuma máscara selecionada.")
        self.selected_label.setWordWrap(True)
        layout.addWidget(self.selected_label)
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
        self.recover_samples_button = QPushButton("Recuperar amostras das fotos salvas")
        self.recover_samples_button.clicked.connect(self._recover_saved_samples)
        layout.addWidget(self.recover_samples_button)
        self.summary = QLabel()
        self.summary.setWordWrap(True)
        layout.addWidget(self.summary)
        pending = QHBoxLayout()
        self.issues = QComboBox()
        self.issues.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.issues.setMinimumContentsLength(30)
        pending.addWidget(self.issues,1)
        self.locate_button = QPushButton("Localizar pendência")
        self.locate_button.clicked.connect(self._locate_issue)
        pending.addWidget(self.locate_button)
        layout.addLayout(pending)
        self.issue_action = QLabel()
        self.issue_action.setWordWrap(True)
        layout.addWidget(self.issue_action)
        self.issues.currentIndexChanged.connect(self._show_issue)
        bottom = QHBoxLayout()
        recover = QPushButton("Recuperar receita pelo debug")
        recover.clicked.connect(self._import_debug)
        bottom.addWidget(recover)
        bottom.addStretch()
        cancel = QPushButton("Cancelar")
        cancel.clicked.connect(self.reject)
        save = QPushButton("Salvar configuração")
        save.clicked.connect(self._save_configuration)
        bottom.addWidget(cancel)
        bottom.addWidget(save)
        layout.addLayout(bottom)
        self._refresh_checks(0)

    def _review_saved_photo(self, name, image, states, missing):
        dialog = QDialog(self)
        dialog.setWindowTitle("Conferir referência salva — " + name)
        dialog.resize(1040, 560)
        layout = QVBoxLayout(dialog)
        note = QLabel(f"{name}: {len(missing)} amostra(s) a recuperar: " + ", ".join(missing)
            + "\nConfira nesta FOTO SALVA se TODAS as máscaras estão nos segmentos corretos "
              "e os estados esperados correspondem à placa boa fotografada. "
              "Verde = ACESO; vermelho = APAGADO; tracejado = amostra pendente. "
              "Não é necessário colocar outra placa ou mudar o modo do display.")
        note.setWordWrap(True)
        layout.addWidget(note)
        canvas = MaskCanvas(image, dialog)
        canvas.masks = self.plan["masks"]
        canvas.states = states
        canvas.pending = set(missing)
        canvas.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        canvas.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        layout.addWidget(canvas, 1)
        buttons = QHBoxLayout()
        skip = QPushButton("Não corresponde / pular")
        skip.clicked.connect(dialog.reject)
        confirm = QPushButton("Confirmar foto e recuperar amostras")
        confirm.clicked.connect(dialog.accept)
        skip.setDefault(True)
        confirm.setAutoDefault(False)
        buttons.addWidget(skip)
        buttons.addWidget(confirm)
        layout.addLayout(buttons)
        return dialog.exec() == QDialog.DialogCode.Accepted

    def _recover_saved_samples(self):
        gaps = reference_gaps(self.plan)
        if not gaps:
            return
        recovered = 0
        problems = []
        for index, missing in gaps.items():
            try:
                name, _, states, _ = reference_source(self.plan, index)
                image = recovery_image(self.plan, self.images, index, self.fallback_image.size())
                if self._review_saved_photo(name, image, states, missing):
                    recovered += len(recover_samples(self.plan, self.images, index,
                        self.fallback_image.size(), confirmed=True))
            except (ValueError, KeyError, TypeError) as exc:
                problems.append(str(exc))
        self._refresh_masks()
        self._show_reference()
        remaining = sum(len(ids) for ids in reference_gaps(self.plan).values())
        text = f"{recovered} amostra(s) recuperada(s) das fotografias existentes. "
        text += f"{remaining} pendente(s). Salve a configuração para persistir a recuperação."
        if problems:
            text += "\n" + "\n".join(problems)
        QMessageBox.information(self, "Recuperação das referências", text)

    def _save_configuration(self):
        if reference_gaps(self.plan):
            answer = QMessageBox.question(
                self, "Amostras pendentes",
                "Existem fotos salvas com amostras ausentes. Recuperar agora sem novas capturas? "
                "Se optar por não recuperar, o rascunho será salvo, mas a inspeção ficará bloqueada.")
            if answer == QMessageBox.StandardButton.Yes:
                self._recover_saved_samples()
        self.accept()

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
        self.canvas.cancel_gesture()
        self._refresh_masks()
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
        self.canvas.cancel_gesture()
        self._refresh_checks(i)

    def _set_blinking(self, enabled):
        if not self._building and self._current():
            self._current()["blinking"] = bool(enabled)

    def _set_stable(self, ms):
        if not self._building and self._current():
            self._current()["stable_ms"] = ms

    def _add_mask(self, roi):
        if self._current() is None:
            return
        try:
            mid = add_mask(self.plan,roi)
        except ValueError as exc:
            QMessageBox.warning(self,"Máscara",str(exc))
            return
        self.canvas.selected = mid
        self._refresh_masks()

    def _selected_mask(self):
        return find_mask(self.plan,self.canvas.selected)

    def _select_mask(self, mid):
        self.canvas.selected = mid
        self._update_selected()

    def _toggle_mask(self, mid):
        if self._current() is None:
            return
        toggle_state(self.plan,self.selector.currentIndex(),mid)
        self.canvas.selected = mid
        self._refresh_masks()

    def _move_mask(self, mid, roi):
        if self._current() is None:
            return
        try:
            changed = move_mask(self.plan,mid,roi)
        except ValueError as exc:
            QMessageBox.warning(self,"Mover máscara",str(exc))
            self.canvas.update()
            return
        if changed:
            self.canvas.selected = mid
            self._refresh_masks()

    def _delete_mask(self):
        m = self._selected_mask()
        if m is None or QMessageBox.question(self,"Excluir máscara",
                f"Excluir {m['id']} de TODOS os CHECKS e calibrações?") != QMessageBox.StandardButton.Yes:
            return
        delete_mask(self.plan,m["id"])
        self.canvas.selected = None
        self._refresh_masks()

    def _refresh_masks(self):
        self._building = True
        self.recover_samples_button.setEnabled(bool(reference_gaps(self.plan)))
        self._hybrid = prepare_hybrid(self.plan,self.images)
        self._diagnostics = diagnose(self.plan,self._hybrid)
        c = self._current()
        self.capture_button.setEnabled(c is not None)
        self.capture_button.setText(f"Capturar referência {c['name']}" if c else "Capturar referência CHECK")
        self.stable.setEnabled(c is not None)
        self.stable.setValue(c.get("stable_ms",300) if c else 300)
        self.blinking.setEnabled(c is not None)
        self.blinking.setChecked(is_blinking(c) if c else False)
        self.canvas.masks = self.plan["masks"]
        self.canvas.states = c["states"] if c else {}
        index = self.selector.currentIndex()
        self.canvas.pending = {mid for issue in self._diagnostics.for_check(index) for mid in issue.masks}
        self.canvas.review = {mid for issue in self._diagnostics.warnings_for_check(index) for mid in issue.masks}
        if self._selected_mask() is None:
            self.canvas.selected = None
        self.canvas.setEnabled(c is not None)
        self.canvas.update()
        self._building = False
        self._update_selected()
        self._refresh_diagnostics()
        self._update_reference_label()

    def _update_selected(self):
        states = self.canvas.states
        masks = self.plan["masks"]
        on = sum(states.get(m["id"]) == ON for m in masks)
        off = sum(states.get(m["id"]) == OFF for m in masks)
        self.counts.setText(f"{len(masks)} máscaras | {on} acesas | {off} apagadas | {len(masks)-on-off} pendentes")
        m = self._selected_mask()
        if m is None:
            self.selected_label.setText("Nenhuma máscara selecionada. Botão direito seleciona sem alternar.")
            return
        state = {ON:"ACESO",OFF:"APAGADO"}.get(states.get(m["id"]),"NÃO DEFINIDO")
        issues = self._diagnostics.for_mask(self.selector.currentIndex(),m["id"])
        text = f"{m['id']} | {state} | Calibração: {self._calibration_label(m)}"
        if issues:
            text += " | PENDÊNCIA: " + " / ".join(x.message for x in issues)
        self.selected_label.setText(text)

    def _calibration_label(self, mask):
        model = self._hybrid.get(mask["id"])
        if model is None:
            return calibration_details(self.plan,mask)["label"]
        if not all(t["safe"] for t in model["templates"].values()):
            return "Híbrido — referência ambígua"
        return "Híbrido experimental"

    def _refresh_diagnostics(self):
        report = self._diagnostics
        self.selector.blockSignals(True)
        for i,c in enumerate(self.plan["checks"]):
            blocked = bool(report.for_check(i))
            review = bool(report.warnings_for_check(i))
            suffix = "PENDENTE" if blocked else "REVISAR" if review else "CONFIGURADO"
            self.selector.setItemText(i,f"{i+1:02d} — {c['name']} | {suffix}")
        self.selector.blockSignals(False)
        self.issues.blockSignals(True)
        self.issues.clear()
        for issue in report.blocking:
            self.issues.addItem("PENDÊNCIA — "+issue.message,issue)
        for issue in report.warnings:
            self.issues.addItem("REVISAR — "+issue.message,issue)
        self.issues.blockSignals(False)
        has_issues = self.issues.count() > 0
        self.issues.setEnabled(has_issues)
        self.locate_button.setEnabled(has_issues)
        if not self.plan["checks"]:
            text = "Nenhum CHECK cadastrado. Adicione o primeiro CHECK."
            color = "#fbbf24"
        elif report.blocking:
            text = f"SEQUÊNCIA BLOQUEADA — {len(report.blocking)} pendência(s). Máscaras com ! precisam de atenção."
            color = "#fb923c"
        elif report.warnings:
            text = f"Sem bloqueios de início | {len(report.warnings)} aviso(s) de referência a revisar."
            color = "#fbbf24"
        else:
            text = "CONFIGURAÇÃO PRONTA PARA TESTE — nenhuma pendência de início."
            color = "#22c55e"
        self.summary.setText(text)
        self.summary.setStyleSheet(f"color:{color};font-weight:700")
        self._show_issue()

    def _show_issue(self,*_):
        issue = self.issues.currentData()
        self.issue_action.setText((issue.message+" "+issue.action) if issue else "")

    def _locate_issue(self):
        issue = self.issues.currentData()
        if issue is None:
            return
        index = self.selector.currentIndex()
        if issue.checks and index not in issue.checks:
            self.selector.setCurrentIndex(issue.checks[0])
            for i in range(self.issues.count()):
                if self.issues.itemData(i) == issue:
                    self.issues.setCurrentIndex(i)
                    break
        if issue.masks:
            self.canvas.selected = issue.masks[0]
            self._update_selected()
            self.canvas.update()
            self.canvas.setFocus(Qt.FocusReason.OtherFocusReason)

    def _set_image(self, image, mode):
        self.canvas.cancel_gesture()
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
        self._refresh_masks()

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
            self._refresh_masks()
            self._show_reference()
        else:
            QMessageBox.warning(self,"Referência","Máscara inválida.")

    def _debug(self):
        show_debug(self, "Diagnóstico da calibração",
                   "Confira os valores ON/OFF e copie o relatório para suporte.",
                   build_debug(self.plan, self.debug_context, hybrid=prepare_hybrid(self.plan,self.images)))
