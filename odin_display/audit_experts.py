"""Audit the five active experts offline; never train or activate weights."""
import argparse
from hashlib import sha256
import json
from pathlib import Path

from .expert_registry import ExpertRegistry, MODEL_NAMES
from .neural_contract import DISPLAY_THRESHOLD
from .neural_dataset import scan, validate_training
from .neural_evaluation import evaluate

ROOT = Path(__file__).resolve().parents[1]


def audit_expert(dataset, check, registry, *, root=ROOT):
    spec = registry.spec(check)
    path = root / spec.output_dir / spec.model_filename
    result = {"check": check, "model": MODEL_NAMES[check],
              "architecture": spec.architecture, "model_path": str(path),
              "model_sha256": None, "dataset_audit": None, "evaluation": None,
              "action": "VERIFICAR", "technical_error": None}
    try:
        samples, _, audit = scan(dataset, skip_originals=True, spec=spec)
        result["dataset_audit"] = audit
        validate_training(audit, spec=spec)
        fingerprint = sha256(path.read_bytes()).hexdigest()
        result["model_sha256"] = fingerprint
        predictor = registry.load(check)
        if tuple(predictor.input_size) != tuple(samples[0].pixels.shape):
            raise ValueError("Dimensão do dataset incompatível com o checkpoint.")
        evaluation = evaluate(dataset, samples, predictor, spec=spec)
        if sha256(path.read_bytes()).hexdigest() != fingerprint:
            raise ValueError("Checkpoint alterado durante a auditoria; execute novamente.")
        result["evaluation"] = evaluation
        result["uncertain_count"] = sum(r["displayed"] == "INCERTO" for r in evaluation["images"])
        result["error_count"] = sum(r["displayed"] == "ERRO" for r in evaluation["images"])
        result["incorrect_count"] = len(evaluation["errors"]) - result["uncertain_count"] - result["error_count"]
        if result["error_count"]:
            result["technical_error"] = "Falha de leitura ou inferência; confira os erros por imagem."
        elif evaluation["all_four_classes_correct"]:
            result["action"] = "PRESERVAR"
        else:
            result["action"] = "RETREINAR"
    except Exception as exc:
        # One invalid specialist must not prevent diagnosis of the remaining ones.
        result["technical_error"] = str(exc)
    return result


def audit_all(dataset, *, registry=None, root=ROOT):
    registry = ExpertRegistry() if registry is None else registry
    models = [audit_expert(dataset, check, registry, root=root)
              for check in registry.available_checks]
    actions = {action: [r["check"] for r in models if r["action"] == action]
               for action in ("PRESERVAR", "RETREINAR", "VERIFICAR")}
    return {"schema": "odin-expert-audit-v1", "experimental_only": True,
            "production_approved": False, "independent_test": False,
            "evaluation": "current_dataset", "dataset": str(dataset.resolve()),
            "display_threshold": DISPLAY_THRESHOLD, "models": models, "actions": actions,
            "limitations": ["Avaliação do acervo atual, não teste independente.",
                            "Não comprova cobertura de fotografias antigas removidas do dataset.",
                            "OFF é uma hipótese visual, não confirmação elétrica.",
                            "Sem retreinamento, ativação ou homologação automática."]}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, default=Path("dataset"))
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        if args.report.suffix.lower() != ".json" or args.report.exists():
            raise ValueError("Informe um relatório JSON novo, sem sobrescrever arquivos.")
        if not args.dataset.is_dir():
            raise ValueError("Dataset inexistente: " + str(args.dataset))
        if args.report.resolve().is_relative_to(args.dataset.resolve()):
            raise ValueError("Salve o relatório fora do dataset.")
        report = audit_all(args.dataset)
        args.report.parent.mkdir(parents=True, exist_ok=True)
        with args.report.open("x", encoding="utf-8") as handle:
            json.dump(report, handle, indent=2, ensure_ascii=False, allow_nan=False)
        print("AUDITORIA DOS ESPECIALISTAS ATIVOS (limiar: 90%)")
        for row in report["models"]:
            evaluation = row["evaluation"]
            counts = (f'{evaluation["correct"]}/{evaluation["total"]} corretas'
                      if evaluation is not None else "não avaliado")
            print(f'{row["model"]}: {counts} — {row["action"]}')
            if row["technical_error"]:
                print("  ERRO: " + row["technical_error"])
            if evaluation is not None:
                for error in evaluation["errors"]:
                    print(f'  {error["file"]}: esperado {error["expected"]}, '
                          f'obtido {error["displayed"]}')
        print(f'Relatório: {args.report}')
        if report["actions"]["VERIFICAR"]:
            return 2
        return 1 if report["actions"]["RETREINAR"] else 0
    except (OSError, ValueError, RuntimeError, TypeError) as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=False))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
