"""Stage 3: train screened synthetic candidates, hold out sources, never activate."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
from shutil import copyfile
from tempfile import TemporaryDirectory

from .audit_resilience import ROOT, fingerprint
from .expert_registry import ExpertRegistry, MODEL_NAMES
from .neural_contract import DISPLAY_THRESHOLD
from .neural_dataset import scan, validate_training
from .neural_evaluation import evaluate
from .neural_training import train
from .resilience_training_data import prepare
from .retrain_experts import next_output
from .segment_geometry import SIZE


def snapshot(samples):
    return {s.path:(s.digest,s.folder) for s in samples}


def plan_models(audit, batch, dataset, manifest_hash, entries, accepted, registry, root):
    if (audit["schema"] != "odin-resilience-audit-v1"
            or audit["manifest_sha256"] != manifest_hash
            or Path(audit["batch"]).resolve() != batch.resolve()
            or Path(audit["dataset"]).resolve() != dataset.resolve()
            or audit["display_threshold"] != DISPLAY_THRESHOLD
            or audit["candidates"] != len(entries)
            or audit["completed_predictions"] != len(entries)*len(registry.available_checks)
            or audit["final_errors"]
            or tuple(m["check"] for m in audit["models"]) != registry.available_checks):
        raise ValueError("Auditoria de resistência desatualizada ou incompleta.")
    expected = {r["file"]:r["pixel_sha256"] for r in entries}
    result = []
    for row in audit["models"]:
        check = row["check"]
        spec = registry.spec(check)
        active = root/spec.output_dir/spec.model_filename
        if (row["technical_error"] or row["model"] != MODEL_NAMES[check]
                or Path(row["model_path"]).resolve() != active.resolve()
                or fingerprint(active) != row["model_sha256"]):
            raise ValueError(f"{check}: peso ativo mudou ou auditoria contém erro.")
        images = row["images"]
        if (len(images)!=len(expected)
                or {r["file"]:r["pixel_sha256"] for r in images} != expected
                or any(r["expected"]!="DEFEITO" or r["displayed"] not in (*spec.classes,"INCERTO")
                       for r in images)):
            raise ValueError(f"{check}: resultados incompatíveis com lote.")
        needed = any(r["file"] in accepted and r["displayed"]!="DEFEITO" for r in images)
        output = next_output(root,spec) if needed else None
        if output is not None and (output.exists() or output.is_symlink()
                or output.resolve().is_relative_to(dataset.resolve())
                or output.resolve().is_relative_to(batch.resolve())):
            raise ValueError("Diretório candidato inválido.")
        result.append((row,spec,active,output))
    return result


def verify_baseline(baseline, audit, dataset, real):
    """Preserve every previously validated real crop and label."""
    if (baseline["schema"] != "odin-expert-retraining-v1"
            or Path(baseline["dataset"]).resolve() != dataset.resolve()
            or baseline["final_errors"]
            or tuple(m["check"] for m in baseline["models"]) != tuple(m["check"] for m in audit["models"])):
        raise ValueError("Relatório anterior de regressão incompatível.")
    current = snapshot(real)
    reference = None
    for old, active in zip(baseline["models"],audit["models"]):
        if (old["status"] != "CANDIDATO_VALIDADO"
                or old["candidate_sha256"] != active["model_sha256"]
                or not old["evaluation"]["all_four_classes_correct"]):
            raise ValueError("Regressão anterior não corresponde aos pesos ativos.")
        rows = old["evaluation"]["images"]
        index = {r["file"]:(r["pixel_sha256"],r["folder"]) for r in rows}
        if not index or len(index)!=len(rows) or any(current.get(p)!=v for p,v in index.items()):
            raise ValueError("Imagem real previamente validada ausente ou alterada.")
        if reference is not None and reference!=index:
            raise ValueError("Regressão anterior inconsistente entre especialistas.")
        reference=index
    return len(reference)


def stage_training(directory, dataset, real, batch, synthetic, split):
    hold = set(split["holdout_source_hashes"])
    for sample in real:
        if sample.digest in hold:
            continue
        dest = directory/sample.folder/"real"/Path(sample.path).relative_to(sample.folder)
        dest.parent.mkdir(parents=True,exist_ok=True)
        copyfile(dataset/sample.path,dest)
    for name in split["train"]:
        sample = synthetic[name]
        dest = directory/sample.folder/"synthetic"/Path(name).relative_to(sample.folder)
        dest.parent.mkdir(parents=True,exist_ok=True)
        copyfile(batch/name,dest)


def verify_staging(samples, real, synthetic, split):
    expected = Counter((s.digest,s.folder) for s in real
                       if s.digest not in set(split["holdout_source_hashes"]))
    expected.update((synthetic[n].digest,synthetic[n].folder) for n in split["train"])
    if Counter((s.digest,s.folder) for s in samples)!=expected:
        raise ValueError("Dados mudaram durante preparação do treino.")


def candidate_evaluation(path, spec, dataset, real, batch, synthetic, split):
    from .neural_inference import ExpertPredictor
    predictor = ExpertPredictor(path,spec=spec)
    if predictor.input_size != SIZE:
        raise ValueError("Dimensão do candidato incompatível.")
    sets = {"real_regression":(dataset,real),
            "synthetic_train":(batch,[synthetic[n] for n in split["train"]]),
            "synthetic_holdout":(batch,[synthetic[n] for n in split["validation"]])}
    # Evaluate held-out real references separately too; never tune epochs on them.
    hold = set(split["holdout_source_hashes"])
    sets["real_holdout"] = (dataset,[s for s in real if s.digest in hold])
    results = {name:evaluate(folder,samples,predictor,spec=spec)
               for name,(folder,samples) in sets.items()}
    if any(r["displayed"]=="ERRO" for result in results.values() for r in result["images"]):
        raise ValueError("Falha técnica na inferência de candidato.")
    return results


def run(audit, review, previous, dataset, batch, *, epochs=100, seed=42, batch_size=8,
        registry=None, root=ROOT):
    if epochs<1 or batch_size<4 or batch_size%4:
        raise ValueError("Use épocas positivas e batch-size múltiplo de quatro.")
    registry=ExpertRegistry() if registry is None else registry
    dataset,batch=Path(dataset).resolve(),Path(batch).resolve()
    split,synthetic,entries=prepare(batch,dataset,review,registry.available_checks,seed)
    accepted=set(split["train"]+split["validation"]+split["cross_excluded"])
    plan=plan_models(audit,batch,dataset,split["manifest_sha256"],entries,accepted,registry,root)
    real,_,real_audit=scan(dataset,skip_originals=True)
    baseline=snapshot(real)
    previous_count=verify_baseline(previous,audit,dataset,real)
    if any(s.pixels.shape!=SIZE for s in real):
        raise ValueError("Dataset real exige recortes nativos 660x200.")
    results=[]
    print("Seleção:",split["selection_method"],"| candidatos:",split["accepted"],
          "| descartados:",split["rejected"],flush=True)
    print("Divisão:",{k:len(split[k]) for k in ("train","validation","cross_excluded")},flush=True)
    with TemporaryDirectory(prefix="odin-resilience-") as tmp:
        directory=Path(tmp)
        stage_training(directory,dataset,real,batch,synthetic,split)
        # All contracts must be trainable before the first model is trained.
        for _,spec,_,_ in plan:
            validate_training(scan(dataset,skip_originals=True,spec=spec)[2],spec=spec)
            samples,_,info=scan(directory,skip_originals=True,spec=spec)
            validate_training(info,spec=spec)
            verify_staging(samples,real,synthetic,split)
        for old,spec,active,output in plan:
            row={"check":old["check"],"active_model":old["model"],
                 "active_sha256":old["model_sha256"],"status":"PRESERVADO",
                 "candidate_model":None,"candidate_path":None,"candidate_sha256":None,
                 "evaluation":None,"error":None}
            results.append(row)
            if output is None:
                continue
            path=output/spec.model_filename
            row.update(status="ERRO",candidate_model=output.name.upper().replace("_"," "),
                       candidate_path=str(path))
            try:
                if fingerprint(active)!=old["model_sha256"]:
                    raise ValueError("Peso ativo alterado.")
                samples,unique,info=scan(directory,skip_originals=True,spec=spec)
                verify_staging(samples,real,synthetic,split)
                print("\nTREINANDO",row["candidate_model"],flush=True)
                trained=train(samples,unique,info,output,epochs,seed,batch_size,
                              spec=spec,balanced=True)
                row.update(epochs_run=trained["epochs_run"],best_epoch=trained["best_epoch"],
                           training_report=str(output/"report.json"),candidate_sha256=fingerprint(path))
                current,_,_=scan(dataset,skip_originals=True,spec=spec)
                if snapshot(current)!=baseline:
                    raise ValueError("Dataset real alterado durante treinamento.")
                evaluations=candidate_evaluation(path,spec,dataset,current,batch,synthetic,split)
                row["evaluation"]=evaluations
                if fingerprint(path)!=row["candidate_sha256"]:
                    raise ValueError("Checkpoint candidato alterado.")
                row["status"]=("CANDIDATO_VALIDADO" if trained["all_folders_display_100_percent"]
                               and all(v["all_correct"] for v in evaluations.values())
                               else "META_NAO_ATINGIDA")
            except Exception as exc:
                row["error"]=str(exc)
    final_errors=[]
    try:
        final_split,_,_=prepare(batch,dataset,review,registry.available_checks,seed)
        if final_split!=split or snapshot(scan(dataset,skip_originals=True)[0])!=baseline:
            raise ValueError("Dados alterados durante lote.")
        for old,spec,active,_ in plan:
            if fingerprint(active)!=old["model_sha256"]:
                raise ValueError("Peso ativo alterado: "+old["model"])
    except Exception as exc:
        final_errors.append(str(exc))
    return {"schema":"odin-resilience-training-v1","experimental_only":True,
            "production_approved":False,"independent_test":False,"activated":False,
            "dataset":str(dataset),"batch":str(batch),"display_threshold":DISPLAY_THRESHOLD,
            "seed":seed,"epochs":epochs,"batch_size":batch_size,"split":split,
            "real_audit":real_audit,"previous_real_count":previous_count,"real_files":[{"file":s.path,"pixel_sha256":s.digest} for s in real],
            "models":results,"final_errors":final_errors,
            "limitations":["Validação por hashes de origem/doador, não por placas ou sessões conhecidas.",
                           "Lote sintético preexistente; cruzamentos excluídos, não teste independente.",
                           "Acervo real regressão inclui fotos usadas em treino e modelos anteriores.",
                           "Triagem automática ou revisão visual não comprova fidelidade física. Nenhuma ativação automática."]}


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--audit",type=Path,required=True)
    parser.add_argument("--review",type=Path,help="Opcional: revisão manual; sem arquivo, triagem automática.")
    parser.add_argument("--baseline",type=Path,required=True)
    parser.add_argument("--batch",type=Path,required=True)
    parser.add_argument("--dataset",type=Path,default=Path("dataset"))
    parser.add_argument("--report",type=Path,required=True)
    parser.add_argument("--epochs",type=int,default=100)
    parser.add_argument("--seed",type=int,default=42)
    parser.add_argument("--batch-size",type=int,default=8)
    args=parser.parse_args(argv)
    try:
        output=args.report.resolve()
        if (args.report.suffix.lower()!=".json" or args.report.exists() or args.report.is_symlink()
                or not output.is_relative_to((ROOT/"reports"/"resilience_training").resolve())
                or output.is_relative_to(args.dataset.resolve()) or output.is_relative_to(args.batch.resolve())):
            raise ValueError("Informe relatório novo em reports/resilience_training.")
        a,b=args.audit.read_bytes(),args.baseline.read_bytes()
        r=args.review.read_bytes() if args.review is not None else None
        report=run(json.loads(a),json.loads(r) if r is not None else None,json.loads(b),args.dataset,args.batch,
                   epochs=args.epochs,seed=args.seed,batch_size=args.batch_size)
        report.update(audit_sha256=sha256(a).hexdigest(),review_sha256=sha256(r).hexdigest() if r is not None else None,
                      baseline_sha256=sha256(b).hexdigest())
        output.parent.mkdir(parents=True,exist_ok=True)
        with output.open("x",encoding="utf-8") as handle:
            json.dump(report,handle,indent=2,ensure_ascii=False,allow_nan=False)
        for row in report["models"]:
            print(row["candidate_model"] or row["active_model"],row["status"])
            for name,result in (row["evaluation"] or {}).items():
                print(f'  {name}: {result["correct"]}/{result["total"]}')
            if row["error"]:
                print("  ERRO:",row["error"])
        print("Relatório:",output)
        if report["final_errors"] or any(r["status"]=="ERRO" for r in report["models"]):
            return 2
        return int(any(r["status"]=="META_NAO_ATINGIDA" for r in report["models"]))
    except (OSError,ValueError,TypeError,KeyError,RuntimeError,ImportError) as exc:
        print("ERRO:",exc)
        return 2


if __name__=="__main__":
    raise SystemExit(main())
