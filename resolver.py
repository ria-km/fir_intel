"""
Identity resolution: merge raw entity mentions that refer to the same real-world
person or object across FIRs.

Strategy
--------
Two-tier match:
  1. HARD match on a high-cardinality identifier (phone, vehicle plate). If two
     mentions share one of these they ARE the same entity.
  2. SOFT match on PERSON names using token-set overlap (handles Rakesh / Raju
     aliasing and R. Kumar <-> Rakesh Kumar).

We emit a "canonical entity" object per cluster plus a confidence score, so the
downstream graph can distinguish strong from weak links.
"""

from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, List, Set, Tuple

from rapidfuzz import fuzz

# Names we want to treat as known aliases (would normally come from a watchlist
# feed; hard-coded here for demo determinism).
KNOWN_ALIASES = {
    "Rakesh Kumar": {"Raju", "Rakesh"},
    "R. Kumar": {"Rakesh Kumar", "Raju"},
    "Raju": {"Rakesh Kumar"},
}

IDENTIFIER_TYPES = {"PHONE", "VEHICLE"}


def _norm_name(s: str) -> str:
    s = s.lower().strip()
    s = re.sub(r"[^a-z\s]", " ", s)
    s = re.sub(r"\s+", " ", s)
    return s.strip()


def _build_alias_groups() -> List[Set[str]]:
    """Merge KNOWN_ALIASES into normalized synonym groups so lookups are
    case-insensitive and work regardless of which name in a group is queried."""
    groups: List[Set[str]] = []
    for key, aliases in KNOWN_ALIASES.items():
        candidate = {_norm_name(key)} | {_norm_name(a) for a in aliases}
        merged = False
        for g in groups:
            if g & candidate:
                g |= candidate
                merged = True
                break
        if not merged:
            groups.append(candidate)
    return groups


_ALIAS_GROUPS = _build_alias_groups()


def _same_alias_group(a_norm: str, b_norm: str) -> bool:
    return any(a_norm in g and b_norm in g for g in _ALIAS_GROUPS)


@dataclass
class CanonicalEntity:
    canonical_id: str
    entity_type: str
    canonical_name: str
    aliases: Set[str] = field(default_factory=set)
    mentions: List[Dict[str, str]] = field(default_factory=list)  # {fir_id, value}
    confidence: float = 1.0

    def as_dict(self) -> Dict[str, Any]:
        return {
            "canonical_id": self.canonical_id,
            "type": self.entity_type,
            "canonical_name": self.canonical_name,
            "aliases": sorted(self.aliases),
            "mentions": self.mentions,
            "mention_count": len(self.mentions),
            "confidence": round(self.confidence, 2),
        }


def _name_tokens(s: str) -> Set[str]:
    return {t for t in _norm_name(s).split() if len(t) >= 3}


def _name_similarity(a: str, b: str) -> float:
    if not a or not b:
        return 0.0
    na, nb = _norm_name(a), _norm_name(b)
    if na == nb:
        return 1.0
    if _same_alias_group(na, nb):
        return 1.0
    # Token-set ratio handles word-order flips ("Rakesh Kumar" vs "Kumar Rakesh")
    return max(fuzz.token_set_ratio(a, b), fuzz.ratio(a, b)) / 100.0


