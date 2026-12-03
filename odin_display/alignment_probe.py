"""Read-only offline diagnostic using an explicitly selected CHECK photo."""
import argparse
from dataclasses import asdict
import json
from pathlib import Path
import sys
import time

import cv2
import numpy as np

from .mask_alignment import Alignment, estimate_alignment, mask_polygons
from .reference_store import ReferenceStore
from .recipe_store import check_structure
from .display_geometry_model import compile_atlas, align_atlas


def default_recipe():
    from PyQt6.QtCore import QCoreApplication, QStandardPaths
    app=QCoreApplication.instance() or QCoreApplication([])
    app.setOrganizationName("ODIN")
    app.setApplicationName("ODIN DISPLAY")
    root=QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppLocalDataLocation)
    if not root:
        raise ValueError("Diretório da receita indisponível; informe --recipe.")
    return Path(root)/"recipe.zip"


def decode(data):
    image=cv2.imdecode(np.frombuffer(data,dtype=np.uint8),cv2.IMREAD_COLOR)
    if image is None:
        raise ValueError("Imagem ilegível.")
    return image


def compare_samples(reference,current,masks,alignment):
    """Native-grid diagnostic quantiles; not the production classifier."""
    matrix=np.asarray(alignment.matrix,dtype=np.float32)
    h,w=current.shape[:2]
    values=current.max(axis=2)
    reference_values=reference.max(axis=2)
    identity=Alignment(((1.,0.,0.),(0.,1.,0.)),"identity")
    original=mask_polygons(masks,current.shape,identity)
    def quantiles(v):
        return [round(float(x),2) for x in np.percentile(v,[10,90])]
    samples={}
    for mid,polygon in original.items():
        l,t=np.rint(polygon[0]).astype(int)
        r,b=np.rint(polygon[2]).astype(int)
        x,y=np.meshgrid(np.arange(l,r+1,dtype=np.float32),np.arange(t,b+1,dtype=np.float32))
        mx=matrix[0,0]*x+matrix[0,1]*y+matrix[0,2]
        my=matrix[1,0]*x+matrix[1,1]*y+matrix[1,2]
        aligned=cv2.remap(values,mx,my,cv2.INTER_LINEAR)
        samples[mid]={"reference_q10_q90":quantiles(reference_values[t:b+1,l:r+1]),
                      "before_q10_q90":quantiles(values[t:b+1,l:r+1]),
                      "after_q10_q90":quantiles(aligned)}
    return samples


def photometry_summary(samples,states):
    """Diagnostic only: group by declared states, never select transforms."""
    groups={}
    for mid,record in samples.items():
        state=states.get(mid,"unknown")
        record["expected_state"]=state
        groups.setdefault(state,[]).append(record)
    summary={}
    for state,rows in groups.items():
        # ON: lower quantile, OFF: upper quantile. Compare distance to
        # reference, not a universal threshold or an OK/NG label.
        index=0 if state=="on" else 1
        refs=np.array([r["reference_q10_q90"][index] for r in rows])
        before=np.array([r["before_q10_q90"][index] for r in rows])
        after=np.array([r["after_q10_q90"][index] for r in rows])
        eb,ea=np.abs(before-refs),np.abs(after-refs)
        summary[state]={"count":len(rows),"quantile":"q10" if index==0 else "q90",
                        "mean_reference":round(float(refs.mean()),2),
                        "mean_before":round(float(before.mean()),2),"mean_after":round(float(after.mean()),2),
                        "mean_abs_error_before":round(float(eb.mean()),2),
                        "mean_abs_error_after":round(float(ea.mean()),2),
                        "closer_to_reference":int((ea+1e-6<eb).sum()),
                        "farther_from_reference":int((ea>eb+1e-6).sum())}
    return summary


