"""Supervised sequential inspection; one bounded sampling timer while active."""
import time
import json
from collections import deque

from PyQt6.QtCore import QTimer, pyqtSignal
from PyQt6.QtWidgets import QApplication, QCheckBox, QGroupBox, QHBoxLayout, QLabel, QMessageBox, QPushButton, QVBoxLayout

from .checks import ON, OFF, UNKNOWN, Sequence, validate
from .segment_reader import read_observations, prepare_hybrid
from .check_debug import build_debug, show_debug
from .checks import new_plan
from .check_progress_widget import CheckProgressWidget
from .inspection_visual import build_view
from .auto_ng import REASONS
from .blink_policy import is_blinking
from .fixture_cycle import FixtureCycle, WAIT_EMPTY, READY, ACTIVE, LOCKED, PRESENT, EMPTY, PRESENCE_GRACE_SECONDS
from .fixture_reader import read_fixture


class InspectionPanel(QGroupBox):
    running_changed = pyqtSignal(bool)
    visual_changed = pyqtSignal(object, object)
    fixture_mode_changed = pyqtSignal(bool)

    def __init__(self, load_plan, snapshot, geometry_key, parent=None, debug_context=None):
        super().__init__("INSPEÇÃO DISPLAY", parent)
        self.load_plan = load_plan
        self.snapshot = snapshot
        self.geometry_key = geometry_key
        self.debug_context = debug_context or (lambda: {})
        self.last_debug = None
        self.sequence = None
        self.key = None
        self._recipe_status_key = None
        self._recipe_status_text = None
        self.available = False
        self.fixture_enabled = False
        self.fixture_required = False
        self.fixture_model = None
        self.fixture_key = None
        self.fixture_snapshot = None
        self.fixture = FixtureCycle()
        self.fixture_distances = {}
        self.reading_trace = deque(maxlen=160)
        self._trace_origin = None
        self.read_pause = ""
        self.fixture_error = ""
        self.fixture_setup_error = "Configure o suporte e salve as três referências."
        self._visual_frame = None
        self._visual_phase = None
        layout = QVBoxLayout(self)
        bar = QHBoxLayout()
        self.start_button = QPushButton("Iniciar sequência")
        self.start_button.clicked.connect(self.start)
        self.fixture_toggle = QCheckBox("Ciclo automático")
        self.fixture_toggle.toggled.connect(self._toggle_fixture)
        self.auto_ng = QCheckBox("NG automático (experimental)")
        self.auto_ng.setChecked(True)
        self.auto_ng.setToolTip("Defeito único, padrão distinto e estável por pelo menos 1,2 s. Ambiguidade exige confirmação.")
        self.confirm_button = QPushButton("Confirmar fase atual")
        self.confirm_button.clicked.connect(self.confirm)
        self.stop_button = QPushButton("Cancelar")
        self.stop_button.clicked.connect(self.cancel)
        self.live_button = QPushButton("Voltar à câmera ao vivo")
        self.live_button.clicked.connect(self.release_frame)
        self.live_button.setVisible(False)
        self.verdict = QLabel("SEM INSPEÇÃO")
        self.debug_button = QPushButton("Copiar debug")
        self.debug_button.clicked.connect(self._debug)
        for b in (self.start_button,self.fixture_toggle,self.auto_ng,self.confirm_button,self.stop_button,self.debug_button,self.live_button,self.verdict):
            bar.addWidget(b)
        bar.addStretch()
        layout.addLayout(bar)
        self.fixture_status = QLabel("Ciclo manual — configure o suporte para automatizar.")
        self.fixture_status.setWordWrap(True)
        layout.addWidget(self.fixture_status)
        self.progress = QLabel("Aguardando câmera e verificação da receita CHECKS.")
        self.progress.setWordWrap(True)
        layout.addWidget(self.progress)
        self.check_progress = CheckProgressWidget()
        layout.addWidget(self.check_progress)
        self.detail = QLabel("")
        self.detail.setWordWrap(True)
        layout.addWidget(self.detail)
        self.timer = QTimer(self)
        self.timer.setInterval(100)
        self.timer.timeout.connect(self.tick)
        self._buttons()

    @property
    def running(self):
        return self.sequence is not None and not self.sequence.terminal

    @property
    def busy(self):
        return self.running or self.fixture_enabled

    def configure_fixture(self,model,key,snapshot,enable=True,error=""):
        if self.busy:
            return
        self.fixture_model,self.fixture_key,self.fixture_snapshot = model,key,snapshot
        self.fixture_setup_error = error or ("Configure o suporte e salve as três referências." if model is None else "")
        self.fixture_required = bool(enable and self._activation_error())
        self._set_toggle(False)
        if enable and not self.fixture_required:
            self._set_toggle(True)
            self._toggle_fixture(True)
        self._fixture_status()
        self._buttons()

    def _activation_error(self):
        if self.running:
            return "Aguarde o término da inspeção manual."
        if not self.available or self.geometry_key() is None:
            return "Aguarde a câmera e o recorte estarem disponíveis."
        if self.fixture_model is None:
            return self.fixture_setup_error or "Configure o suporte."
        if self.fixture_key != self.geometry_key():
            return "O recorte mudou. Recalibre o suporte."
        if self.fixture_snapshot is None:
            return "Não há fonte de imagens do recorte."
        return ""

    def _set_toggle(self,checked):
        previous = self.fixture_toggle.blockSignals(True)
        self.fixture_toggle.setChecked(checked)
        self.fixture_toggle.blockSignals(previous)

    def _toggle_fixture(self,enabled):
        if enabled:
            error = self._activation_error()
            if error:
                self._set_toggle(False)
                self._fixture_status()
                self._buttons()
                QMessageBox.information(self,"Ciclo automático",error)
                return
            self.clear_result()
            self.fixture = FixtureCycle()
            self.fixture_error = ""
            self.fixture_enabled = True
            self.fixture_required = False
            self.timer.start()
        else:
            # Leaving automatic mode is an explicit operator action, not
            # an observed removal. Never resume automatic sampling afterward.
            if self.fixture_enabled and self.running:
                self.timer.stop()
                answer=QMessageBox.question(
                    self,"Desativar ciclo automático",
                    "Cancelar a inspeção atual e voltar ao modo manual? Nenhum resultado parcial será aproveitado.",
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                    QMessageBox.StandardButton.No)
                if answer != QMessageBox.StandardButton.Yes:
                    self._set_toggle(True)
                    if self.running:
                        self.sequence.missing()
                        self._clear_visual_frame()
                        self.render()
                    # The existing frame-gap protection still applies when
                    # the timer resumes; no evidence spans this modal pause.
                    if self.available and self.fixture_enabled:
                        self.timer.start()
                    self._fixture_status()
                    self._buttons()
                    return
            self.fixture_enabled = False
            self.fixture_required = False
            self.timer.stop()
            if self.running:
                self._trace_reading(time.monotonic(),event="manual_mode_cancel")
                self.cancel()
            self.read_pause = ""
            self._publish_visual()
        self.fixture_mode_changed.emit(self.fixture_enabled)
        self._fixture_status()
        self._buttons()

    def _fixture_status(self):
        if not self.fixture_enabled:
            error = self._activation_error()
            message = ("MODO MANUAL | Ciclo automático indisponível — " + error) if error else "MODO MANUAL | SUPORTE CONFIGURADO — marque Ciclo automático para iniciar."
            self.fixture_status.setText(message)
            self.fixture_status.setStyleSheet("font-weight:700;color:#fb923c;" if error else "font-weight:700;color:#22c55e;")
            return
        c=self.fixture
        presence={PRESENT:"PLACA PRESENTE",EMPTY:"SUPORTE VAZIO"}.get(c.presence,"PRESENÇA INCERTA")
        power=("ATIVIDADE DO DISPLAY DETECTADA" if c.activity_seen else "SEM ATIVIDADE CONFIRMADA") if c.presence != EMPTY else "SEM PLACA"
        if c.state == LOCKED:
            verdict=self.sequence.status if self.sequence and self.sequence.terminal else "INTERROMPIDO"
            action=f"{verdict} — RETIRE A PLACA | novo ciclo bloqueado"
        elif c.state == WAIT_EMPTY:
            action="RETIRE A PLACA / CONFIRME SUPORTE VAZIO"
        elif c.state == READY:
            action="AGUARDANDO NOVA PLACA"
        elif not c.can_sample():
            action="INSPEÇÃO PAUSADA — AGUARDANDO PRESENÇA ESTÁVEL"
        elif not c.activity_seen:
            action="AGUARDANDO ENERGIZAÇÃO / HI"
        else:
            action="INSPEÇÃO AUTOMÁTICA"
        self.fixture_status.setText(f"CICLO AUTOMÁTICO ATIVO | {presence} | {power} | {action}"+(" | "+self.fixture_error if self.fixture_error else ""))
        self.fixture_status.setStyleSheet("font-weight:700;color:"+("#fb923c" if c.state in (LOCKED,WAIT_EMPTY) or (c.state == ACTIVE and not c.can_sample()) else "#22c55e")+";")

    def _prepare_recipe(self):
        """Use the same validated configuration for status and actual start."""
        plan,hybrid=new_plan(),{}
        try:
            plan,images=self.load_plan()
            hybrid=prepare_hybrid(plan,images)
            errors=validate(plan,hybrid)
        except (OSError,ValueError,KeyError,TypeError) as exc:
            plan,hybrid=new_plan(),{}
            errors=[f"Não foi possível carregar a receita CHECKS: {exc}"]
        return plan,hybrid,errors

    def _remember_recipe_status(self,plan,errors):
        self._recipe_status_key=self.geometry_key()
        if errors:
            self._recipe_status_text=f"CHECKS BLOQUEADOS — {len(errors)} pendência(s): "+" | ".join(errors[:3])+" | Copiar debug"
        else:
            self._recipe_status_text=f"CHECKS CONFIGURADOS — {len(plan['masks'])} máscaras | {len(plan['checks'])} CHECKS | Pronto para iniciar."

    def _idle_recipe_status(self):
        if not self.available or self.geometry_key() is None:
            return "Aguardando câmera e geometria do recorte."
        if self._recipe_status_text is not None and self._recipe_status_key==self.geometry_key():
            return self._recipe_status_text
        return "Aguardando verificação da receita salva. Iniciar sequência valida os CHECKS."

    def refresh_recipe_status(self):
        """Called on recipe/camera configuration events, never per frame."""
        if self.running:
            return
        if self.available and self.geometry_key() is not None:
            plan,hybrid,errors=self._prepare_recipe()
            self._remember_recipe_status(plan,errors)
            if self.sequence is None:
                self.last_debug=build_debug(plan,self.debug_context(),errors=errors,hybrid=hybrid) if errors else None
        else:
            self._recipe_status_key=self._recipe_status_text=None
        if self.sequence is None:
            self.progress.setText(self._idle_recipe_status())
        self._buttons()

    def clear_result(self):
        if self.fixture_enabled and self.fixture.state == LOCKED:
            return
        if self.running:
            self.cancel()
        self.sequence = None
        self.last_debug = None
        self.reading_trace.clear()
        self._trace_origin = None
        self.read_pause = ""
        self.verdict.setText("SEM INSPEÇÃO")
        self.verdict.setStyleSheet("")
        self.progress.setText(self._idle_recipe_status())
        self.check_progress.render(None)
        self.detail.clear()
        self._clear_visual_frame()
        self._publish_visual()
        self._buttons()

    def set_available(self, available):
        self.available = bool(available)
        if not available:
            self._recipe_status_key=self._recipe_status_text=None
            if self.fixture_enabled:
                self.fixture.interrupt()
                self.fixture_error = "Câmera indisponível — bloqueio preservado"
                self.timer.stop()
            if self.running:
                self.cancel()
            if not (self.fixture_enabled and self.sequence and self.sequence.status in ("OK","NG")):
                self._clear_visual_frame()
                self._publish_visual()
        elif self.fixture_enabled:
            self.timer.start()
        self._fixture_status()
        if self.sequence is None:
            self.progress.setText(self._idle_recipe_status())
        self._buttons()

    def _clear_visual_frame(self):
        self._visual_frame = None
        self._visual_phase = None

    def _publish_visual(self):
        view = build_view(self.sequence,self._visual_phase)
        self.live_button.setVisible(bool(not self.fixture_enabled and self.sequence and self.sequence.terminal and self._visual_frame is not None))
        self.visual_changed.emit(view,self._visual_frame)

    def release_frame(self):
        if not self.fixture_enabled and self.sequence is not None and self.sequence.terminal:
            self._clear_visual_frame()
            self._publish_visual()

    def _buttons(self):
        self.start_button.setEnabled(self.available and not self.busy and not self.fixture_required)
        self.start_button.setToolTip("Ciclo automático solicitado, mas suporte indisponível: "+self._activation_error() if self.fixture_required else "Iniciar validação da receita CHECKS salva.")
        self.start_button.setText("Aguardando nova placa" if self.fixture_enabled and self.fixture.state == READY else "Sequência bloqueada" if self.fixture_required or (self.fixture_enabled and self.fixture.state in (WAIT_EMPTY,LOCKED)) else "Iniciar sequência")
        # The removal interlock governs automatic starts, not the operator's
        # ability to exit automatic mode. Manual inspections cannot switch in.
        self.fixture_toggle.setEnabled(self.fixture_enabled or not self.running)
        self.fixture_toggle.setToolTip(
            ("Desativar ciclo automático e cancelar a inspeção mediante confirmação."
             if self.running else "Desativar ciclo automático e voltar ao modo manual.")
            if self.fixture_enabled else (self._activation_error() or "Ativar ciclo automático; exige suporte vazio novamente."))
        self.auto_ng.setEnabled(not self.running)
        self.confirm_button.setEnabled(
            self.running and self.sequence.status == "AGUARDANDO"
            and not self.sequence.confirmed and bool(self.sequence.observed)
            and self._visual_phase == self.sequence.index
            and not self.sequence.blink_dark
            and (not self.fixture_enabled or self.fixture.can_sample())
            and all(v != UNKNOWN for v in self.sequence.observed.values())
        )
        self.stop_button.setEnabled(self.running)

    def start(self,automatic=False):
        fixture_start = bool(automatic and self.fixture_enabled and self.fixture.can_sample())
        if not self.available or self.running or self.fixture_required or ((self.fixture_enabled or automatic) and not fixture_start):
            return
        self.last_debug = None
        self.debug_button.setText("Copiar debug")
        plan,hybrid,errors=self._prepare_recipe()
        self._remember_recipe_status(plan,errors)
        if errors:
            self.last_debug = build_debug(plan, self.debug_context(), errors=errors, hybrid=hybrid)
            self.progress.setText(self._idle_recipe_status())
            if automatic:
                self.fixture.lock()
                self.fixture_error = "CHECKS incompletos — retire a placa; consulte Copiar debug."
                self._fixture_status()
                self._buttons()
                return
            show_debug(self, "Configuração incompleta",
                       f"{len(errors)} pendência(s). " + " | ".join(errors[:3]) + " — Copie o debug completo.",
                       self.last_debug)
            return
        self.key = self.geometry_key()
        if self.key is None:
            return
        self._clear_visual_frame()
        self.reading_trace.clear()
        self._trace_origin = None
        self.read_pause = ""
        self.sequence = Sequence(plan, hybrid, auto_ng=self.auto_ng.isChecked(), start_present=fixture_start)
        self.running_changed.emit(True)
        self.timer.start()
        self.render()

    def _debug(self):
        if self.last_debug is not None:
            debug = self.last_debug
        else:
            try:
                if self.sequence is not None:
                    plan, hybrid = self.sequence.plan, self.sequence.hybrid
                else:
                    plan, images = self.load_plan()
                    hybrid = prepare_hybrid(plan, images)
                debug = build_debug(plan, self.debug_context(), self.sequence, hybrid=hybrid)
            except (OSError, ValueError, KeyError, TypeError) as exc:
                debug = build_debug(new_plan(), self.debug_context(), errors=[type(exc).__name__])
        data=json.loads(debug)
        data["reading_trace"]=list(self.reading_trace)
        data["read_pause"]=self.read_pause
        data["fixture"]={"enabled":self.fixture_enabled,"requires_calibration":self.fixture_required,
                         "calibrated":self.fixture_model is not None,"camera_available":self.available,
                         "geometry_matches":self.fixture_key is not None and self.fixture_key == self.geometry_key(),
                         "activation_error":self._activation_error() if not self.fixture_enabled else "",
                         "state":self.fixture.state,"presence":self.fixture.presence,
                         "activity_seen":self.fixture.activity_seen,"raw_presence":self.fixture.raw_presence,
                         "distances":self.fixture_distances,"error":self.fixture_error}
        debug=json.dumps(data,ensure_ascii=False,indent=2)
        QApplication.clipboard().setText(debug)
        self.debug_button.setText("Debug copiado")

    def confirm(self):
        if not self.running or self.sequence.status != "AGUARDANDO" or self._visual_phase != self.sequence.index or self.sequence.blink_dark or (self.fixture_enabled and not self.fixture.can_sample()):
            return
        name = self.sequence.current["name"] if self.sequence.current else ""
        pattern = tuple(self.sequence.observed.get(mid, UNKNOWN) for mid in self.sequence.ids)
        if UNKNOWN in pattern:
            return
        self.timer.stop()
        try:
            answer = QMessageBox.question(self, "Confirmar fase", f"Confirma que a placa está energizada, alinhada e na fase {name}, mesmo se houver defeito?")
            if self.running:
                self.sequence.missing()
                self._clear_visual_frame()
                if answer == QMessageBox.StandardButton.Yes and self.key == self.geometry_key():
                    self.sequence.confirm_phase(pattern)
        finally:
            if self.running:
                self.timer.start()
        self.render()

    def cancel(self):
        if self.running:
            self.sequence.cancel()
            self._clear_visual_frame()
            self.finish()
        self._buttons()

    def finish(self):
        if self.fixture_enabled:
            if self.fixture.state == ACTIVE:
                self.fixture.lock()
            if self.available:
                self.timer.start()
        else:
            self.timer.stop()
        self.running_changed.emit(False)
        self._fixture_status()
        self.render()

    def _trace_reading(self,now,**entry):
        if self._trace_origin is None:
            self._trace_origin=now
        self.reading_trace.append({"elapsed_ms":round((now-self._trace_origin)*1000),**entry})

    def _restart_after_presence_gap(self,now):
        """Retain the recipe, not a partial verdict that could belong to another board."""
        if not self.running:
            return
        previous=self.sequence
        self._trace_reading(now,event="presence_recheck",previous_results=list(previous.results),
                            previous_phase=previous.index)
        self.sequence=Sequence(previous.plan,previous.hybrid,auto_ng=previous.auto_ng,start_present=True)
        self._clear_visual_frame()
        self.fixture_error="Presença recuperada — reavaliando desde "+self.sequence.current["name"]

    def tick(self):
        frame = None
        if self.fixture_enabled:
            if not self.available or self.fixture_key != self.geometry_key():
                self.fixture.interrupt()
                self.cancel()
                self.fixture_error = "Geometria/câmera indisponível — ciclo bloqueado"
                self._fixture_status()
                self._buttons()
                return
            sampled = self.fixture_snapshot()
            if sampled is None:
                if self.running:
                    self.fixture.interrupt()
                    self.cancel()
                else:
                    self.fixture.interrupt()
                self._fixture_status()
                self._buttons()
                return
            token,full,image=sampled
            if token == self.fixture.last_token:
                return
            presence,self.fixture_distances=self.fixture_model.classify(read_fixture(full))
            event=self.fixture.observe(token,time.monotonic(),presence)
            if event == "removed":
                self.clear_result()
                self.fixture_error = ""
            elif event == "start":
                self.start(automatic=True)
            elif event == "recheck":
                self._restart_after_presence_gap(time.monotonic())
            elif event in ("interrupted","presence_lost"):
                self.fixture_error = {"interrupted":"Perda de frames","presence_lost":f"Presença não recuperada em {PRESENCE_GRACE_SECONDS:g} s"}[event]
                self.cancel()
            self._fixture_status()
            self._buttons()
            if not self.running:
                return
            if not self.fixture.can_sample():
                age = max(0.,time.monotonic()-self.fixture.uncertain_since) if self.fixture.uncertain_since is not None else 0.
                self.read_pause = f"PRESENÇA NÃO CONFIRMADA — julgamento pausado ({age:.1f}/{PRESENCE_GRACE_SECONDS:g} s); não é defeito de segmento."
                self._trace_reading(time.monotonic(),event="presence_gate",phase=self.sequence.index,
                                    raw_presence=self.fixture.raw_presence,presence=self.fixture.presence,
                                    distances=dict(self.fixture_distances),pause_ms=round(age*1000))
                self.sequence.missing()
                self._clear_visual_frame()
                self.render()
                return
            frame=(token,image)
        if not self.running:
            return
        if self.key != self.geometry_key():
            self.cancel()
            return
        if frame is None:
            frame = self.snapshot()
        if frame is None:
            self.sequence.missing()
            self._clear_visual_frame()
            self.render()
            return
        token, image = frame
        if token == self.sequence.last_token:
            return
        self.read_pause = ""
        phase = -1 if self.sequence.status == "ARMAR_OFF" else self.sequence.index
        readings, spatial = read_observations(image,self.sequence.plan["masks"],self.sequence.hybrid)
        now=time.monotonic()
        self.sequence.feed(token,now,readings,spatial)
        self._trace_reading(now,event="segments",phase=phase,
                            observed=dict(self.sequence.observed),samples=dict(readings),
                            limits=dict(self.sequence.limits),
                            fixture=dict(self.fixture_distances) if self.fixture_enabled else None)
        if self.fixture_enabled and phase >= 0:
            if self.fixture_error.startswith("Presença recuperada") and self.sequence.index != 0:
                self.fixture_error = ""
            # No duplicate classifier: reuse individually calibrated ON readings.
            # This is a historical positive indication, not a voltage measurement.
            positive = any(self.sequence.observed.get(mid) == ON
                           for mid,limits in self.sequence.limits.items() if limits is not None)
            self.fixture.note_activity(positive)
            self._fixture_status()
        # Store exactly the evaluated crop and its pre-feed phase: feed can advance.
        self._visual_frame = image
        self._visual_phase = phase
        if self.sequence.terminal:
            self.finish()
        else:
            self.render()

    def render(self):
        s = self.sequence
        self.check_progress.render(s)
        self._publish_visual()
        if s is None:
            self._buttons()
            return
        if s.status in ("OK","NG"):
            color = "#22c55e" if s.status == "OK" else "#f87171"
            self.verdict.setText(s.status)
        else:
            color = "#fbbf24"
            self.verdict.setText("CANCELADO" if s.status == "CANCELADO" else "PAUSADO" if self.read_pause else "EM INSPEÇÃO")
        self.verdict.setStyleSheet(f"font-size:24px;font-weight:700;color:{color}")
        approved = s.results.count("OK")
        total = len(s.results)
        summary = f"{approved}/{total} CHECKS aprovados"
        if s.status == "AGUARDANDO":
            summary += f" | Etapa {s.index+1}/{total} — {s.current['name']}"
        elif s.status == "ARMAR_OFF":
            summary += " | Preparação: aguardando placa OFF"
        elif s.status == "NG":
            summary += f" | Reprovado na etapa {s.index+1}/{total}"
        elif s.status == "CANCELADO":
            summary += " | Sequência cancelada"
        else:
            summary += " | Sequência concluída"
        self.progress.setText(summary)
        if s.status == "ARMAR_OFF":
            detail = "Aguardando todos os segmentos APAGADOS. Posicione a placa desligada; ligue somente após o armamento."
        elif s.status == "AGUARDANDO":
            expected = s.current["states"]
            correct = sum(s.observed.get(mid) == value for mid,value in expected.items())
            unknown = sum(s.observed.get(mid,UNKNOWN) == UNKNOWN for mid in expected)
            if is_blinking(s.current) and s.blink_dark:
                detail = f"{s.current['name']} | Intervalo apagado normal — aguardando próximo pulso"
            elif s.count == 0:
                detail = self.read_pause or f"Analisando {s.current['name']} | Aguardando novas leituras"
            else:
                detail = f"Analisando {s.current['name']} | {correct}/{len(expected)} conformes | {unknown} incertos"
            if s.observed and unknown:
                uncertain_ids=[mid for mid in expected if s.observed.get(mid,UNKNOWN)==UNKNOWN]
                detail += " | Incertos: "+", ".join(uncertain_ids)
            if s.confirmed:
                detail += " | Fase confirmada; avaliando estabilidade."
            elif s.auto_ng:
                diagnostic = s.auto_diagnostic
                detail += " | " + REASONS.get(diagnostic["reason"],"Aguardando fase.")
                if diagnostic.get("blinking"):
                    detail += f" | Pulsos NG confirmados: {diagnostic['pulses']}/2"
                    if diagnostic.get("failed_ids") and diagnostic["reason"] != "off":
                        detail += " | Suspeita: "+", ".join(diagnostic["failed_ids"])
                    if diagnostic.get("dark_ms") is not None:
                        detail += (f" | OFF: {diagnostic['dark_ms']} ms, "
                                   f"{diagnostic['dark_frames']}/{diagnostic['dark_required_frames']} frames")
                    if diagnostic.get("last_reset") == "dark_window_insufficient":
                        detail += " | Intervalo OFF anterior insuficiente"
                    if diagnostic.get("unknown_ids"):
                        detail += " | Incertos: "+", ".join(diagnostic["unknown_ids"])
                    if diagnostic.get("reason") in ("candidate","weak_transition","ambiguous") and "lit_required" in diagnostic:
                        detail += f" | ON confirmados: {diagnostic['lit_conforming']}/{diagnostic['lit_required']} mínimos"
                if diagnostic["reason"] == "candidate":
                    detail += f" {diagnostic['stable_ms']}/{diagnostic['required_ms']} ms"
            else:
                detail += " | Se houver defeito, confirme a fase atual."
        elif s.status == "NG":
            words = {ON:"ACESO",OFF:"APAGADO"}
            detail = "; ".join(f"{mid}: esperado {words[e]}, observado {words[o]}" for mid,e,o in s.failed)
            detail = ("NG automático por pulsos | " if s.ng_source == "auto_blink" else "NG automático visual | " if s.ng_source == "auto_visual" else "NG confirmado | ") + detail
        elif s.status == "OK":
            detail = "Todos os CHECKS integralmente conformes."
        else:
            detail = "Inspeção interrompida. Nenhuma aprovação emitida."
        if s.hybrid:
            detail += f" | Híbrido experimental: {len(s.hybrid)} máscaras"
        self.detail.setText(detail)
        self._buttons()
