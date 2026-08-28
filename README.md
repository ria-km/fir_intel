# FIR Intel — Investigative Graph Demo

A hackathon-ready demo that turns a pile of First Information Reports (FIRs)
into a connected evidence graph and surfaces hidden cross-case connections a
human investigator would miss.

Pipeline (one click):

```
Upload FIR  →  Extract entities  →  Resolve duplicate identity
            →  Generate graph  →  Find hidden connection
            →  Explain why it was flagged  →  Verify evidence integrity
            →  Record investigator action
```

---

## 1. Setup (5 minutes)

```bash
# from project root
cd fir-intel
python -m venv .venv
# Windows:
.venv\Scripts\activate
# macOS/Linux:
source .venv/bin/activate

pip install -r backend/requirements.txt
```

That's it — no spaCy model downloads, no GPU. The synthetic dataset is bundled.

## 2. Run

```bash
cd backend
python -m uvicorn app.main:app --host 0.0.0.0 --port 8000
```

Open <http://localhost:8000>. The frontend loads and the "Run Demo" button
auto-fires against the bundled synthetic dataset.

To upload your own FIRs, click **Upload FIR** and choose a `.json` file. The
file can be a single FIR object or a JSON array. Minimum schema:

```json
{
  "fir_id": "FIR-2024-099",
  "date": "2024-08-01",
  "station": "Andheri, Mumbai",
  "ipc_sections": ["379"],
  "complainant": "Rohit Sharma",
  "accused": ["Unknown"],
  "witnesses": [],
  "narrative": "On 31-Jul-2024 a white Fortuner KA-01-HH-1234 was seen near...",
  "evidence": ["CCTV clip"]
}
```

## 3. What the demo shows

The synthetic dataset contains **7 FIRs** with intentional overlaps:

- **Rakesh Kumar** is accused in `FIR-001`, `FIR-003`, `FIR-007` — under
  three different aliases (`Rakesh Kumar`, `R. Kumar`, `Raju`). The
  resolver merges them into one canonical person.
- Phone **`+91-98xxx-22110`** appears in `FIR-001`, `FIR-002`, `FIR-003`,
  `FIR-004` — tying a theft ring, a fraud case, a phishing case, and a
  pub brawl together.
- Vehicle **`KA-01-HH-1234`** appears in `FIR-002` and `FIR-005` — a fraud
  case and an unrelated bike theft, which is suspicious.
- **Priya Sharma** is a *witness* in `FIR-002` but an *accused* in
  `FIR-006` — a "role flip" that surfaces as a high-severity finding.

When you click **Run Demo**, you should see:

- 7 FIR cards on the left
- A graph in the centre with person / phone / vehicle / FIR nodes connected
- A list of HIGH and MEDIUM findings on the right with explanations
- The audit log at the bottom recording every action you take

Try clicking **Escalate** / **Dismiss** / **Add Note** on a finding — each
click appends an entry to the audit log with a chained SHA-256 hash.

## 4. Architecture explainer (for the demo)

Keep this under 90 seconds when pitching:

> "Police stations file hundreds of FIRs as plain text. Investigators can't
> read across all of them to spot patterns. **FIR Intel** reads them for you.
>
> Step 1, **extract**: regex + heuristics pull out names, phones, vehicle
> plates, locations, IPC sections.
>
> Step 2, **resolve identity**: 'Rakesh Kumar', 'R. Kumar', 'Raju' — same
> person. A shared phone across FIRs forces a merge; fuzzy name matching
> handles aliases.
>
> Step 3, **graph**: every entity becomes a node. Co-mention in the same
> FIR becomes an edge. NetworkX backs it.
>
> Step 4, **hidden connection discovery**: we look for shared identifiers
> across FIRs, recurring accused, witness-to-accused role flips, repeated
> IPC sections — each finding carries an explanation string and a confidence
> score so an investigator can triage quickly.
>
> Step 5, **integrity**: each FIR is hashed with SHA-256. If anyone edits an
> FIR after analysis, the fingerprint flips to TAMPERED.
>
> Step 6, **audit**: every Escalate / Dismiss / Note click is appended to a
> hash-chained JSONL log. You can't rewrite history without breaking the
> chain. This is what makes the finding defensible in court."

## 5. Tech stack

| Layer       | Choice                                       |
|-------------|----------------------------------------------|
| Backend     | FastAPI + Uvicorn (Python)                   |
| Graph       | NetworkX                                     |
| Matching    | rapidfuzz (token-set ratio for names)        |
| Extraction  | regex + heuristics (no model download)        |
| Hashing     | hashlib (SHA-256)                            |
| Frontend    | Single-file HTML + vanilla SVG (no build)    |
| Data        | JSON (bundled synthetic 7-FIR dataset)       |

## 6. REST API

| Method | Path           | Purpose                                  |
|--------|----------------|------------------------------------------|
| GET    | `/`            | Frontend                                 |
| GET    | `/api/health`  | Liveness                                 |
| GET    | `/api/demo`    | Run analysis on synthetic dataset        |
| POST   | `/api/upload`  | Upload FIR JSON, returns full analysis   |
| GET    | `/api/graph`   | Graph payload of latest analysis         |
| GET    | `/api/audit`   | Read audit log + chain verification      |
| POST   | `/api/audit`   | Append investigator action               |

## 7. Files

```
fir-intel/
├── backend/
│   ├── app/
│   │   ├── extractor.py     # entity extraction (regex + heuristic)
│   │   ├── resolver.py      # identity resolution (fuzzy + hard-identifier)
│   │   ├── graph_engine.py  # NetworkX graph + hidden-connection rules
│   │   ├── integrity.py     # SHA-256 + hash-chained audit log
│   │   ├── pipeline.py      # wires everything
│   │   └── main.py          # FastAPI
│   └── requirements.txt
├── frontend/
│   └── index.html           # single-page UI
├── data/
│   ├── synthetic_firs.py    # regenerates the demo dataset
│   └── synthetic_firs.json  # 7 overlapping FIRs
└── README.md
```

## 8. Demo script (60 seconds)

1. Open <http://localhost:8000>. Demo auto-runs.
2. Point at the graph: "every node is a canonical entity — person, phone,
   vehicle. Strong edges mean they co-occur in 2+ FIRs."
3. Read out one HIGH finding: *"Same phone +91-98xxx-22110 links Rakesh
   Kumar across 3 FIRs"* — that alone would have taken an investigator
   weeks to spot manually.
4. Click **Escalate** on that finding. Show the audit log entry appearing.
5. Drag a custom FIR JSON into the drop zone — show the graph and findings
   update live.
6. Close with the integrity pitch: "Every FIR has a SHA-256 fingerprint.
   Every action you take is hash-chained. Tamper with anything and the
   chain breaks visibly."
