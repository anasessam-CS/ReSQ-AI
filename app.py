import copy, json, os, sqlite3
from datetime import datetime
from zoneinfo import ZoneInfo
import streamlit as st
from html import escape
import folium
from streamlit_folium import st_folium
from google_maps import google_maps_directions, google_maps_embed, google_maps_location
from dotenv import load_dotenv
from operation_store import StateConflict, load_operations, save_operations
from gemini_key_store import read_saved_key, remove_saved_key, save_key
from resq_engine import *

load_dotenv()
LEGACY_MAP_PIN_LABEL = "نقطة مختارة من Google Maps"
st.set_page_config(page_title="ResQ AI | غرفة عمليات القاهرة", page_icon="🚨", layout="wide", initial_sidebar_state="collapsed")

st.markdown(r"""
<style>
@import url('https://fonts.googleapis.com/css2?family=Cairo:wght@400;500;600;700;800&display=swap');
:root{--navy:#10243a;--navy2:#183651;--ink:#172b40;--muted:#53677c;--line:#d5e0eb;--bg:#f3f6fa;--white:#ffffff;--red:#c8324b;--amber:#a96508;--green:#147a55}
html,body,[class*="css"],button,input,textarea,select{font-family:Cairo,Segoe UI,Tahoma,sans-serif!important}
.stApp{background:var(--bg);color:var(--ink)}
[data-testid="stHeader"]{background:rgba(243,246,250,.96)}
section[data-testid="stSidebar"]{background:#10243a;border-right:1px solid #29435e}
section[data-testid="stSidebar"] h1,section[data-testid="stSidebar"] h3,
section[data-testid="stSidebar"] [data-testid="stMarkdownContainer"] p,
section[data-testid="stSidebar"] [data-testid="stMarkdownContainer"] a,
section[data-testid="stSidebar"] [data-testid="stWidgetLabel"] p{color:#f4f7fb!important}
section[data-testid="stSidebar"] [data-testid="stCaptionContainer"] p{color:#c7d6e5!important}
section[data-testid="stSidebar"] [data-testid="stButton"] button p{color:#10243a!important}
section[data-testid="stSidebar"] [data-testid="stButton"] button[data-testid="stBaseButton-primary"] p{color:#fff!important}
section[data-testid="stSidebar"] [data-testid="stTextInput"] button{color:#10243a!important}
section[data-testid="stSidebar"] input{color:#172b40!important;-webkit-text-fill-color:#172b40!important;background:#fff!important}
.stApp h1,.stApp h2,.stApp h3,.stApp h4{color:var(--navy)!important;font-weight:800!important}
.stApp p,.stApp label,.stApp [data-testid="stMarkdownContainer"],.stApp [data-testid="stWidgetLabel"]{color:var(--ink)}
.stApp [data-testid="stCaptionContainer"] p{color:var(--muted)!important}
.stTextArea textarea,.stTextInput input,[data-baseweb="input"] input,[data-baseweb="select"]>div{background:#fff!important;color:#172b40!important;-webkit-text-fill-color:#172b40!important;border:1px solid #aebfd0!important;border-radius:9px!important}
.stTextArea textarea::placeholder,.stTextInput input::placeholder{color:#718399!important;-webkit-text-fill-color:#718399!important;opacity:1!important}
.stButton>button,.stDownloadButton>button{background:#e8eef5;color:#10243a;border:1px solid #b7c7d7;border-radius:10px;min-height:42px;font-weight:700}
.stButton>button[kind="primary"]{background:#c8324b;color:#fff;border-color:#c8324b}
.stButton>button:hover{border-color:#315879;color:#10243a}
[data-testid="stExpander"]{background:#fff;border:1px solid #d5e0eb;border-radius:12px}
[data-testid="stAlert"]{background:#eaf1f8!important;border:1px solid #c7d6e5!important;border-radius:11px!important}
[data-testid="stAlert"] *{color:#172b40!important;-webkit-text-fill-color:#172b40!important}
.metric{background:#fff;border:1px solid #d5e0eb;border-radius:14px;padding:14px 16px;box-shadow:0 2px 8px rgba(16,36,58,.04)}
.metric small{color:#53677c;font-weight:700}.metric strong{display:block;font-size:30px;color:#10243a;line-height:1.5}
.panel{background:#fff;border:1px solid #d5e0eb;border-radius:13px;padding:15px 17px;margin:8px 0;color:#172b40}
.panel *{color:inherit}.subtle{color:#53677c!important}.risk-critical{color:#b4233c!important;font-weight:800}.risk-high{color:#a45b00!important;font-weight:800}.risk-medium{color:#225f9b!important;font-weight:800}.risk-low{color:#147a55!important;font-weight:800}
.pill{display:inline-block;padding:3px 10px;border-radius:20px;background:#edf2f7;color:#183651;font-size:12px;font-weight:800}
.shortage{background:#fff5df;border:1px solid #e6bd69;border-right:5px solid #d28a17;border-radius:10px;padding:12px;margin:7px 0;color:#563500}
.agent{background:#fff;border:1px solid #d5e0eb;border-radius:12px;padding:13px;margin:7px 0}
hr{border-color:#d5e0eb!important}
[data-testid="stMainBlockContainer"]{padding-top:4rem;max-width:1440px}
[data-testid="stMain"] [data-testid="stMarkdownContainer"], textarea, .stTextInput input{text-align:right;direction:rtl}
[data-testid="stTabs"] [role="tablist"]{direction:rtl;overflow-x:auto}
[data-testid="stTabs"] [role="tab"]{font-weight:800;white-space:nowrap}
[data-testid="stForm"]{background:white;border:1px solid #d5e0eb;border-radius:18px;padding:1.15rem}
.hero{background:#10243a;color:#f8fafc;padding:1.8rem 2rem;border-radius:20px;direction:rtl;text-align:right}
.hero strong{display:block;font-size:clamp(1.55rem,4vw,2.6rem);line-height:1.25;margin:.45rem 0}
.hero small{color:#c0d6ec;font-size:.9rem}
.hero span{color:#dce9f6}
.metric{text-align:right;direction:rtl}
.stFormSubmitButton button[kind="primary"], .stFormSubmitButton button[data-testid="stBaseButton-primaryFormSubmit"]{background:#be2440;color:#fff;border-color:#be2440;font-weight:800}
.stButton button[data-testid="stBaseButton-primary"] p,
.stFormSubmitButton button[data-testid="stBaseButton-primaryFormSubmit"] p{color:#fff!important}
[data-testid="stMain"] [data-testid="stText"]{text-align:right;direction:rtl;unicode-bidi:plaintext;white-space:pre-wrap;overflow-wrap:anywhere}
[data-testid="stMetricValue"]{font-size:1.55rem}
@media(max-width:700px){.hero{padding:1.2rem} [data-testid="stMainBlockContainer"]{padding-top:3.5rem} .metric strong{font-size:22px}}

</style>
""", unsafe_allow_html=True)

