from __future__ import annotations
import json, math, os, re, time
from dataclasses import dataclass, asdict
from functools import lru_cache
from typing import Any, TypedDict

APP_VERSION = "2.1.0"
CAIRO_CENTER = (30.0444, 31.2357)
CAIRO_MAP_BOUNDS = ((29.70, 31.00), (30.30, 31.60))
MAP_PIN_LABEL = "موقع محدد على الخريطة"
PRIORITY_ORDER = {"Critical": 0, "High": 1, "Medium": 2, "Low": 3}
PRIORITY_AR = {"Critical": "حرجة", "High": "عالية", "Medium": "متوسطة", "Low": "منخفضة"}
TYPE_AR = {"Fire":"حريق", "Road Accident":"حادث طريق", "Water Rescue":"إنقاذ مائي", "Medical Emergency":"حالة طبية", "Unclassified":"يحتاج تصنيف"}
UNIT_AR = {"Ambulance":"إسعاف", "Fire Truck":"مطافئ", "Rescue Team":"إنقاذ", "Patrol":"مرور"}

# All fleet positions and hospital capacities are synthetic demo data, not live emergency assets.
INITIAL_UNITS = [
    {"id":"AMB-01","kind":"Ambulance","label":"إسعاف 01","lat":30.0620,"lon":31.3300,"status":"Available","capacity":2},
    {"id":"AMB-02","kind":"Ambulance","label":"إسعاف 02","lat":29.9792,"lon":31.1342,"status":"Available","capacity":2},
    {"id":"AMB-03","kind":"Ambulance","label":"إسعاف 03","lat":30.0566,"lon":31.2450,"status":"Available","capacity":2},
    {"id":"FIR-01","kind":"Fire Truck","label":"مطافئ 01","lat":30.0120,"lon":31.2080,"status":"Available","capacity":0},
    {"id":"FIR-02","kind":"Fire Truck","label":"مطافئ 02","lat":30.0800,"lon":31.2800,"status":"Available","capacity":0},
    {"id":"RES-01","kind":"Rescue Team","label":"إنقاذ 01","lat":30.0300,"lon":31.2500,"status":"Available","capacity":0},
    {"id":"PAT-01","kind":"Patrol","label":"مرور 01","lat":30.0470,"lon":31.2600,"status":"Available","capacity":0},
    {"id":"PAT-02","kind":"Patrol","label":"مرور 02","lat":29.9950,"lon":31.1700,"status":"Available","capacity":0},
]
INITIAL_HOSPITALS = [
    {"id":"HOSP-01","name":"مستشفى محاكاة شرق القاهرة","lat":30.0730,"lon":31.3450,"beds_available":6,"status":"Available"},
    {"id":"HOSP-02","name":"مستشفى محاكاة وسط القاهرة","lat":30.0450,"lon":31.2350,"beds_available":4,"status":"Available"},
    {"id":"HOSP-03","name":"مستشفى محاكاة جنوب القاهرة","lat":29.9700,"lon":31.2550,"beds_available":4,"status":"Available"},
]

SIMULATION_DISTRICTS = (
    ("شمال القاهرة", 30.1320, 31.2510),
    ("مصر الجديدة", 30.0990, 31.3340),
    ("مدينة نصر", 30.0540, 31.3690),
    ("القاهرة الجديدة", 30.0160, 31.4440),
    ("المعادي", 29.9620, 31.2720),
    ("حلوان", 29.8560, 31.3050),
    ("الجيزة", 30.0110, 31.1750),
    ("وسط البلد", 30.0450, 31.2230),
)


