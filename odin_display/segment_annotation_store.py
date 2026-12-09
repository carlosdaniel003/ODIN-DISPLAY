"""Versioned local annotation database. No camera, Qt or model dependencies."""
from contextlib import closing
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import sqlite3

import cv2
import numpy as np

from .segment_annotation import Draft, Mark, NAMES, STATES, initial_draft, list_crops
from .segment_geometry import SIZE

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DB = ROOT / "reports" / "segment_annotations" / "annotations.sqlite3"
SCHEMA = "odin-segment-annotations-v1"


def load_crop(path):
    raw = Path(path).read_bytes()
    image = cv2.imdecode(np.frombuffer(raw,np.uint8),cv2.IMREAD_COLOR)
    if image is None or image.shape[:2] != SIZE:
        raise ValueError("PNG inválido ou recorte diferente de 660 × 200.")
    values = image.max(axis=2)
    return raw, values, sha256(raw).hexdigest(), sha256(str(values.shape).encode()+values.tobytes()).hexdigest()


def encode(draft, registered):
    if tuple(draft.marks) != NAMES or type(registered) is not bool or type(draft.confirmed) is not bool:
        raise ValueError("Contrato de anotação inválido.")
    rows = []
    for name, mark in draft.marks.items():
        if mark.state not in STATES or mark.origin not in ("suggested","manual"):
            raise ValueError("Estado ou origem inválida.")
        x,y,w,h = mark.rect
        if (any(type(v) is not int for v in (x,y,w,h)) or min(x,y)<0
                or min(w,h)<3 or x+w>SIZE[1] or y+h>SIZE[0]):
            raise ValueError("Retângulo inválido.")
        rows.append({"segment":name,"state":mark.state,"rect":list(mark.rect),
                     "origin":mark.origin,"observed":mark.observed,"expected":mark.expected})
    return {"schema":SCHEMA,"size":[SIZE[1],SIZE[0]],"registered":registered,
            "human_reviewed":draft.confirmed,"segments":rows}


def decode(payload):
    if payload["schema"] != SCHEMA or payload["size"] != [SIZE[1],SIZE[0]]:
        raise ValueError("Versão de anotação incompatível.")
    rows = payload["segments"]
    if tuple(r["segment"] for r in rows) != NAMES:
        raise ValueError("Lista de segmentos incompatível.")
    marks = {r["segment"]:Mark(r["state"],tuple(r["rect"]),r["origin"]) for r in rows}
    draft = Draft(marks,payload["human_reviewed"])
    if encode(draft,payload["registered"]) != payload:
        raise ValueError("Anotação inconsistente.")
    return draft,payload["registered"]


class AnnotationStore:
    """Append-only revisions, with an optimistic lock for concurrent editors."""
    def __init__(self,dataset,db=DEFAULT_DB):
        self.dataset=Path(dataset).resolve()
        self.db=Path(db).resolve()
        if self.db.is_relative_to(self.dataset):
            raise ValueError("Banco deve ficar fora do dataset.")
        self.db.parent.mkdir(parents=True,exist_ok=True)
        with closing(self._connect()) as con, con:
            con.execute("""CREATE TABLE IF NOT EXISTS annotations (
                id INTEGER PRIMARY KEY, dataset TEXT NOT NULL, path TEXT NOT NULL,
                file_sha256 TEXT NOT NULL, pixel_sha256 TEXT NOT NULL,
                method TEXT NOT NULL, payload TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)""")
            con.execute("""CREATE INDEX IF NOT EXISTS annotation_identity
                ON annotations(dataset,path,file_sha256,id)""")

    def _connect(self):
        return sqlite3.connect(self.db,timeout=10)

    def _key(self,relative,digest):
        path=(self.dataset/relative).resolve()
        if not path.is_relative_to(self.dataset):
            raise ValueError("Foto fora do dataset.")
        return str(self.dataset),path.relative_to(self.dataset).as_posix(),digest

    @staticmethod
    def _latest(con,key):
        return con.execute("""SELECT id,pixel_sha256,payload FROM annotations
            WHERE dataset=? AND path=? AND file_sha256=? ORDER BY id DESC LIMIT 1""",key).fetchone()

    def load(self,relative,digest,pixel_hash):
        with closing(self._connect()) as con:
            row=self._latest(con,self._key(relative,digest))
        if row is None:
            return None
        if row[1]!=pixel_hash:
            raise ValueError("Hash de pixels incompatível.")
        draft,registered=decode(json.loads(row[2]))
        return row[0],draft,registered

    def save(self,relative,digest,pixel_hash,draft,registered,*,expected_revision,method):
        if method not in ("automatic","manual_edit","manual_confirmation","undo"):
            raise ValueError("Método inválido.")
        if method=="automatic" and (draft.confirmed or any(m.origin!="suggested" for m in draft.marks.values())):
            raise ValueError("Geração automática não pode simular revisão humana.")
        key=self._key(relative,digest)
        payload=json.dumps(encode(draft,registered),ensure_ascii=False,allow_nan=False)
        if sha256((self.dataset/key[1]).read_bytes()).hexdigest()!=digest:
            raise ValueError("Foto mudou; reabra antes de salvar.")
        with closing(self._connect()) as con, con:
            con.execute("BEGIN IMMEDIATE")
            row=self._latest(con,key)
            actual=None if row is None else row[0]
            if actual!=expected_revision:
                raise ValueError("Anotação modificada em outra sessão; reabra a foto.")
            cursor=con.execute("""INSERT INTO annotations
                (dataset,path,file_sha256,pixel_sha256,method,payload)
                VALUES (?,?,?,?,?,?)""",(*key,pixel_hash,method,payload))
            return cursor.lastrowid