# -------------------------- State --------------------------
if "incidents" not in st.session_state:
    st.session_state.incidents = demo_incidents()
    st.session_state.units = copy.deepcopy(INITIAL_UNITS)
    st.session_state.hospitals = copy.deepcopy(INITIAL_HOSPITALS)
    st.session_state.result = None
    st.session_state.next_id = 4
    st.session_state.decision = "بانتظار المشرف"
    st.session_state.logs = []
st.session_state.setdefault("field_reports", [])
st.session_state.setdefault("report_requests", {})

persistent_operations = os.getenv("RESQ_PERSIST_STATE", "") == "1" or (
    os.getenv("RESQ_PERSIST_STATE") != "0"
    and st.get_option("server.address") in {"localhost", "127.0.0.1", "::1"}
)
operation_fields = ("result", "incidents", "units", "hospitals", "next_id", "decision", "logs", "plan_revision", "field_reports", "report_requests")

if persistent_operations and "operation_revision" not in st.session_state:
    try:
        revision, stored = load_operations()
        if stored and st.session_state.result is not None:
            st.warning("فيه سجل محفوظ. حدّث الصفحة لفتحه.")
            st.stop()
        st.session_state.update(stored)
        st.session_state.operation_revision = revision
    except (OSError, sqlite3.Error, ValueError):
        st.error("تعذّر فتح سجل التشغيل المحفوظ.")
        st.stop()


def persist_operations():
    if persistent_operations:
        try:
            st.session_state.operation_revision = save_operations(
                st.session_state.operation_revision,
                {field: st.session_state[field] for field in operation_fields},
            )
        except StateConflict:
            st.error("السجل اتحدّث من تبويب تاني. حدّث الصفحة قبل أي تعديل جديد.")
            st.stop()
        except (OSError, sqlite3.Error, ValueError):
            st.error("تعذّر حفظ التغييرات في سجل التشغيل.")
            st.stop()


if st.session_state.pop("clear_gemini_input", False):
    st.session_state.api_key = ""

configured_key = os.getenv("GOOGLE_API_KEY", "").strip()
allow_key_save = (
    st.get_option("server.address") in {"localhost", "127.0.0.1", "::1"}
    or os.getenv("RESQ_ALLOW_KEY_SAVE") == "1"
)
saved_key = ""
key_storage_error = False
if allow_key_save and not configured_key:
    try:
        saved_key = read_saved_key()
    except (OSError, UnicodeError):
        key_storage_error = True


def active_gemini_key():
    return configured_key or saved_key or st.session_state.get("api_key", "").strip()


def run_pipeline(use_api=True, cases=None, *, persist=True, event="تشغيل دورة الوكلاء الخمسة"):
    key = active_gemini_key() if use_api else ""
    units, hospitals = merge_simulation_resources(st.session_state.units, st.session_state.hospitals)
    with st.spinner("الوكلاء بيحللوا البلاغات وبيبنوا خطة الاستجابة..."):
        result = ResQOrchestrator().run(st.session_state.incidents if cases is None else cases, units, hospitals, key, allocations=support_allocations(st.session_state.field_reports))
    st.session_state.plan_revision = st.session_state.get("plan_revision", 0) + 1
    st.session_state.result = result
    st.session_state.incidents = result["incidents"]
    st.session_state.units = units
    st.session_state.hospitals = hospitals
    st.session_state.decision = "بانتظار المشرف"
    st.session_state.logs.append({"time":datetime.now(ZoneInfo("Africa/Cairo")).strftime("%Y-%m-%d %H:%M:%S"),"event":event,"mode":result["model_mode"]})
    if persist:
        persist_operations()

def pin_picker_state(name, revision, initial_pin=None):
    state_key = f"{name}_picker_state"
    state = st.session_state.get(state_key)
    if state is None or state["revision"] != revision:
        state = {"revision": revision, "reset": 0, "pin": initial_pin, "outside": False}
        st.session_state[state_key] = state
    return state


