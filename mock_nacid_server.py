"""
Mock external API for demoing the NACID / ERP / Research adapters.

Runs a tiny FastAPI service on http://localhost:9001 that returns indicator
rows in the canonical shape our adapter expects:

    {"rows": [{"ref": "...", "indicator": "N4.1.2", "value": 28, ...}, ...]}

The values are made up — half match the bundled defaults, the rest are
deliberately different so you can SEE the live fetch in the report (e.g.
the active-doctoral-students count will change from 14 to whatever this
server returns).

Start with:
    python mock_nacid_server.py

Then in the main app's PowerShell window:
    $env:NACID_API_URL = "http://localhost:9001/api/RuPublic/Filtered"
    # restart uvicorn

Click Generate report. The NACID adapter will fetch from this server.
You can confirm by looking at the "Initialise project" step in the UI —
it lists which adapters are running against `remote` vs `local`.
"""
from __future__ import annotations
import random
from datetime import datetime
from fastapi import FastAPI

app = FastAPI(title="Mock NACID Public API")

# A made-up dataset for one institution. Values are loosely realistic but
# different from the bundled demo so you can tell they're coming from here.
MOCK_ROWS = [
    # Standard 4 — students (NACID territory)
    {"ref": "4.1", "indicator": "N4.1.1", "description": "Applicants per advertised place", "value": 2.6, "unit": "", "source": "nacid"},
    {"ref": "4.2", "indicator": "N4.1.2", "description": "Enrolled doctoral students", "value": 28, "unit": "", "source": "nacid"},
    {"ref": "4.3", "indicator": "N4.1.3", "description": "Graduation rate (%)", "value": 73, "unit": "%", "source": "nacid"},
    {"ref": "4.4", "indicator": "N4.1.4", "description": "Graduates continuing academic career (%)", "value": 51, "unit": "%", "source": "nacid"},
    {"ref": "4.5", "indicator": "N4.1.5", "description": "Incoming mobility (count)", "value": 5, "unit": "", "source": "nacid"},
    {"ref": "4.6", "indicator": "N4.1.6", "description": "Outgoing mobility (count)", "value": 8, "unit": "", "source": "nacid"},
    {"ref": "4.7", "indicator": "N4.1.7", "description": "Avg annual publications per doctoral student", "value": 1.4, "unit": "", "source": "nacid"},
    {"ref": "4.8", "indicator": "N4.1.8", "description": "Avg annual conference participations per doctoral student", "value": 2.1, "unit": "", "source": "nacid"},
    {"ref": "4.9", "indicator": "N4.1.9", "description": "Avg annual project participations per doctoral student", "value": 1.2, "unit": "", "source": "nacid"},
    {"ref": "4.10", "indicator": "N4.1.10", "description": "Doctoral students awarded for research (%)", "value": 22, "unit": "%", "source": "nacid"},
    # Standard 5.1 — staff (NACID territory)
    {"ref": "5.1", "indicator": "N5.1.1", "description": "Habilitated staff on primary contract", "value": 11, "unit": "", "source": "nacid"},
    {"ref": "5.2", "indicator": "N5.1.2", "description": "Non-habilitated PhD staff on primary contract", "value": 6, "unit": "", "source": "nacid"},
    {"ref": "5.3", "indicator": "N5.1.3", "description": "Supervision ratio among qualified staff (%)", "value": 92, "unit": "%", "source": "nacid"},
]


@app.get("/api/RuPublic/Filtered")
def filtered(id_vu: int | None = None, limit: int | None = None):
    """Mock the NACID `Filtered` endpoint. Optional id_vu filter does nothing
    here (all rows are returned), but in a real integration it would scope
    the query to a single HEI."""
    rows = MOCK_ROWS[: limit] if limit else MOCK_ROWS
    return {
        "served_at": datetime.utcnow().isoformat() + "Z",
        "id_vu_filter": id_vu,
        "count": len(rows),
        "rows": rows,
    }


@app.get("/api/health")
def health():
    return {"status": "ok", "service": "mock-nacid"}


if __name__ == "__main__":
    import uvicorn
    print("\nMock NACID API listening on http://localhost:9001")
    print("Test it:  curl http://localhost:9001/api/RuPublic/Filtered\n")
    uvicorn.run(app, host="0.0.0.0", port=9001, log_level="info")
