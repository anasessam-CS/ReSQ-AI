const $ = (selector) => document.querySelector(selector);
const $$ = (selector) => Array.from(document.querySelectorAll(selector));
const CAIRO = [30.0444, 31.2357];
const CAIRO_BOUNDS = [[29.70, 31.00], [30.30, 31.60]];
const AREAS = {
  "مدينة نصر": [30.0511, 31.3656],
  "مصر الجديدة": [30.0870, 31.3220],
  "المعادي": [29.9602, 31.2569],
  "وسط البلد": [30.0478, 31.2370],
  "ميدان التحرير": CAIRO,
  "صلاح سالم": [30.073, 31.300],
  "شبرا": [30.1085, 31.2437],
  "الجيزة": [30.0131, 31.2089],
  "القاهرة الجديدة": [30.0200, 31.4300],
};
const TITLES = {
  Fire: "حريق",
  "Road Accident": "حادث طريق",
  "Water Rescue": "إنقاذ مائي",
  "Medical Emergency": "حالة طبية",
  Unclassified: "بلاغ يحتاج تصنيف",
};
const PRIORITIES = { Critical: "حرجة", High: "عالية", Medium: "متوسطة", Low: "منخفضة" };
const UNIT_TYPES = { Ambulance: "إسعاف", "Fire Truck": "مطافئ", "Rescue Team": "إنقاذ", Patrol: "مرور", "Hospital beds": "أسرة المستشفيات" };
const FIELD_STATUSES = {
  en_route: "في الطريق",
  on_scene: "وصلت للموقع",
  transporting: "بتنقل حالة",
  completed: "المهمة اكتملت",
  blocked: "فيه عائق",
  beds_ready: "الأسرة جاهزة",
  received: "تم استقبال الحالة",
};
const FIELD_UNIT_STATUSES = ["en_route", "on_scene", "transporting", "completed", "blocked"];
const HOSPITAL_STATUSES = ["beds_ready", "received", "completed", "blocked"];
const LOG_TYPES = {
  "Human approval": "اعتماد",
  "Human rejection": "رفض",
  "Human edit": "تعديل",
  "Support decision": "قرار إمداد",
  "Field report": "تحديث ميداني",
  "Local parser": "تحليل محلي",
  "Local fallback": "تحليل محلي",
};
const MAP_COLORS = { Critical: "#b83137", High: "#bc722c", Medium: "#3a6f75", Low: "#526c7e" };

const state = {
  operations: null,
  view: "dashboard",
  activeIncident: null,
  reportPin: null,
  reportPreview: null,
  dashboardMap: null,
  dashboardMarkers: null,
  reportMap: null,
  reportMarker: null,
  unitId: null,
  unitSnapshot: null,
  unitIncidentId: null,
  unitRequest: 0,
  feedbackPending: false,
  fieldRevision: -1,
  fieldSnapshot: null,
  fieldReports: [],
  toastTimer: null,
};

function node(tag, className = "", text = "") {
  const element = document.createElement(tag);
  if (className) element.className = className;
  if (text !== "") element.textContent = text;
  return element;
}

function setText(selector, value) {
  const element = $(selector);
  if (element) element.textContent = value;
}

function empty(text) {
  return node("p", "empty-state", text);
}

function number(value) {
  return new Intl.NumberFormat("ar-EG").format(value);
}

function normalize(value) {
  return String(value ?? "")
    .normalize("NFKD")
    .replace(/\p{M}/gu, "")
    .replace(/[أإآٱ]/g, "ا")
    .replace(/ى/g, "ي")
    .replace(/[٠-٩]/g, (digit) => String("٠١٢٣٤٥٦٧٨٩".indexOf(digit)))
    .trim()
    .toLowerCase();
}

function badge(priority) {
  return node("span", `badge ${priority?.toLowerCase() || "muted"}`, PRIORITIES[priority] || "قيد التقييم");
}

function notify(message, isError = false) {
  const toast = $("#toast");
  if (!toast) return;
  window.clearTimeout(state.toastTimer);
  toast.textContent = message;
  toast.classList.toggle("error", isError);
  toast.hidden = false;
  state.toastTimer = window.setTimeout(() => { toast.hidden = true; }, isError ? 7500 : 4200);
}

function banner(element, message, isError = false) {
  if (!element) return;
  element.textContent = message;
  element.hidden = !message;
  element.classList.toggle("error", isError);
  element.setAttribute("role", isError ? "alert" : "status");
}

async function request(path, body) {
  let response;
  try {
    response = await fetch(path, {
      headers: body === undefined ? { Accept: "application/json" } : { "Content-Type": "application/json", Accept: "application/json" },
      ...(body === undefined ? {} : { method: "POST", body: JSON.stringify(body) }),
    });
  } catch {
    throw new Error("الاتصال بالخادم انقطع. حاول مرة تانية.");
  }
  const result = await response.json().catch(() => null);
  if (!response.ok || !result) {
    const message = typeof result?.detail === "string" ? result.detail : "الخادم ما قدرش يكمل الطلب. حاول مرة تانية.";
    const error = new Error(message);
    error.status = response.status;
    throw error;
  }
  return result;
}

function point(entry) {
  return Number.isFinite(entry?.lat) && Number.isFinite(entry?.lon) ? [entry.lat, entry.lon] : null;
}

function directions(destination, origin = null) {
  const target = point(destination);
  if (!target) return null;
  const start = point(origin);
  const params = start
    ? new URLSearchParams({ api: "1", origin: start.join(","), destination: target.join(","), travelmode: "driving" })
    : new URLSearchParams({ api: "1", query: target.join(",") });
  return `https://www.google.com/maps/${start ? "dir" : "search"}/?${params}`;
}

function mapLink(href, label) {
  const link = node("a", "text-link", label);
  link.href = href;
  link.target = "_blank";
  link.rel = "noopener noreferrer";
  return link;
}

function chosenIncident() {
  return state.operations?.incidents.find((incident) => incident.id === state.activeIncident);
}

