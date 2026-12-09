from datetime import datetime
from json import JSONDecodeError
from hashlib import sha256
import logging
import os
from pathlib import Path
from secrets import compare_digest
import sqlite3
from typing import Annotated, Literal
from uuid import uuid4
from zoneinfo import ZoneInfo

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.security import HTTPBasic
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictFloat, StrictInt, StringConstraints

from gemini_key_store import read_saved_key
from operation_store import StateConflict, load_operations, save_operations, update_operations
from resq_engine import (
    COUNT_LABELS,
    MAP_PIN_LABEL,
    ResQOrchestrator,
    SupervisorAgent,
    demo_incidents,
    extract_reports,
    haversine_km,
    local_intake,
    make_incident,
    map_pin_in_cairo,
    merge_simulation_resources,
    resolve_incident_location,
    risk_score,
    support_allocations,
)


WEB_DIRECTORY = Path(__file__).resolve().parent / "web"
CAIRO_TIME = ZoneInfo("Africa/Cairo")
COUNT_FIELDS = ("injured", "trapped", "deaths")
DECISION_PENDING = "بانتظار المشرف"
DECISION_APPROVED = "معتمدة داخل المحاكاة"
DECISION_REJECTED = "مرفوضة — مطلوب إعادة التخطيط"
LOCATION_UNKNOWN = "غير محدد — مطلوب تأكيد"
REVISION_CONFLICT = "سجل التشغيل اتحدّث. حدّث البيانات قبل إعادة المحاولة."
PIN_OUTSIDE_CAIRO = "اختار موقع البلاغ داخل نطاق القاهرة الكبرى."
FIELD_STATUS_AR = {
    "en_route": "في الطريق",
    "on_scene": "وصل موقع البلاغ",
    "transporting": "جاري النقل",
    "completed": "المهمة اكتملت",
    "blocked": "فيه عائق",
    "beds_ready": "سعة الاستقبال جاهزة",
    "received": "تم الاستقبال",
}
HOSPITAL_STATUSES = {"beds_ready", "received", "completed", "blocked"}
UNIT_STATUSES = {"en_route", "on_scene", "transporting", "completed", "blocked"}

load_dotenv(Path(__file__).resolve().with_name(".env"))

app = FastAPI(title="ResQ AI", docs_url=None, redoc_url=None, openapi_url=None)
app.mount("/static", StaticFiles(directory=WEB_DIRECTORY, check_dir=False), name="static")


Coordinate = tuple[StrictFloat, StrictFloat]
ReportText = Annotated[str, StringConstraints(min_length=1, max_length=2000)]
LocationText = Annotated[str, StringConstraints(max_length=120)]
NoteText = Annotated[str, StringConstraints(max_length=1000)]
ResourceId = Annotated[str, StringConstraints(min_length=1, max_length=30)]
Count = Annotated[StrictInt, Field(ge=0, le=50)]
Revision = Annotated[StrictInt, Field(ge=0)]


class ReportInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    report: ReportText
    location: LocationText | None = None
    pin: Coordinate | None = None


class ReviewedReportInput(ReportInput):
    revision: Revision
    idempotency_key: Annotated[str, StringConstraints(min_length=16, max_length=64, pattern=r"^[a-zA-Z0-9_-]+$")] | None = None
    type: Literal["Fire", "Road Accident", "Water Rescue", "Medical Emergency", "Unclassified"] | None = None
    injured: Count | None = None
    trapped: Count | None = None
    deaths: Count | None = None


class DecisionInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    decision: Literal["approve", "reject"]
    note: NoteText = ""
    revision: Revision


class AssignmentInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    incident_id: ResourceId
    unit_id: ResourceId
    replacement_id: ResourceId
    revision: Revision


class FieldFeedbackInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    incident_id: ResourceId
    status: Literal["en_route", "on_scene", "transporting", "completed", "blocked", "beds_ready", "received"]
    note: NoteText = ""
    support_requested: StrictBool = False
    support_note: NoteText = ""
    revision: Revision | None = None


class SupportDecisionInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    decision: Literal["approve", "reject"]
    unit_id: ResourceId | None = None
    note: Annotated[str, StringConstraints(min_length=1, max_length=1000)]
    revision: Revision


