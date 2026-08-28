"""
Evidence integrity + investigator audit log.

For each FIR we compute a SHA-256 fingerprint over (id, narrative, evidence list).
Any later change to a FIR will break the fingerprint and surface as TAMPERED.

We also record every investigator action in an append-only JSONL audit log,
chain-linked: each entry's hash includes the previous entry's hash (Merkle-lite).
"""

from __future__ import annotations

import hashlib
import json
import os
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional


def fingerprint_fir(fir: Dict[str, Any]) -> str:
    """Stable SHA-256 over canonicalised FIR fields."""
    payload = {
        "fir_id": fir.get("fir_id", ""),
        "date": fir.get("date", ""),
        "station": fir.get("station", ""),
        "complainant": fir.get("complainant", ""),
        "narrative": fir.get("narrative", "").strip(),
        "evidence": sorted(fir.get("evidence", [])),
        "accused": sorted(fir.get("accused", [])),
        "witnesses": sorted(fir.get("witnesses", [])),
        "ipc_sections": sorted(fir.get("ipc_sections", [])),
    }
    blob = json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(blob).hexdigest()


def verify_firs(firs: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Return per-FIR integrity status."""
    out = []
    for f in firs:
        stored = f.get("_fingerprint")
        actual = fingerprint_fir(f)
        out.append({
            "fir_id": f["fir_id"],
            "stored_fingerprint": stored,
            "actual_fingerprint": actual,
            "status": "OK" if stored == actual else
                      "MISSING" if stored is None else "TAMPERED",
        })
    return out


# ----- audit log ---------------------------------------------------------

@dataclass
class AuditEntry:
    timestamp: str
    actor: str
    action: str
    target: str
    notes: str = ""
    prev_hash: str = ""
    entry_hash: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


class AuditLog:
    """Append-only JSONL audit log with chained hashes."""

    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if not self.path.exists():
            self.path.write_text("", encoding="utf-8")
        self._last_hash = self._tail_hash()

    def _tail_hash(self) -> str:
        if not self.path.exists() or self.path.stat().st_size == 0:
            return "0" * 64
        last_line = ""
        with self.path.open("rb") as f:
            f.seek(0, os.SEEK_END)
            size = f.tell()
            block = 1024
            while size > 0:
                read_size = min(block, size)
                f.seek(size - read_size)
                chunk = f.read(read_size)
                lines = chunk.splitlines()
                if lines:
                    last_line = lines[-1].decode("utf-8", errors="ignore")
                    if last_line.strip():
                        break
                size -= read_size
                block *= 2
            else:
                last_line = ""
        if not last_line.strip():
            return "0" * 64
        try:
            entry = json.loads(last_line)
            return entry.get("entry_hash", "0" * 64)
        except json.JSONDecodeError:
            return "0" * 64

    def append(self, actor: str, action: str, target: str, notes: str = "") -> AuditEntry:
        entry = AuditEntry(
            timestamp=time.strftime("%Y-%m-%dT%H:%M:%S"),
            actor=actor,
            action=action,
            target=target,
            notes=notes,
            prev_hash=self._last_hash,
        )
        # Hash only the fields that exist before entry_hash itself is known,
        # so this matches exactly what verify_chain() recomputes later.
        payload = {k: v for k, v in entry.to_dict().items() if k != "entry_hash"}
        blob = json.dumps(payload, sort_keys=True).encode("utf-8")
        entry.entry_hash = hashlib.sha256(blob).hexdigest()
        with self.path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(entry.to_dict()) + "\n")
        self._last_hash = entry.entry_hash
        return entry

    def read_all(self) -> List[Dict[str, Any]]:
        if not self.path.exists() or self.path.stat().st_size == 0:
            return []
        out = []
        with self.path.open("r", encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    out.append(json.loads(line))
        return out

    def verify_chain(self) -> Dict[str, Any]:
        entries = self.read_all()
        prev = "0" * 64
        for i, e in enumerate(entries):
            stored_hash = e.get("entry_hash", "")
            stored_prev = e.get("prev_hash", "")
            payload = {k: v for k, v in e.items() if k != "entry_hash"}
            blob = json.dumps(payload, sort_keys=True).encode("utf-8")
            recomputed = hashlib.sha256(blob).hexdigest()
            if stored_hash != recomputed or stored_prev != prev:
                return {
                    "valid": False,
                    "broken_at_index": i,
                    "broken_entry": e,
                }
            prev = stored_hash
        return {"valid": True, "entries": len(entries)}
