"""Atomic per-geometry support drafts and explicitly committed calibrations."""
import hashlib
import json
import os
from pathlib import Path
import tempfile
from uuid import uuid4

from .fixture_model import FixtureModel


class FixtureStore:
    def __init__(self,root,key):
        if not isinstance(key,str) or not key:
            raise ValueError("Geometria do suporte indisponível.")
        self.path=Path(root)/"fixture"/(hashlib.sha256(key.encode("utf-8")).hexdigest()+".json")
        self.key=key

    def load(self):
        if not self.path.exists():
            return {"version":1,"geometry":self.key,"draft":None,"active":None}
        record=json.loads(self.path.read_text(encoding="utf-8"))
        if (not isinstance(record,dict) or record.get("version")!=1
                or record.get("geometry")!=self.key
                or any(record.get(k) is not None and not isinstance(record[k],dict)
                       for k in ("draft","active"))):
            raise ValueError("Arquivo local do suporte inválido. Referências preservadas.")
        return record

    def _write(self,record):
        self.path.parent.mkdir(parents=True,exist_ok=True)
        tmp=None
        try:
            with tempfile.NamedTemporaryFile(mode="w",encoding="utf-8",dir=self.path.parent,
                                             suffix=".tmp",delete=False) as handle:
                tmp=Path(handle.name)
                json.dump(record,handle,ensure_ascii=False,allow_nan=False,separators=(",",":"))
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(tmp,self.path)
        finally:
            if tmp is not None and tmp.exists():
                tmp.unlink()

    def save_draft(self,config):
        record=self.load()
        record["draft"]=config
        self._write(record)

    def commit(self,config):
        # Validate before replacing active; a bad draft cannot erase it.
        FixtureModel(config)
        record=self.load()
        if record.get("active") is not None and record["active"]!=config:
            self._backup(record)
        record["draft"]=config
        record["active"]=config
        self._write(record)

    def _backup(self,record):
        folder=self.path.parent/"backups"
        folder.mkdir(parents=True,exist_ok=True)
        target=folder/(self.path.stem+"-"+uuid4().hex+".json")
        target.write_text(json.dumps(record,ensure_ascii=False,allow_nan=False),encoding="utf-8")

    def invalidate(self):
        if self.path.exists():
            record=self.load()
            self._backup(record)
            self._write({"version":1,"geometry":self.key,"draft":None,"active":None})