def show_pin_picker(name, state, center=CAIRO_CENTER, zoom=11):
    component_key = f"{name}_map_{state['revision']}_{state['reset']}"

    def choose_pin():
        clicked = st.session_state[component_key].get("last_clicked")
        if clicked:
            pin = (clicked.get("lat"), clicked.get("lng"))
            state["outside"] = not map_pin_in_cairo(pin)
            if not state["outside"]:
                state["pin"] = pin

    def clear_pin():
        state.update(pin=None, outside=False, reset=state["reset"] + 1)

    (south, west), (north, east) = CAIRO_MAP_BOUNDS
    map_view = folium.Map(
        location=center, zoom_start=zoom, tiles="OpenStreetMap",
        max_bounds=True, min_lat=south, max_lat=north, min_lon=west, max_lon=east,
    )
    marker_layer = folium.FeatureGroup()
    if state["pin"] is not None:
        folium.CircleMarker(
            state["pin"], radius=8, color="#ffffff", weight=3,
            fill=True, fill_color="#c8324b", fill_opacity=1, interactive=False,
        ).add_to(marker_layer)

    st_folium(
        map_view, key=component_key, height=320, use_container_width=True,
        feature_group_to_add=marker_layer, returned_objects=["last_clicked"], on_change=choose_pin,
    )
    if state["outside"]:
        st.warning("النقطة اللي ضغطت عليها خارج نطاق خريطة القاهرة. اختار نقطة تانية.")
    if state["pin"] is not None:
        st.caption(f"النقطة المختارة · {state['pin'][0]:.6f}, {state['pin'][1]:.6f}")
        st.button("امسح الدبوس", key=f"{name}_clear_pin", on_click=clear_pin)


def save_report(draft, location, kind, counts, map_pin=None):
    location = location.strip() or (MAP_PIN_LABEL if map_pin else "غير محدد — مطلوب تأكيد")
    reviewed = {
        "type": kind,
        "location": location,
        "location_confirmed": resolve_incident_location(location, map_pin)[0] is not None,
        **{field: count if count is not None else 0 for field, count in counts.items()},
        "deaths_unconfirmed": counts["deaths"] is None,
        "injured_unconfirmed": counts["injured"] is None,
        "extraction_method": draft["extraction_method"].removesuffix(" · راجعه المشرف") + " · راجعه المشرف",
        "uncertainties": [f"عدد {COUNT_LABELS[field]} محتاج تأكيد." for field, count in counts.items() if count is None],
    }
    editing = draft.get("editing", False)
    incident = make_incident(draft["id"], draft["report"], location, map_pin)
    incident["reviewed_intake"] = reviewed
    cases = [case for case in st.session_state.incidents if case["id"] != draft["id"]]
    run_pipeline(use_api=False, cases=[*cases, incident], persist=False, event=f"حفظ البلاغ {draft['id']}")
    if not editing:
        st.session_state.next_id += 1
    persist_operations()
    st.session_state.receipt = draft["id"]
    st.session_state.pop("draft", None)
    st.session_state.clear_report_inputs = True


def analyze_draft(draft):
    with st.spinner("بنستخرج تفاصيل البلاغ…"):
        _, draft["gemini_error"] = extract_reports([draft], active_gemini_key())
        draft["score"], draft["priority"], draft["risk_reasons"] = risk_score(draft)
    return draft


def deaths_display(incident):
    return count_display(incident, "deaths")


def count_display(incident, field):
    return "قيد التأكيد" if incident.get(f"{field}_unconfirmed") else str(incident.get(field, 0))


def refresh_audit():
    result=st.session_state.result
    trace, audit = SupervisorAgent().run(result["plan"], result["incidents"], result["units"], result["hospitals"])
    result["audit"] = audit
    result["traces"][-1] = trace.dict()

# -------------------------- Sidebar --------------------------
with st.sidebar:
    st.markdown("# 🚨 ResQ AI")
    st.caption("غرفة دعم قرار الطوارئ · القاهرة · محاكاة")
    st.markdown("### مفتاح Gemini API")
    key_notice = st.session_state.pop("gemini_key_notice", "")
    if key_notice:
        st.success(key_notice)
    if configured_key:
        st.caption("Gemini هيستخدم المفتاح المُعدّ للبرنامج تلقائيًا.")
    elif allow_key_save:
        if key_storage_error:
            st.warning("تعذرت قراءة المفتاح المحفوظ. تقدر تدخل المفتاح وتحفظه من جديد.")
        if saved_key and not key_notice:
            st.success("المفتاح محفوظ. Gemini هيستخدمه تلقائيًا.")
        with st.form("gemini_key_form"):
            entered_key = st.text_input(
                "Google AI Studio API Key", type="password", key="api_key", max_chars=256,
                placeholder="الصق مفتاح جديد" if saved_key else "الصق المفتاح هنا",
            )
            save_clicked = st.form_submit_button(
                "حدّث مفتاح Gemini" if saved_key else "احفظ مفتاح Gemini",
                use_container_width=True,
            )
        if save_clicked:
            try:
                save_key(entered_key)
            except ValueError:
                st.error("الصق مفتاح API صالح من غير مسافات.")
            except OSError:
                st.error("تعذّر حفظ المفتاح. راجع صلاحيات مجلد البرنامج.")
            else:
                st.session_state.clear_gemini_input = True
                st.session_state.gemini_key_notice = "تم حفظ المفتاح. Gemini هيستخدمه تلقائيًا."
                st.rerun()
        if saved_key and st.button("امسح المفتاح المحفوظ", use_container_width=True):
            try:
                remove_saved_key()
            except OSError:
                st.error("تعذّر مسح المفتاح. راجع صلاحيات مجلد البرنامج.")
            else:
                st.session_state.clear_gemini_input = True
                st.session_state.gemini_key_notice = "تم مسح المفتاح المحفوظ."
                st.rerun()
    else:
        st.text_input(
            "Google AI Studio API Key", type="password", key="api_key", max_chars=256,
            placeholder="الصق المفتاح للجلسة الحالية",
        )
    st.caption("اختياري. عند تفعيله يُرسل نص البلاغ إلى Gemini لاستخراج التفاصيل.")
    st.markdown("[إدارة مفتاح Gemini](https://aistudio.google.com/app/apikey)")
    if st.button("تشغيل الوكلاء على كل البلاغات", type="primary", use_container_width=True):
        run_pipeline(use_api=True); st.rerun()
    if st.button("إعادة سيناريو العرض من البداية", use_container_width=True):
        st.session_state.incidents=demo_incidents(); st.session_state.units=copy.deepcopy(INITIAL_UNITS)
        st.session_state.hospitals=copy.deepcopy(INITIAL_HOSPITALS)
        for key in ("draft", "receipt"):
            st.session_state.pop(key, None)
        st.session_state.clear_report_inputs = True
        run_pipeline(use_api=True, event="إعادة سيناريو العرض"); st.rerun()
    st.divider()
    st.markdown("### أنواع الموارد")
    st.caption("إسعاف · مطافئ · إنقاذ · مرور · مستشفيات")
    st.divider()
    st.caption("كل المركبات والسعات المعروضة افتراضية للمحاكاة. لا يوجد إرسال فعلي أو اتصال بجهات الطوارئ.")