def probe(recipe,image,check,output=None,*,version=5):
    plan,images=ReferenceStore(recipe).load(True)
    if plan is None:
        raise ValueError("Receita não encontrada. Informe --recipe se necessário.")
    check_structure(plan)
    if check.casefold()=="off":
        meta=plan.get("board_off_image")
        states={m["id"]:"off" for m in plan["masks"]}
    else:
        selected=next((c for c in plan["checks"] if c["name"].casefold()==check.casefold()),None)
        if selected is None:
            raise ValueError("CHECK inexistente: "+check)
        meta=selected.get("reference_image")
        states=selected["states"]
    data=images.get((meta or {}).get("sha256"))
    if not data:
        raise ValueError("Fotografia de referência não disponível para "+check)
    reference=decode(data)
    current=decode(Path(image).read_bytes())
    atlas_details=None
    compile_ms=0.
    if version in (4,5) and check.casefold()!="off":
        references=[]
        for c in plan["checks"]:
            digest=(c.get("reference_image") or {}).get("sha256")
            if digest in images:
                references.append((c["name"],decode(images[digest]),c["states"]))
        started=time.perf_counter()
        atlas=compile_atlas(plan["masks"],references,version=version)
        compile_ms=(time.perf_counter()-started)*1000
        started=time.perf_counter()
        result,atlas_details=align_atlas(atlas,current,plan["masks"])
    else:
        started=time.perf_counter()
        result=estimate_alignment(reference,current,plan["masks"],off=check.casefold()=="off")
    elapsed=(time.perf_counter()-started)*1000
    report={"schema":f"odin-alignment-probe-v{version}","check":check,"accepted":result.accepted,
            "mask_count":len(plan["masks"]),"elapsed_ms":round(elapsed,2),
            **asdict(result),"diagnostic_only":True}
    if version in (4,5):
        report["atlas_compile_ms"]=round(compile_ms,2)
        report["atlas"]=atlas_details
        report["matrix_coordinates"]="nominal_masks_to_current" if atlas_details is not None else "reference_to_current"
    if result.accepted:
        report["mask_samples"]=compare_samples(reference,current,plan["masks"],result)
        report["photometry_summary"]=photometry_summary(report["mask_samples"],states)
    if result.accepted and output is not None:
        path=Path(output)
        if path.suffix.casefold()!=".png":
            raise ValueError("Use extensão .png para a visualização.")
        identity=Alignment(((1.,0.,0.),(0.,1.,0.)),"identity")
        for polygon in mask_polygons(plan["masks"],current.shape,identity).values():
            cv2.polylines(current,[np.rint(polygon).astype(np.int32)],True,(0,100,255),1)
        for polygon in mask_polygons(plan["masks"],current.shape,result).values():
            cv2.polylines(current,[np.rint(polygon).astype(np.int32)],True,(0,255,0),1)
        ok,encoded=cv2.imencode(".png",current)
        if not ok:
            raise ValueError("Falha ao codificar a visualização.")
        # Never overwrite a source capture, recipe, or prior diagnostic.
        with path.open("xb") as handle:
            handle.write(encoded.tobytes())
        report["overlay_saved"]=True
    return report


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--recipe",type=Path,help="recipe.zip local (padrão: perfil ODIN DISPLAY)")
    parser.add_argument("--image",type=Path,required=True,help="PNG/JPEG/WEBP do recorte original")
    parser.add_argument("--check",required=True,help="Nome do mesmo CHECK da foto atual, ou OFF")
    parser.add_argument("--output",type=Path,help="PNG novo: máscaras originais laranja, propostas verdes")
    parser.add_argument("--report",type=Path,help="JSON completo novo; terminal exibe resumo compacto")
    parser.add_argument("--version",type=int,choices=(3,4,5),default=5,help="Comparar V3, V4 e V5 offline")
    args=parser.parse_args(argv)
    try:
        if args.report is not None and (args.report.suffix.lower()!=".json" or args.report.exists()):
            raise ValueError("Informe um caminho JSON novo para --report.")
        report=probe(args.recipe or default_recipe(),args.image,args.check,args.output,version=args.version)
        if args.report is not None:
            with args.report.open("x",encoding="utf-8") as handle:
                json.dump(report,handle,ensure_ascii=False,indent=2,allow_nan=False)
            report={k:v for k,v in report.items() if k!="mask_samples"}
            report["report_saved"]=str(args.report)
    except (OSError,ValueError,KeyError,TypeError,cv2.error) as exc:
        print(json.dumps({"accepted":False,"error":str(exc)},ensure_ascii=False))
        return 2
    print(json.dumps(report,ensure_ascii=False,indent=2,allow_nan=False))
    return 0 if report["accepted"] else 1


if __name__=="__main__":
    sys.exit(main())
