"""Copyable local diagnostics. No images, raw device IDs or file paths."""
import json
from datetime import datetime, timezone

from PyQt6.QtWidgets import QApplication, QDialog, QLabel, QPlainTextEdit, QPushButton, QHBoxLayout, QVBoxLayout

from .checks import calibration_details, validate, MIN_GAP, reference_gaps
from .hybrid import describe_models
from .blink_policy import is_blinking


def build_debug(plan, context=None, sequence=None, errors=None, hybrid=None):
    issues = validate(plan, hybrid) if errors is None else errors
    checks = plan.get("checks", [])
    masks = plan.get("masks", [])
    mask_details = []
    for mask in masks:
        try:
            mask_details.append({**calibration_details(plan, mask), "roi": mask["roi"]})
        except (KeyError, TypeError, AttributeError, ValueError):
            mask_details.append({"status": "invalid_mask_configuration"})
    details = {
        "schema": "odin-display-check-debug-v1",
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "context": context or {},
        "validation_errors": issues,
        "minimum_gap": MIN_GAP,
        "hybrid_experimental": describe_models(hybrid or {}),
        "mask_count": len(masks),
        "check_count": len(checks),
        "board_off_sample_count": len(plan.get("board_off", {})),
        "board_off_photo_saved": bool(plan.get("board_off_image")),
        "missing_saved_photo_samples": {str(i): list(ids) for i, ids in reference_gaps(plan).items()},
        "checks": [
            {"name": c.get("name"), "stable_ms": c.get("stable_ms"), "blinking": is_blinking(c),
             "states": c.get("states", {}), "reference_sample_count": len(c.get("reference", {})),
             "photo_saved": bool(c.get("reference_image")),
             "photo_captured_at": (c.get("reference_image") or {}).get("captured_at")}
            for c in checks
        ],
        "masks": mask_details,
    }
    if sequence is not None:
        details["sequence"] = {"status": sequence.status, "index": sequence.index,
                               "results": sequence.results, "observed": sequence.observed,
                               "start_mode": sequence.start_mode,
                               "failed": sequence.failed, "evidence": sequence.evidence,
                               "ng_source": sequence.ng_source, "auto_ng": sequence.auto_ng,
                               "auto_diagnostic": sequence.auto_diagnostic,
                               "blink_trace": list(sequence.blink_trace)}
    return json.dumps(details, ensure_ascii=False, indent=2)


def show_debug(parent, title, message, debug):
    dialog = QDialog(parent)
    dialog.setWindowTitle(title)
    dialog.resize(820, 560)
    layout = QVBoxLayout(dialog)
    label = QLabel(message)
    label.setWordWrap(True)
    layout.addWidget(label)
    output = QPlainTextEdit(debug)
    output.setReadOnly(True)
    layout.addWidget(output, 1)
    bar = QHBoxLayout()
    copy = QPushButton("Copiar debug")

    def copy_text():
        QApplication.clipboard().setText(debug)
        copy.setText("Debug copiado")

    copy.clicked.connect(copy_text)
    bar.addWidget(copy)
    bar.addStretch()
    close = QPushButton("Fechar")
    close.clicked.connect(dialog.accept)
    bar.addWidget(close)
    layout.addLayout(bar)
    dialog.exec()
