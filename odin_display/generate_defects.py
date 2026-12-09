"""Generate separate, review-required synthetic NG crops from real OKs."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path

import cv2
import numpy as np

from .neural_dataset import scan
from .segment_geometry import SEGMENTS, SIZE, read_segments
from .synthetic_defects import Reference, proposals, render

MODES=('HI','BT','USB','FM','AUX')
ROOT=Path(__file__).resolve().parents[1]


def digest(values):
    return sha256(str(values.shape).encode()+values.tobytes()).hexdigest()


def generate(dataset, output, *, seed=42):
    dataset,output=Path(dataset).resolve(),Path(output).resolve()
    if output.exists() or output.is_relative_to(dataset) or dataset.is_relative_to(output):
        raise ValueError('Saída deve ser uma pasta nova separada do dataset.')
    samples,_,_=scan(dataset,skip_originals=True)
    sources=[]; skipped=[]; seen=set()
    for sample in samples:
        mode=sample.folder.upper().removeprefix('01_OK_')
        if mode not in MODES:
            continue
        reading=read_segments(sample.pixels)
        if reading is None or any(v is None for v in reading[2]):
            skipped.append({'source':sample.path,'reason':'geometria ou estado incerto'})
            continue
        if sample.digest in seen:
            skipped.append({'source':sample.path,'reason':'pixels duplicados'})
            continue
        seen.add(sample.digest)
        sources.append(Reference(sample.path,mode,sample.digest,sample.pixels,*reading))
    if not sources:
        raise ValueError('Nenhuma referência OK utilizável.')
    output.mkdir(parents=True,exist_ok=False)
    known={s.digest for s in samples}
    rows=[]; rejected=Counter(); by_mode=Counter(); by_kind=Counter()
    for ref in sources:
        for fault in proposals(ref,seed):
            result,reason=render(ref,fault,sources)
            if result is None:
                rejected[reason]+=1;continue
            values,states,donor=result
            fingerprint=digest(values)
            if fingerprint in known:
                rejected['duplicate_pixels']+=1;continue
            known.add(fingerprint)
            segments=[SEGMENTS[i].name for i in fault.indices]
            name=f'{len(rows)+1:05d}_{fault.kind}_{"-".join(segments)}.png'
            path=output/f'02_NG_{ref.mode}'/name
            path.parent.mkdir(exist_ok=True)
            ok,encoded=cv2.imencode('.png',values)
            if not ok:
                raise ValueError('Falha ao codificar PNG: '+name)
            with path.open('xb') as handle:
                handle.write(encoded.tobytes())
            rows.append({'file':path.relative_to(output).as_posix(),'source':ref.path,
                         'source_pixel_sha256':ref.digest,'pixel_sha256':fingerprint,
                         'mode':ref.mode,'kind':fault.kind,'segments':segments,
                         'source_states':ref.states,'observed_states':states,
                         'donor':None if donor is None else donor.path,
                         'donor_pixel_sha256':None if donor is None else donor.digest,
                         'review_required':True})
            by_mode[ref.mode]+=1;by_kind[fault.kind]+=1
    report={'schema':'odin-synthetic-defects-v1','synthetic_only':True,
            'training_authorized':False,'independent_test':False,'seed':seed,
            'dataset':str(dataset),'size':[SIZE[1],SIZE[0]],'sources_used':len(sources),
            'segment_order':[s.name for s in SEGMENTS],
            'skipped_sources':skipped,'missing_modes':[m for m in MODES if not any(r.mode==m for r in sources)],
            'generated':len(rows),'by_mode':dict(by_mode),'by_kind':dict(by_kind),
            'rejected':dict(rejected),'images':rows,
            'limitations':['Simulação em plano V, não defeito físico medido.',
                           'Rótulos candidatos exigem revisão; não importar automaticamente.',
                           'Padrões legítimos desconhecidos podem existir.',
                           'Não usar variantes da mesma origem como teste independente.']}
    with (output/'manifest.json').open('x',encoding='utf-8') as handle:
        json.dump(report,handle,ensure_ascii=False,indent=2,allow_nan=False)
    return report


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dataset',type=Path,default=Path('dataset'))
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--seed',type=int,default=42)
    args=parser.parse_args(argv)
    try:
        if not args.output.resolve().is_relative_to((ROOT/'reports'/'synthetic_defects').resolve()):
            raise ValueError('Use uma pasta nova em reports/synthetic_defects.')
        report=generate(args.dataset,args.output,seed=args.seed)
        print(f'Referências OK: {report["sources_used"]} | Candidatos: {report["generated"]}')
        for kind,count in sorted(report['by_kind'].items()):
            print(f'  {kind}: {count}')
        for mode,count in sorted(report['by_mode'].items()):
            print(f'  {mode}: {count}')
        print('Descartes:',report['rejected'])
        print('Manifesto:',args.output/'manifest.json')
        return 0 if report['generated'] else 1
    except (OSError,ValueError,RuntimeError) as exc:
        print('ERRO:',exc)
        return 2


if __name__=='__main__':
    raise SystemExit(main())
