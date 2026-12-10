"""Stage 5.2: refine V2 with training-only margins, same architecture and split."""
import argparse
from pathlib import Path
import re
import sqlite3
from .segment_annotation_store import ROOT,DEFAULT_DB
from .train_segment_v2 import train


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--batch",type=Path,required=True)
    parser.add_argument("--audit",type=Path,required=True)
    parser.add_argument("--epochs",type=int,default=100)
    parser.add_argument("--seed",type=int,default=42)
    parser.add_argument("--batch-size",type=int,default=8)
    parser.add_argument("--output",type=Path,default=ROOT/"reports"/"segment_v3")
    args=parser.parse_args(argv)
    try:
        output=args.output.resolve()
        if (output.parent!=(ROOT/"reports").resolve()
                or not re.fullmatch(r"segment_v(?:[3-9]|[1-9][0-9]+)",output.name)):
            raise ValueError("Use diretório novo reports/segment_vN (N>=3).")
        report=train(ROOT/"dataset",DEFAULT_DB,args.batch,ROOT/"reports"/"segment_v1",
                     args.audit,output,args.epochs,args.seed,args.batch_size,
                     parent_dir=ROOT/"reports"/"segment_v2")
        print("Melhor época:",report["best_epoch"],"(0 = V2 preservada)")
        for name in ("real_regression","real_reserved"):
            r=report[name]
            print(name,f"{r['correct']}/{r['known']}")
        for name in ("synthetic_train","synthetic_reserved","synthetic_cross_excluded","synthetic_all"):
            r=report[name]["summary"]
            print(name,f"ESTADOS={r['all']['correct']}/{r['all']['known']} "
                       f"EXTRA={r['changed']['correct_on']}/{r['changed']['on']} "
                       f"FALTA={r['changed']['correct_off']}/{r['changed']['off']}")
        print("Metas:",report["goals"])
        print("Cobertura completa:",report["coverage_complete"])
        print("Relatório:",output/"report.json")
        return 0 if report["known_state_goal_met"] and report["coverage_complete"] else 1
    except (OSError,ValueError,KeyError,TypeError,RuntimeError,ImportError,sqlite3.Error) as exc:
        print("ERRO:",exc)
        return 2


if __name__=="__main__":
    raise SystemExit(main())