if st.session_state.result is None:
    run_pipeline(use_api=False, persist=False)
elif persistent_operations and st.session_state.operation_revision == 0 and (st.session_state.next_id > 4 or len(st.session_state.logs) > 1):
    persist_operations()
result=st.session_state.result
incidents=result["incidents"]
# Defensive schema repair: a partially populated/new incident must never crash the dashboard.
for inc in incidents:
    inc.setdefault("type", classify_type(inc.get("report", "")))
    inc.setdefault("location", inc.get("confirmed_location") or "غير محدد — مطلوب تأكيد")
    inc.setdefault("injured", 0); inc.setdefault("trapped", 0); inc.setdefault("deaths", 0)
    inc.setdefault("score", 0); inc.setdefault("priority", "Medium")
    inc.setdefault("lat", None); inc.setdefault("lon", None)
    inc.setdefault("risk_reasons", []); inc.setdefault("uncertainties", [])
    inc.setdefault("extraction_method", "لم يتم تحديد طريقة الفهم")
    inc.setdefault("geo_note", "الموقع يحتاج تأكيد المشرف")
st.session_state.incidents = incidents
plans=result["plan"]; audit=result["audit"]
units_by_id = {unit["id"]: unit for unit in st.session_state.units}
hospitals_by_id = {hospital["id"]: hospital for hospital in st.session_state.hospitals}

# -------------------------- Header and KPIs --------------------------
st.markdown(
    '<div class="hero"><small>ResQ AI · القاهرة · محاكاة</small><strong>غرفة عمليات الطوارئ</strong>'
    '<span>استقبال البلاغات ومراجعة خطط الاستجابة</span></div>',
    unsafe_allow_html=True,
)
cols=st.columns(5)
metrics=[("البلاغات النشطة",len(incidents)),("حالات حرجة",sum(i.get("priority")=="Critical" for i in incidents)),("وحدات متاحة",sum(u["status"]=="Available" for u in st.session_state.units)),("مستشفيات المحاكاة",len(st.session_state.hospitals)),("وحدات مقترح تخصيصها",sum(len(p["assignments"]) for p in plans))]
for col,(label,value) in zip(cols,metrics): col.markdown(f'<div class="metric"><small>{label}</small><strong>{value}</strong></div>',unsafe_allow_html=True)

tabs = st.tabs(["بلاغ جديد", "الخريطة والأولويات", "الوكلاء الخمسة", "خطة الموارد والاعتماد", "سجل التشغيل"])

# -------------------------- New report --------------------------
if st.session_state.pop("clear_report_inputs", False):
    st.session_state.report_text = ""
    st.session_state.report_location = ""
    st.session_state.report_picker_revision = st.session_state.get("report_picker_revision", 0) + 1