function setView() {
  const name = window.location.hash.slice(1);
  const match = /^unit\/([A-Za-z0-9-]{1,40})$/.exec(name);
  const unitId = match?.[1].toUpperCase() || null;
  const view = unitId ? "unit" : $$("[data-view]").some((section) => section.dataset.view === name) ? name : "dashboard";
  const previousView = state.view;
  state.view = view;
  if (state.unitId !== unitId) {
    state.unitRequest++;
    state.unitId = unitId;
    state.unitSnapshot = null;
    state.unitIncidentId = null;
    state.feedbackPending = false;
    $("#unit-feedback-form")?.reset();
    banner($("#unit-feedback-message"), "");
  }
  for (const section of $$("[data-view]")) section.hidden = section.dataset.view !== view;
  for (const nav of $$("[data-nav]")) {
    if (nav.dataset.nav === view) nav.setAttribute("aria-current", "page");
    else nav.removeAttribute("aria-current");
    nav.classList.toggle("active", nav.dataset.nav === (view === "unit" ? "resources" : view));
  }
  if (view === "dashboard" || view === "report") {
    requestAnimationFrame(() => {
      if (view === "dashboard") {
        initDashboardMap();
        state.dashboardMap?.invalidateSize();
        renderMap();
      } else {
        initReportMap();
        state.reportMap?.invalidateSize();
      }
    });
  }
  if (view === "unit") {
    if (!state.unitSnapshot) {
      setText("#unit-heading", unitId || "صفحة الوحدة");
      setText("#unit-subtitle", unitId ? "جاري تحميل تكليف الوحدة…" : "اختار وحدة من دليل الموارد.");
      setText("#unit-status", "");
      $("#unit-assignments")?.replaceChildren();
      $("#unit-timeline")?.replaceChildren();
      renderUnitForm();
    }
    if (unitId) refreshUnit();
  }
  if (["agents", "resources"].includes(view) && previousView !== view && state.operations) {
    refreshOperations().catch((error) => notify(error.message, true));
  }
  const pageTitles = { dashboard: "غرفة العمليات", report: "بلاغ جديد", history: "سجل التشغيل", agents: "الوكلاء الخمسة", resources: "خطة الاستجابة", unit: "صفحة الوحدة" };
  document.title = `${pageTitles[view]} | ResQ AI`;
}

function initMap(id) {
  const container = document.getElementById(id);
  if (!container) return null;
  if (!window.L) {
    container.replaceChildren(empty("الخريطة غير متاحة دلوقتي."));
    return null;
  }
  const map = window.L.map(container, {
    maxBounds: CAIRO_BOUNDS,
    maxBoundsViscosity: 0.8,
    minZoom: 9,
    zoomControl: false,
    scrollWheelZoom: false,
  }).setView(CAIRO, 11);
  window.L.control.zoom({ position: "topleft", zoomInTitle: "تكبير", zoomOutTitle: "تصغير" }).addTo(map);
  map.attributionControl.setPrefix(false);
  window.L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
    maxZoom: 19,
    attribution: '© <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',
  }).addTo(map);
  return map;
}

function initDashboardMap() {
  if (state.dashboardMap) return;
  state.dashboardMap = initMap("dashboard-map");
  if (state.dashboardMap) state.dashboardMarkers = window.L.layerGroup().addTo(state.dashboardMap);
}

function renderMap() {
  if (!state.dashboardMarkers || !state.operations) return;
  state.dashboardMarkers.clearLayers();
  const assigned = new Set(state.operations.plan.flatMap((plan) => plan.assignments.map(({ unit_id }) => unit_id)));
  for (const unit of state.operations.units) {
    if (!assigned.has(unit.id)) continue;
    const coordinates = point(unit);
    if (!coordinates) continue;
    const marker = window.L.circleMarker(coordinates, {
      radius: 5, color: "#edf2ef", weight: 1.5, fillColor: "#39746b", fillOpacity: 1,
    });
    marker.bindTooltip(node("span", "", unit.label || unit.id));
    marker.addTo(state.dashboardMarkers);
  }
  for (const incident of state.operations.incidents) {
    const coordinates = point(incident);
    if (!coordinates) continue;
    const selected = state.activeIncident === incident.id;
    const display = node("span", `map-pin ${incident.priority?.toLowerCase() || "low"}${selected ? " selected" : ""}`);
    display.style.setProperty("--pin-color", MAP_COLORS[incident.priority] || MAP_COLORS.Low);
    const icon = window.L.divIcon({ className: "leaflet-incident-icon", html: display, iconSize: [24, 24], iconAnchor: [12, 12] });
    const label = `${incident.id} · ${TITLES[incident.type] || "بلاغ"} · ${incident.location || "الموقع غير محدد"}`;
    const marker = window.L.marker(coordinates, { icon, title: label, alt: label, zIndexOffset: selected ? 1000 : 100 });
    marker.bindTooltip(node("span", "", label));
    marker.on("click", () => selectIncident(incident.id, false));
    marker.addTo(state.dashboardMarkers);
  }
}

function updateReportPin(pin, label = "") {
  state.reportPin = pin;
  if (state.reportMarker) {
    state.reportMarker.remove();
    state.reportMarker = null;
  }
  if (pin && state.reportMap) {
    state.reportMarker = window.L.circleMarker(pin, {
      radius: 9, color: "#fff", weight: 3, fillColor: "#b83137", fillOpacity: 1,
    }).addTo(state.reportMap);
  }
  setText("#pin-status", pin ? (label || "اتحدد موقع البلاغ على الخريطة") : "اختار نقطة على الخريطة");
  const clearButton = $("#clear-pin");
  if (clearButton) clearButton.disabled = !pin;
  invalidatePreview();
}

function chooseCoordinates(lat, lon, label) {
  if (lat < CAIRO_BOUNDS[0][0] || lat > CAIRO_BOUNDS[1][0] || lon < CAIRO_BOUNDS[0][1] || lon > CAIRO_BOUNDS[1][1]) {
    notify("اختار نقطة جوّه نطاق القاهرة.", true);
    return;
  }
  updateReportPin([lat, lon], label);
}

function initReportMap() {
  if (state.reportMap) return;
  state.reportMap = initMap("report-map");
  if (!state.reportMap) return;
  state.reportMap.on("click", ({ latlng }) => {
    if ($("#report-place")) $("#report-place").value = "";
    chooseCoordinates(latlng.lat, latlng.lng);
  });
  if (state.reportPin) {
    state.reportMarker = window.L.circleMarker(state.reportPin, {
      radius: 9, color: "#fff", weight: 3, fillColor: "#b83137", fillOpacity: 1,
    }).addTo(state.reportMap);
  }
}

function incidentList() {
  const search = normalize($("#incident-search")?.value);
  const priority = $("#priority-filter")?.value || "all";
  return (state.operations?.incidents || [])
    .filter((incident) => {
      const searchable = normalize(`${incident.id} ${TITLES[incident.type]} ${incident.location} ${incident.report}`);
      return searchable.includes(search) && (priority === "all" || priority === incident.priority);
    })
    .sort((left, right) => (
      Object.keys(PRIORITIES).indexOf(left.priority) - Object.keys(PRIORITIES).indexOf(right.priority)
      || (right.score ?? 0) - (left.score ?? 0)
      || right.id.localeCompare(left.id, undefined, { numeric: true })
    ));
}

function selectIncident(id, center = true) {
  state.activeIncident = id;
  renderIncidentList();
  renderDetail();
  renderMap();
  const incident = chosenIncident();
  const coordinates = point(incident);
  if (center && coordinates && state.dashboardMap) {
    state.dashboardMap.setView(coordinates, Math.max(state.dashboardMap.getZoom(), 12));
  }
}

