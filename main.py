"""
FastAPI backend for the FIR intel demo.

Endpoints
---------
GET  /                  - serves the frontend
GET  /api/health        - liveness
POST /api/upload        - upload FIR(s) as JSON; returns analysis
GET  /api/demo          - run analysis on the synthetic dataset
GET  /api/audit         - read investigator audit log
POST /api/audit         - append an investigator action
GET  /api/graph         - get graph payload for the latest analysis
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List

from fastapi import FastAPI, HTTPException, UploadFile, File
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse, FileResponse
from fastapi.staticfiles import StaticFiles

from app.integrity import AuditLog
from app.pipeline import analyze, run_demo

# ---- paths -------------------------------------------------------------

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
FRONTEND = ROOT / "frontend"
DATA = ROOT / "data"
AUDIT_PATH = ROOT / "data" / "audit.log"

# ---- state -------------------------------------------------------------

app = FastAPI(title="FIR Intel", version="1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

LAST_ANALYSIS: Dict[str, Any] = {}
audit_log = AuditLog(AUDIT_PATH)

# Serve frontend static files
app.mount("/static", StaticFiles(directory=str(FRONTEND)), name="static")


# ---- routes ------------------------------------------------------------

@app.get("/", response_class=HTMLResponse)
def index() -> FileResponse:
    return FileResponse(FRONTEND / "index.html")


@app.get("/api/health")
def health() -> Dict[str, str]:
    return {"status": "ok"}


@app.get("/api/demo")
def demo() -> JSONResponse:
    """Run analysis on the bundled synthetic dataset."""
    global LAST_ANALYSIS
    ds = DATA / "synthetic_firs.json"
    if not ds.exists():
        raise HTTPException(500, "Synthetic dataset not found")
    result = run_demo(ds)
    LAST_ANALYSIS = result.as_dict()
    return JSONResponse(LAST_ANALYSIS)


@app.post("/api/upload")
async def upload(file: UploadFile = File(...)) -> JSONResponse:
    """Accept a JSON file containing a single FIR or a list of FIRs and analyze."""
    global LAST_ANALYSIS
    content = await file.read()
    try:
        payload = json.loads(content)
    except json.JSONDecodeError as e:
        raise HTTPException(400, f"Invalid JSON: {e}")

    firs = payload if isinstance(payload, list) else [payload]
    for f in firs:
        if "fir_id" not in f:
            raise HTTPException(400, "Each FIR must have an fir_id")

    # Record audit
    audit_log.append(
        actor="system",
        action="UPLOAD_FIR",
        target=file.filename or "uploaded.json",
        notes=f"Uploaded {len(firs)} FIR(s)",
    )

    result = analyze(firs)
    LAST_ANALYSIS = result.as_dict()
    return JSONResponse(LAST_ANALYSIS)


@app.get("/api/audit")
def get_audit() -> JSONResponse:
    return JSONResponse({
        "chain_status": audit_log.verify_chain(),
        "entries": audit_log.read_all(),
    })


@app.post("/api/audit")
def post_audit(payload: Dict[str, Any]) -> JSONResponse:
    actor = payload.get("actor", "investigator")
    action = payload.get("action", "REVIEW")
    target = payload.get("target", "")
    notes = payload.get("notes", "")
    if not target:
        raise HTTPException(400, "target is required")
    entry = audit_log.append(actor=actor, action=action, target=target, notes=notes)
    return JSONResponse({"entry": entry.to_dict(), "chain_status": audit_log.verify_chain()})


@app.get("/api/graph")
def get_graph() -> JSONResponse:
    if not LAST_ANALYSIS:
        return JSONResponse({"nodes": [], "edges": []})
    return JSONResponse(LAST_ANALYSIS["graph"])


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("app.main:app", host="0.0.0.0", port=8000, reload=False)
