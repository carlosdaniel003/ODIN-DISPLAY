"""Read-only snapshot of the latest annotations for current real photographs."""
from contextlib import closing
from dataclasses import dataclass
import json
from pathlib import Path
import sqlite3

from .segment_annotation import NAMES, list_crops
from .segment_annotation_store import decode, load_crop


@dataclass
class SegmentSample:
    file: str
    file_sha256: str
    pixel_sha256: str
    revision: int
    registered: bool
    human_reviewed: bool
    observed: tuple
    expected: tuple
    pixels: object

    def metadata(self):
        return {k:v for k,v in vars(self).items() if k!="pixels"}


def read_samples(dataset, database):
    dataset=Path(dataset).resolve()
    database=Path(database).resolve()
    if not database.is_file() or not dataset.is_dir():
        raise ValueError("Dataset ou banco inexistente. Gere as anotações primeiro.")
    paths=list_crops(dataset)
    if not paths:
        raise ValueError("Nenhum recorte rotulado.")
    samples=[]
    with closing(sqlite3.connect(database.as_uri()+"?mode=ro",uri=True)) as con:
        con.execute("BEGIN")
        for path in paths:
            relative=path.relative_to(dataset).as_posix()
            _,pixels,digest,pixel_hash=load_crop(path)
            row=con.execute("""SELECT id,pixel_sha256,payload FROM annotations
                WHERE dataset=? AND path=? AND file_sha256=? ORDER BY id DESC LIMIT 1""",
                (str(dataset),relative,digest)).fetchone()
            if row is None or row[1]!=pixel_hash:
                raise ValueError("Anotação ausente ou desatualizada: "+relative)
            draft,registered=decode(json.loads(row[2]))
            observed=tuple(draft.marks[n].observed for n in NAMES)
            expected=tuple(draft.marks[n].expected for n in NAMES)
            samples.append(SegmentSample(relative,digest,pixel_hash,row[0],registered,
                                         draft.confirmed,observed,expected,pixels))
    return samples


def unique_samples(samples):
    seen={}
    for sample in samples:
        previous=seen.get(sample.pixel_sha256)
        if previous is not None and previous.observed!=sample.observed:
            raise ValueError("Pixels idênticos com anotações observadas diferentes: "
                             +previous.file+" / "+sample.file)
        seen.setdefault(sample.pixel_sha256,sample)
    return list(seen.values())


def coverage(samples):
    return {name:{"on":sum(s.observed[i]==1 for s in samples),
                  "off":sum(s.observed[i]==0 for s in samples),
                  "unknown":sum(s.observed[i] is None for s in samples)}
            for i,name in enumerate(NAMES)}