function renderIncidentList() {
  const container = $("#incident-list");
  if (!container) return;
  const incidents = incidentList();
  const focusedId = container.contains(document.activeElement) ? document.activeElement.dataset.incidentId : null;
  setText("#overview-count", number(incidents.length));
  if (!incidents.length) {
    container.replaceChildren(empty(state.operations ? "مفيش بلاغات مطابقة للبحث." : "جاري تحميل البلاغات…"));
    return;
  }
  const buttons = incidents.map((incident) => {
    const selected = incident.id === state.activeIncident;
    const button = node("button", `incident-list-button ${incident.priority?.toLowerCase() || "muted"}`);
    button.type = "button";
    button.dataset.incidentId = incident.id;
    button.classList.toggle("selected", selected);
    button.setAttribute("aria-pressed", String(selected));

    const copy = node("span", "incident-copy");
    copy.append(
      node("span", "incident-id", incident.id),
      node("strong", "incident-title", TITLES[incident.type] || "بلاغ"),
      node("span", "incident-location", incident.location || "الموقع غير محدد"),
    );
    button.append(copy, badge(incident.priority));
    button.addEventListener("click", () => selectIncident(incident.id));
    return button;
  });
  container.replaceChildren(...buttons);
  if (focusedId) buttons.find((button) => button.dataset.incidentId === focusedId)?.focus({ preventScroll: true });
}

function casualty(incident, key) {
  if (incident[`${key}_unconfirmed`]) return "قيد التأكيد";
  return Number.isInteger(incident[key]) ? number(incident[key]) : "غير محدد";
}

function riskReasons(incident, className = "detail-reasons") {
  const list = node("ul", className);
  for (const reason of incident.risk_reasons || []) list.append(node("li", "", reason));
  return list;
}

function renderDetail() {
  const container = $("#incident-detail");
  if (!container) return;
  const incident = chosenIncident();
  if (!incident) {
    container.replaceChildren(empty("اختار بلاغ عشان تراجع التفاصيل."));
    setText("#map-selection", "القاهرة الكبرى");
    return;
  }
  const plan = state.operations.plan.find((candidate) => candidate.incident_id === incident.id);
  setText("#map-selection", point(incident) ? incident.location : "القاهرة الكبرى");

  const header = node("div", "detail-heading");
  const top = node("div", "detail-topline");
  top.append(node("span", "incident-id", incident.id), badge(incident.priority));
  const title = node("h2", "detail-title", TITLES[incident.type] || "بلاغ");
  header.append(top, title, node("p", "incident-location", incident.location || "الموقع غير محدد"));

  const score = node("div", "detail-score");
  score.append(node("span", "", "درجة الخطورة"), node("strong", "", `${number(incident.score ?? 0)} / ${number(100)}`));
  const track = node("div", "detail-score-track");
  track.setAttribute("role", "progressbar");
  track.setAttribute("aria-label", "درجة الخطورة");
  track.setAttribute("aria-valuemin", "0");
  track.setAttribute("aria-valuemax", "100");
  track.setAttribute("aria-valuenow", String(incident.score ?? 0));
  const bar = node("span", `score-fill ${incident.priority?.toLowerCase() || "low"}`);
  bar.style.width = `${Math.max(0, Math.min(100, Number(incident.score) || 0))}%`;
  track.append(bar);

  const metrics = node("div", "detail-metrics");
  for (const [field, label] of Object.entries({ injured: "مصابون", trapped: "محاصرون", deaths: "وفيات" })) {
    const metric = node("div", "detail-metric");
    metric.append(node("strong", "", casualty(incident, field)), node("span", "", label));
    metrics.append(metric);
  }

  const reasons = node("section", "detail-section");
  reasons.append(node("h3", "", "سبب التقييم"), riskReasons(incident));

  const report = node("section", "detail-section");
  report.append(node("h3", "", "نص البلاغ"), node("p", "report-excerpt", incident.report || "—"));

  const actions = node("div", "detail-actions");
  if (plan?.assignments.length) {
    const navigate = node("a", "text-link", "راجع خطة الاستجابة");
    navigate.href = "#resources";
    actions.append(navigate);
  }
  if (point(incident)) actions.append(mapLink(directions(incident), "الموقع على Google Maps"));
  container.replaceChildren(header, score, track, metrics, reasons, report, actions);
}

function acceptOperations(operations) {
  if (state.operations && operations.revision < state.operations.revision) return;
  state.operations = operations;
  updateFieldInbox(operations);
  if (!chosenIncident()) state.activeIncident = incidentList()[0]?.id ?? null;
  const assigned = new Set(operations.plan.flatMap((plan) => plan.assignments.map(({ unit_id }) => unit_id)));
  for (const [name, count] of Object.entries({
    total: operations.incidents.length,
    critical: operations.incidents.filter((incident) => incident.priority === "Critical").length,
    units: operations.units.filter((unit) => unit.status === "Available" && !assigned.has(unit.id)).length,
    unresolved: operations.plan.filter((plan) => plan.status === "Needs review").length,
  })) {
    setText(`#kpi-${name}, [data-kpi="${name}"]`, number(count));
  }
  renderIncidentList();
  renderDetail();
  renderMap();
  renderResources();
  renderHistory();
  renderAgents();
}

async function refreshOperations() {
  const operations = await request("/api/operations");
  acceptOperations(operations);
}

function readReport() {
  const form = $("#report-form");
  return {
    report: form.elements.namedItem("report").value.trim(),
    location: form.elements.namedItem("location")?.value.trim() || "",
    // Snapshot the location so moving the pin won't alter a submitted draft.
    pin: state.reportPin ? [...state.reportPin] : null,
  };
}

function invalidatePreview() {
  if (!state.reportPreview) return;
  state.reportPreview = null;
  if ($("#preview-result")) $("#preview-result").hidden = true;
  if ($("#review-form")) $("#review-form").hidden = true;
  banner($("#report-success"), "");
}

function renderPreview(incident) {
  const container = $("#preview-result");
  if (container) {
    const header = node("div", "detail-topline");
    header.append(node("h2", "", "راجع تفاصيل البلاغ"), badge(incident.priority));
    const summary = node("p", "review-summary", `${TITLES[incident.type] || "بلاغ"} · ${incident.extraction_method || "تحليل البلاغ"}`);
    container.replaceChildren(header, summary, riskReasons(incident, "review-reasons"));
    if (incident.uncertainties?.length) {
      const checks = node("ul", "review-reasons");
      for (const issue of incident.uncertainties) checks.append(node("li", "", issue));
      container.append(checks);
    }
    container.hidden = false;
    container.tabIndex = -1;
    container.focus();
  }

  const form = $("#review-form");
  if (!form) return;
  const typeField = form.elements.namedItem("type");
  if (typeField) {
    if (!typeField.options.length) {
      for (const [type, label] of Object.entries(TITLES)) typeField.add(new Option(label, type));
    }
    typeField.value = incident.type;
  }
  const locationField = form.elements.namedItem("location");
  if (locationField) locationField.value = incident.location || "";
  for (const field of ["injured", "trapped", "deaths"]) {
    const input = form.elements.namedItem(field);
    if (input) input.value = incident[`${field}_unconfirmed`] ? "" : (incident[field] ?? "");
  }
  form.hidden = false;
}