with tabs[0]:
    entry, review = st.columns([1, 1], gap="large")
    with entry:
        st.subheader("استقبال بلاغ")
        report = st.text_area(
            "احكي إيه اللي حصل", key="report_text", height=140, max_chars=2000,
            placeholder="الحقونا، في حريقة في مخزن بمدينة نصر وفيه تلاتة محاصرين واتنين اتعوروا.",
        )
        st.markdown("#### اختار مكان الحادث على الخريطة")
        st.caption("قرّب الخريطة واضغط مرة على مكان الحادث عشان تحط الدبوس. اضغط مكان تاني عشان تنقله.")
        report_map = pin_picker_state("report", st.session_state.get("report_picker_revision", 0))
        show_pin_picker("report", report_map)
        location = st.text_input("وصف الموقع (اختياري)", key="report_location", max_chars=120,
                                 placeholder="المنطقة أو أقرب علامة مميزة")
        if st.button("حلّل البلاغ", type="primary", use_container_width=True):
            if not report.strip():
                st.error("اكتب تفاصيل البلاغ الأول.")
            elif report_map["outside"]:
                st.error("اختار نقطة داخل نطاق الخريطة قبل تحليل البلاغ.")
            else:
                st.session_state.pop("receipt", None)
                draft = make_incident(
                    f"INC-{st.session_state.next_id:03d}", report.strip(), location.strip(), report_map["pin"],
                )
                st.session_state.draft = analyze_draft(draft)
                st.session_state.draft_revision = st.session_state.get("draft_revision", 0) + 1
    with review:
        draft = st.session_state.get("draft")
        receipt = st.session_state.get("receipt")
        if draft:
            st.subheader("راجع البيانات قبل التسجيل")
            st.caption(f"{draft['id']} · مصدر التحليل: {draft['extraction_method']}")
            if draft.get("gemini_error"):
                st.warning(f"{draft['gemini_error']} تم استخدام التحليل المحلي.")
            st.text(draft["report"])
            st.write(f"التقييم الأولي **{PRIORITY_AR[draft['priority']]} · {draft['score']}/100**")
            with st.expander("ملاحظات التحليل", expanded=bool(draft["uncertainties"])):
                st.caption(draft["geo_note"])
                for message in draft["uncertainties"]:
                    if message != draft.get("gemini_error"):
                        st.text(message)
                for reason in draft["risk_reasons"]:
                    st.text(reason)
            revision = st.session_state.draft_revision
            review_map = pin_picker_state("review", revision, draft.get("map_pin"))
            if st.toggle("راجع أو غيّر الموقع على الخريطة", key=f"review_map_open_{revision}"):
                draft_center = (draft["lat"], draft["lon"])
                if map_pin_in_cairo(draft_center):
                    show_pin_picker("review", review_map, center=draft_center, zoom=15)
                else:
                    show_pin_picker("review", review_map)
            elif review_map["pin"] is not None:
                st.caption("تم تحديد مكان البلاغ بدبوس على الخريطة.")
            elif draft["lat"] is None:
                st.warning("تقدر تسجّل البلاغ، وهيستنى تحديد موقع قبل اقتراح موارد.")

            kinds = list(TYPE_AR)
            kind = st.selectbox(
                "نوع الحادث", kinds, index=kinds.index(draft["type"]), format_func=TYPE_AR.get,
                key=f"review_kind_{revision}",
            )
            detected = draft["location"]
            if detected.startswith("غير محدد") or detected in {MAP_PIN_LABEL, LEGACY_MAP_PIN_LABEL}:
                detected = ""
            verified_location = st.text_input(
                "وصف الموقع للمراجعة", value=detected, max_chars=120, key=f"review_address_{revision}",
            )
            dimensions = st.columns(3)
            counts = {
                key: column.number_input(
                    label, min_value=0, max_value=50, step=1,
                    value=None if draft.get(f"{key}_unconfirmed") else draft[key],
                    placeholder="قيد التأكيد", key=f"review_{key}_{revision}",
                )
                for column, (key, label) in zip(dimensions, COUNT_LABELS.items())
            }
            if st.button("سجّل البلاغ وحدّث الخطة", type="primary", use_container_width=True):
                if review_map["outside"]:
                    st.error("اختار نقطة داخل نطاق الخريطة قبل تسجيل البلاغ.")
                else:
                    save_report(draft, verified_location, kind, counts, review_map["pin"])
                    st.rerun()
        elif receipt:
            saved = next(case for case in incidents if case["id"] == receipt)
            st.success(f"تم تسجيل {receipt} وتحديث خطة المحاكاة.")
            st.subheader(TYPE_AR[saved["type"]])
            st.text(saved["location"])
            maps_url = google_maps_location(saved)
            if maps_url:
                st.link_button("افتح موقع البلاغ في Google Maps", maps_url)
            st.write(f"الأولوية **{PRIORITY_AR[saved['priority']]} · {saved['score']}/100**")
            st.caption(f"مصابون {count_display(saved, 'injured')} · محاصرون {saved['trapped']} · وفيات {deaths_display(saved)}")
            if saved["lat"] is None or saved["type"] == "Unclassified":
                st.warning("البلاغ في انتظار استكمال الموقع أو النوع قبل تخصيص الموارد.")
        else:
            st.subheader("مراجعة البلاغ")
            st.caption("بعد التحليل هتظهر هنا تفاصيل الحادث والموقع والأعداد، وتقدر تصححها قبل التسجيل.")

    st.divider()
    st.subheader("البلاغات المسجلة")
    for inc in reversed(incidents):
        with st.expander(f"{inc['id']} · {TYPE_AR[inc['type']]} · {PRIORITY_AR[inc['priority']]}"):
            st.text(inc["report"])
            st.text(f"{inc['location']} · {inc['geo_note']}")
            st.write(f"مصابون {count_display(inc, 'injured')} · محاصرون {inc['trapped']} · وفيات {deaths_display(inc)}")
            edit, reanalyze = st.columns(2)
            if edit.button("مراجعة بيانات البلاغ", key=f"review_case_{inc['id']}"):
                st.session_state.draft = {**inc, "editing": True}
                st.session_state.draft_revision = st.session_state.get("draft_revision", 0) + 1
                st.rerun()
            if reanalyze.button("إعادة تحليل نص البلاغ", key=f"reanalyze_case_{inc['id']}"):
                location = inc["location"]
                if location.startswith("غير محدد") or location in {MAP_PIN_LABEL, LEGACY_MAP_PIN_LABEL}:
                    location = ""
                draft = make_incident(inc["id"], inc["report"], location, inc.get("map_pin"))
                st.session_state.draft = {**analyze_draft(draft), "editing": True}
                st.session_state.draft_revision = st.session_state.get("draft_revision", 0) + 1
                st.rerun()