class IdentityResolver:
    def __init__(self, name_match_threshold: float = 0.82):
        self.name_match_threshold = name_match_threshold
        self._clusters: List[CanonicalEntity] = []
        self._id_counter = 0

    def _next_id(self, prefix: str) -> str:
        self._id_counter += 1
        return f"{prefix}-{self._id_counter:03d}"

    # ---- public -----------------------------------------------------------

    def resolve(self, extracted: Dict[str, Dict[str, List[str]]]) -> List[Dict[str, Any]]:
        """Resolve entities across all FIRs. Returns list of canonical dicts."""
        # 1. Hard-identifier clusters (phone, plate)
        for ent_type in IDENTIFIER_TYPES:
            self._cluster_by_identifier(extracted, ent_type)

        # 2. Soft PERSON clusters
        self._cluster_persons(extracted)

        # 3. Other types (LOCATION, CASE_REF, IPC_SECTION): each unique value is its own cluster
        self._cluster_literal(extracted, "LOCATION")
        self._cluster_literal(extracted, "CASE_REF")
        self._cluster_literal(extracted, "IPC_SECTION")

        return [c.as_dict() for c in self._clusters]

    # ---- internal ---------------------------------------------------------

    def _cluster_by_identifier(
        self,
        extracted: Dict[str, Dict[str, List[str]]],
        ent_type: str,
    ) -> None:
        prefix = "P" if ent_type == "PHONE" else "V"
        # Group mentions by raw value
        value_to_firs: Dict[str, List[str]] = defaultdict(list)
        for fir_id, ents in extracted.items():
            for v in ents.get(ent_type, []):
                value_to_firs[v].append(fir_id)

        for value, fir_ids in value_to_firs.items():
            cluster = CanonicalEntity(
                canonical_id=self._next_id(prefix),
                entity_type=ent_type,
                canonical_name=value,
                mentions=[{"fir_id": fid, "value": value} for fid in fir_ids],
                confidence=1.0,
            )
            self._clusters.append(cluster)

    def _cluster_persons(self, extracted: Dict[str, Dict[str, List[str]]]) -> None:
        # Flatten mentions with provenance
        mentions: List[Tuple[str, str, str]] = []  # (fir_id, raw_name, normalized)
        for fir_id, ents in extracted.items():
            for name in ents.get("PERSON", []):
                mentions.append((fir_id, name, _norm_name(name)))

        # Union-Find by similarity
        parent: Dict[int, int] = {i: i for i in range(len(mentions))}

        def find(i: int) -> int:
            while parent[i] != i:
                parent[i] = parent[parent[i]]
                i = parent[i]
            return i

        def union(i: int, j: int) -> None:
            ri, rj = find(i), find(j)
            if ri != rj:
                parent[ri] = rj

        for i in range(len(mentions)):
            for j in range(i + 1, len(mentions)):
                if _name_similarity(mentions[i][2], mentions[j][2]) >= self.name_match_threshold:
                    union(i, j)

        groups: Dict[int, List[int]] = defaultdict(list)
        for i in range(len(mentions)):
            groups[find(i)].append(i)

        for indices in groups.values():
            raw_names = [mentions[i][1] for i in indices]
            # Pick the longest full name as canonical (preserves surname info)
            canonical = max(raw_names, key=lambda n: (len(n.split()), len(n)))
            cluster = CanonicalEntity(
                canonical_id=self._next_id("PER"),
                entity_type="PERSON",
                canonical_name=canonical,
                aliases=set(raw_names) - {canonical},
                mentions=[
                    {"fir_id": mentions[i][0], "value": mentions[i][1]} for i in indices
                ],
                confidence=1.0 if len(raw_names) == 1 else 0.92,
            )
            self._clusters.append(cluster)

    def _cluster_literal(
        self,
        extracted: Dict[str, Dict[str, List[str]]],
        ent_type: str,
    ) -> None:
        prefix = ent_type[0]  # L, C, I
        seen: Dict[str, CanonicalEntity] = {}
        for fir_id, ents in extracted.items():
            for v in ents.get(ent_type, []):
                if v not in seen:
                    seen[v] = CanonicalEntity(
                        canonical_id=self._next_id(prefix),
                        entity_type=ent_type,
                        canonical_name=v,
                        mentions=[],
                        confidence=1.0,
                    )
                seen[v].mentions.append({"fir_id": fir_id, "value": v})
        self._clusters.extend(seen.values())


if __name__ == "__main__":
    from extractor import extract_all, load_firs
    from pathlib import Path

    here = Path(__file__).resolve().parents[2]
    firs = load_firs(here / "data" / "synthetic_firs.json")
    extracted = extract_all(firs)
    resolver = IdentityResolver()
    import json as _json
    print(_json.dumps(resolver.resolve(extracted), indent=2))