async function previewReport(event) {
  event.preventDefault();
  const form = event.currentTarget;
  const submit = event.submitter || form.querySelector('button[type="submit"]');
  if (submit?.disabled) return;
  const body = readReport();
  if (!body.report) {
    banner($("#report-success"), "اكتب اللي حصل في البلاغ.", true);
    form.elements.namedItem("report").focus();
    return;
  }
  invalidatePreview();
  banner($("#report-success"), "");
  if (submit) submit.disabled = true;
  form.setAttribute("aria-busy", "true");
  const original = submit?.textContent;
  if (submit) submit.textContent = "جاري تحليل البلاغ…";
  try {
    const response = await request("/api/reports/preview", body);
    if (JSON.stringify(body) !== JSON.stringify(readReport())) {
      banner($("#report-success"), "البلاغ اتغيّر أثناء التحليل. اضغط تحليل البلاغ تاني.");
      return;
    }
    const incident = response.incident || response;
    state.reportPreview = { body, idempotencyKey: crypto.randomUUID() };
    renderPreview(incident);
  } catch (error) {
    banner($("#report-success"), error.message, true);
  } finally {
    if (submit) {
      submit.disabled = false;
      submit.textContent = original;
    }
    form.removeAttribute("aria-busy");
  }
}

async function saveReport(event) {
  event.preventDefault();
  const form = event.currentTarget;
  const submit = event.submitter || form.querySelector('button[type="submit"]');
  if (submit?.disabled || !state.reportPreview) return;
  if (!state.operations) {
    try {
      await refreshOperations();
    } catch (error) {
      banner($("#report-success"), error.message, true);
      return;
    }
  }
  const body = {
    ...state.reportPreview.body, revision: state.operations.revision,
    idempotency_key: state.reportPreview.idempotencyKey,
  };
  for (const field of ["type", "location", "injured", "trapped", "deaths"]) {
    const input = form.elements.namedItem(field);
    if (input) {
      if (field === "type" || field === "location") body[field] = input.value.trim();
      else body[field] = input.value === "" ? null : Number(input.value);
    }
  }
  const original = submit?.textContent;
  if (submit) {
    submit.disabled = true;
    submit.textContent = "جاري تسجيل البلاغ…";
  }
  form.setAttribute("aria-busy", "true");
  try {
    const operations = await request("/api/reports", body);
    const added = operations.incidents.find(({ id }) => id === operations.saved_incident_id);
    if (added) {
      state.activeIncident = added.id;
      if ($("#incident-search")) $("#incident-search").value = "";
      if ($("#priority-filter")) $("#priority-filter").value = "all";
    }
    acceptOperations(operations);
    $("#report-form").reset();
    form.reset();
    updateReportPin(null);
    updateReportCount();
    const receipt = added ? `البلاغ ${added.id} اتسجّل بنجاح.` : "البلاغ اتسجّل بنجاح.";
    banner($("#report-success"), receipt);
    $("#report-success")?.focus();
    notify(receipt);
  } catch (error) {
    if (error.status === 409) await refreshOperations().catch(() => {});
    banner($("#report-success"), error.message, true);
  } finally {
    form.removeAttribute("aria-busy");
    if (submit) {
      submit.disabled = false;
      submit.textContent = original;
    }
  }
}

function updateReportCount() {
  const field = $("#report-form")?.elements.namedItem("report");
  if (field) setText("#report-count", number(field.value.length));
}

function unitLink(id, label = id) {
  const link = node("a", "unit-link incident-id", label);
  link.href = `#unit/${encodeURIComponent(id)}`;
  return link;
}

function renderDirectory() {
  const operations = state.operations;
  const list = $("#resource-list");
  if (!list) return;
  if (!operations) {
    list.replaceChildren(empty("جاري تحميل دليل الموارد…"));
    return;
  }
  const term = normalize($("#resource-search")?.value);
  const kind = $("#resource-kind")?.value || "all";
  const assigned = new Set(operations.plan.flatMap((plan) => plan.assignments.map((assignment) => assignment.unit_id)));
  const rows = [];
  for (const unit of operations.units) {
    const label = unit.label || UNIT_TYPES[unit.kind] || unit.kind;
    if ((kind !== "all" && kind !== unit.kind) || !normalize(`${unit.id} ${label} ${unit.kind}`).includes(term)) continue;
    const row = node("article", "resource-row");
    const copy = node("div", "resource-name");
    copy.append(node("strong", "", label), unitLink(unit.id));
    const status = assigned.has(unit.id) ? "ضمن الخطة" : unit.status === "Available" ? "متاحة" : "غير متاحة";
    row.append(copy, node("span", "badge muted", status));
    rows.push(row);
  }
  if (kind === "all" || kind === "Hospital") {
    for (const hospital of operations.hospitals) {
      if (!normalize(`${hospital.id} ${hospital.name}`).includes(term)) continue;
      const row = node("article", "resource-row");
      const copy = node("div", "resource-name");
      copy.append(node("strong", "", hospital.name), unitLink(hospital.id));
      row.append(copy, node("span", "badge muted", `${number(hospital.beds_available)} سرير`));
      rows.push(row);
    }
  }
  setText("#resource-count", number(rows.length));
  list.replaceChildren(...(rows.length ? rows : [empty("مفيش موارد مطابقة للبحث.")]));
}