# -------------------------- Map and priorities --------------------------
with tabs[1]:
    left,right=st.columns([1.55,1],gap="large")
    with left:
        st.subheader("خريطة الحوادث والوحدات — القاهرة")
        maps_embed_key = os.getenv("GOOGLE_MAPS_EMBED_KEY", "").strip()
        provider = "OpenStreetMap"
        if maps_embed_key:
            provider = st.radio("الخريطة", ("OpenStreetMap", "Google Maps"), horizontal=True)
        if provider == "Google Maps":
            located = {inc["id"]: inc for inc in incidents if google_maps_location(inc)}
            selected_incident_id = st.selectbox(
                "موقع العرض",
                ["", *located],
                format_func=lambda iid: f"{iid} · {located[iid]['location']}" if iid else "نظرة على القاهرة",
            )
            case_on_map = located.get(selected_incident_id)
            center = case_on_map or {"lat": CAIRO_CENTER[0], "lon": CAIRO_CENTER[1]}
            maps_embed_url = google_maps_embed(maps_embed_key, center, zoom=15 if case_on_map else 11)
            if maps_embed_url:
                embed_html = (
                    f'<body style="margin:0"><iframe src="{escape(maps_embed_url)}" title="Google Maps" '
                    'referrerpolicy="strict-origin-when-cross-origin" allowfullscreen '
                    'style="display:block;width:100%;height:520px;border:0"></iframe></body>'
                )
                if hasattr(st, "iframe"):
                    st.iframe(embed_html, height=520)
                else:
                    from streamlit.components.v1 import html as component_html
                    component_html(embed_html, height=520)
            if case_on_map:
                st.link_button("افتح علامة البلاغ في Google Maps", google_maps_location(case_on_map))
        else:
            fmap=folium.Map(location=CAIRO_CENTER,zoom_start=11,tiles="OpenStreetMap",control_scale=True)
            for inc in incidents:
                maps_url = google_maps_location(inc)
                if not maps_url:
                    continue
                color={"Critical":"red","High":"orange","Medium":"blue","Low":"green"}.get(inc.get("priority"),"gray")
                popup=f"<b>{inc['id']}</b><br>{TYPE_AR.get(inc.get('type'), 'بلاغ غير مصنف')}<br>{escape(inc['geo_note'])}<br>الخطورة: {inc.get('score',0)}/100<br>مصابون: {count_display(inc, 'injured')} · محاصرون: {inc.get('trapped',0)} · وفيات: {deaths_display(inc)}"
                popup += f'<br><a href="{escape(maps_url)}" target="_blank" rel="noopener noreferrer">افتح في Google Maps</a>'
                folium.Marker([inc["lat"],inc["lon"]],popup=folium.Popup(popup,max_width=300),tooltip=f"{inc['id']} · {PRIORITY_AR[inc['priority']]}",icon=folium.Icon(color=color,icon="fire" if inc.get("type")=="Fire" else "warning-sign",prefix="glyphicon")).add_to(fmap)
            assigned={a["unit_id"] for p in plans for a in p["assignments"]}
            for u in st.session_state.units:
                col="#15966a" if u["id"] not in assigned else "#8b9bad"
                folium.CircleMarker([u["lat"],u["lon"]],radius=7,color=col,fill=True,fill_color=col,fill_opacity=.9,tooltip=f"{u['id']} · {UNIT_AR[u['kind']]} · {'متاحة' if u['id'] not in assigned else 'ضمن الخطة المقترحة'}").add_to(fmap)
            for h in st.session_state.hospitals:
                folium.Marker([h["lat"],h["lon"]],tooltip=f"{h['name']} · سعة افتراضية {h['beds_available']} سرير",icon=folium.Icon(color="cadetblue",icon="plus-sign",prefix="glyphicon")).add_to(fmap)
            fmap.fit_bounds(CAIRO_MAP_BOUNDS)
            overview_html = fmap.get_root().render()
            if hasattr(st, "iframe"):
                st.iframe(overview_html, height=520)
            else:
                from streamlit.components.v1 import html as component_html
                component_html(overview_html, height=520)
        if provider == "Google Maps":
            st.caption("الخريطة بتعرض المنطقة المحيطة بالموقع المختار. خريطة OpenStreetMap بتعرض البلاغات والوحدات كلها.")
        else:
            st.caption("البلاغات ذات المواقع المعروفة بتظهر على الخريطة. مواقع الوحدات والمستشفيات وسعاتها بيانات محاكاة.")
    with right:
        st.subheader("ترتيب البلاغات حسب الخطورة")
        for inc in sorted(incidents,key=lambda x:(PRIORITY_ORDER[x["priority"]],-x["score"])):
            css={"Critical":"risk-critical","High":"risk-high","Medium":"risk-medium","Low":"risk-low"}[inc["priority"]]
            st.markdown(f'''<div class="panel"><b>{inc['id']} · {TYPE_AR.get(inc.get('type'), 'بلاغ غير مصنف')}</b><br><span class="subtle">{escape(inc['location'])}</span><br><span class="{css}">{PRIORITY_AR[inc['priority']]} · {inc['score']}/100</span><br>مصابون: {count_display(inc, 'injured')} · محاصرون: {inc['trapped']} · وفيات: {deaths_display(inc)}</div>''',unsafe_allow_html=True)
            maps_url = google_maps_location(inc)
            if maps_url:
                st.link_button(f"Google Maps · {inc['id']}", maps_url)
        st.subheader("نقص الموارد")
        if audit["shortages"]:
            for shortage in audit["shortages"]: st.markdown(f'<div class="shortage"><b>{shortage["incident_id"]}</b><br>{shortage["message"]}</div>',unsafe_allow_html=True)
        else: st.success("الخطة المقترحة تغطي الاحتياجات المسجلة بالموارد المتاحة.")

