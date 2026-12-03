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


def probe(recipe,image,check,output=None):
    plan,images=ReferenceStore(recipe).load(True)
    if plan is None:
        raise ValueError("Receita não encontrada. Informe --recipe se necessário.")
    check_structure(plan)
    if check.casefold()=="off":
        meta=plan.get("board_off_image")
    else:
        selected=next((c for c in plan["checks"] if c["name"].casefold()==check.casefold()),None)
        if selected is None:
            raise ValueError("CHECK inexistente: "+check)
        meta=selected.get("reference_image")
    data=images.get((meta or {}).get("sha256"))
    if not data:
        raise ValueError("Fotografia de referência não disponível para "+check)
    reference=decode(data)
    current=decode(Path(image).read_bytes())
    started=time.perf_counter()
    result=estimate_alignment(reference,current,plan["masks"])
    elapsed=(time.perf_counter()-started)*1000
    report={"schema":"odin-alignment-probe-v1","check":check,"accepted":result.accepted,
            "mask_count":len(plan["masks"]),"elapsed_ms":round(elapsed,2),
            **asdict(result),"diagnostic_only":True}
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
    args=parser.parse_args(argv)
    try:
        report=probe(args.recipe or default_recipe(),args.image,args.check,args.output)
    except (OSError,ValueError,KeyError,TypeError,cv2.error) as exc:
        print(json.dumps({"accepted":False,"error":str(exc)},ensure_ascii=False))
        return 2
    print(json.dumps(report,ensure_ascii=False,indent=2,allow_nan=False))
    return 0 if report["accepted"] else 1


if __name__=="__main__":
    sys.exit(main())
