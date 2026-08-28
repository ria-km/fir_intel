"""
Synthetic FIR dataset generator.
Creates overlapping FIRs so the demo shows real hidden connections.
Names are intentionally varied (Rakesh / R. Kumar / Rakesh Kumar) to exercise
identity resolution.
"""

from __future__ import annotations

import json
import os
import random
from pathlib import Path

random.seed(7)

# Hidden network we want the system to surface:
#   Rakesh Kumar (alias Raju) - links FIR-001 (theft), FIR-003 (fraud),
#                              FIR-007 (cybercrime)
#   Same phone +91-98xxxx-22110 appears across FIR-001 and FIR-004
#   Same vehicle KA-01-HH-1234 appears across FIR-002 and FIR-005
#   Witness "Priya Sharma" in FIR-002 is actually accused in FIR-006 (hidden link)

FIRS = [
    {
        "fir_id": "FIR-2024-001",
        "date": "2024-03-12",
        "station": "MG Road, Bengaluru",
        "ipc_sections": ["379", "411"],
        "complainant": "Suresh Iyer",
        "narrative": (
            "Complainant Suresh Iyer reports theft of a laptop from his car parked "
            "outside the MG Road mall on 11-Mar-2024 at night. A suspect identified "
            "as Rakesh Kumar (alias Raju) was seen on CCTV breaking the window. "
            "He used phone number +91-98xxx-22110 to call an accomplice. "
            "Vehicle used: white Swift Dzire, plate KA-05-AB-4421."
        ),
        "accused": ["Rakesh Kumar"],
        "witnesses": ["Mall security guard"],
        "evidence": ["CCTV clip mall_cam_03.mp4", "Broken glass fragments"],
    },
    {
        "fir_id": "FIR-2024-002",
        "date": "2024-04-02",
        "station": "Indiranagar, Bengaluru",
        "ipc_sections": ["420", "406"],
        "complainant": "Anita Desai",
        "narrative": (
            "Complainant Anita Desai was cheated of Rs 4.2 lakh by a person calling "
            "himself R. Kumar who promised a high-return investment. He drove a "
            "white Swift Dzire bearing KA-01-HH-1234. The transaction was coordinated "
            "via phone +91-98xxx-22110. Witness Priya Sharma saw the accused hand over "
            "documents at a cafe in Indiranagar."
        ),
        "accused": ["R. Kumar"],
        "witnesses": ["Priya Sharma"],
        "evidence": ["Bank transfer receipt", "Cafe CCTV"],
    },
    {
        "fir_id": "FIR-2024-003",
        "date": "2024-05-19",
        "station": "Cyber Crime, Bengaluru",
        "ipc_sections": ["66D", "420"],
        "complainant": "Vikram Reddy",
        "narrative": (
            "Complainant received a phishing link from WhatsApp number +91-98xxx-22110 "
            "and lost Rs 1.8 lakh. The sender identified himself as Raju and asked "
            "for OTP. Number traced to an individual named Rakesh Kumar, r/o "
            "Whitefield, Bengaluru."
        ),
        "accused": ["Raju"],
        "witnesses": [],
        "evidence": ["Screenshot of chat", "Bank transaction log"],
    },
    {
        "fir_id": "FIR-2024-004",
        "date": "2024-06-08",
        "station": "Koramangala, Bengaluru",
        "ipc_sections": ["323", "504"],
        "complainant": "Mohammed Faisal",
        "narrative": (
            "Minor altercation at a pub. The main aggressor used phone +91-98xxx-22110 "
            "and fled in an auto. No vehicle plate captured. The person is locally "
            "known as Raju."
        ),
        "accused": ["Raju"],
        "witnesses": ["Bouncer"],
        "evidence": ["Pub CCTV"],
    },
    {
        "fir_id": "FIR-2024-005",
        "date": "2024-06-22",
        "station": "Whitefield, Bengaluru",
        "ipc_sections": ["379"],
        "complainant": "Karthik Nair",
        "narrative": (
            "Bike theft from apartment basement. Vehicle was a black Royal Enfield, "
            "plate KA-01-HH-1234. Witnesses describe a thin man in a helmet. "
            "No clear face captured."
        ),
        "accused": ["Unknown"],
        "witnesses": ["Apartment security"],
        "evidence": ["Basement CCTV"],
    },
    {
        "fir_id": "FIR-2024-006",
        "date": "2024-07-04",
        "station": "HSR Layout, Bengaluru",
        "ipc_sections": ["498A", "506"],
        "complainant": "Ramesh Gowda",
        "narrative": (
            "Dowry harassment complaint filed by the husband of Priya Sharma. "
            "Accused is Priya Sharma (wife). Allegations of repeated demands for "
            "cash and threats via phone +91-99xxx-77821. Priya's family claims "
            "this is retaliation for her witnessing the R. Kumar fraud case."
        ),
        "accused": ["Priya Sharma"],
        "witnesses": ["Ramesh Gowda"],
        "evidence": ["WhatsApp screenshots", "Audio recording"],
    },
    {
        "fir_id": "FIR-2024-007",
        "date": "2024-07-18",
        "station": "Electronic City, Bengaluru",
        "ipc_sections": ["66C", "379"],
        "complainant": "Naveen Krishnan",
        "narrative": (
            "Identity theft using Aadhaar card. The perpetrator used credentials "
            "obtained from an unknown source to open a bank account. The mule account "
            "received Rs 2.3 lakh from the +91-98xxx-22110 number. Investigation "
            "traces the mule to one Rakesh Kumar alias Raju, resident of Whitefield."
        ),
        "accused": ["Rakesh Kumar alias Raju"],
        "witnesses": [],
        "evidence": ["Bank KYC documents", "Aadhaar misuse report"],
    },
]


def build_dataset(output_path: str | Path) -> Path:
    out = Path(output_path)
    out.write_text(json.dumps(FIRS, indent=2), encoding="utf-8")
    return out


if __name__ == "__main__":
    here = Path(__file__).resolve().parent
    target = here / "synthetic_firs.json"
    build_dataset(target)
    print(f"Wrote {len(FIRS)} synthetic FIRs -> {target}")
