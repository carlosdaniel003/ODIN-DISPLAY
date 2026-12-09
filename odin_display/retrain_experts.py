"""Retrain only experts flagged by a current audit; never activate candidates."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re

from .audit_experts import ROOT
from .expert_registry import ExpertRegistry, MODEL_NAMES
from .neural_contract import DISPLAY_THRESHOLD
from .neural_dataset import scan, validate_training
from .neural_evaluation import evaluate
from .neural_training import train


def fingerprint(path):
    return sha256(path.read_bytes()).hexdigest()


def sample_index(samples, spec):
    return {s.path: (s.digest, spec.classes[s.label]) for s in samples}


def audited_index(rows):
    index = {}
    for row in rows:
        path = row["file"]
        if path in index:
            raise ValueError("Imagem repetida no relatório de auditoria.")
        index[path] = (row["pixel_sha256"], row["expected"])
    return index


def checked_samples(dataset, spec, expected):
    samples, unique, audit = scan(dataset, skip_originals=True, spec=spec)
    validate_training(audit, spec=spec)
    if sample_index(samples, spec) != expected:
        raise ValueError("Dataset mudou desde a auditoria. Execute nova auditoria.")
    return samples, unique, audit


def next_output(root, spec):
    active = root / spec.output_dir
    match = re.fullmatch(r"(.+)_v([0-9]+)", active.name)
    if match is None:
        raise ValueError("Diretório ativo sem versão: " + str(active))
    prefix, version = match[1], int(match[2])
    for path in active.parent.iterdir():
        candidate = re.fullmatch(re.escape(prefix) + r"_v([0-9]+)", path.name)
        if candidate:
            version = max(version, int(candidate[1]))
    return active.parent / f"{prefix}_v{version+1}"


def preflight(report, dataset, registry, *, root=ROOT):
    """Validate every active model and exact labelled pixel snapshot before any training."""
    if (report["schema"] != "odin-expert-audit-v1"
            or report["evaluation"] != "current_dataset"
            or report["display_threshold"] != DISPLAY_THRESHOLD
            or Path(report["dataset"]).resolve() != dataset.resolve()):
        raise ValueError("Auditoria incompatível com dataset/limiar atual.")
    checks = tuple(registry.available_checks)
    rows = report["models"]
    if tuple(r["check"] for r in rows) != checks:
        raise ValueError("Auditoria não contém todos os especialistas ativos em ordem.")
    plan = []
    for row in rows:
        check = row["check"]
        spec = registry.spec(check)
        active = root / spec.output_dir / spec.model_filename
        if (row["model"] != MODEL_NAMES[check] or row["architecture"] != spec.architecture
                or Path(row["model_path"]).resolve() != active.resolve()
                or fingerprint(active) != row["model_sha256"]):
            raise ValueError(f"{check}: modelo ativo mudou. Execute nova auditoria.")
        if row["action"] == "VERIFICAR" or row["technical_error"]:
            raise ValueError(f"{check}: resolva o problema técnico e faça nova auditoria.")
        images = row["evaluation"]["images"]
        expected = audited_index(images)
        checked_samples(dataset, spec, expected)
        if any(r["displayed"] not in (*spec.classes, "INCERTO") for r in images):
            raise ValueError(f"{check}: avaliação inválida ou erro técnico.")
        action = "PRESERVAR" if all(r["expected"] == r["displayed"] for r in images) else "RETREINAR"
        if row["action"] != action:
            raise ValueError(f"{check}: recomendação inconsistente no relatório.")
        output = next_output(root, spec) if action == "RETREINAR" else None
        if output is not None and (output.exists() or output.is_symlink()
                or output.resolve().is_relative_to(dataset.resolve())):
            raise ValueError("Diretório candidato inválido: " + str(output))
        plan.append((row, spec, active, expected, output))
    for action in ("PRESERVAR", "RETREINAR", "VERIFICAR"):
        if report["actions"][action] != [r["check"] for r in rows if r["action"] == action]:
            raise ValueError("Resumo de ações incompatível com a auditoria.")
    return plan


def validate_candidate(dataset, samples, path, spec):
    from .neural_inference import ExpertPredictor
    return evaluate(dataset, samples, ExpertPredictor(path, spec=spec), spec=spec)


def run_batch(report, dataset, *, epochs=100, seed=42, batch_size=8,
              registry=None, root=ROOT):
    if epochs < 1 or batch_size < 1:
        raise ValueError("Epochs e batch-size devem ser positivos.")
    registry = ExpertRegistry() if registry is None else registry
    plan = preflight(report, dataset, registry, root=root)
    results = []
    for row, spec, active, expected, output in plan:
        result = {"check": row["check"], "active_model": row["model"],
                  "active_sha256": row["model_sha256"], "status": "PRESERVADO",
                  "candidate_model": None, "candidate_path": None,
                  "candidate_sha256": None, "training_report": None,
                  "evaluation": None, "error": None}
        results.append(result)
        if output is None:
            continue
        path = output / spec.model_filename
        result.update(status="ERRO", candidate_model=output.name.upper().replace("_", " "),
                      candidate_path=str(path))
        try:
            print(f"\nTREINANDO {result['candidate_model']}", flush=True)
            samples, unique, audit = checked_samples(dataset, spec, expected)
            if fingerprint(active) != row["model_sha256"]:
                raise ValueError("Peso ativo alterado durante o lote.")
            trained = train(samples, unique, audit, output, epochs, seed, batch_size, spec=spec)
            result["training_report"] = str(output / "report.json")
            result["epochs_run"] = trained["epochs_run"]
            result["best_epoch"] = trained["best_epoch"]
            result["candidate_sha256"] = fingerprint(path)
            samples, _, _ = checked_samples(dataset, spec, expected)
            evaluation = validate_candidate(dataset, samples, path, spec)
            result["evaluation"] = evaluation
            if fingerprint(path) != result["candidate_sha256"]:
                raise ValueError("Peso candidato alterado durante a validação.")
            if any(r["displayed"] == "ERRO" for r in evaluation["images"]):
                raise ValueError("Falha técnica na inferência do candidato.")
            result["status"] = ("CANDIDATO_VALIDADO" if
                trained["all_folders_display_100_percent"] and
                evaluation["all_four_classes_correct"] else "META_NAO_ATINGIDA")
        except Exception as exc:
            result["error"] = str(exc)
    # Detect external dataset or active-weight changes even for preserved experts.
    final_errors = []
    for row, spec, active, expected, _ in plan:
        try:
            checked_samples(dataset, spec, expected)
            if fingerprint(active) != row["model_sha256"]:
                raise ValueError("Peso ativo alterado durante o lote.")
        except Exception as exc:
            final_errors.append(f"{row['check']}: {exc}")
    return {"schema": "odin-expert-retraining-v1", "experimental_only": True,
            "production_approved": False, "independent_test": False,
            "activated": False, "dataset": str(dataset.resolve()),
            "display_threshold": DISPLAY_THRESHOLD, "epochs": epochs, "seed": seed,
            "batch_size": batch_size, "models": results, "final_errors": final_errors,
            "limitations": ["Validação no acervo de treino, não teste independente.",
                            "Nenhum peso ativo substituído. Ativação exige autorização.",
                            "Não comprova cobertura de imagens removidas antes da auditoria."]}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--audit", type=Path, required=True)
    parser.add_argument("--dataset", type=Path, default=Path("dataset"))
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--epochs", type=int, default=100)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--batch-size", type=int, default=8)
    args = parser.parse_args(argv)
    try:
        if (args.report.suffix.lower() != ".json" or args.report.exists()
                or args.report.is_symlink()
                or args.report.resolve().is_relative_to(args.dataset.resolve())):
            raise ValueError("Informe relatório JSON novo fora do dataset.")
        # Restrict batch summary to its own folder, never a checkpoint directory.
        if not args.report.resolve().is_relative_to((ROOT / "reports" / "retreinamento").resolve()):
            raise ValueError("Salve o resumo em reports/retreinamento.")
        source = args.audit.read_bytes()
        report = run_batch(json.loads(source), args.dataset, epochs=args.epochs,
                           seed=args.seed, batch_size=args.batch_size)
        report["audit_sha256"] = sha256(source).hexdigest()
        args.report.parent.mkdir(parents=True, exist_ok=True)
        with args.report.open("x", encoding="utf-8") as handle:
            json.dump(report, handle, indent=2, ensure_ascii=False, allow_nan=False)
        print("\nRESULTADO DO LOTE (SEM ATIVAÇÃO)")
        for row in report["models"]:
            evaluation = row["evaluation"]
            counts = "" if evaluation is None else f' — {evaluation["correct"]}/{evaluation["total"]}'
            print(f'{row["active_model"]} -> {row["candidate_model"] or row["active_model"]}: '
                  f'{row["status"]}{counts}')
            if row["error"]:
                print("  ERRO: " + row["error"])
        for error in report["final_errors"]:
            print("  ERRO: " + error)
        print(f"Relatório: {args.report}")
        if report["final_errors"] or any(r["status"] == "ERRO" for r in report["models"]):
            return 2
        return int(any(r["status"] == "META_NAO_ATINGIDA" for r in report["models"]))
    except (OSError, ValueError, KeyError, TypeError, RuntimeError, ImportError) as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=False))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