# -------------------------- Agents --------------------------
with tabs[2]:
    st.subheader("تنفيذ الوكلاء — كل وكيل له مهمة ومخرج")
    st.caption("مصدر فهم كل بلاغ ظاهر في سجل وكيل الاستقبال.")
    agent_order=[("intake","1 · Intake Agent","يفهم العامية المصرية ويستخرج نوع الحادث والموقع والأشخاص."),("risk","2 · Risk Assessment Agent","يحسب درجة الخطورة ويرتب الأولويات مع الأسباب."),("resource","3 · Resource Agent","يفحص الوحدات المتاحة والمستشفيات والمسافات."),("planner","4 · Planning Agent","يبني خطة توزيع حسب الأولوية والمسافة والسعة والتخصص."),("supervisor","5 · Supervisor Agent","يكتشف الحجز المزدوج والتخصيص غير الصحيح ونقص الموارد." )]
    traces={x["id"]:x for x in result["traces"]}
    for aid,title,description in agent_order:
        tr=traces[aid]
        with st.expander(f"✅ {title} — {tr['duration_ms']} ms",expanded=True):
            st.write(description)
            st.markdown(f"**المدخل:** {tr['input']}  \n**المخرج:** {tr['output']}  \n**الحالة:** {tr['summary']}")
            if aid=="intake":
                for item in tr["details"]:
                    st.text(f"{item['id']} · {TYPE_AR.get(item['type'], item['type'])} · {item['location']}")
                    st.caption(f"{item['extraction_method']} · مصابون {count_display(item, 'injured')} · محاصرون {item['trapped']} · وفيات {deaths_display(item)}")
            elif aid=="risk":
                for item in tr["details"]:
                    st.write(f"{item['id']}: {PRIORITY_AR[item['priority']]} ({item['score']}/100) — "+"؛ ".join(item["reasons"]))
            elif aid=="resource":
                inv=tr["details"][0]
                for kind,items in inv.items():
                    label=UNIT_AR.get(kind,"مستشفيات")
                    st.write(f"**{label}:** {len(items)}")
            elif aid=="planner":
                for plan in tr["details"][0]:
                    st.write(f"**{plan['incident_id']}**: "+("، ".join(x['unit_id'] for x in plan['assignments']) or "لا يوجد تخصيص")+ (" · عجز: "+"، ".join(UNIT_AR.get(x,x) for x in plan['missing']) if plan['missing'] else ""))
            elif aid=="supervisor": st.write(tr["details"][0]["summary"])
    st.markdown("#### تسليم المهام بين الوكلاء")
    for msg in result["messages"]:
        st.markdown(f'<div class="panel"><b>{msg["from"]} → {msg["to"]}</b><br>{msg["message"]}</div>',unsafe_allow_html=True)
    if result.get("gemini_error"):
        st.error("فشل استدعاء Gemini في آخر محاولة؛ النظام استخدم التحليل المحلي الاحتياطي. تفاصيل الخطأ: "+result["gemini_error"])
    st.caption("شفافية: Gemini يُستخدم لوكيل فهم البلاغ. الوكلاء الأربعة الآخرون ينفذون قواعد وخوارزميات متخصصة قابلة للمراجعة، وليسوا استدعاءات شكلية للنموذج.")