function renderResources() {
  const operations = state.operations;
  renderDirectory();
  const planContainer = $("#response-plan");
  if (planContainer) {
    const assigned = new Set(operations.plan.flatMap((plan) => plan.assignments.map((assignment) => assignment.unit_id)));
    const cards = operations.plan.map((plan) => {
      const incident = operations.incidents.find(({ id }) => id === plan.incident_id);
      const card = node("article", "plan-row");
      const header = node("div", "detail-topline");
      const label = node("strong", "", TITLES[incident?.type] || "بلاغ");
      const id = node("span", "incident-id", plan.incident_id);
      header.append(id, label, badge(plan.priority));
      card.append(header, node("p", "incident-location", incident?.location || "الموقع غير محدد"));
      if (plan.status === "Needs review") {
        card.append(node("p", "plan-warning", "محتاج مراجعة نوع البلاغ أو موقعه."));
      } else if (!plan.assignments.length) {
        card.append(node("p", "plan-warning", "مفيش وحدات مخصصة."));
      }
      for (const assignment of plan.assignments) {
        const resource = operations.units.find(({ id: unitId }) => unitId === assignment.unit_id);
        const row = node("div", "assignment-row");
        const copy = node("div", "assignment-copy");
        copy.append(
          node("strong", "", resource?.label || UNIT_TYPES[assignment.kind] || assignment.unit_id),
          unitLink(assignment.unit_id),
          ...(assignment.support_request_id ? [node("span", "badge muted", "إمداد إضافي")] : []),
          node("span", "", `${number(assignment.distance_km)} كم · ${number(assignment.eta_minutes_estimate)} د تقريبًا`),
        );
        row.append(copy);
        const href = point(resource) ? directions(incident, resource) : null;
        if (href) row.append(mapLink(href, "الاتجاهات"));
        const replacements = operations.units.filter((unit) => unit.kind === assignment.kind && unit.status === "Available" && !assigned.has(unit.id));
        if (replacements.length && !assignment.support_request_id) {
          const select = node("select", "assignment-select");
          select.setAttribute("aria-label", `تغيير الوحدة ${assignment.unit_id} في البلاغ ${plan.incident_id}`);
          select.add(new Option("غيّر الوحدة", ""));
          for (const unit of replacements) select.add(new Option(`${unit.label || unit.kind} · ${unit.id}`, unit.id));
          select.addEventListener("change", () => replaceAssignment(select, plan.incident_id, assignment.unit_id));
          row.append(select);
        }
        card.append(row);
      }
      if (plan.hospital) {
        const hospital = operations.hospitals.find(({ id: hospitalId }) => hospitalId === plan.hospital.id);
        const row = node("div", "assignment-row");
        const copy = node("div", "assignment-copy");
        copy.append(
          node("strong", "", plan.hospital.name),
          unitLink(plan.hospital.id),
          node("span", "", `${number(plan.hospital.beds_reserved)} سرير في الخطة`),
        );
        row.append(copy);
        const href = point(incident) && point(hospital) ? directions(hospital, incident) : null;
        if (href) row.append(mapLink(href, "الاتجاهات"));
        card.append(row);
      }
      if (plan.missing?.length) {
        const missing = [...new Set(plan.missing)].map((kind) => UNIT_TYPES[kind] || kind);
        card.append(node("p", "plan-warning", `احتياج غير مغطّى · ${missing.join("، ")}`));
      }
      return card;
    });
    planContainer.replaceChildren(...(cards.length ? cards : [empty("مفيش خطط مسجلة.")]));
  }
  setText("#audit-summary", operations.audit?.summary || "");
  setText("#decision-status", operations.decision || "بانتظار المشرف");
}

async function replaceAssignment(select, incidentId, unitId) {
  if (!select.value || !state.operations) return;
  select.disabled = true;
  try {
    const operations = await request("/api/assignments", {
      incident_id: incidentId, unit_id: unitId, replacement_id: select.value, revision: state.operations.revision,
    });
    acceptOperations(operations);
    notify("اتغيّر التخصيص واتراجع من جديد.");
  } catch (error) {
    if (error.status === 409) await refreshOperations().catch(() => {});
    select.value = "";
    notify(error.message, true);
  } finally {
    select.disabled = false;
  }
}


let decisionPending = false;
async function submitDecision(decision) {
  if (!state.operations || decisionPending) return;
  const buttons = $$("[data-decision]");
  const current = buttons.find((button) => button.dataset.decision === decision);
  const note = $("#decision-note");
  const original = current?.textContent;
  decisionPending = true;
  buttons.forEach((button) => { button.disabled = true; });
  if (current) current.textContent = "جاري الحفظ…";
  try {
    const operations = await request("/api/decision", {
      decision, note: note?.value.trim() || "", revision: state.operations.revision,
    });
    acceptOperations(operations);
    if (note) note.value = "";
    notify(decision === "approve" ? "تم اعتماد الخطة داخل المحاكاة." : "تم تسجيل رفض الخطة.");
  } catch (error) {
    if (error.status === 409) await refreshOperations().catch(() => {});
    notify(error.message, true);
  } finally {
    decisionPending = false;
    buttons.forEach((button) => { button.disabled = false; });
    if (current) current.textContent = original;
  }
}

function currentFieldAssignment() {
  return state.unitSnapshot?.assignments.find(({ incident }) => incident.id === state.unitIncidentId);
}

function reportTime(report) {
  const timestamp = node("time", "field-report-time", report.time || "");
  if (report.time) timestamp.dateTime = report.time.replace(" ", "T");
  return timestamp;
}

const supportDrafts = new Map();

function supportControls(report) {
  const form = node("form", "support-decision");
  form.setAttribute("aria-label", `مراجعة طلب الإمداد للبلاغ ${report.incident_id}`);
  const select = node("select");
  select.name = "unit";
  select.setAttribute("aria-label", "وحدة الإمداد");
  select.add(new Option("اختار وحدة متاحة", ""));
  const { plan, units } = state.fieldSnapshot || state.operations;
  const used = new Set(plan.flatMap(({ assignments }) => assignments.map(({ unit_id }) => unit_id)));
  for (const unit of units.filter((unit) => unit.status === "Available" && !used.has(unit.id))) {
    select.add(new Option(`${unit.label || unit.kind} · ${unit.id}`, unit.id));
  }
  const reason = node("input");
  reason.name = "note";
  reason.placeholder = "سبب القرار";
  reason.maxLength = 1000;
  reason.required = true;
  reason.setAttribute("aria-label", "سبب قرار الإمداد");
  const draft = supportDrafts.get(report.id);
  if (draft) {
    select.value = draft.unit;
    reason.value = draft.note;
  }
  form.addEventListener("input", () => supportDrafts.set(report.id, { unit: select.value, note: reason.value }));
  form.append(select, reason);
  const actions = node("div", "button-row");
  for (const [decision, label, style] of [
    ["approve", "اعتمد الإمداد", "primary"],
    ["reject", "ارفض الطلب", "secondary"],
  ]) {
    const button = node("button", `button ${style}`, label);
    button.type = "submit";
    button.value = decision;
    actions.append(button);
  }
  form.append(actions);
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const decision = event.submitter?.value;
    if (!decision) return;
    if (decision === "approve" && !select.value) {
      notify("اختار وحدة الإمداد الأول.", true);
      select.focus();
      return;
    }
    if (!reason.value.trim()) {
      notify("اكتب سبب القرار.", true);
      reason.focus();
      return;
    }
    for (const button of actions.querySelectorAll("button")) button.disabled = true;
    try {
      const operations = await request(`/api/support/${encodeURIComponent(report.id)}/decision`, {
        decision, unit_id: decision === "approve" ? select.value : null,
        note: reason.value.trim(), revision: (state.fieldSnapshot || state.operations).revision,
      });
      supportDrafts.delete(report.id);
      acceptOperations(operations);
      notify("اتسجّل قرار الإمداد وظهر في صفحة الطاقم.");
    } catch (error) {
      if (error.status === 409) await refreshOperations().catch(() => {});
      notify(error.message, true);
    } finally {
      for (const button of actions.querySelectorAll("button")) button.disabled = false;
    }
  });
  return form;
}

