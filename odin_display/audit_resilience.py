"""Offline stress test of active experts on synthetic defect candidates."""
import argparse
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path

from .expert_registry import ExpertRegistry, MODEL_NAMES
from .neural_contract import DISPLAY_THRESHOLD
from .neural_dataset import scan
from .neural_evaluation import evaluate
from .segment_geometry import SEGMENTS, SIZE

ROOT = Path(__file__).resolve().parents[1]
KINDS = ("missing", "extra", "dim", "character_missing", "multiple_missing")
OUTCOMES = ("DEFEITO", "CHECK_INCORRETO", "OUTRO_OK", "OFF", "INCERTO", "ERRO")


def fingerprint(path):
    return sha256(path.read_bytes()).hexdigest()


def load_batch(batch, dataset):
    """Reject stale or altered candidates before any model is loaded."""
    batch, dataset = Path(batch).resolve(), Path(dataset).resolve()
    if batch.is_relative_to(dataset) or dataset.is_relative_to(batch):
        raise ValueError("Lote sintético deve estar separado do dataset.")
    source = (batch / "manifest.json").read_bytes()
    manifest = json.loads(source)
    names = [s.name for s in SEGMENTS]
    if (manifest["schema"] != "odin-synthetic-defects-v1"
            or manifest["synthetic_only"] is not True
            or manifest["training_authorized"] is not False
            or manifest["independent_test"] is not False
            or manifest["segment_order"] != names
            or manifest["size"] != [SIZE[1], SIZE[0]]
            or Path(manifest["dataset"]).resolve() != dataset):
        raise ValueError("Manifesto incompatível com o dataset ou contrato sintético.")
    entries = manifest["images"]
    if not entries or len(entries) != manifest["generated"]:
        raise ValueError("Quantidade inválida de candidatos.")
    samples, _, audit = scan(batch, skip_originals=True)
    originals, _, _ = scan(dataset, skip_originals=True)
    real = {s.path: s for s in originals}
    real_hashes = {s.digest for s in originals}
    by_path = {s.path: s for s in samples}
    if (audit["duplicates"] or audit["empty_folders"] or audit["ignored_folders"]
            or audit["skipped_originals"] or len(samples) != len(entries)
            or len({r["file"] for r in entries}) != len(entries)
            or set(by_path) != {r["file"] for r in entries}):
        raise ValueError("Arquivos do lote não correspondem ao manifesto.")
    modes = set(ExpertRegistry().available_checks)
    for row in entries:
        sample = by_path[row["file"]]
        mode, kind, segments = row["mode"], row["kind"], row["segments"]
        if (mode not in modes or kind not in KINDS
                or sample.folder != "02_NG_" + mode or sample.label != 2
                or sample.pixels.shape != SIZE or sample.digest != row["pixel_sha256"]
                or sample.digest in real_hashes or row["review_required"] is not True
                or not segments or len(set(segments)) != len(segments)
                or not set(segments).issubset(names)
                or not (batch / sample.path).resolve().is_relative_to(batch)):
            raise ValueError("Candidato inválido: " + sample.path)
        origin = real.get(row["source"])
        if (origin is None or origin.folder.upper() != "01_OK_" + mode
                or origin.digest != row["source_pixel_sha256"]
                or not (dataset / origin.path).resolve().is_relative_to(dataset)):
            raise ValueError("Origem alterada ou ausente: " + row["source"])
        donor = real.get(row["donor"])
        if kind == "extra":
            if (donor is None or donor.folder.upper().removeprefix("01_OK_") not in modes
                    or donor.digest != row["donor_pixel_sha256"]
                    or not (dataset / donor.path).resolve().is_relative_to(dataset)):
                raise ValueError("Doador alterado ou ausente: " + sample.path)
        elif row["donor"] is not None or row["donor_pixel_sha256"] is not None:
            raise ValueError("Doador inesperado: " + sample.path)
        before, after = row["source_states"], row["observed_states"]
        changed = {names[i] for i in range(len(names)) if len(before)==len(after)==len(names)
                   and before[i] != after[i]}
        if (len(before) != len(names) or len(after) != len(names)
                or any(type(v) is not int or v not in (0,1) for v in before)
                or any(v is not None and (type(v) is not int or v not in (0,1)) for v in after)
                or changed != set(segments)
                or any(before[names.index(n)] != (0 if kind=="extra" else 1)
                       or after[names.index(n)] not in ((1,) if kind=="extra" else
                           (0,None) if kind=="dim" else (0,)) for n in segments)):
            raise ValueError("Estados sintéticos inconsistentes: " + sample.path)
    if (dict(Counter(r["mode"] for r in entries)) != manifest["by_mode"]
            or dict(Counter(r["kind"] for r in entries)) != manifest["by_kind"]):
        raise ValueError("Contagens do manifesto inconsistentes.")
    return samples, entries, sha256(source).hexdigest()


def outcome(label, spec):
    # A target-class false positive can contribute to CHECK confirmation;
    # OUTRO_OK does not advance it, and OFF can contribute to NG release.
    return "CHECK_INCORRETO" if label == spec.classes[0] else label


def counts(rows):
    values = Counter(r["outcome"] for r in rows)
    total = len(rows)
    return {"total": total, **{k: values[k] for k in OUTCOMES},
            "detection_rate": values["DEFEITO"] / total if total else None}


def grouped(rows, field):
    groups = defaultdict(list)
    for row in rows:
        for key in row[field] if field == "segments" else (row[field],):
            groups[key].append(row)
    return {key: counts(group) for key, group in sorted(groups.items())}


