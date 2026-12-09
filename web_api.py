from datetime import datetime
from json import JSONDecodeError
import logging
import os
from pathlib import Path
import sqlite3
from typing import Annotated, Literal
from zoneinfo import ZoneInfo

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, StrictFloat, StrictInt, StringConstraints

from gemini_key_store import read_saved_key
from operation_store import StateConflict, load_operations, save_operations
from resq_engine import (
    COUNT_LABELS,
    INITIAL_HOSPITALS,
    INITIAL_UNITS,
    MAP_PIN_LABEL,
    ResQOrchestrator,
    SupervisorAgent,
    demo_incidents,
    extract_reports,
    haversine_km,
    local_intake,
    make_incident,
    map_pin_in_cairo,
    resolve_incident_location,
    risk_score,
)


WEB_DIRECTORY = Path(__file__).resolve().parent / "web"
CAIRO_TIME = ZoneInfo("Africa/Cairo")
COUNT_FIELDS = ("injured", "trapped", "deaths")
DECISION_PENDING = "بانتظار المشرف"
LOCATION_UNKNOWN = "غير محدد — مطلوب تأكيد"
REVISION_CONFLICT = "سجل التشغيل اتحدّث. حدّث البيانات قبل إعادة المحاولة."
PIN_OUTSIDE_CAIRO = "اختار موقع البلاغ داخل نطاق القاهرة الكبرى."

load_dotenv(Path(__file__).resolve().with_name(".env"))

# Serve only on loopback or behind an authenticated private preview. The
# operation store is shared across tabs and with the local Streamlit app.
app = FastAPI(title="ResQ AI", docs_url=None, redoc_url=None, openapi_url=None)
app.mount("/static", StaticFiles(directory=WEB_DIRECTORY, check_dir=False), name="static")


Coordinate = tuple[StrictFloat, StrictFloat]
ReportText = Annotated[str, StringConstraints(min_length=1, max_length=2000)]
LocationText = Annotated[str, StringConstraints(max_length=120)]
Count = Annotated[StrictInt, Field(ge=0, le=50)]
Revision = Annotated[StrictInt, Field(ge=0)]


class ReportInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    report: ReportText
    location: LocationText | None = None
    pin: Coordinate | None = None


class ReviewedReportInput(ReportInput):
    revision: Revision
    type: Literal["Fire", "Road Accident", "Water Rescue", "Medical Emergency", "Unclassified"] | None = None
    injured: Count | None = None
    trapped: Count | None = None
    deaths: Count | None = None


class DecisionInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    decision: Literal["approve", "reject"]
    note: Annotated[str, StringConstraints(max_length=1000)] = ""
    revision: Revision


class AssignmentInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    incident_id: Annotated[str, StringConstraints(min_length=1, max_length=30)]
    unit_id: Annotated[str, StringConstraints(min_length=1, max_length=30)]
    replacement_id: Annotated[str, StringConstraints(min_length=1, max_length=30)]
    revision: Revision


@app.middleware("http")
async def disable_operation_caching(request: Request, call_next):
    response = await call_next(request)
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    return response


@app.exception_handler(RequestValidationError)
async def invalid_request(_request: Request, error: RequestValidationError):
    location = error.errors()[0]["loc"]
    field = location[1] if len(location) > 1 else None
    messages = {
        "report": "اكتب نص البلاغ في حدود ٢٠٠٠ حرف.",
        "location": "اكتب وصف الموقع في حدود ١٢٠ حرف.",
        "pin": "اختار إحداثيات صحيحة للموقع.",
        "type": "اختار نوع حادث من القائمة.",
        "revision": "حدّث سجل التشغيل قبل إعادة المحاولة.",
        "note": "اكتب ملاحظة في حدود ١٠٠٠ حرف.",
    }
    message = "اكتب عدد صحيح من صفر إلى ٥٠." if field in COUNT_FIELDS else messages.get(field)
    return JSONResponse(
        {"detail": message or "راجع البيانات المدخلة وحاول تاني."},
        status_code=422,
    )


