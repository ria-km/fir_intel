"""
Entity extraction for FIR text.

We intentionally avoid a heavyweight NER model so the demo is fast and offline.
Regex + heuristic rules cover what we need:
  PERSON       - explicit 'accused' / 'witnesses' fields plus title-cased
                 two-token phrases in the narrative.
  PHONE        - +91 / 0xxxxxxx patterns.
  VEHICLE      - Indian plate format (e.g. KA-01-HH-1234).
  LOCATION     - Bengaluru localities from a small known list.
  CASE_REF     - FIR IDs and IPC section numbers.

Returns a dict: { fir_id -> { entity_type: [values] } }.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Dict, List

PERSON_TITLE_RE = re.compile(
    r"\b(?:Mr|Mrs|Ms|Dr|Shri|Smt)\.?\s+([A-Z][a-z]+(?:\s+[A-Z][a-z]+){0,2})"
)
PHONE_RE = re.compile(r"(?:\+91[-\s]?|0)?[6-9]\d{1,2}[-\s]?x{2,4}[-\s]?\d{4,6}")
PLATE_RE = re.compile(r"\b([A-Z]{2}-\d{2}-[A-Z]{2}-\d{4})\b")
ALIAS_SPLIT_RE = re.compile(r"\s+alias\s+", re.I)
FIR_ID_RE = re.compile(r"\bFIR-\d{4}-\d{3,4}\b")
IPC_RE = re.compile(r"\b(?:Section\s+)?(\d{2,3}[A-Z]?)\s+IPC\b", re.I)

KNOWN_LOCALITIES = {
    "Bengaluru",
    "Whitefield",
    "Indiranagar",
    "Koramangala",
    "HSR Layout",
    "Electronic City",
    "MG Road",
}

# Names we never want to treat as accused (stop words / common nouns)
STOP_PHRASES = {
    "Royal Enfield",
    "Swift Dzire",
    "Section",
    "Fir",
    "Whatsapp Number",
    "Phone Number",
}


def _is_probably_name(span: str) -> bool:
    if span in STOP_PHRASES:
        return False
    if span in KNOWN_LOCALITIES:
        return False
    # Match plates & phones leaked into name regex
    if PLATE_RE.match(span) or PHONE_RE.match(span) or FIR_ID_RE.match(span):
        return False
    return True


def _split_alias_names(raw: str) -> List[str]:
    """'Rakesh Kumar alias Raju' -> ['Rakesh Kumar', 'Raju'] so each name in an
    'X alias Y' mention is captured individually instead of being dropped for
    not looking like a single person's name."""
    return [part.strip() for part in ALIAS_SPLIT_RE.split(raw) if part.strip()]


def extract_from_fir(fir: Dict[str, Any]) -> Dict[str, List[str]]:
    narrative = fir.get("narrative", "")
    text = " ".join([fir.get("complainant", ""), narrative])

    people: List[str] = []
    for src in (fir.get("accused", []) or []) + (fir.get("witnesses", []) or []):
        if not src:
            continue
        for part in _split_alias_names(src):
            if _is_probably_name(part):
                people.append(part)

    # Heuristic: look for "the accused <Name>" / "suspect <Name>" in narrative.
    accused_in_text = re.findall(
        r"(?:accused|suspect|perpetrator|individual)\s+([A-Z][a-z]+(?:\s+[A-Z][a-z]+){0,2})",
        narrative,
    )
    people.extend(a.strip() for a in accused_in_text if _is_probably_name(a))

    # Also catch title-prefixed names and bare capitalised 2-token names.
    for m in PERSON_TITLE_RE.findall(text):
        if _is_probably_name(m):
            people.append(m.strip())

    # Filter to names that look like a real person: at least one common-surname pattern.
    def looks_like_person(s: str) -> bool:
        parts = s.split()
        if not 1 <= len(parts) <= 3:
            return False
        return all(p[0].isupper() and p[1:].islower() and len(p) >= 3 for p in parts)

    persons = [p for p in dict.fromkeys(people) if looks_like_person(p)]

    phones = sorted(set(PHONE_RE.findall(narrative)))
    plates = sorted(set(PLATE_RE.findall(narrative)))
    fir_ids = sorted(set(FIR_ID_RE.findall(narrative + " " + fir.get("fir_id", ""))))
    ipc_sections = sorted(set(IPC_RE.findall(narrative)))
    locations = sorted(loc for loc in KNOWN_LOCALITIES if loc in narrative)

    return {
        "PERSON": persons,
        "PHONE": phones,
        "VEHICLE": plates,
        "CASE_REF": fir_ids,
        "IPC_SECTION": ipc_sections,
        "LOCATION": locations,
    }


def extract_all(firs: List[Dict[str, Any]]) -> Dict[str, Dict[str, List[str]]]:
    return {fir["fir_id"]: extract_from_fir(fir) for fir in firs}


def load_firs(path: str | Path) -> List[Dict[str, Any]]:
    return json.loads(Path(path).read_text(encoding="utf-8"))


if __name__ == "__main__":
    here = Path(__file__).resolve().parents[2]
    firs = load_firs(here / "data" / "synthetic_firs.json")
    out = extract_all(firs)
    print(json.dumps(out, indent=2))
