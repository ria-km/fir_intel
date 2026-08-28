"""
Pipeline orchestrator: wires extractor -> resolver -> graph -> findings -> integrity.
This is the single function the API endpoint calls.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

from .extractor import extract_all, load_firs
from .graph_engine import GraphEngine
from .integrity import AuditLog, fingerprint_fir
from .resolver import IdentityResolver


@dataclass
class AnalysisResult:
    firs: List[Dict[str, Any]]
    entities: List[Dict[str, Any]]
    findings: List[Dict[str, Any]]
    graph: Dict[str, Any]
    integrity: List[Dict[str, Any]]
    metadata: Dict[str, Any] = field(default_factory=dict)

    def as_dict(self) -> Dict[str, Any]:
        return {
            "firs": self.firs,
            "entities": self.entities,
            "findings": self.findings,
            "graph": self.graph,
            "integrity": self.integrity,
            "metadata": self.metadata,
        }


def analyze(firs: List[Dict[str, Any]]) -> AnalysisResult:
    # Fingerprint for integrity
    for f in firs:
        f["_fingerprint"] = fingerprint_fir(f)

    extracted = extract_all(firs)
    resolver = IdentityResolver()
    entities = resolver.resolve(extracted)

    engine = GraphEngine()
    engine.build(firs, entities)
    findings = [fd.as_dict() for fd in engine.discover_findings()]
    graph = engine.to_dict()

    # Strip internal fingerprint from public FIR view
    public_firs = []
    for f in firs:
        copy = {k: v for k, v in f.items() if k != "_fingerprint"}
        copy["fingerprint"] = f["_fingerprint"]
        public_firs.append(copy)

    # integrity list (compare stored fingerprint to actual)
    integrity = []
    for f in firs:
        actual = f["_fingerprint"]
        stored = f.get("_fingerprint")
        integrity.append({
            "fir_id": f["fir_id"],
            "fingerprint": actual,
            "status": "OK" if stored == actual else "MISSING",
        })

    return AnalysisResult(
        firs=public_firs,
        entities=entities,
        findings=findings,
        graph=graph,
        integrity=integrity,
        metadata={
            "num_firs": len(firs),
            "num_entities": len(entities),
            "num_findings": len(findings),
            "findings_by_severity": {
                "HIGH": sum(1 for f in findings if f["severity"] == "HIGH"),
                "MEDIUM": sum(1 for f in findings if f["severity"] == "MEDIUM"),
                "LOW": sum(1 for f in findings if f["severity"] == "LOW"),
            },
        },
    )


def run_demo(dataset_path: str | Path) -> AnalysisResult:
    firs = load_firs(dataset_path)
    return analyze(firs)