def audit(batch, dataset, *, registry=None, root=ROOT):
    registry = ExpertRegistry() if registry is None else registry
    batch, dataset = Path(batch).resolve(), Path(dataset).resolve()
    samples, entries, manifest_hash = load_batch(batch, dataset)
    metadata = {r["file"]: r for r in entries}
    priority = [r["file"] for r in entries if r["mode"] == "HI"
                and r["kind"] == "character_missing" and set(r["segments"]) == {"3B","3C"}]
    models = []
    for check in registry.available_checks:
        spec = registry.spec(check)
        path = root / spec.output_dir / spec.model_filename
        record = {"check": check, "model": MODEL_NAMES[check], "model_path": str(path),
                  "model_sha256": None, "summary": None, "technical_error": None}
        models.append(record)
        try:
            record["model_sha256"] = fingerprint(path)
            predictor = registry.load(check)
            if tuple(predictor.input_size) != SIZE:
                raise ValueError("Dimensão de modelo incompatível.")
            evaluation = evaluate(batch, samples, predictor, spec=spec)
            if fingerprint(path) != record["model_sha256"]:
                raise ValueError("Checkpoint alterado durante a auditoria.")
            rows = []
            for row in evaluation["images"]:
                meta = metadata[row["file"]]
                rows.append({**row, **{k: meta[k] for k in ("source","donor","mode","kind","segments")},
                             "outcome": outcome(row["displayed"], spec)})
            record.update(summary=counts(rows), by_mode=grouped(rows,"mode"),
                          by_kind=grouped(rows,"kind"), by_segment=grouped(rows,"segments"),
                          by_source=grouped(rows,"source"), latency=evaluation["latency"],
                          priority_hi=[r for r in rows if r["file"] in priority],
                          images=rows)
            if record["summary"]["ERRO"]:
                record["technical_error"] = "Falhas de leitura/inferência nas imagens."
        except Exception as exc:
            record["technical_error"] = str(exc)
    final_errors = []
    try:
        _, _, final_hash = load_batch(batch,dataset)
        if final_hash != manifest_hash:
            raise ValueError("Manifesto alterado durante a auditoria.")
    except Exception as exc:
        final_errors.append(str(exc))
    for record in models:
        if record["model_sha256"] is not None:
            try:
                if fingerprint(Path(record["model_path"])) != record["model_sha256"]:
                    raise ValueError("Checkpoint alterado: " + record["model"])
            except Exception as exc:
                final_errors.append(str(exc))
    return {"schema": "odin-resilience-audit-v1", "synthetic_only": True,
            "review_required": True, "independent_test": False,
            "training_authorized": False, "production_approved": False,
            "dataset": str(dataset), "batch": str(batch), "manifest_sha256": manifest_hash,
            "display_threshold": DISPLAY_THRESHOLD, "candidates": len(samples),
            "planned_predictions": len(samples)*len(models),
            "completed_predictions": sum(r["summary"]["total"]-r["summary"]["ERRO"]
                                         for r in models if r["summary"] is not None),
            "priority_hi_files": priority, "models": models, "final_errors": final_errors,
            "limitations": ["Rótulos sintéticos candidatos, ainda sujeitos a revisão visual.",
                            "Fotos de origem e doadores conhecidos; não teste independente.",
                            "CHECK_INCORRETO indica risco de avanço, não aprovação integral observada.",
                            "OFF indica risco de liberação indevida, não desligamento elétrico.",
                            "Apenas inferência por imagem; sem avaliação temporal, treino ou ativação."]}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--batch", type=Path, required=True)
    parser.add_argument("--dataset", type=Path, default=Path("dataset"))
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        output = args.report.resolve()
        if (args.report.suffix.lower() != ".json" or args.report.exists()
                or args.report.is_symlink()
                or not output.is_relative_to((ROOT/"reports"/"resilience").resolve())
                or output.is_relative_to(args.dataset.resolve())
                or output.is_relative_to(args.batch.resolve())):
            raise ValueError("Informe relatório JSON novo em reports/resilience, fora do lote e dataset.")
        report = audit(args.batch,args.dataset)
        output.parent.mkdir(parents=True,exist_ok=True)
        with output.open("x",encoding="utf-8") as handle:
            json.dump(report,handle,ensure_ascii=False,indent=2,allow_nan=False)
        print(f'Candidatos: {report["candidates"]} | Inferências válidas: '
              f'{report["completed_predictions"]}/{report["planned_predictions"]}')
        for model in report["models"]:
            print(model["model"] + ":")
            if model["summary"] is not None:
                print("  " + " | ".join(f'{k}={model["summary"][k]}' for k in OUTCOMES))
                for row in model["priority_hi"]:
                    score = row.get("scores",{}).get("DEFEITO")
                    detail = f"{score:.2%}" if score is not None else "indisponível"
                    print(f'  HI sem I: {row["file"]} -> {row["displayed"]} (DEFEITO={detail})')
            if model["technical_error"]:
                print("  ERRO: " + model["technical_error"])
        for error in report["final_errors"]:
            print("ERRO:",error)
        print("Relatório:",output)
        if report["final_errors"] or any(m["technical_error"] for m in report["models"]):
            return 2
        return int(any(m["summary"]["DEFEITO"] != report["candidates"] for m in report["models"]))
    except (OSError,ValueError,KeyError,TypeError,RuntimeError,ImportError) as exc:
        print("ERRO:",exc)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