demo_auth = HTTPBasic(realm="ReSQ AI Jury", auto_error=False)


@app.get("/health")
def health():
    return {"status": "ok"}


@app.middleware("http")
async def protect_demo_and_disable_operation_caching(request: Request, call_next):
    password = os.getenv("RESQ_DEMO_PASSWORD")
    if request.url.path == "/health":
        return await call_next(request)
    if os.getenv("RESQ_REQUIRE_DEMO_AUTH") == "1" and not password:
        return JSONResponse({"detail": "Demo access is not configured."}, status_code=503)
    if password:
        try:
            credentials = await demo_auth(request)
        except HTTPException:
            credentials = None
        if (
            credentials is None
            or not compare_digest(credentials.username, "jury")
            or not compare_digest(credentials.password.encode(), password.encode())
        ):
            return Response(
                status_code=401,
                headers={"WWW-Authenticate": 'Basic realm="ReSQ AI Jury"', "Cache-Control": "no-store"},
            )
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
        "support_note": "اكتب تفاصيل الدعم في حدود ١٠٠٠ حرف.",
        "status": "اختار حالة من القائمة.",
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
    return _prepare_operations(revision, state)


def _prepare_operations(revision, state):
    units, hospitals = merge_simulation_resources(state.get("units", []), state.get("hospitals", []))
    state.update(units=units, hospitals=hospitals)
    state.setdefault("field_reports", [])
    state.setdefault("report_requests", {})
    if not state.get("result"):
        result = ResQOrchestrator().run(
            state.get("incidents", demo_incidents()),
            units,
            hospitals,
            allocations=support_allocations(state["field_reports"]),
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
    else:
        state["result"].update(units=units, hospitals=hospitals)
    return revision, state


def _operation_snapshot(revision, state):
    result = state["result"]
    trace_fields = ("id", "name", "name_ar", "status", "input", "output", "summary", "duration_ms")
    return {
        **{key: state[key] for key in ("incidents", "units", "hospitals", "logs", "decision", "field_reports")},
        "plan": state["result"]["plan"],
        "audit": result["audit"],
        "workflow": {
            "mode": result.get("workflow_mode"),
            "duration_ms": result.get("duration_ms"),
            "model_mode": result.get("model_mode"),
            "steps": [{field: trace[field] for field in trace_fields if field in trace}
                      for trace in result.get("traces", [])],
            "handoffs": result.get("messages", []),
        },
        "revision": revision,
    }


def _log(state, event, mode):
    state["logs"].append({
        "time": datetime.now(CAIRO_TIME).strftime("%Y-%m-%d %H:%M:%S"),
        "event": event,
        "mode": mode,
    })


def _resource_snapshot(unit_id, revision, state):
    resource = next((unit for unit in state["units"] if unit["id"] == unit_id), None)
    hospital = next((hospital for hospital in state["hospitals"] if hospital["id"] == unit_id), None)
    if hospital:
        resource = {**hospital, "label": hospital["name"], "kind": "Hospital"}
    if resource is None:
        raise HTTPException(404, "المورد ده مش موجود في سجل المحاكاة.")

    plan_status = {
        DECISION_APPROVED: "Approved",
        DECISION_REJECTED: "Rejected",
    }.get(state["decision"], "Proposed")
    incidents = {incident["id"]: incident for incident in state["incidents"]}
    assignments = []
    for plan in state["result"]["plan"]:
        incident = incidents[plan["incident_id"]]
        if hospital:
            referral = plan.get("hospital")
            if referral and referral["id"] == unit_id:
                assignments.append({
                    **referral,
                    "unit_id": unit_id,
                    "kind": "Hospital",
                    "incident": incident,
                    "plan_status": plan_status,
                })
        else:
            assignments.extend(
                {**assignment, "incident": incident, "plan_status": plan_status}
                for assignment in plan["assignments"]
                if assignment["unit_id"] == unit_id
            )
    return {
        "unit": resource,
        "assignments": assignments,
        "field_reports": [report for report in state["field_reports"] if report["unit_id"] == unit_id],
        "revision": revision,
        "decision": state["decision"],
    }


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
    if payload.model_fields_set - {"report", "revision", "idempotency_key"}:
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


@app.get("/api/units/{unit_id}")
def resource_details(unit_id: str):
    return _resource_snapshot(unit_id, *_operations())


@app.post("/api/units/{unit_id}/feedback", status_code=201, dependencies=[Depends(require_json)])
def report_field_feedback(unit_id: str, payload: FieldFeedbackInput):
    revision, state = _operations(payload.revision)
    view = _resource_snapshot(unit_id, revision, state)
    if state["decision"] == DECISION_REJECTED or not any(
        assignment["incident"]["id"] == payload.incident_id for assignment in view["assignments"]
    ):
        raise HTTPException(409, "البلاغ ده مش ضمن تكليفات المورد الحالية. حدّث صفحة المورد.")
    allowed_statuses = HOSPITAL_STATUSES if view["unit"]["kind"] == "Hospital" else UNIT_STATUSES
    if payload.status not in allowed_statuses:
        raise HTTPException(422, "اختار حالة مناسبة لنوع المورد.")
    if payload.support_requested and not payload.support_note:
        raise HTTPException(422, "اكتب نوع الدعم المطلوب.")
    if payload.support_note and not payload.support_requested:
        raise HTTPException(422, "فعّل طلب الدعم قبل كتابة تفاصيله.")

    report = {
        "id": uuid4().hex,
        "unit_id": unit_id,
        "incident_id": payload.incident_id,
        "status": payload.status,
        "note": payload.note,
        "support_requested": payload.support_requested,
        "support_note": payload.support_note,
        "time": datetime.now(CAIRO_TIME).strftime("%Y-%m-%d %H:%M:%S"),
    }
    state["field_reports"].append(report)
    event = f"{view['unit']['label']} · {payload.incident_id} · {FIELD_STATUS_AR[payload.status]}"
    if payload.support_requested:
        event += " · طلب دعم"
    _log(state, event, "Field report")
    return _resource_snapshot(unit_id, save_operations(revision, state), state)


@app.post("/api/reports/preview", dependencies=[Depends(require_json)])
def preview_report(payload: ReportInput):
    _validate_pin(payload.pin)
    draft = make_incident("DRAFT", payload.report, payload.location or "", payload.pin)
    _, draft["gemini_error"] = extract_reports([draft], _private_gemini_key())
    draft["score"], draft["priority"], draft["risk_reasons"] = risk_score(draft)
    return draft


def _register_report(payload, state):
    incident = _reviewed_incident(payload, f"INC-{state['next_id']:03d}")
    result = ResQOrchestrator().run(
        [*state["incidents"], incident], state["units"], state["hospitals"],
        allocations=support_allocations(state["field_reports"]),
    )
    state.update(
        result=result,
        incidents=result["incidents"],
        next_id=state["next_id"] + 1,
        plan_revision=state["plan_revision"] + 1,
        decision=DECISION_PENDING,
    )
    _log(state, f"حفظ البلاغ {incident['id']}", result["model_mode"])
    return incident["id"]


@app.post("/api/reports", status_code=201, dependencies=[Depends(require_json)])
def save_report(payload: ReviewedReportInput, response: Response):
    _validate_pin(payload.pin)
    if payload.idempotency_key is None:
        revision, state = _operations(payload.revision)
        _register_report(payload, state)
        return _operation_snapshot(save_operations(revision, state), state)

    fingerprint = sha256(payload.model_dump_json(exclude={"revision", "idempotency_key"}).encode()).hexdigest()

    def register(revision, state):
        revision, state = _prepare_operations(revision, state)
        receipts = state["report_requests"]
        previous = receipts.get(payload.idempotency_key)
        if previous:
            if previous["fingerprint"] != fingerprint:
                raise HTTPException(409, "مفتاح التسجيل ده مستخدم مع بيانات بلاغ مختلفة.")
            response.status_code = 200
            return {**_operation_snapshot(revision, state), "saved_incident_id": previous["incident_id"]}, None
        incident_id = _register_report(payload, state)
        receipts[payload.idempotency_key] = {"fingerprint": fingerprint, "incident_id": incident_id}
        return {**_operation_snapshot(revision + 1, state), "saved_incident_id": incident_id}, state

    return update_operations(register)


@app.post("/api/support/{request_id}/decision", dependencies=[Depends(require_json)])
def decide_support(request_id: str, payload: SupportDecisionInput):
    revision, state = _operations(payload.revision)
    report = next((item for item in state["field_reports"] if item["id"] == request_id and item["support_requested"]), None)
    if report is None:
        raise HTTPException(404, "طلب الإمداد مش موجود.")
    if report.get("support_response"):
        raise HTTPException(409, "الطلب اتراجع بالفعل.")
    result = state["result"]
    unit_label = None
    if payload.decision == "approve":
        plan = next((item for item in result["plan"] if item["incident_id"] == report["incident_id"]), None)
        incident = next((item for item in state["incidents"] if item["id"] == report["incident_id"]), None)
        unit = next((item for item in state["units"] if item["id"] == payload.unit_id), None)
        occupied = {item["unit_id"] for item_plan in result["plan"] for item in item_plan["assignments"]}
        if state["decision"] == DECISION_REJECTED or not plan or not incident or plan["status"] == "Needs review":
            raise HTTPException(422, "راجع البلاغ وخطته قبل إضافة الإمداد.")
        if not unit or unit["status"] != "Available" or unit["id"] in occupied:
            raise HTTPException(422, "اختار وحدة متاحة ومش مخصصة لبلاغ تاني.")
        distance = round(haversine_km(incident, unit), 1)
        plan["assignments"].append({
            "unit_id": unit["id"], "kind": unit["kind"], "distance_km": distance,
            "eta_minutes_estimate": max(3, round(distance * 3)),
            "reason": "إمداد اعتمده المشرف", "support_request_id": request_id,
        })
        if unit["kind"] in plan["missing"]:
            plan["missing"].remove(unit["kind"])
        trace, audit = SupervisorAgent().run(result["plan"], state["incidents"], state["units"], state["hospitals"])
        if not audit["passed"]:
            raise HTTPException(409, "التخصيص محتاج مراجعة بسبب تعارض في الخطة.")
        result["audit"] = audit
        result["traces"][-1] = trace.dict()
        state["plan_revision"] += 1
        unit_label = unit["label"]
    elif payload.unit_id:
        raise HTTPException(422, "قرار الرفض ما بيخصصش وحدة.")
    report["support_response"] = {
        "decision": payload.decision, "unit_id": payload.unit_id, "unit_label": unit_label,
        "note": payload.note, "time": datetime.now(CAIRO_TIME).strftime("%Y-%m-%d %H:%M:%S"),
    }
    event = "اعتماد إمداد" if payload.decision == "approve" else "رفض طلب إمداد"
    _log(state, f"{event} · {report['incident_id']} · {report['unit_id']} · {payload.note}", "Support decision")
    return _operation_snapshot(save_operations(revision, state), state)


@app.post("/api/decision", dependencies=[Depends(require_json)])
def decide(payload: DecisionInput):
    revision, state = _operations(payload.revision)
    result = state["result"]
    if payload.decision == "approve":
        if not result["audit"]["passed"] or any(plan["status"] == "Needs review" for plan in result["plan"]):
            raise HTTPException(422, "راجع التعارضات والبلاغات اللي لسه محتاجة تحديد النوع أو الموقع قبل الاعتماد.")
        state["decision"] = DECISION_APPROVED
        _log(state, f"اعتماد الخطة: {payload.note or 'بدون ملاحظات'}", "Human approval")
    else:
        state["decision"] = DECISION_REJECTED
        _log(state, f"رفض الخطة: {payload.note or 'لم يذكر سبب'}", "Human rejection")
    return _operation_snapshot(save_operations(revision, state), state)


@app.post("/api/assignments", dependencies=[Depends(require_json)])
def replace_assignment(payload: AssignmentInput):
    revision, state = _operations(payload.revision)
    result = state["result"]
    plan = next((item for item in result["plan"] if item["incident_id"] == payload.incident_id), None)
    assignment = next((item for item in plan["assignments"] if item["unit_id"] == payload.unit_id), None) if plan else None
    if assignment and assignment.get("support_request_id"):
        raise HTTPException(422, "الوحدة دي إمداد مؤكد للبلاغ.")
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