function fieldReportRow(report, includeUnit = false) {
  const row = node("article", `field-report-row field-update${report.support_requested ? " is-support" : ""}`);
  const header = node("div", "field-report-heading");
  if (includeUnit) header.append(unitLink(report.unit_id));
  header.append(node("span", "incident-id", report.incident_id), reportTime(report));
  row.append(header, node("strong", "field-report-status", FIELD_STATUSES[report.status] || "تحديث ميداني"));
  if (report.note) row.append(node("p", "field-report-note", report.note));
  if (report.support_requested) {
    row.append(node("p", "support-alert", `طلب دعم · ${report.support_note}`));
    const response = report.support_response;
    if (response) {
      const decision = node("div", "support-response");
      const approved = response.decision === "approve";
      decision.append(node("strong", "", approved ? "الإمداد اتعمد" : "الطلب اترفض"), reportTime(response));
      if (approved && response.unit_id) decision.append(unitLink(response.unit_id, response.unit_label || response.unit_id));
      if (response.note) decision.append(node("p", "", response.note));
      row.append(decision);
    } else {
      row.append(node("p", "field-hint", "الطلب في انتظار قرار المشرف."));
      if (includeUnit && state.operations) row.append(supportControls(report));
    }
  }
  return row;
}

function renderFieldAlerts() {
  const container = $("#field-alerts");
  if (!container) return;
  const reports = state.fieldReports.slice().reverse();
  const latest = new Map();
  const requests = reports.filter((report) => report.support_requested);
  for (const report of reports) {
    const key = `${report.unit_id}/${report.incident_id}`;
    if (!latest.has(key)) latest.set(key, report);
  }
  const open = requests.filter((item) => !item.support_response);
  const closed = requests.filter((item) => item.support_response);
  const active = Array.from(latest.values()).filter((item) => !item.support_requested);
  const rows = [...open, ...active, ...closed].map((item) => fieldReportRow(item, true));
  container.replaceChildren(...(rows.length ? rows : [empty("لسه مفيش تحديثات من الوحدات.")]));
}

function renderUnitAssignments() {
  const container = $("#unit-assignments");
  if (!container) return;
  const snapshot = state.unitSnapshot;
  const assignment = currentFieldAssignment();
  if (!assignment) {
    container.replaceChildren(empty("الوحدة دي مفيش بلاغ مخصص لها في الخطة الحالية."));
    return;
  }

  const incident = assignment.incident;
  const card = node("article", "field-assignment-card");
  const top = node("div", "detail-topline");
  top.append(node("span", "incident-id", incident.id), badge(incident.priority));
  card.append(top, node("h3", "field-assignment-title", TITLES[incident.type] || "بلاغ"));
  card.append(node("p", "incident-location", incident.location || "الموقع قيد التحديد"));
  const latest = (snapshot.field_reports || []).slice().reverse().find((report) => report.incident_id === incident.id);
  if (latest) {
    const status = node("div", "field-last-update");
    status.append(node("strong", "", FIELD_STATUSES[latest.status] || "تحديث ميداني"), reportTime(latest));
    card.append(status);
  }

  const metrics = node("div", "detail-metrics");
  for (const [field, label] of Object.entries({ injured: "مصابون", trapped: "محاصرون", deaths: "وفيات" })) {
    const metric = node("div", "detail-metric");
    metric.append(node("strong", "", casualty(incident, field)), node("span", "", label));
    metrics.append(metric);
  }
  card.append(metrics, node("h4", "", "نص البلاغ"), node("p", "report-excerpt", incident.report || "—"));
  if (incident.risk_reasons?.length) {
    const details = node("details", "field-risk");
    details.append(node("summary", "", "سبب الأولوية"), riskReasons(incident));
    card.append(details);
  }
  const actions = node("div", "detail-actions");
  const hospital = snapshot.unit.kind === "Hospital";
  const href = hospital && point(incident) ? directions(snapshot.unit, incident) : directions(incident, snapshot.unit);
  if (href) actions.append(mapLink(href, point(snapshot.unit) && point(incident) ? "اتجاهات القيادة" : "افتح الموقع على Google Maps"));
  if (Number.isFinite(assignment.distance_km)) {
    const eta = Number.isFinite(assignment.eta_minutes_estimate) ? ` · ${number(assignment.eta_minutes_estimate)} د تقريبًا` : "";
    actions.append(node("span", "field-hint", `${number(assignment.distance_km)} كم${eta}`));
  }
  if (hospital && Number.isFinite(assignment.beds_reserved)) {
    actions.append(node("span", "badge muted", `${number(assignment.beds_reserved)} سرير في الخطة`));
  }
  card.append(actions);
  container.replaceChildren(card);
}

function renderUnitForm() {
  const form = $("#unit-feedback-form");
  if (!form) return;
  const assignment = currentFieldAssignment();
  const enabled = Boolean(assignment) && assignment.plan_status !== "Rejected" && !state.feedbackPending;
  form.hidden = !assignment;
  for (const field of form.querySelectorAll("input, select, textarea, button")) field.disabled = !enabled;
  // Leave assignment selection usable if it would reveal another current assignment.
  const selection = form.elements.namedItem("incident_id");
  if (selection) selection.disabled = !assignment || Boolean(state.feedbackPending);
  const support = form.elements.namedItem("support_requested");
  const supportFields = $("#unit-support-fields");
  if (supportFields) supportFields.hidden = !support?.checked;
  const note = form.elements.namedItem("support_note");
  if (note) {
    note.disabled = !enabled || !support?.checked;
    note.required = Boolean(support?.checked);
  }
  form.setAttribute("aria-busy", String(Boolean(state.feedbackPending)));
}

function setUnitFormOptions(snapshot) {
  const form = $("#unit-feedback-form");
  if (!form) return;
  const selection = form.elements.namedItem("incident_id");
  if (selection) {
    selection.replaceChildren(...snapshot.assignments.map(({ incident }) => new Option(
      `${incident.id} · ${TITLES[incident.type] || "بلاغ"}`, incident.id,
    )));
    selection.value = state.unitIncidentId || "";
  }
  const field = form.elements.namedItem("status");
  if (field) {
    const previousStatus = field.value;
    const options = snapshot.unit.kind === "Hospital" ? HOSPITAL_STATUSES : FIELD_UNIT_STATUSES;
    field.replaceChildren(new Option("اختار الحالة", ""), ...options.map((status) => new Option(FIELD_STATUSES[status], status)));
    field.value = options.includes(previousStatus) ? previousStatus : "";
  }
}

