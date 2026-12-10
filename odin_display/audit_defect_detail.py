"""Read-only diagnostic audit of NG crops; does not run or alter the judge."""
import argparse
from dataclasses import asdict
import json
from pathlib import Path

from .defect_detail import inspect_values
from .neural_dataset import scan


def audit(dataset,*,neural_v3=False):
    if neural_v3:
        from .segment_defect_detail import SegmentDefectDetail
        diagnostic=SegmentDefectDetail()
        inspect=diagnostic.inspect_values
        diagnostic._load()  # fail preflight even for geometrically invalid crops
    else:
        inspect=inspect_values
    samples, _, _ = scan(dataset,skip_originals=True)
    rows = []
    for sample in samples:
        if sample.label != 2:
            continue
        try:
            detail = asdict(inspect(sample.pixels,dataset))
        except (OSError,ValueError,RuntimeError,KeyError,TypeError,ImportError) as exc:
            detail = {"technical_error":str(exc),"message":str(exc),"regions":[],"reference":"","reference_count":0,"distance":None}
        if not neural_v3:
            detail.pop("observed",None)  # preserve historical v2 report contract
        rows.append({"file":sample.path,**detail})
    return {"schema":"odin-defect-detail-audit-v3" if neural_v3 else "odin-defect-detail-audit-v2","diagnostic_only":True,
            "reader":"ODIN SEGMENT V3" if neural_v3 else "optical_historical",
            "technical_errors":sum("technical_error" in r for r in rows),
            "total":len(rows),"localized":sum(bool(r["regions"]) for r in rows),"images":rows}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset",type=Path,default=Path("dataset"))
    parser.add_argument("--neural-v3",action="store_true",help="Mesmo diagnóstico neural pós-NG da interface")
    parser.add_argument("--report",type=Path,required=True)
    args = parser.parse_args(argv)
    try:
        if (args.report.suffix.lower() != ".json" or args.report.exists()
                or args.report.resolve().is_relative_to(args.dataset.resolve())):
            raise ValueError("Informe um relatório JSON novo fora do dataset.")
        report = audit(args.dataset,neural_v3=args.neural_v3)
        args.report.parent.mkdir(parents=True,exist_ok=True)
        with args.report.open("x",encoding="utf-8") as handle:
            json.dump(report,handle,indent=2,ensure_ascii=False,allow_nan=False)
        for row in report["images"]:
            segments = ", ".join(f'{r["segment"]} {r["kind"]}' for r in row["regions"])
            print(f'{row["file"]}: {len(row["regions"])} regiões — {segments or row["message"]}')
        print(f'Localização: {report["localized"]}/{report["total"]} | {args.report}')
        return 2 if report["technical_errors"] else 0
    except (OSError,ValueError,RuntimeError,KeyError,TypeError,ImportError) as exc:
        print(str(exc))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
