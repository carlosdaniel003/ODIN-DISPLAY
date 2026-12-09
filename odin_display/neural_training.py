"""Shared offline training and reporting for independent display specialists."""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path

from .neural_contract import HI_SPEC, DISPLAY_THRESHOLD
from .neural_dataset import scan, validate_training


def balanced_order(labels, rng, classes):
    """Equal expected class exposure without modifying the source dataset."""
    import numpy as np
    labels = np.asarray(labels)
    per_class = (len(labels)+len(classes)-1)//len(classes)
    groups = [rng.choice(np.flatnonzero(labels==i),size=per_class,replace=True)
              for i in range(len(classes))]
    # Interleave classes, shuffle within each group of four.
    return np.concatenate([rng.permutation(row) for row in np.stack(groups,axis=1)])


def train(samples, unique, audit, output, epochs, seed, batch_size, *, spec=HI_SPEC,
          balanced=False):
    validate_training(audit, spec=spec)
    if epochs < 1 or batch_size < 1 or output.exists():
        raise ValueError("Use epochs/batch positivos e pasta de saída nova.")
    classes = spec.classes
    import numpy as np
    import torch
    from .neural_model import DisplayExpert, tensor

    torch.manual_seed(seed)
    rng = np.random.default_rng(seed)
    torch.set_num_threads(min(4,torch.get_num_threads()))
    model = DisplayExpert(len(classes))
    optimizer = torch.optim.AdamW(model.parameters(),lr=.002)
    counts = Counter(s.label for s in unique)
    weights = torch.tensor([len(unique)/(len(classes)*counts[i]) for i in range(len(classes))],dtype=torch.float32)
    criterion = torch.nn.CrossEntropyLoss(weight=None if balanced else weights)
    # Full unique acervo each epoch. Duplicates are audited but not multiplied.
    inputs = torch.stack([tensor(s.pixels) for s in unique])
    labels = torch.tensor([s.label for s in unique])
    best_key, best_state, best_epoch = None,None,None
    history = []
    consecutive = 0
    for epoch in range(1,epochs+1):
        model.train()
        order = balanced_order(labels.numpy(),rng,classes) if balanced else rng.permutation(len(unique))
        total_loss = 0.
        for start in range(0,len(order),batch_size):
            idx = order[start:start+batch_size]
            x = torch.stack([tensor(unique[i].pixels,rng) if rng.random()<.65 else inputs[i] for i in idx])
            y = labels[idx]
            optimizer.zero_grad()
            loss = criterion(model(x),y)
            loss.backward()
            optimizer.step()
            total_loss += float(loss.item())*len(idx)
        model.eval()
        with torch.inference_mode():
            probs = torch.cat([model(x).softmax(1) for x in inputs.split(batch_size)])
        pred = probs.argmax(1)
        per_class = [float((pred[labels==i]==i).float().mean()) for i in range(len(classes))]
        min_score = float(probs[torch.arange(len(labels)),labels].min())
        key = (min(per_class),sum(per_class),min_score)
        if best_key is None or key>best_key:
            best_key,best_epoch = key,epoch
            best_state = {k:v.detach().clone() for k,v in model.state_dict().items()}
        perfect = all(x==1. for x in per_class)
        consecutive = consecutive+1 if perfect and min_score>=DISPLAY_THRESHOLD else 0
        record = {"epoch":epoch,"loss":round(total_loss/len(order),6),
                  "class_training_accuracy":dict(zip(classes,per_class)),
                  "minimum_true_class_score":round(min_score,6)}
        history.append(record)
        print(json.dumps(record,ensure_ascii=False),flush=True)
        if consecutive>=5:
            break
    model.load_state_dict(best_state)
    model.eval()
    with torch.inference_mode():
        probs = torch.cat([model(x).softmax(1) for x in inputs.split(batch_size)])
    by_digest = {s.digest:probs[i].tolist() for i,s in enumerate(unique)}
    folders = defaultdict(lambda:{"total":0,"correct":0,"display_correct":0})
    confusion = [[0]*len(classes) for _ in classes]
    rows = []
    for s in samples:
        scores = by_digest[s.digest]
        predicted = max(range(len(classes)),key=lambda i:scores[i])
        correct = predicted==s.label
        displayed = classes[predicted] if scores[predicted]>=DISPLAY_THRESHOLD else "INCERTO"
        folders[s.folder]["total"]+=1
        folders[s.folder]["correct"]+=int(correct)
        folders[s.folder]["display_correct"]+=int(displayed==classes[s.label])
        confusion[s.label][predicted]+=1
        rows.append({"file":s.path,"expected":classes[s.label],"predicted":classes[predicted],
                     "scores":dict(zip(classes,scores)),"displayed":displayed,"correct":correct,"pixel_sha256":s.digest})
    for row in folders.values():
        row["accuracy"]=row["correct"]/row["total"]
        row["display_accuracy"]=row["display_correct"]/row["total"]
    report = {"schema":spec.report_schema,"experimental_only":True,"evaluation":"training_resubstitution",
              "independent_test":False,"production_approved":False,"seed":seed,
              "best_epoch":best_epoch,"epochs_run":len(history),"audit":audit,
              "training_sampling":"balanced_classes" if balanced else "full_unique_weighted",
              "classes":list(classes),"folders":dict(folders),"confusion_matrix":confusion,
              "all_folders_100_percent":all(r["accuracy"]==1. for r in folders.values()),
              "all_folders_display_100_percent":all(r["display_accuracy"]==1. for r in folders.values()),
              "display_threshold":DISPLAY_THRESHOLD,"history":history,"images":rows,
              "limitations":["No independent split: source plates and sessions are not identified.",
                             "Softmax scores are not calibrated confidence.",
                             "Known defect images do not establish unseen defect detection.",
                             "OFF is an optical pattern, not proof of electrical power or physical presence."]}
    output.mkdir(parents=True,exist_ok=False)
    torch.save({"architecture":spec.architecture,"state_dict":best_state,"classes":classes,
                "input_size":list(unique[0].pixels.shape),"experimental_only":True},output/spec.model_filename)
    with (output/"report.json").open("x",encoding="utf-8") as handle:
        json.dump(report,handle,indent=2,ensure_ascii=False,allow_nan=False)
    print(json.dumps({k:v for k,v in report.items() if k not in ("history","images")},ensure_ascii=False,indent=2))
    return report


def main(argv=None, *, spec=HI_SPEC, skip_originals=False, require_goal=False):
    parser=argparse.ArgumentParser(description=f"Treinamento experimental {spec.architecture} — {spec.classes}")
    parser.add_argument("--dataset",type=Path,default=Path("dataset"))
    parser.add_argument("--output",type=Path,default=Path(spec.output_dir))
    parser.add_argument("--audit",action="store_true")
    parser.add_argument("--epochs",type=int,default=100)
    parser.add_argument("--seed",type=int,default=42)
    parser.add_argument("--batch-size",type=int,default=8)
    args=parser.parse_args(argv)
    try:
        samples,unique,audit=scan(args.dataset, skip_originals=skip_originals, spec=spec)
        print(json.dumps(audit,ensure_ascii=False,indent=2),flush=True)
        if args.audit:
            return 0
        report = train(samples,unique,audit,args.output,args.epochs,args.seed,args.batch_size, spec=spec)
        if require_goal and not report["all_folders_display_100_percent"]:
            return 1
        return 0
    except (OSError,ValueError,ImportError,RuntimeError) as exc:
        print(json.dumps({"error":str(exc)},ensure_ascii=False))
        return 2