@app.exception_handler(StateConflict)
async def stale_operation(_request: Request, _error: StateConflict):
    return JSONResponse({"detail": REVISION_CONFLICT}, status_code=409)


@app.exception_handler(sqlite3.Error)
@app.exception_handler(OSError)
async def operation_store_unavailable(_request: Request, _error: Exception):
    logging.getLogger(__name__).warning("ResQ operation storage was unavailable for this request")
    return JSONResponse({"detail": "تعذر الوصول لسجل التشغيل. جرّب تاني."}, status_code=503)


def require_json(request: Request):
    # JSON requests need a CORS preflight when initiated from a different
    # origin. Traditional cross-origin form posts cannot mutate this app.
    if request.headers.get("content-type", "").lower().partition(";")[0].strip() != "application/json":
        raise HTTPException(415, "أرسل البيانات بصيغة JSON.")


def _private_gemini_key():
    configured = os.getenv("GOOGLE_API_KEY", "").strip()
    if configured or os.getenv("RESQ_ALLOW_KEY_SAVE") != "1":
        return configured
    try:
        return read_saved_key()
    except (OSError, UnicodeError):
        return ""


def _validate_pin(pin: Coordinate | None):
    if pin is not None and not map_pin_in_cairo(pin):
        raise HTTPException(422, PIN_OUTSIDE_CAIRO)


def _operations(expected_revision=None):
    try:
        revision, state = load_operations()
    except sqlite3.OperationalError as error:
        # A first-use write can create the file before its table commits.
        if str(error) != "no such table: operations":
            raise
        revision, state = 0, {}
    except JSONDecodeError:
        raise HTTPException(503, "تعذر قراءة سجل التشغيل المحفوظ.") from None
    if expected_revision is not None and revision != expected_revision:
        raise StateConflict
    if not state.get("result"):
        result = ResQOrchestrator().run(
            state.get("incidents", demo_incidents()),
            state.get("units", INITIAL_UNITS),
            state.get("hospitals", INITIAL_HOSPITALS),
        )
        state = {
            **state,
            "result": result,
            "incidents": result["incidents"],
            "units": result["units"],
            "hospitals": result["hospitals"],
            "next_id": state.get("next_id", 4),
            "decision": state.get("decision", DECISION_PENDING),
            "logs": state.get("logs", []),
            "plan_revision": state.get("plan_revision", 0),
        }
    return revision, state


def _operation_snapshot(revision, state):
    return {
        **{key: state[key] for key in ("incidents", "units", "hospitals", "logs", "decision")},
        "plan": state["result"]["plan"],
        "audit": state["result"]["audit"],
        "revision": revision,
    }


def _log(state, event, mode):
    state["logs"].append({
        "time": datetime.now(CAIRO_TIME).strftime("%Y-%m-%d %H:%M:%S"),
        "event": event,
        "mode": mode,
    })


def _reviewed_incident(payload: ReviewedReportInput, incident_id: str):
    location = payload.location or ""
    incident = make_incident(incident_id, payload.report, location, payload.pin)
    reviewed = local_intake(payload.report, location, payload.pin)
    if "location" in payload.model_fields_set:
        reviewed["location"] = location or (MAP_PIN_LABEL if payload.pin else LOCATION_UNKNOWN)
        reviewed["location_confirmed"] = resolve_incident_location(reviewed["location"], payload.pin)[0] is not None
    if payload.type is not None:
        reviewed["type"] = payload.type
    for field in COUNT_FIELDS:
        if field in payload.model_fields_set:
            count = getattr(payload, field)
            reviewed[field] = count if count is not None else 0
            reviewed[f"{field}_unconfirmed"] = count is None
    if payload.model_fields_set - {"report", "revision"}:
        reviewed["extraction_method"] = "بيانات راجعها المشرف"
        reviewed["uncertainties"] = [
            f"عدد {COUNT_LABELS[field]} محتاج تأكيد."
            for field in COUNT_FIELDS
            if reviewed.get(f"{field}_unconfirmed")
        ]
    incident["reviewed_intake"] = reviewed
    return incident