# -------------------------- Plan and human approval --------------------------
with tabs[3]:
    st.subheader("خطة الاستجابة المقترحة")
    st.info("الخطة توصية داخل محاكاة فقط. لا يتم إرسال أي مركبة أو إخطار أي جهة طوارئ.")
    st.caption("الروابط بتفتح اتجاهات القيادة في Google Maps. المسافات وأوقات الوصول المعروضة في الخطة تقديرات المحاكاة.")
    for plan in plans:
        inc=next(x for x in incidents if x["id"]==plan["incident_id"])
        with st.expander(f"{plan['incident_id']} · {PRIORITY_AR[plan['priority']]} · {plan['score']}/100",expanded=True):
            st.write(f"**نوع البلاغ:** {TYPE_AR.get(inc.get('type'), 'بلاغ غير مصنف')}  |  **الموقع:** {inc['location']}")
            if plan["assignments"]:
                for a in plan["assignments"]:
                    unit_id = a["unit_id"]
                    route = google_maps_directions(units_by_id.get(unit_id), inc)
                    route_link = f" · [اتجاهات {unit_id} في Google Maps]({route})" if route else ""
                    st.markdown(f"• {UNIT_AR[a['kind']]} **{unit_id}** — {a['distance_km']} كم — زمن وصول تقديري {a['eta_minutes_estimate']} دقيقة. {a['reason']}.{route_link}")
            elif plan["status"] == "Needs review": st.warning("مطلوب استكمال النوع والموقع قبل تخصيص الموارد.")
            else: st.write("لم يتم تخصيص وحدات.")
            if plan.get("hospital"):
                h = plan["hospital"]
                hospital = hospitals_by_id.get(h["id"])
                route = google_maps_directions(inc, hospital)
                route_link = f" · [اتجاهات للمستشفى في Google Maps]({route})" if route else ""
                st.markdown(f"🏥 إحالة مقترحة: **{h['name']}** — حجز سعة محاكاة {h['beds_reserved']} سرير — {h['distance_km']} كم.{route_link}")
            if plan["missing"]: st.warning("احتياجات غير مغطاة: "+"، ".join(UNIT_AR.get(x,x) for x in plan["missing"]))
    st.divider(); st.subheader("تعديل التخصيص قبل الاعتماد")
    st.caption("تقدر تغيّر الوحدة المقترحة من نفس النوع. بعد التعديل المشرف الآلي يعيد فحص التعارضات.")
    units=st.session_state.units
    edits=[]
    for plan in plans:
        for idx,assignment in enumerate(plan["assignments"]):
            if assignment.get("support_request_id"):
                continue
            options=[u["id"] for u in units if u["kind"]==assignment["kind"]]
            if options:
                current=assignment["unit_id"]
                default_idx=options.index(current) if current in options else 0
                selected=st.selectbox(f"{plan['incident_id']} · {UNIT_AR[assignment['kind']]}",options,index=default_idx,key=f"edit_{st.session_state.plan_revision}_{plan['incident_id']}_{idx}")
                edits.append((plan,idx,selected))
    if st.button("تطبيق التعديلات وإعادة تدقيق الخطة",use_container_width=True):
        incidents_by_id = {incident["id"]: incident for incident in incidents}
        for plan, idx, selected in edits:
            assignment = plan["assignments"][idx]
            if assignment["unit_id"] != selected:
                distance = round(haversine_km(incidents_by_id[plan["incident_id"]], units_by_id[selected]), 1)
                assignment.update(unit_id=selected, distance_km=distance,
                                  eta_minutes_estimate=max(3, round(distance * 3)),
                                  reason="اختيار المشرف")
        refresh_audit(); st.session_state.decision="تم تعديل الخطة — بانتظار اعتماد المشرف"
        st.session_state.logs.append({"time":datetime.now(ZoneInfo("Africa/Cairo")).strftime("%Y-%m-%d %H:%M:%S"),"event":"تعديل تخصيصات الموارد وإعادة التدقيق","mode":"Human edit"})
        persist_operations()
        st.rerun()
    audit=result["audit"]
    st.subheader("نتيجة مراجعة Supervisor Agent")
    if audit["passed"] and not audit["shortages"]: st.success(audit["summary"])
    elif audit["passed"]: st.warning(audit["summary"])
    else: st.error(audit["summary"])
    if audit["conflicts"]:
        for c in audit["conflicts"]: st.error(f"تعارض: الوحدة {c['unit']} مخصصة لـ {c['first']} و{c['second']}.")
    if audit["shortages"]:
        for s in audit["shortages"]: st.warning(f"{s['incident_id']}: {s['message']}")
    note=st.text_area("ملاحظات المشرف وسبب القرار",key="approval_note")
    a,b=st.columns(2)
    if a.button("اعتماد الخطة داخل المحاكاة",type="primary",use_container_width=True):
        if audit["passed"] and all(plan["status"] != "Needs review" for plan in plans):
            st.session_state.decision="معتمدة داخل المحاكاة"
            st.session_state.logs.append({"time":datetime.now(ZoneInfo("Africa/Cairo")).strftime("%Y-%m-%d %H:%M:%S"),"event":"اعتماد الخطة: "+(note or "بدون ملاحظات"),"mode":"Human approval"})
            persist_operations()
            st.success("تم تسجيل اعتماد المشرف.")
        else: st.error("راجع التعارضات والبلاغات اللي لسه محتاجة تحديد النوع أو الموقع قبل الاعتماد.")
    if b.button("رفض الخطة وطلب إعادة التخطيط",use_container_width=True):
        st.session_state.decision="مرفوضة — مطلوب إعادة التخطيط"
        st.session_state.logs.append({"time":datetime.now(ZoneInfo("Africa/Cairo")).strftime("%Y-%m-%d %H:%M:%S"),"event":"رفض الخطة: "+(note or "لم يذكر سبب"),"mode":"Human rejection"})
        persist_operations()
        st.warning("تم تسجيل الرفض. اضغط إعادة تشغيل الوكلاء بعد تعديل الموارد أو البلاغات.")
    st.markdown(f"**حالة قرار المشرف:** {st.session_state.decision}")
    if st.button("إعادة التخطيط",use_container_width=True): run_pipeline(use_api=True); st.rerun()

# -------------------------- Audit / export --------------------------
with tabs[4]:
    st.subheader("سجل التشغيل والتدقيق")
    st.write(f"**حالة التحليل:** {result['model_mode']}  |  **تدفق الوكلاء:** {result.get('workflow_mode','')}  |  **زمن الدورة:** {result['duration_ms']} ms")
    for msg in result["messages"]: st.write(f"• **{msg['from']} → {msg['to']}**: {msg['message']}")
    for entry in reversed(st.session_state.logs): st.markdown(f"- `{entry['time']}` — **{entry['event']}** ({entry['mode']})")
    payload={"simulation_only":True,"city":"Cairo","created_at":datetime.now().isoformat(),"incidents":incidents,"units":units,"hospitals":st.session_state.hospitals,"plan":plans,"audit":audit,"traces":result["traces"],"messages":result["messages"],"human_decision":st.session_state.decision,"logs":st.session_state.logs}
    st.download_button("تنزيل تقرير المحاكاة JSON",json.dumps(payload,ensure_ascii=False,indent=2),file_name="resq_ai_cairo_report.json",mime="application/json")

st.divider()
st.caption("ResQ AI · AOU AI Hackathon 2026 · محاكاة القاهرة فقط · بيانات الموارد افتراضية · الاعتماد النهائي للمشرف البشري · لا يوجد dispatch فعلي.")