def generate_all(store, progress=lambda done,total:None):
    paths=list_crops(store.dataset)
    result={"total":len(paths),"generated":0,"preserved":0,"errors":[],
            "observed":0,"unknown":0,"expected":0,"missing":0,"extra":0,
            "unregistered":0,"human_reviewed":0}
    for i,path in enumerate(paths):
        relative=path.relative_to(store.dataset).as_posix()
        try:
            _,values,digest,pixel_hash=load_crop(path)
            current=store.load(relative,digest,pixel_hash)
            if current is None:
                draft,registered=initial_draft(values,relative,store.dataset)
                # OFF folder is evidence of the intended pattern, not observed light.
                # Only an entirely dark image permits automatic observed OFF labels
                # without registration; nominal boxes are flagged unregistered.
                if (Path(relative).parts[0].upper()=="01_OK_OFF"
                        and not registered and int(values.max())<=130):
                    draft.marks={name:Mark("off",mark.rect) for name,mark in draft.marks.items()}
                store.save(relative,digest,pixel_hash,draft,registered,
                           expected_revision=None,method="automatic")
                result["generated"]+=1
            else:
                _,draft,registered=current
                result["preserved"]+=1
            result["observed"]+=draft.observed_count
            result["unknown"]+=len(NAMES)-draft.observed_count
            result["expected"]+=sum(m.expected is not None for m in draft.marks.values())
            result["missing"]+=sum(m.state=="missing" for m in draft.marks.values())
            result["extra"]+=sum(m.state=="extra" for m in draft.marks.values())
            result["unregistered"]+=not registered
            result["human_reviewed"]+=draft.confirmed
        except (OSError,ValueError,KeyError,TypeError,sqlite3.Error,cv2.error) as exc:
            result["errors"].append({"file":relative,"error":str(exc)})
        progress(i+1,len(paths))
    return result


def write_summary(store,result):
    """Write an immutable batch summary outside the industrial dataset."""
    stamp=datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S_%f")
    path=store.db.parent/f"generation_{stamp}.json"
    with path.open("x",encoding="utf-8") as handle:
        json.dump({"schema":"odin-segment-generation-v1","dataset":str(store.dataset),
                   "database":str(store.db),"experimental_only":True,
                   "independent_validation":False,**result},handle,
                  ensure_ascii=False,indent=2,allow_nan=False)
    return path


def main():
    try:
        store=AnnotationStore(ROOT/"dataset")
        result=generate_all(store)
        report=write_summary(store,result)
        print(json.dumps(result,ensure_ascii=False,indent=2))
        print("Relatório:",report)
        return 1 if result["errors"] or not result["total"] else 0
    except (OSError,ValueError,sqlite3.Error) as exc:
        print("ERRO:",exc)
        return 2


if __name__=="__main__":
    raise SystemExit(main())