@app.get("/", include_in_schema=False)
def dashboard():
    return FileResponse(WEB_DIRECTORY / "index.html")


@app.get("/api/operations")
def current_operations():
    return _operation_snapshot(*_operations())


@app.post("/api/reports/preview", dependencies=[Depends(require_json)])
def preview_report(payload: ReportInput):
    _validate_pin(payload.pin)
    draft = make_incident("DRAFT", payload.report, payload.location or "", payload.pin)
    _, draft["gemini_error"] = extract_reports([draft], _private_gemini_key())
    draft["score"], draft["priority"], draft["risk_reasons"] = risk_score(draft)
    return draft


@app.post("/api/reports", status_code=201, dependencies=[Depends(require_json)])
def save_report(payload: ReviewedReportInput):
    _validate_pin(payload.pin)
    revision, state = _operations(payload.revision)
    incident = _reviewed_incident(payload, f"INC-{state['next_id']:03d}")
    result = ResQOrchestrator().run([*state["incidents"], incident], state["units"], state["hospitals"])
    state.update(
        result=result,
        incidents=result["incidents"],
        next_id=state["next_id"] + 1,
        plan_revision=state["plan_revision"] + 1,
        decision=DECISION_PENDING,
    )
    _log(state, f"حفظ البلاغ {incident['id']}", result["model_mode"])
    return _operation_snapshot(save_operations(revision, state), state)


@app.post("/api/decision", dependencies=[Depends(require_json)])
def decide(payload: DecisionInput):
    revision, state = _operations(payload.revision)
    result = state["result"]
    if payload.decision == "approve":
        if not result["audit"]["passed"] or any(plan["status"] == "Needs review" for plan in result["plan"]):
            raise HTTPException(422, "راجع التعارضات والبلاغات اللي لسه محتاجة تحديد النوع أو الموقع قبل الاعتماد.")
        state["decision"] = "معتمدة داخل المحاكاة"
        _log(state, f"اعتماد الخطة: {payload.note or 'بدون ملاحظات'}", "Human approval")
    else:
        state["decision"] = "مرفوضة — مطلوب إعادة التخطيط"
        _log(state, f"رفض الخطة: {payload.note or 'لم يذكر سبب'}", "Human rejection")
    return _operation_snapshot(save_operations(revision, state), state)


@app.post("/api/assignments", dependencies=[Depends(require_json)])
def replace_assignment(payload: AssignmentInput):
    revision, state = _operations(payload.revision)
    result = state["result"]
    plan = next((item for item in result["plan"] if item["incident_id"] == payload.incident_id), None)
    assignment = next((item for item in plan["assignments"] if item["unit_id"] == payload.unit_id), None) if plan else None
    units = {unit["id"]: unit for unit in state["units"]}
    replacement = units.get(payload.replacement_id)
    assigned_ids = {item["unit_id"] for item_plan in result["plan"] for item in item_plan["assignments"]}
    if (not assignment or not replacement or replacement["kind"] != assignment["kind"]
        or replacement["status"] != "Available" or replacement["id"] in assigned_ids):
        raise HTTPException(422, "اختار وحدة متاحة من نفس النوع ومش مخصصة لبلاغ تاني.")
    incident = next(item for item in state["incidents"] if item["id"] == payload.incident_id)
    distance = round(haversine_km(incident, replacement), 1)
    assignment.update(
        unit_id=replacement["id"], distance_km=distance,
        eta_minutes_estimate=max(3, round(distance * 3)), reason="اختيار المشرف",
    )
    trace, result["audit"] = SupervisorAgent().run(
        result["plan"], state["incidents"], state["units"], state["hospitals"]
    )
    result["traces"][-1] = trace.dict()
    state["plan_revision"] += 1
    state["decision"] = DECISION_PENDING
    _log(state, f"تغيير وحدة {payload.incident_id} من {payload.unit_id} إلى {replacement['id']}", "Human edit")
    return _operation_snapshot(save_operations(revision, state), state)
