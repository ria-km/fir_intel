"""
Graph construction + hidden connection discovery.

We build a heterogeneous graph:
  Nodes: PERSON, PHONE, VEHICLE, LOCATION, CASE_REF, IPC_SECTION
  Edges: co-mentioned in the same FIR.

"Hidden connection" = a non-trivial path between two canonical entities that
the human investigator wouldn't see by reading one FIR at a time. We surface:
  - shared identifier (phone / vehicle) across different FIRs
  - co-accused in 2+ FIRs
  - same IPC section pattern in 2+ FIRs involving the same person cluster
  - witness in one FIR becoming accused in another (role flip)

Each finding carries an explanation string and a confidence score.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Set, Tuple

import networkx as nx


@dataclass
class Finding:
    finding_id: str
    severity: str  # LOW / MEDIUM / HIGH
    confidence: float
    title: str
    explanation: str
    involved_entities: List[str] = field(default_factory=list)
    fir_ids: List[str] = field(default_factory=list)
    evidence_refs: List[str] = field(default_factory=list)

    def as_dict(self) -> Dict[str, Any]:
        return {
            "finding_id": self.finding_id,
            "severity": self.severity,
            "confidence": round(self.confidence, 2),
            "title": self.title,
            "explanation": self.explanation,
            "involved_entities": self.involved_entities,
            "fir_ids": sorted(set(self.fir_ids)),
            "evidence_refs": sorted(set(self.evidence_refs)),
        }


class GraphEngine:
    def __init__(self) -> None:
        self.graph = nx.Graph()

    # ---- graph construction ----------------------------------------------

    def build(
        self,
        firs: List[Dict[str, Any]],
        entities: List[Dict[str, Any]],
    ) -> None:
        # Index entities by canonical_id
        ent_by_id = {e["canonical_id"]: e for e in entities}

        # Index FIRs
        fir_by_id = {f["fir_id"]: f for f in firs}

        # Add entity nodes
        for e in entities:
            self.graph.add_node(
                e["canonical_id"],
                type=e["type"],
                name=e["canonical_name"],
                mention_count=e["mention_count"],
                confidence=e["confidence"],
            )

        # Add FIR nodes (so we can model "mentioned together in FIR X")
        for f in firs:
            self.graph.add_node(f["fir_id"], type="FIR", name=f["fir_id"])

        # Index entities by raw value -> canonical_id, scoped per FIR
        per_fir_value_to_entity: Dict[str, Dict[str, Set[str]]] = defaultdict(lambda: defaultdict(set))
        for e in entities:
            for m in e["mentions"]:
                per_fir_value_to_entity[m["fir_id"]][m["value"]].add(e["canonical_id"])

        # Edges: entity <-> entity (co-mentioned in same FIR)
        # Edges: FIR <-> entity (mentioned in)
        for fir_id, value_map in per_fir_value_to_entity.items():
            canonical_ids_in_fir: Set[str] = set()
            for value, cids in value_map.items():
                for cid in cids:
                    canonical_ids_in_fir.add(cid)
                    if not self.graph.has_edge(fir_id, cid):
                        self.graph.add_edge(fir_id, cid, kind="mentioned_in")

            # pairwise entity co-mention edges
            cids = sorted(canonical_ids_in_fir)
            for i in range(len(cids)):
                for j in range(i + 1, len(cids)):
                    a, b = cids[i], cids[j]
                    if self.graph.has_edge(a, b):
                        # accumulate firs where they co-occur
                        d = self.graph.get_edge_data(a, b)
                        d["fir_ids"].add(fir_id)
                        d["weight"] += 1
                    else:
                        self.graph.add_edge(
                            a, b,
                            kind="co_mentioned",
                            fir_ids={fir_id},
                            weight=1,
                        )

        # Attach metadata for explainability
        self.firs = firs
        self.ent_by_id = ent_by_id
        self.fir_by_id = fir_by_id

    # ---- hidden connection discovery -------------------------------------

    def discover_findings(self) -> List[Finding]:
        findings: List[Finding] = []
        self._fcounter = 0

        def next_id() -> str:
            self._fcounter += 1
            return f"FND-{self._fcounter:03d}"

        # 1. Shared identifier (phone / vehicle) across FIRs (multi-hop person
        #    linkage).
        for ent_id in self.ent_by_id:
            ent = self.ent_by_id[ent_id]
            if ent["type"] not in ("PHONE", "VEHICLE"):
                continue
            if ent["mention_count"] < 2:
                continue
            fir_ids = sorted({m["fir_id"] for m in ent["mentions"]})
            connected_people = self._neighbors_of_type(ent_id, "PERSON")
            if not connected_people:
                continue
            severity = "HIGH" if ent["type"] == "PHONE" and len(connected_people) >= 2 else "MEDIUM"
            evidence_refs = self._evidence_for_firs(fir_ids)
            findings.append(
                Finding(
                    finding_id=next_id(),
                    severity=severity,
                    confidence=0.95,
                    title=(
                        f"Same {ent['type'].lower()} '{ent['canonical_name']}' links "
                        f"{len(connected_people)} person cluster(s) across "
                        f"{len(fir_ids)} FIRs"
                    ),
                    explanation=(
                        f"The {ent['type'].lower()} {ent['canonical_name']} appears in "
                        f"FIRs {', '.join(fir_ids)} and ties the following person "
                        f"entities: {', '.join(connected_people)}. Any one FIR looked "
                        f"isolated; the shared identifier reveals a cross-case pattern."
                    ),
                    involved_entities=[ent_id] + connected_people,
                    fir_ids=fir_ids,
                    evidence_refs=evidence_refs,
                )
            )

        # 2. PERSON appearing as accused in 2+ FIRs
        for ent_id, ent in self.ent_by_id.items():
            if ent["type"] != "PERSON":
                continue
            # Find FIRs where this person is accused (via the FIR's accused list)
            accused_in = []
            witness_in = []
            for fid, f in self.fir_by_id.items():
                raw_names = [ent["canonical_name"]] + list(ent.get("aliases", []))
                if any(self._name_matches(n, f.get("accused", [])) for n in raw_names):
                    accused_in.append(fid)
                elif any(self._name_matches(n, f.get("witnesses", [])) for n in raw_names):
                    witness_in.append(fid)

            if len(accused_in) >= 2:
                evidence_refs = self._evidence_for_firs(accused_in)
                findings.append(
                    Finding(
                        finding_id=next_id(),
                        severity="HIGH",
                        confidence=0.9,
                        title=(
                            f"Recurring accused: '{ent['canonical_name']}' is named "
                            f"as accused in {len(accused_in)} FIRs"
                        ),
                        explanation=(
                            f"{ent['canonical_name']} appears as accused in "
                            f"{', '.join(accused_in)}. Aliases observed: "
                            f"{', '.join(ent.get('aliases', [])) or '(none)'}. "
                            f"Treating these as the same individual is supported by "
                            f"name normalization + shared identifiers."
                        ),
                        involved_entities=[ent_id],
                        fir_ids=accused_in,
                        evidence_refs=evidence_refs,
                    )
                )

            # 3. Role flip: witness in one FIR, accused in another
            if accused_in and witness_in:
                evidence_refs = self._evidence_for_firs(accused_in + witness_in)
                findings.append(
                    Finding(
                        finding_id=next_id(),
                        severity="HIGH",
                        confidence=0.88,
                        title=(
                            f"Role flip: '{ent['canonical_name']}' is a witness in "
                            f"{', '.join(witness_in)} but accused in "
                            f"{', '.join(accused_in)}"
                        ),
                        explanation=(
                            "A witness in one case turning accused in another is a "
                            "common pattern in collusion. The flipped role suggests "
                            "the witness may have had prior knowledge or involvement."
                        ),
                        involved_entities=[ent_id],
                        fir_ids=sorted(set(accused_in + witness_in)),
                        evidence_refs=evidence_refs,
                    )
                )

        # 4. Co-accused (two distinct persons connected through FIRs they share)
        seen_pairs: Set[Tuple[str, str]] = set()
        for ent_id, ent in self.ent_by_id.items():
            if ent["type"] != "PERSON":
                continue
            for other_id, other in self.ent_by_id.items():
                if other["type"] != "PERSON" or other_id == ent_id:
                    continue
                pair = tuple(sorted([ent_id, other_id]))
                if pair in seen_pairs:
                    continue
                shared_firs = sorted(
                    self._shared_firs(ent_id, other_id)
                )
                if len(shared_firs) >= 1 and self._co_accused(pair, shared_firs):
                    seen_pairs.add(pair)
                    findings.append(
                        Finding(
                            finding_id=next_id(),
                            severity="MEDIUM",
                            confidence=0.78,
                            title=(
                                f"Co-accused link: '{ent['canonical_name']}' and "
                                f"'{other['canonical_name']}' co-occur in {len(shared_firs)} FIR(s)"
                            ),
                            explanation=(
                                f"Both persons are named as accused in "
                                f"{', '.join(shared_firs)}. Joint presence in multiple "
                                f"cases is a strong collaboration signal."
                            ),
                            involved_entities=[pair[0], pair[1]],
                            fir_ids=shared_firs,
                            evidence_refs=self._evidence_for_firs(shared_firs),
                        )
                    )

        # 5. Same IPC section reused across FIRs involving the same person
        ipc_groups: Dict[str, List[str]] = defaultdict(list)
        for fid, f in self.fir_by_id.items():
            for ipc in f.get("ipc_sections", []):
                ipc_groups[ipc].append(fid)

        for ipc, fids in ipc_groups.items():
            if len(fids) < 2:
                continue
            # Find persons accused in 2+ of these FIRs
            for ent_id, ent in self.ent_by_id.items():
                if ent["type"] != "PERSON":
                    continue
                hits = [fid for fid in fids if self._name_matches_any_alias(ent, fid, role="accused")]
                if len(hits) >= 2:
                    findings.append(
                        Finding(
                            finding_id=next_id(),
                            severity="MEDIUM",
                            confidence=0.72,
                            title=(
                                f"Modus operandi repeat: '{ent['canonical_name']}' "
                                f"linked to IPC {ipc} in {len(hits)} FIRs"
                            ),
                            explanation=(
                                f"{ent['canonical_name']} is accused under IPC "
                                f"{ipc} in {', '.join(hits)}. Repeated use of the "
                                f"same section suggests a stable modus operandi."
                            ),
                            involved_entities=[ent_id],
                            fir_ids=hits,
                            evidence_refs=self._evidence_for_firs(hits),
                        )
                    )

        return findings

    # ---- helpers ----------------------------------------------------------

    def _neighbors_of_type(self, node_id: str, ntype: str) -> List[str]:
        out = []
        for nbr in self.graph.neighbors(node_id):
            if self.graph.nodes[nbr].get("type") == ntype:
                out.append(nbr)
        return out

    def _shared_firs(self, a: str, b: str) -> Set[str]:
        if not self.graph.has_edge(a, b):
            return set()
        return set(self.graph.get_edge_data(a, b).get("fir_ids", set()))

    def _name_matches(self, name: str, candidates: List[str]) -> bool:
        from .resolver import _name_similarity, _norm_name
        n = _norm_name(name)
        for c in candidates or []:
            if _name_similarity(n, _norm_name(c)) >= 0.82:
                return True
        return False

    def _name_matches_any_alias(self, ent: Dict[str, Any], fid: str, role: str) -> bool:
        f = self.fir_by_id.get(fid, {})
        names = [ent["canonical_name"]] + list(ent.get("aliases", []))
        pool = f.get("accused", []) if role == "accused" else f.get("witnesses", [])
        return any(self._name_matches(n, pool) for n in names)

    def _co_accused(self, pair: Tuple[str, str], fids: List[str]) -> bool:
        a, b = pair
        for fid in fids:
            f = self.fir_by_id[fid]
            names_a = [self.ent_by_id[a]["canonical_name"]] + list(
                self.ent_by_id[a].get("aliases", [])
            )
            names_b = [self.ent_by_id[b]["canonical_name"]] + list(
                self.ent_by_id[b].get("aliases", [])
            )
            hit_a = any(self._name_matches(n, f.get("accused", [])) for n in names_a)
            hit_b = any(self._name_matches(n, f.get("accused", [])) for n in names_b)
            if hit_a and hit_b:
                return True
        return False

    def _evidence_for_firs(self, fids: List[str]) -> List[str]:
        out: List[str] = []
        for fid in fids:
            f = self.fir_by_id.get(fid, {})
            for e in f.get("evidence", []):
                out.append(f"{fid}: {e}")
        return out

    # ---- serialization ----------------------------------------------------

    def to_dict(self) -> Dict[str, Any]:
        nodes = []
        for n, attrs in self.graph.nodes(data=True):
            nodes.append({"id": n, **attrs})
        edges = []
        for u, v, attrs in self.graph.edges(data=True):
            edges.append({
                "source": u, "target": v, **attrs,
                "fir_ids": sorted(attrs.get("fir_ids", set())),
            })
        return {"nodes": nodes, "edges": edges}