function acceptUnit(snapshot) {
  state.unitSnapshot = snapshot;
  if (!currentFieldAssignment()) state.unitIncidentId = snapshot.assignments[0]?.incident.id || null;
  setText("#unit-heading", snapshot.unit.label || UNIT_TYPES[snapshot.unit.kind] || snapshot.unit.id);
  setText("#unit-subtitle", snapshot.unit.id);
  const planStatus = snapshot.assignments.length ? snapshot.decision || "بانتظار المشرف" : "مفيش تكليف حالي";
  setText("#unit-status", planStatus);
  setUnitFormOptions(snapshot);
  renderUnitAssignments();
  renderUnitForm();
  const feedbackMessage = $("#unit-feedback-message");
  const assignment = currentFieldAssignment();
  if (feedbackMessage && (!assignment || assignment.plan_status === "Rejected")) {
    feedbackMessage.dataset.assignmentNotice = "true";
    banner(feedbackMessage, assignment ? "الخطة مرفوضة حاليًا. التحديث متاح لما يتحدد تكليف جديد." : "التحديث الميداني متاح لما الوحدة تتكلف ببلاغ.");
  } else if (feedbackMessage?.dataset.assignmentNotice) {
    delete feedbackMessage.dataset.assignmentNotice;
    banner(feedbackMessage, "");
  }
  const timeline = $("#unit-timeline");
  if (timeline) {
    const rows = (snapshot.field_reports || []).slice().reverse().map((report) => fieldReportRow(report));
    timeline.replaceChildren(...(rows.length ? rows : [empty("مفيش تحديثات ميدانية مسجّلة للوحدة.")]));
  }
}

async function refreshUnit() {
  const unitId = state.unitId;
  if (!unitId) return;
  const ticket = ++state.unitRequest;
  try {
    const snapshot = await request(`/api/units/${encodeURIComponent(unitId)}`);
    if (state.unitId === unitId && state.unitRequest === ticket) acceptUnit(snapshot);
  } catch (error) {
    if (state.unitId !== unitId || state.unitRequest !== ticket) return;
    if (!state.unitSnapshot) setText("#unit-subtitle", error.message);
    banner($("#unit-feedback-message"), error.message, true);
  }
}

async function submitUnitFeedback(event) {
  event.preventDefault();
  const assignment = currentFieldAssignment();
  if (state.feedbackPending || !state.unitSnapshot || !assignment || assignment.plan_status === "Rejected") return;
  const form = event.currentTarget;
  const unitId = state.unitId;
  const generation = ++state.unitRequest;
  const support = form.elements.namedItem("support_requested")?.checked || false;
  const body = {
    incident_id: state.unitIncidentId,
    status: form.elements.namedItem("status").value,
    note: form.elements.namedItem("note")?.value.trim() || "",
    support_requested: support,
    support_note: support ? form.elements.namedItem("support_note")?.value.trim() || "" : "",
    revision: state.unitSnapshot.revision,
  };
  const feedback = Symbol();
  state.feedbackPending = feedback;
  renderUnitForm();
  banner($("#unit-feedback-message"), "");
  try {
    const snapshot = await request(`/api/units/${encodeURIComponent(unitId)}/feedback`, body);
    if (state.unitId === unitId && state.unitRequest === generation) {
      form.reset();
      acceptUnit(snapshot);
      banner($("#unit-feedback-message"), "التحديث اتسجّل ووصل للوحة المشرف.");
    }
    await refreshOperations().catch(() => {});
  } catch (error) {
    if (state.unitId === unitId && state.unitRequest === generation) {
      if (error.status === 409) await refreshUnit();
      if (state.unitId === unitId) banner($("#unit-feedback-message"), error.message, true);
    }
  } finally {
    if (state.feedbackPending === feedback) {
      state.feedbackPending = false;
      renderUnitForm();
    }
  }
}

function updateFieldInbox(operations) {
  if (operations.revision <= state.fieldRevision) return;
  state.fieldRevision = operations.revision;
  state.fieldSnapshot = operations;
  state.fieldReports = operations.field_reports || [];
  if (!$("#field-alerts")?.contains(document.activeElement)) renderFieldAlerts();
}

let pollingInbox = false;
async function pollFieldInbox() {
  if (document.hidden || state.view !== "resources" || pollingInbox) return;
  pollingInbox = true;
  try {
    updateFieldInbox(await request("/api/operations"));
  } catch {
    // Manual refresh remains available and reports connection errors.
  } finally {
    pollingInbox = false;
  }
}

let pollingUnit = false;
async function pollUnit() {
  if (document.hidden || state.view !== "unit" || !state.unitId || !state.unitSnapshot ||
      state.feedbackPending || pollingUnit || document.activeElement?.matches("#unit-feedback-form :is(input,select,textarea)")) return;
  pollingUnit = true;
  const unitId = state.unitId;
  const ticket = state.unitRequest;
  try {
    const snapshot = await request(`/api/units/${encodeURIComponent(unitId)}`);
    if (state.unitId === unitId && state.unitRequest === ticket && !state.feedbackPending &&
        snapshot.revision > state.unitSnapshot.revision &&
        !document.activeElement?.matches("#unit-feedback-form :is(input,select,textarea)")) acceptUnit(snapshot);
  } catch {
    // Manual refresh remains available if connection is interrupted.
  } finally {
    pollingUnit = false;
  }
}

const AGENT_STEPS = [
  { id: "intake", title: "فهم البلاغ", role: "يستخرج نوع الحادث والموقع والأعداد من النص المصري. عند توفر Gemini، يستخدمه مع تحقق محلي، ويحتفظ بتصحيحات المشرف." },
  { id: "risk", title: "تقييم الخطورة", role: "يطبق قواعد الخطورة على بيانات البلاغ. بيطلع درجة وأولوية وأسباب قابلة للمراجعة." },
  { id: "resource", title: "فحص الموارد", role: "يحصر الوحدات المتاحة وأنواعها وسعة المستشفيات قبل التخطيط." },
  { id: "planner", title: "تخطيط الاستجابة", role: "يقترح وحدات حسب احتياجات البلاغ والأولوية والمسافة والسعة، ويحترم الإمدادات المعتمدة." },
  { id: "supervisor", title: "تدقيق الخطة", role: "يفحص التخصيصات ويكشف الحجز المزدوج والوحدات غير المتاحة والعجز قبل قرار المشرف." },
];
const AGENT_NAMES = {
  Intake: "فهم البلاغ", Risk: "تقييم الخطورة", Resource: "فحص الموارد",
  Planning: "تخطيط الاستجابة", Supervisor: "تدقيق الخطة", "Human Supervisor": "المشرف البشري",
};
const TRACE_STATUS = {
  Completed: "اكتمل", Passed: "اجتاز التدقيق", "Replan required": "مراجعة مطلوبة",
};