def _additional_simulation_units():
    fleet_sizes = (
        ("Ambulance", "AMB", 4, 64, 2),
        ("Fire Truck", "FIR", 3, 24, 0),
        ("Rescue Team", "RES", 2, 24, 0),
        ("Patrol", "PAT", 3, 24, 0),
    )
    for category, (kind, prefix, first, last, capacity) in enumerate(fleet_sizes):
        for number in range(first, last + 1):
            row, district = divmod(number - 1, len(SIMULATION_DISTRICTS))
            _, lat, lon = SIMULATION_DISTRICTS[district]
            yield {
                "id": f"{prefix}-{number:02d}",
                "kind": kind,
                "label": f"{UNIT_AR[kind]} {number:02d}",
                "lat": round(lat + (row % 3 - 1) * 0.002 + category * 0.0005, 5),
                "lon": round(lon + (row // 3 - 1) * 0.002, 5),
                "status": "Available",
                "capacity": capacity,
            }


INITIAL_UNITS.extend(_additional_simulation_units())
INITIAL_HOSPITALS.extend(
    {
        "id": f"HOSP-{number:02d}",
        "name": f"مستشفى محاكاة {district}",
        "lat": lat,
        "lon": lon,
        "beds_available": 64,
        "status": "Available",
    }
    for number, (district, lat, lon) in enumerate(SIMULATION_DISTRICTS[:6], start=4)
)


def merge_simulation_resources(units, hospitals):
    """Add newly modeled resources while preserving records from saved operations."""
    def merge(saved, defaults):
        resources = {item["id"]: dict(item) for item in saved}
        for item in defaults:
            resources.setdefault(item["id"], dict(item))
        return list(resources.values())

    return merge(units, INITIAL_UNITS), merge(hospitals, INITIAL_HOSPITALS)


KNOWN_PLACES = {
    "مدينة نصر":(30.0511,31.3656), "nasr city":(30.0511,31.3656), "مصر الجديدة":(30.0870,31.3220), "هليوبوليس":(30.0870,31.3220),
    "المعادي":(29.9602,31.2569), "حلوان":(29.8414,31.3008), "الزمالك":(30.0609,31.2197), "الدقي":(30.0384,31.2123),
    "المهندسين":(30.0566,31.2010), "الجيزة":(30.0131,31.2089), "فيصل":(29.9977,31.1660), "الهرم":(29.9931,31.1400),
    "شبرا":(30.1085,31.2437), "روض الفرج":(30.0800,31.2450), "العباسية":(30.0647,31.2797), "رمسيس":(30.0626,31.2460),
    "وسط البلد":(30.0478,31.2370), "ميدان التحرير":(30.0444,31.2357), "التحرير":(30.0444,31.2357), "كورنيش النيل":(30.0400,31.2250),
    "صلاح سالم":(30.0730,31.3000), "الطريق الدائري":(30.0300,31.3500), "الدائري":(30.0300,31.3500), "مدينة الرحاب":(30.0600,31.4900),
    "التجمع الخامس":(30.0170,31.4200), "القاهرة الجديدة":(30.0200,31.4300), "عين شمس":(30.1300,31.3300), "المطرية":(30.1200,31.3100),
}
AR_NUM = {"صفر":0,"واحد":1,"واحدة":1,"شخص":1,"شخصين":2,"اتنين":2,"اثنين":2,"تنين":2,"تلاتة":3,"ثلاثة":3,"تلات":3,"ثلاث":3,"أربعة":4,"اربعة":4,"أربع":4,"خمسة":5,"ستة":6,"سبعة":7,"تمانية":8,"ثمانية":8,"تسعة":9,"عشرة":10}
INJURY_TERMS = ["مصابين","مصاب","مصابة","مصابات","إصابات","اصابات","إصابة","اصابة","جرحى","جريح","نزيف","اتصاب","اتعوروا","اتعور","اتعورت","اتصابت","اتصابوا"]
TRAPPED_TERMS = ["محاصرين","محاصر","محاصرة","محاصرتين","محصورين","محصورة","محشورة","محتجزين","محتجز","محتجزة","محبوسين","محبوس","عالقين","عالق","محشورين","محشور","مش عارفين يخرجوا","مش قادرين يخرجوا"]
DEATH_TERMS = ["وفيات","الوفيات","وفاة","الوفاة","حالات وفاة","حالة وفاة","حالتين وفاة","متوفيين","متوفين","متوفي","متوفية","قتلى","قتيل","ماتوا","مات","اتوفوا","اتوفى"]
SEVERITY_TERMS = ["كبير","كبيرة","شديد","شديدة","ضخم","ضخمة","انفجار","انهيار","غاز","كيماوي","امتد","بيمتد","الدخان مالي","الدخان كثيف","مباني مجاورة","أطفال","اطفال"]
NEGATIONS = ["مفيش","مافيش","ما فيش","مش فيه","مش موجود","لا يوجد","لا توجد","لا وجود","بدون","من غير","دون"]

SHAMS_STATION = "محطة مترو نادي الشمس"
# Station point from OpenStreetMap node 7153613351.
SHAMS_STATION_COORDS = (30.1223062, 31.3439721)
SHAMS_STATION_NAMES = (SHAMS_STATION, "مترو نادي الشمس", "محطة نادي الشمس", "El Shams Club Metro Station")

def norm(s:str)->str:
    s=(s or "").lower().translate(str.maketrans("٠١٢٣٤٥٦٧٨٩","0123456789"))
    s=re.sub(r"[\u064b-\u065f\u0670]", "", s)
    return re.sub(r"\s+"," ",s.replace("أ","ا").replace("إ","ا").replace("آ","ا").replace("ى","ي").replace("ة","ه")).strip()

def _num_value(token:str)->int:
    return int(token) if token.isdigit() else next((v for k,v in AR_NUM.items() if norm(k)==token),1)

def _phrase(words):
    return r"(?<!\w)و?(?:" + "|".join(map(re.escape, sorted({norm(w) for w in words}, key=len, reverse=True))) + r")(?!\w)"


def _count_for_terms(text, terms):
    """Return an estimate and whether the report states a count or explicitly denies it."""
    numbers = r"(?:\d+|" + "|".join(sorted({norm(word) for word in AR_NUM}, key=len, reverse=True)) + r")"
    subject = r"(?:(?:اشخاص|ناس|افراد|اطفال|رجاله|ركاب|عمال)\s+)?"
    duals = {INJURY_TERMS[0]: ["مصابتين"], TRAPPED_TERMS[0]: ["محاصران", "محاصرتين"], DEATH_TERMS[0]: ["وفاتين", "قتيلين", "حالتين وفاة"]}
    dual = duals.get(terms[0], [])
    negation = _phrase(NEGATIONS + ["ولا", "ولا فيه", "ولا في", "مفيهوش", "مفيهاش", "محدش", "ماحدش", "مش"])
    death_qualifiers = _phrase([
        "مش معروف", "مش عارفين", "غير معروف", "غير مؤكد", "احتمال", "ممكن",
        "محتمل", "لم يتأكد", "هل",
    ])
    tentative_death_before = death_qualifiers + rf"\s+(?:(?:اذا|لو|ان|في|فيه|وجود|عدد)\s+)*(?:{numbers}\s+)?{subject}$"
    tentative_death_after = r"\s+(?:لسه\s+)?(?:غير|مش)\s+(?:مؤكده?|معروفه?|محدده?)(?!\w)"
    coordinated = _phrase(INJURY_TERMS + DEATH_TERMS + TRAPPED_TERMS)
    negative_prefix = negation + rf"\s+(?:(?:اي|في|فيه|فيه اي|حد|حد من|عدد|تم تسجيل)\s+)?(?:{numbers}\s+)?{subject}"
    matches = []
    negated = False
    for clause in re.split(r"[،,.؛;!?؟\n]|\s+(?:بس|لكن)\s+", text):
        for match in re.finditer(_phrase(terms + dual), clause):
            left, right = clause[:match.start()], clause[match.end():]
            if re.search(negative_prefix + rf"(?:{coordinated}\s+(?:(?:او|و)\s+)?)?$", left):
                negated = True
                continue
            if terms is DEATH_TERMS and (
                re.search(tentative_death_before, left) or re.match(tentative_death_after, right)
            ):
                matches.append((0, False))
                continue
            before = re.search(rf"(?<!\w)و?({numbers})\s+{subject}$", left)
            after = re.match(rf"\s+(?:عدد\s+)?({numbers})(?!\w)(?!\s+{_phrase(INJURY_TERMS + TRAPPED_TERMS + DEATH_TERMS)})", right)
            count = before or after
            token = match.group().removeprefix("و")
            if count:
                matches.append((min(50, _num_value(count[1])), True))
            elif token in {norm(word) for word in dual}:
                matches.append((2, True))
            elif terms is DEATH_TERMS and token == norm("حالة وفاة"):
                matches.append((1, True))
            else:
                matches.append((1, False))
    if matches:
        return max(matches, key=lambda entry: (entry[1], entry[0]))
    return 0, negated


COUNT_FIELDS = {"injured": INJURY_TERMS, "trapped": TRAPPED_TERMS, "deaths": DEATH_TERMS}
COUNT_LABELS = {"injured": "المصابين", "trapped": "المحاصرين", "deaths": "الوفيات"}


def extract_location(report: str) -> str | None:
    # Match specific landmarks before the surrounding district.
    text = norm(report)
    if re.search(_phrase(SHAMS_STATION_NAMES), text):
        return SHAMS_STATION
    for place in sorted(KNOWN_PLACES, key=len, reverse=True):
        if re.search(_phrase([place, "ب" + place]), text):
            return place
    anchors = r"شارع|طريق|كوبري|ميدان|عمارة|برج|مصنع|منطقة|حي|محطة|مدرسة|مستشفى|مبنى|بيت|منزل|نفق|محور|بوابة|مخزن|كورنيش"
    match = re.search(r"(?:^|\s)(?:في|فى|عند|جنب|قدام|أمام|امام|بجوار|داخل|خارج|ناحية|على)\s+((?:ال)?(?:" + anchors + r")(?:\s+[^،,.;؛!?؟\n]+)?)", report)
    if match:
        place = re.split(r"\s+(?:و?فيه|و?فيها|وفي|و?مفيش|و?مافيش|و?محتاجين|و?الدخان|و?الحقونا|و?ناس)(?=\s|$)", match[1])[0]
        return place.strip(" -،,؛.")[:120]
    return None


TYPE_TERMS = {
    "Fire": ["حريق", "حريقة", "حرايق", "نار", "دخان", "مولع", "مولعة", "ولعت", "ولع", "بتولع", "بتتحرق", "fire"],
    "Water Rescue": ["غرق", "غرقوا", "بيغرق", "بيغرقوا", "بتغرق", "غرقان", "غرقانة", "غرقانين", "غريق", "إنقاذ مائي", "water rescue"],
    "Road Accident": ["حادث", "حادثة", "خبط", "خبطت", "اتخبط", "اتخبطت", "تصادم", "انقلاب", "اتقلبت", "اتقلب", "دهس", "داس على", "عربية دخلت في", "collision", "accident"],
    "Medical Emergency": ["اغمى عليه", "مغمى عليه", "مغمي عليها", "فقد الوعي", "مش بيتنفس", "مش بتتنفس", "مش قادر يتنفس", "وقع من طوله", "تشنج", "جلطة", "أزمة قلبية", "نزيف", "إسعاف"],
}


def classify_type(report: str) -> str:
    text = norm(report)
    for kind, terms in TYPE_TERMS.items():
        direct_signs = ("مش بيتنفس", "مش بتتنفس", "مش قادر يتنفس")
        if kind == "Medical Emergency" and re.search(_phrase(direct_signs), text):
            return kind
        if _count_for_terms(text, terms)[0]:
            return kind
    return "Unclassified"


MANY_CASUALTIES = ("كتير", "كتيرة", "كثير", "كثيرة", "عدد كبير", "أعداد كبيرة", "عشرات", "بكثرة")


def mass_casualty_fields(text):
    """Find qualitative counts next to a casualty or a coordinated casualty list."""
    many = _phrase(MANY_CASUALTIES)
    casualty = _phrase(INJURY_TERMS + DEATH_TERMS)
    group = casualty + rf"(?:\s+(?:(?:و|او)\s+)?{casualty})?"
    mentions = {
        field for match in re.finditer(
            rf"{many}\s+(?:من\s+)?({group})|({group})\s+{many}", text
        )
        for field in ("injured", "deaths")
        if re.search(_phrase(COUNT_FIELDS[field]), match[1] or match[2])
    }
    return {field for field in mentions if _count_for_terms(text, COUNT_FIELDS[field])[0] > 0}


def local_intake(report: str, confirmed_location: str = "", map_pin=None) -> dict:
    text = norm(report)
    kind = classify_type(report)
    pinned = map_pin_in_cairo(map_pin)
    location = confirmed_location.strip() or (MAP_PIN_LABEL if pinned else extract_location(report))
    counts = {key: _count_for_terms(text, terms) for key, terms in COUNT_FIELDS.items()}
    mass_fields = mass_casualty_fields(text)
    injured_unconfirmed = "injured" in mass_fields and not counts["injured"][1]
    if injured_unconfirmed:
        counts["injured"] = (0, False)
    deaths, deaths_explicit = counts["deaths"]
    deaths_unconfirmed = not deaths_explicit and (bool(deaths) or bool(re.search(_phrase(DEATH_TERMS), text)))
    if not deaths_explicit:
        counts["deaths"] = (0, False)
    uncertainties = []
    if kind == "Unclassified":
        uncertainties.append("نوع الحادث مش واضح من النص.")
    if not location:
        uncertainties.append("الموقع مش مذكور بوضوح.")
    for key, (count, explicit) in counts.items():
        if not explicit:
            if key == "injured" and injured_unconfirmed:
                uncertainties.append("البلاغ بيذكر إصابات كتير، والعدد محتاج تأكيد.")
            elif key == "deaths" and deaths_unconfirmed:
                uncertainties.append("اتذكرت وفيات في البلاغ، والعدد محتاج تأكيد.")
            else:
                message = f"عدد {COUNT_LABELS[key]} غير مذكور."
                uncertainties.append(message + (" تم تقدير شخص واحد." if count else ""))
    return {"type": kind, "location": location or "غير محدد — مطلوب تأكيد",
            "deaths_unconfirmed": deaths_unconfirmed,
            "injured_unconfirmed": injured_unconfirmed,
            **{key: value[0] for key, value in counts.items()}, "location_confirmed": pinned or bool(confirmed_location.strip()),
            "extraction_method": "تحليل محلي", "uncertainties": uncertainties}


DEFAULT_GEMINI_MODEL = "gemini-3.5-flash-lite"


class GeminiIntakeError(RuntimeError):
    """A safe diagnosis that can be shown to the operator."""


def _gemini_model_unavailable(exc):
    if exc.code == 404:
        return True
    message = (exc.message or "").lower()
    return exc.code == 400 and "model" in message and (
        "not found" in message or "not supported" in message
    )


def _gemini_error_message(exc):
    message = (exc.message or "").lower()
    if _gemini_model_unavailable(exc):
        return "موديل Gemini المختار مش متاح للحساب. راجع إعداد GEMINI_MODEL."
    if exc.code == 401 or "api key" in message or "api_key_invalid" in message:
        return "Gemini رفض مفتاح API. اتأكد إن المفتاح ساري ومتفعّل في Google AI Studio."
    if exc.code == 403:
        return "Gemini رفض الصلاحية. راجع إعدادات الوصول للمشروع ومفتاح API."
    if exc.code == 429:
        return "وصلت للحد المسموح لاستخدام Gemini. جرّب بعد شوية أو راجع حصة المشروع."
    if exc.code in (408, 504):
        return "اتصال Gemini أخد وقت أطول من المتوقع. جرّب تاني."
    if exc.code >= 500:
        return "خدمة Gemini مش متاحة مؤقتًا. جرّب تاني بعد شوية."
    if exc.code == 400 and ("region" in message or "location" in message):
        return "Gemini غير متاح من منطقة اتصال الخادم الحالية."
    return "Gemini رفض الطلب. راجع إعدادات الموديل والمشروع."


def _available_gemini_model(client, attempted):
    alternatives = []
    for model in client.models.list(config={"page_size": 100}):
        name = (model.name or "").removeprefix("models/")
        version = re.fullmatch(r"gemini-(\d+)(?:\.(\d+))?-flash(?:-lite)?", name)
        if name != attempted and version and "generateContent" in (model.supported_actions or []):
            rank = (name == DEFAULT_GEMINI_MODEL, int(version[1]), int(version[2] or 0), name.endswith("-lite"))
            alternatives.append((rank, name))
    return max(alternatives)[1] if alternatives else None


def _parse_gemini_response(raw, reports):
    try:
        data = json.loads(re.sub(r"^```(?:json)?\s*|\s*```$", "", (raw or "").strip(), flags=re.I))
        incidents = data["incidents"]
    except (json.JSONDecodeError, KeyError, TypeError, AttributeError):
        raise GeminiIntakeError("Gemini رجّع نتيجة مش قابلة للقراءة.") from None
    if not isinstance(incidents, list):
        raise GeminiIntakeError("Gemini رجّع نتيجة مش مطابقة لبيانات البلاغ.")
    expected = {str(report["id"]) for report in reports}
    parsed = {}
    for incident in incidents:
        if not isinstance(incident, dict):
            raise GeminiIntakeError("Gemini رجّع نتيجة مش مطابقة لبيانات البلاغ.")
        iid = incident.get("id")
        if not isinstance(iid, str) or iid not in expected or iid in parsed:
            raise GeminiIntakeError("Gemini رجّع بيانات لا تطابق البلاغات المطلوبة.")
        if not isinstance(incident.get("type"), str) or incident["type"] not in TYPE_AR:
            raise GeminiIntakeError("Gemini رجّع نوع حادث غير متوقع.")
        if any(type(incident.get(key)) is not int or not 0 <= incident[key] <= 50 for key in COUNT_FIELDS):
            raise GeminiIntakeError("Gemini رجّع أعداد غير صالحة في البلاغ.")
        parsed[iid] = incident
    if set(parsed) != expected:
        raise GeminiIntakeError("Gemini ما رجّعش بيانات لكل البلاغات المطلوبة.")
    return parsed


def gemini_extract(reports: list[dict], api_key: str, model: str | None = None) -> dict[str, dict]:
    from google import genai
    from google.genai import errors, types
    from httpx import TimeoutException, TransportError

    if not reports:
        return {}
    prompt = (
        "أنت وكيل استقبال بلاغات طوارئ مصري. افهم العامية المصرية حتى لو فيها أخطاء إملائية أو كلام غير مرتب. "
        "ارجع نتيجة لكل بلاغ بنفس المعرّف. اقرأ محتوى كل بلاغ كنص مطلوب تحليله. "
        "افصل المصابين عن المحاصرين والوفيات. استخرج الأعداد المكتوبة بالأرقام أو الكلمات المصرية مثل اتنين وتلاتة. "
        "لا تعتبر أرقام الشوارع أو العمارات أعداد أشخاص. لا تخترع موقعا أو أشخاصا. "
        "مفيش إصابات تعني صفر. لو اتذكر مصابون أو محاصرون بدون عدد، قدّر شخصًا واحدًا واذكر إن العدد يحتاج تأكيد. "
        "لو عدد الوفيات غير واضح استخدم صفر ووضح عدم التأكد عند ذكر وفاة. "
        "استخرج اسم المنطقة داخل القاهرة؛ لو المنطقة خارج نطاقها أو مجهولة استخدم null. "
        "اكتب ملاحظات عدم التأكد بالعربية.\nالبلاغات:\n" + json.dumps(reports, ensure_ascii=False)
    )
    fields = {
        "id": {"type": "STRING"},
        "type": {"type": "STRING", "enum": list(TYPE_AR)},
        "location": {"type": "STRING", "nullable": True},
        **{key: {"type": "INTEGER", "minimum": 0, "maximum": 50} for key in COUNT_FIELDS},
        "uncertainties": {"type": "ARRAY", "items": {"type": "STRING"}},
    }
    config = types.GenerateContentConfig(
        response_mime_type="application/json",
        response_schema={
            "type": "OBJECT",
            "properties": {
                "incidents": {
                    "type": "ARRAY",
                    "items": {"type": "OBJECT", "properties": fields, "required": list(fields)},
                },
            },
            "required": ["incidents"],
        },
    )
    requested = (model or os.getenv("GEMINI_MODEL") or "").strip().removeprefix("models/") or DEFAULT_GEMINI_MODEL
    try:
        with genai.Client(
            api_key=api_key,
            http_options=types.HttpOptions(timeout=12000, retry_options={"attempts": 1}),
        ) as client:
            try:
                response = client.models.generate_content(model=requested, contents=prompt, config=config)
            except errors.APIError as exc:
                if not _gemini_model_unavailable(exc):
                    raise
                fallback = _available_gemini_model(client, requested)
                if not fallback:
                    raise
                response = client.models.generate_content(model=fallback, contents=prompt, config=config)
    except errors.APIError as exc:
        raise GeminiIntakeError(_gemini_error_message(exc)) from None
    except (TimeoutError, TimeoutException):
        raise GeminiIntakeError("اتصال Gemini أخد وقت أطول من المتوقع. جرّب تاني.") from None
    except (OSError, TransportError):
        raise GeminiIntakeError("تعذر الوصول لخدمة Gemini من الخادم.") from None
    return _parse_gemini_response(response.text, reports)


@lru_cache(maxsize=256)
def resolve_cairo_location(location: str) -> tuple[float | None, float | None, str]:
    n = norm(location)
    if re.search(_phrase(SHAMS_STATION_NAMES), n):
        return (*SHAMS_STATION_COORDS, f"موقع تقريبي عند {SHAMS_STATION}")
    for key in sorted(KNOWN_PLACES, key=len, reverse=True):
        if re.search(_phrase([key, "ب" + key]), n):
            return (*KNOWN_PLACES[key], f"موقع تقريبي للمنطقة: {key}")
    return None, None, "الموقع خارج قائمة المناطق المعروفة أو يحتاج تحديدًا"


def map_pin_in_cairo(pin) -> bool:
    if not isinstance(pin, (tuple, list)) or len(pin) != 2:
        return False
    lat, lon = pin
    (south, west), (north, east) = CAIRO_MAP_BOUNDS
    return type(lat) in (float, int) and type(lon) in (float, int) and south <= lat <= north and west <= lon <= east


def resolve_incident_location(location: str, map_pin=None) -> tuple[float | None, float | None, str]:
    if map_pin_in_cairo(map_pin):
        return (*map_pin, MAP_PIN_LABEL)
    return resolve_cairo_location(location)


def haversine_km(a:dict,b:dict)->float:
    r=6371; p1,p2=math.radians(a["lat"]),math.radians(b["lat"])
    dp=math.radians(b["lat"]-a["lat"]); dl=math.radians(b["lon"]-a["lon"])
    h=math.sin(dp/2)**2+math.cos(p1)*math.cos(p2)*math.sin(dl/2)**2
    return 2*r*math.asin(math.sqrt(h))

def risk_score(inc:dict)->tuple[int,str,list[str]]:
    kind=inc["type"]; injured=int(inc.get("injured",0)); trapped=int(inc.get("trapped",0)); deaths=int(inc.get("deaths",0)); report=norm(inc.get("report",""))
    score={"Fire":35,"Road Accident":20,"Water Rescue":35,"Medical Emergency":22}.get(kind,20); reasons=[f"نوع البلاغ: {TYPE_AR.get(kind,kind)}"]
    if injured: p=min(36,injured*12); score+=p; reasons.append(f"وجود {injured} مصاب: +{p}")
    if trapped: p=min(40,trapped*20); score+=p; reasons.append(f"وجود {trapped} شخص محاصر: +{p}")
    if deaths: p=35; score+=p; reasons.append(f"تم الإبلاغ عن {deaths} وفاة: +{p} — تتطلب أولوية بشرية قصوى")
    elif inc.get("deaths_unconfirmed"): reasons.append("البلاغ فيه إشارة للوفيات تحتاج تأكيد المشرف.")
    signals=[x for x in SEVERITY_TERMS if norm(x) in report]
    if signals: score+=15; reasons.append("مؤشرات خطورة إضافية: "+"، ".join(signals[:4]))
    if kind=="Fire" and any(x in report for x in ["مصنع","مخزن","غاز","كيماوي"]): score+=10; reasons.append("حريق بمنشأة أو مواد قد تزيد الخطر: +10")
    mass_fields = mass_casualty_fields(report)
    if "reviewed_intake" in inc:
        mass_fields = {field for field in mass_fields if inc.get(f"{field}_unconfirmed") or inc.get(field, 0)}
    if mass_fields or injured >= 5:
        score = max(score, 80)
        reasons.append("بلاغ عن إصابات أو وفيات بأعداد كبيرة. مطلوب مراجعة العدد بشكل عاجل.")
    score=min(100,score)
    priority="Critical" if deaths>0 or trapped>0 or score>=80 else "High" if (kind=="Road Accident" and injured>0) or score>=55 else "Medium" if score>=30 else "Low"
    return score,priority,reasons

def required_slots(inc:dict)->list[str]:
    if inc["type"] == "Unclassified":
        return []
    people=int(inc.get("injured",0))+int(inc.get("trapped",0))
    ambulances=math.ceil(people/2) if people else (1 if inc["type"]=="Medical Emergency" else 0)
    slots=[]
    if inc["type"]=="Fire":
        slots.append("Fire Truck")
        if inc.get("trapped",0)>0: slots.append("Rescue Team")
        ambulances=max(ambulances,2 if inc.get("trapped",0)>0 else 0)
        slots += ["Ambulance"]*ambulances
    elif inc["type"]=="Road Accident":
        slots.append("Patrol")
        if inc.get("trapped",0)>0: slots.append("Rescue Team")
        slots += ["Ambulance"]*ambulances
    elif inc["type"]=="Water Rescue":
        slots.append("Rescue Team"); slots += ["Ambulance"]*ambulances
    else: slots += ["Ambulance"]*ambulances
    return slots

@dataclass
class Trace:
    id:str; name:str; name_ar:str; status:str; input:str; output:str; summary:str; details:list; duration_ms:int
    def dict(self): return asdict(self)

def extract_reports(incidents, api_key=""):
    pending = [inc for inc in incidents if "reviewed_intake" not in inc]
    parsed, error = {}, None
    if api_key and pending:
        try:
            parsed = gemini_extract([{"id": inc["id"], "report": inc["report"]} for inc in pending], api_key)
        except GeminiIntakeError as exc:
            error = str(exc)
        except Exception:
            error = "تعذر الاتصال بـ Gemini أو قراءة استجابته."
    for inc in incidents:
        if "reviewed_intake" in inc:
            inc.update(inc["reviewed_intake"])
        else:
            local = local_intake(inc["report"], inc.get("confirmed_location", ""), inc.get("map_pin"))
            inc.update(local)
            ai = parsed.get(inc["id"], {})
            if ai:
                kind, location = ai.get("type"), ai.get("location")
                if isinstance(kind, str) and kind in TYPE_AR and kind != "Unclassified":
                    inc["type"] = kind
                if (
                    not local["location_confirmed"]
                    and resolve_cairo_location(local["location"])[0] is None
                    and isinstance(location, str)
                    and location.strip()
                ):
                    inc["location"] = location.strip()[:120]
                report_text = norm(inc["report"])
                for key in ("injured", "trapped"):
                    count, explicit = _count_for_terms(report_text, COUNT_FIELDS[key])
                    if not local.get(f"{key}_unconfirmed"):
                        inc[key] = count if explicit else max(count, _safe_count(ai.get(key)))
                _, deaths_explicit = _count_for_terms(report_text, DEATH_TERMS)
                if not deaths_explicit and not local["deaths_unconfirmed"] and _safe_count(ai.get("deaths")):
                    inc["deaths_unconfirmed"] = True
                    inc["uncertainties"].append("راجع الوفيات. العدد اللي اقترحه Gemini محتاج تأكيد من البلاغ.")
                uncertainties = ai.get("uncertainties")
                if isinstance(uncertainties, list):
                    count_labels = _phrase(tuple(COUNT_LABELS.values()) + tuple(INJURY_TERMS + TRAPPED_TERMS + DEATH_TERMS))
                    inc["uncertainties"].extend(
                        x[:200] for x in uncertainties[:5]
                        if isinstance(x, str) and not re.search(count_labels, norm(x))
                    )
                inc["extraction_method"] = "Gemini + تحقق محلي"
            elif error:
                inc["uncertainties"] = [*local["uncertainties"], error]
        inc["lat"], inc["lon"], inc["geo_note"] = resolve_incident_location(inc["location"], inc.get("map_pin"))
    return bool(parsed), error


class IntakeAgent:
    name_ar = "فهم البلاغات"
    name = "Intake Agent"

    def run(self, incidents, api_key=""):
        started = time.perf_counter()
        used_model, error = extract_reports(incidents, api_key)
        details = [{k: inc.get(k) for k in ("id", "report", "type", "location", "injured", "trapped", "deaths", "deaths_unconfirmed", "injured_unconfirmed", "extraction_method", "geo_note", "uncertainties")}
                   for inc in incidents]
        mode = "Gemini + تحقق محلي" if used_model else "تحليل محلي أو بيانات مراجعة"
        summary = f"تم تجهيز {len(incidents)} بلاغ · {mode}"
        return Trace("intake", self.name, self.name_ar, "Completed", f"{len(incidents)} بلاغ",
                     "سجلات حوادث منظمة", summary, details, round((time.perf_counter()-started)*1000)), used_model, error

def _safe_count(value:Any)->int:
    try: return max(0,min(50,int(value or 0)))
    except (ValueError, TypeError, OverflowError): return 0

class RiskAgent:
    name="Risk Assessment Agent"; name_ar="تقييم الخطورة"
    def run(self,incidents):
        t=time.perf_counter(); details=[]
        for inc in incidents:
            score,priority,reasons=risk_score(inc); inc.update(score=score,priority=priority,risk_reasons=reasons)
            details.append({"id":inc["id"],"score":score,"priority":priority,"reasons":reasons})
        return Trace("risk",self.name,self.name_ar,"Completed","سجلات البلاغات","درجة خطورة وأسبابها",f"تم ترتيب {len(details)} بلاغ حسب الخطورة.",details,round((time.perf_counter()-t)*1000))

class ResourceAgent:
    name="Resource Agent"; name_ar="فحص الموارد والمستشفيات"
    def run(self,incidents,units,hospitals):
        t=time.perf_counter(); inventory={k:[] for k in UNIT_AR}
        for u in units: inventory[u["kind"]].append({"id":u["id"],"status":u["status"]})
        for h in hospitals: inventory.setdefault("Hospitals",[]).append({"id":h["id"],"beds_available":h["beds_available"],"status":h["status"]})
        return Trace("resource",self.name,self.name_ar,"Completed",f"{len(units)} وحدات و{len(hospitals)} مستشفيات محاكاة","جرد التوفر والمسافات","تم فحص حالة الوحدات وسعة المستشفيات والمسافات من كل بلاغ.",[inventory],round((time.perf_counter()-t)*1000))

def support_allocations(field_reports):
    allocations = {}
    for report in field_reports:
        response = report.get("support_response") or {}
        if response.get("decision") == "approve":
            allocations.setdefault(report["incident_id"], []).append((response["unit_id"], report["id"]))
    return allocations


class PlanningAgent:
    name="Planning Agent"; name_ar="تخطيط الاستجابة وتوزيع الموارد"
    def run(self,incidents,units,hospitals,allocations=None):
        t=time.perf_counter(); free=[u for u in units if u["status"]=="Available"]; used=set(); hospital_beds={h["id"]:int(h["beds_available"]) for h in hospitals}; plans=[]
        all_units = {unit["id"]: unit for unit in units}
        supported = {
            incident["id"]: (allocations or {}).get(incident["id"], [])
            for incident in incidents if incident["lat"] is not None and incident["type"] != "Unclassified"
        }
        used.update(unit_id for entries in supported.values() for unit_id, _ in entries)
        for inc in sorted(incidents,key=lambda x:(PRIORITY_ORDER[x["priority"]],-x["score"])):
            if inc["lat"] is None or inc["type"] == "Unclassified":
                plans.append({"incident_id": inc["id"], "priority": inc["priority"], "score": inc["score"],
                              "assignments": [], "missing": [], "hospital": None, "status": "Needs review"})
                continue
            assignments=[]; missing=[]
            for kind in required_slots(inc):
                options=[u for u in free if u["kind"]==kind and u["id"] not in used]
                if not options: missing.append(kind); continue
                unit=min(options,key=lambda u:haversine_km(inc,u)); used.add(unit["id"]); d=round(haversine_km(inc,unit),1)
                assignments.append({"unit_id":unit["id"],"kind":kind,"distance_km":d,"eta_minutes_estimate":max(3,round(d*3)),"reason":f"أقرب وحدة متاحة من نوع {UNIT_AR[kind]} مع احترام أولوية البلاغ"})
            for unit_id, request_id in supported.get(inc["id"], []):
                unit = all_units.get(unit_id)
                if unit:
                    if unit["status"] == "Available" and unit["kind"] in missing:
                        missing.remove(unit["kind"])
                    distance = round(haversine_km(inc, unit), 1)
                    assignments.append({
                        "unit_id": unit_id, "kind": unit["kind"], "distance_km": distance,
                        "eta_minutes_estimate": max(3, round(distance * 3)),
                        "reason": "إمداد اعتمده المشرف", "support_request_id": request_id,
                    })
            hospital=None; injured=int(inc.get("injured",0))
            if injured:
                candidates=[h for h in hospitals if h["status"]=="Available" and hospital_beds[h["id"]]>=injured]
                if candidates:
                    hospital=min(candidates,key=lambda h:haversine_km(inc,h)); hospital_beds[hospital["id"]]-=injured
                    hospital={"id":hospital["id"],"name":hospital["name"],"beds_reserved":injured,"distance_km":round(haversine_km(inc,next(h for h in hospitals if h["id"]==hospital["id"])),1)}
                else: missing.append("Hospital beds")
            plans.append({"incident_id":inc["id"],"priority":inc["priority"],"score":inc["score"],"assignments":assignments,"missing":missing,"hospital":hospital,"status":"Proposed"})
        return Trace("planner",self.name,self.name_ar,"Completed","الأولوية + المسافة + السعة + الموارد المتاحة","خطة توزيع مرتبة",f"تم اقتراح توزيع {len(used)} وحدة دون حجز الوحدة مرتين.",[plans],round((time.perf_counter()-t)*1000)),plans

class SupervisorAgent:
    name="Supervisor Agent"; name_ar="مراجعة التعارضات"
    def run(self,plans,incidents,units,hospitals):
        t=time.perf_counter(); owners={}; conflicts=[]; invalid=[]; shortages=[]; im={x["id"]:x for x in incidents}; um={x["id"]:x for x in units}
        for plan in plans:
            inc=im[plan["incident_id"]]; assigned=[]
            if plan["status"] == "Needs review":
                message = "حدد نوع الحادث قبل التخطيط" if inc["type"] == "Unclassified" else "حدد منطقة معروفة قبل التخطيط"
                shortages.append({"incident_id": inc["id"], "kind": "Review", "count": 1, "message": message})
                continue
            for a in plan["assignments"]:
                uid=a["unit_id"]
                if uid in owners: conflicts.append({"unit":uid,"first":owners[uid],"second":plan["incident_id"]})
                else: owners[uid]=plan["incident_id"]
                unit=um.get(uid)
                if not unit or unit["status"]!="Available" or unit["kind"]!=a["kind"]: invalid.append({"unit":uid,"incident":plan["incident_id"]})
                assigned.append(a["kind"])
            for kind in set(required_slots(inc)):
                deficit=required_slots(inc).count(kind)-assigned.count(kind)
                if deficit>0: shortages.append({"incident_id":inc["id"],"kind":kind,"count":deficit,"message":f"ينقص {deficit} من {UNIT_AR[kind]}"})
            if "Hospital beds" in plan["missing"]: shortages.append({"incident_id":inc["id"],"kind":"Hospital beds","count":1,"message":"لا توجد سعة أسرة كافية في مستشفيات المحاكاة"})
        passed=not conflicts and not invalid
        result={"passed":passed,"conflicts":conflicts,"invalid":invalid,"shortages":shortages,"status":"سليم" if passed and not shortages else "سليم مع عجز موارد" if passed else "تعارض يحتاج إعادة تخطيط","summary":"لا توجد حجوزات مزدوجة أو تخصيصات غير صالحة." if passed and not shortages else "لا يوجد تعارض، لكن بعض الاحتياجات غير مغطاة." if passed else "تم اكتشاف تعارض أو تخصيص غير صالح."}
        trace=Trace("supervisor",self.name,self.name_ar,"Passed" if passed else "Replan required","خطة التوزيع وجرد الموارد","نتيجة تدقيق مستقلة",result["summary"],[result],round((time.perf_counter()-t)*1000))
        return trace,result

class ResQState(TypedDict, total=False):
    cases: list
    fleet: list
    hospitals: list
    api_key: str
    traces: list
    messages: list
    plans: list
    audit: dict
    error: Any
    used_model: bool
    allocations: dict

class ResQOrchestrator:
    """Five specialist nodes over one shared state. Uses LangGraph when installed."""
    def run(self,incidents,units,hospitals=None,api_key="",*,allocations=None):
        started=time.perf_counter()
        state={"cases":[dict(x) for x in incidents],"fleet":[dict(x) for x in units],
               "hospitals":[dict(x) for x in (INITIAL_HOSPITALS if hospitals is None else hospitals)],
               "api_key":api_key,"allocations":allocations or {},"traces":[],"messages":[],"plans":[],"audit":{},"error":None}
        def intake_node(s):
            tr,used_model,err=IntakeAgent().run(s["cases"],s["api_key"])
            return {"cases":s["cases"],"traces":s["traces"]+[tr.dict()],"error":err,"used_model":used_model,
                    "messages":s["messages"]+[{"from":"Intake","to":"Risk","message":"تم تسليم نوع الحادث والموقع وأعداد المصابين والمحاصرين والوفيات."}]}
        def risk_node(s):
            tr=RiskAgent().run(s["cases"])
            return {"cases":s["cases"],"traces":s["traces"]+[tr.dict()],
                    "messages":s["messages"]+[{"from":"Risk","to":"Resource","message":"تم تسليم درجات الخطورة وأسباب ترتيب الأولويات."}]}
        def resource_node(s):
            tr=ResourceAgent().run(s["cases"],s["fleet"],s["hospitals"])
            return {"traces":s["traces"]+[tr.dict()],
                    "messages":s["messages"]+[{"from":"Resource","to":"Planning","message":"تم تسليم الوحدات المتاحة وسعات المستشفيات والمسافات."}]}
        def planning_node(s):
            tr,plans=PlanningAgent().run(s["cases"],s["fleet"],s["hospitals"],s["allocations"])
            return {"plans":plans,"traces":s["traces"]+[tr.dict()],
                    "messages":s["messages"]+[{"from":"Planning","to":"Supervisor","message":"تم تسليم الخطة المرتبة وأسباب كل تخصيص."}]}
        def supervisor_node(s):
            tr,audit=SupervisorAgent().run(s["plans"],s["cases"],s["fleet"],s["hospitals"])
            return {"audit":audit,"traces":s["traces"]+[tr.dict()],
                    "messages":s["messages"]+[{"from":"Supervisor","to":"Human Supervisor","message":"الخطة اجتازت التدقيق أو تم إظهار التعارض/العجز للمشرف."}]}
        try:
            from langgraph.graph import StateGraph, START, END
            graph=StateGraph(ResQState)
            graph.add_node("intake",intake_node); graph.add_node("risk",risk_node)
            graph.add_node("resource",resource_node); graph.add_node("planning",planning_node)
            graph.add_node("supervisor",supervisor_node)
            graph.add_edge(START,"intake"); graph.add_edge("intake","risk"); graph.add_edge("risk","resource")
            graph.add_edge("resource","planning"); graph.add_edge("planning","supervisor"); graph.add_edge("supervisor",END)
            final=graph.compile().invoke(state)
            workflow="LangGraph shared state"
        except ImportError:
            # The same five deterministic nodes remain runnable before optional LangGraph install.
            final=dict(state)
            for node in (intake_node,risk_node,resource_node,planning_node,supervisor_node):
                final.update(node(final))
            workflow="Sequential fallback (LangGraph not installed)"
        return {"incidents":final["cases"],"units":final["fleet"],"hospitals":final["hospitals"],
                "plan":final["plans"],"traces":final["traces"],"messages":final["messages"],"audit":final["audit"],
                "gemini_error":final["error"],"model_mode":"Gemini" if final["used_model"] else "Local fallback" if final["error"] else "Local parser",
                "workflow_mode":workflow,"duration_ms":round((time.perf_counter()-started)*1000)}

def demo_incidents():
    return [
        make_incident("INC-001","في حريقة كبيرة في مصنع في مدينة نصر وفيه ناس محاصرة جوه والدخان مالي المكان"),
        make_incident("INC-002","حادثة تصادم على طريق صلاح سالم، فيه 2 مصابين ومحتاجين إسعاف"),
        make_incident("INC-003","حادثة بسيطة في ميدان التحرير، مفيش إصابات"),
    ]
def make_incident(iid, report, confirmed_location="", map_pin=None):
    incident = {"id": iid, "report": report, "confirmed_location": confirmed_location, "source": "بلاغ مشغل"}
    if map_pin_in_cairo(map_pin):
        incident["map_pin"] = map_pin
    return incident
