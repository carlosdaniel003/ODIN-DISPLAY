"""Read-only diagnostic audit of NG crops; does not run or alter the judge."""
import argparse
from dataclasses import asdict
import json
from pathlib import Path

from .defect_detail import inspect_values
from .neural_dataset import scan


def audit(dataset):
    samples, _, _ = scan(dataset,skip_originals=True)
    rows = []
    for sample in samples:
        if sample.label != 2:
            continue
        try:
            detail = asdict(inspect_values(sample.pixels,dataset))
        except (OSError,ValueError,RuntimeError) as exc:
            detail = {"message":str(exc),"regions":[],"reference":"","reference_count":0,"distance":None}
        rows.append({"file":sample.path,**detail})
    return {"schema":"odin-defect-detail-audit-v2","diagnostic_only":True,
            "total":len(rows),"localized":sum(bool(r["regions"]) for r in rows),"images":rows}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset",type=Path,default=Path("dataset"))
    parser.add_argument("--report",type=Path,required=True)
    args = parser.parse_args(argv)
    try:
        if (args.report.suffix.lower() != ".json" or args.report.exists()
                or args.report.resolve().is_relative_to(args.dataset.resolve())):
            raise ValueError("Informe um relatório JSON novo fora do dataset.")
        report = audit(args.dataset)
        args.report.parent.mkdir(parents=True,exist_ok=True)
        with args.report.open("x",encoding="utf-8") as handle:
            json.dump(report,handle,indent=2,ensure_ascii=False,allow_nan=False)
        for row in report["images"]:
            segments = ", ".join(f'{r["segment"]} {r["kind"]}' for r in row["regions"])
            print(f'{row["file"]}: {len(row["regions"])} regiões — {segments or row["message"]}')
        print(f'Localização: {report["localized"]}/{report["total"]} | {args.report}')
        return 0
    except (OSError,ValueError,RuntimeError) as exc:
        print(str(exc))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