function renderAgents() {
  const workflow = state.operations?.workflow;
  const steps = $("#agent-steps");
  const handoffs = $("#agent-handoffs");
  const run = $("#agent-run");
  if (!steps || !handoffs || !run) return;
  const current = new Map((workflow?.steps || []).map((step) => [step.id, step]));
  const seen = new Set(Array.from(steps.querySelectorAll("details[open]"), (item) => item.dataset.step));
  const firstRender = !steps.children.length;
  const mode = workflow?.mode?.startsWith("LangGraph") ? "LangGraph" : workflow?.mode ? "تشغيل متسلسل" : "قيد التحميل";
  const sources = {
    Gemini: "Gemini مع تحقق محلي",
    "Local parser": "محلي أو بيانات راجعها المشرف",
    "Local fallback": "محلّي بعد تعذّر Gemini",
  };
  const metrics = [
    ["تنفيذ المراحل", `${number(current.size)} / ${number(AGENT_STEPS.length)}`],
    ["محرك سير العمل", mode],
    ["فهم البلاغات في التشغيل", sources[workflow?.model_mode] || "—"],
    ["زمن آخر دورة", Number.isFinite(workflow?.duration_ms) ? `${number(workflow.duration_ms)} ملّي ثانية` : "—"],
  ];
  run.replaceChildren(...metrics.map(([label, value]) => {
    const item = node("div", "agent-stat");
    item.append(node("span", "", label), node("strong", "", value));
    return item;
  }));
  steps.replaceChildren(...AGENT_STEPS.map(({ id, title, role }, index) => {
    const trace = current.get(id);
    const item = node("li", "agent-step");
    const details = node("details");
    details.dataset.step = id;
    details.open = seen.has(id) || (firstRender && index === 0);
    const header = node("summary", "agent-step-heading");
    const heading = node("span", "agent-step-title");
    if (trace?.name) {
      const officialName = node("bdi", "agent-official-name", trace.name);
      officialName.dir = "ltr";
      officialName.lang = "en";
      heading.append(officialName, node("span", "agent-role-title", title));
    } else {
      heading.textContent = title;
    }
    const meta = node("span", "agent-step-meta");
    const status = node("span", `badge ${trace?.status === "Replan required" ? "high" : "low"}`,
      TRACE_STATUS[trace?.status] || "في انتظار البيانات");
    meta.append(status);
    if (Number.isFinite(trace?.duration_ms)) meta.append(node("span", "", `${number(trace.duration_ms)} ملّي ثانية`));
    header.append(node("span", "agent-step-index", number(index + 1)), heading, meta);
    const body = node("div", "agent-step-body");
    body.append(node("p", "", role));
    if (trace) {
      const io = node("dl", "agent-io");
      for (const [label, value] of [["المدخل", trace.input], ["المخرج", trace.output]]) {
        const field = node("div");
        field.append(node("dt", "", label), node("dd", "", value || "—"));
        io.append(field);
      }
      body.append(io, node("p", "agent-result", trace.summary || "—"));
    }
    details.append(header, body);
    item.append(details);
    return item;
  }));
  const transfers = (workflow?.handoffs || []).map(({ from, to, message }) => {
    const item = node("li");
    item.append(node("strong", "", `${AGENT_NAMES[from] || from} ← ${AGENT_NAMES[to] || to}`), node("p", "", message));
    return item;
  });
  handoffs.replaceChildren(...(transfers.length ? transfers : [node("li", "empty-state", "سجل التسليم بيظهر بعد تشغيل الوكلاء.")]));
}

function renderHistory() {
  const container = $("#history-list");
  if (!container) return;
  const search = normalize($("#history-search")?.value);
  const records = (state.operations?.logs || [])
    .filter(({ time, event, mode }) => normalize(`${time} ${event} ${mode} ${LOG_TYPES[mode] || ""}`).includes(search))
    .slice().reverse();
  setText("#history-count", number(records.length));
  if (!records.length) {
    container.replaceChildren(empty(search ? "مفيش أحداث مطابقة للبحث." : "مفيش أحداث مسجلة."));
    return;
  }
  const rows = records.map(({ time, event, mode }) => {
    const row = node("article", "history-row");
    const when = node("time", "timeline-time", time || "");
    const action = node("strong", "timeline-event", event || "تحديث للعمليات");
    const type = node("span", "timeline-type badge muted", LOG_TYPES[mode] || mode || "سجل التشغيل");
    row.append(when, action, type);
    return row;
  });
  container.replaceChildren(...rows);
}

function wireInteractions() {
  for (const nav of $$("[data-nav]")) {
    nav.addEventListener("click", () => {
      if (window.location.hash === `#${nav.dataset.nav}`) setView();
      else window.location.hash = nav.dataset.nav;
    });
  }
  window.addEventListener("hashchange", setView);
  $("#incident-search")?.addEventListener("input", renderIncidentList);
  $("#priority-filter")?.addEventListener("change", renderIncidentList);
  $("#history-search")?.addEventListener("input", renderHistory);
  $("#resource-search")?.addEventListener("input", renderDirectory);
  $("#resource-kind")?.addEventListener("change", renderDirectory);
  const unitForm = $("#unit-feedback-form");
  unitForm?.addEventListener("submit", submitUnitFeedback);
  unitForm?.elements.namedItem("incident_id")?.addEventListener("change", (event) => {
    state.unitIncidentId = event.currentTarget.value;
    banner($("#unit-feedback-message"), "");
    renderUnitAssignments();
    renderUnitForm();
  });
  unitForm?.elements.namedItem("support_requested")?.addEventListener("change", renderUnitForm);
  $("#field-alerts")?.addEventListener("focusout", (event) => {
    if (!event.currentTarget.contains(event.relatedTarget)) queueMicrotask(renderFieldAlerts);
  });
  window.setInterval(pollFieldInbox, 15000);
  window.setInterval(pollUnit, 15000);
  $("#report-form")?.addEventListener("submit", previewReport);
  $("#report-form")?.addEventListener("input", () => {
    invalidatePreview();
    updateReportCount();
  });
  $("#review-form")?.addEventListener("submit", saveReport);
  $("#clear-pin")?.addEventListener("click", () => {
    if ($("#report-place")) $("#report-place").value = "";
    updateReportPin(null);
  });
  const place = $("#report-place");
  if (place) {
    for (const name of Object.keys(AREAS)) {
      if (!Array.from(place.options).some(({ value }) => value === name)) place.add(new Option(name, name));
    }
    place.addEventListener("change", () => {
      const location = AREAS[place.value];
      if (location) {
        chooseCoordinates(...location, place.value);
        state.reportMap?.setView(location, 13);
      }
    });
  }
  for (const button of $$("[data-decision]")) {
    button.addEventListener("click", () => submitDecision(button.dataset.decision));
  }
  for (const button of $$("[data-refresh]")) {
    button.addEventListener("click", () => {
      if (state.view === "unit") {
        if (!state.feedbackPending) refreshUnit();
      } else {
        refreshOperations().catch((error) => notify(error.message, true));
      }
    });
  }
  setText("#hero-date", new Intl.DateTimeFormat("ar-EG", {
    timeZone: "Africa/Cairo", weekday: "long", day: "numeric", month: "long", year: "numeric",
  }).format(new Date()));
  updateReportPin(null);
  updateReportCount();
  setView();
  renderIncidentList();
  renderAgents();
  refreshOperations().catch((error) => {
    $("#incident-list")?.replaceChildren(empty(error.message));
    notify(error.message, true);
  });
}

if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", wireInteractions, { once: true });
else wireInteractions();
