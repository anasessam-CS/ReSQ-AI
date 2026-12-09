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
const LOG_TYPES = {
  "Human approval": "اعتماد",
  "Human rejection": "رفض",
  "Human edit": "تعديل",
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
  const view = $$( "[data-view]" ).some((section) => section.dataset.view === name) ? name : "dashboard";
  state.view = view;
  for (const section of $$("[data-view]")) section.hidden = section.dataset.view !== view;
  for (const nav of $$("[data-nav]")) {
    if (nav.dataset.nav === view) nav.setAttribute("aria-current", "page");
    else nav.removeAttribute("aria-current");
    nav.classList.toggle("active", nav.dataset.nav === view);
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
  document.title = `${{ dashboard: "غرفة العمليات", report: "بلاغ جديد", history: "سجل التشغيل", resources: "خطة الاستجابة" }[view]} | ResQ AI`;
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
  for (const unit of state.operations.units) {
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
  state.operations = operations;
  if (!chosenIncident()) state.activeIncident = incidentList()[0]?.id ?? null;
  for (const [name, count] of Object.entries({
    total: operations.incidents.length,
    critical: operations.incidents.filter((incident) => incident.priority === "Critical").length,
    units: operations.units.filter((unit) => unit.status === "Available").length,
    unresolved: operations.plan.filter((plan) => plan.status === "Needs review").length,
  })) {
    setText(`#kpi-${name}, [data-kpi="${name}"]`, number(count));
  }
  renderIncidentList();
  renderDetail();
  renderMap();
  renderResources();
  renderHistory();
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
    state.reportPreview = { body };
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
  const knownIds = new Set(state.operations.incidents.map(({ id }) => id));
  const body = { ...state.reportPreview.body, revision: state.operations.revision };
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
    const added = operations.incidents.find(({ id }) => !knownIds.has(id));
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

function renderResources() {
  const operations = state.operations;
  const list = $("#resource-list");
  if (list) {
    const assigned = new Set(operations.plan.flatMap((plan) => plan.assignments.map((assignment) => assignment.unit_id)));
    const rows = [];
    for (const unit of operations.units) {
      const row = node("article", "resource-row");
      const copy = node("div", "resource-name");
      copy.append(node("strong", "", unit.label || UNIT_TYPES[unit.kind] || unit.kind), node("span", "incident-id", unit.id));
      const status = assigned.has(unit.id) ? "ضمن الخطة" : unit.status === "Available" ? "متاحة" : "غير متاحة";
      row.append(copy, node("span", "badge muted", status));
      rows.push(row);
    }
    for (const hospital of operations.hospitals) {
      const row = node("article", "resource-row");
      const copy = node("div", "resource-name");
      copy.append(node("strong", "", hospital.name), node("span", "incident-id", hospital.id));
      row.append(copy, node("span", "badge muted", `${number(hospital.beds_available)} سرير`));
      rows.push(row);
    }
    list.replaceChildren(...(rows.length ? rows : [empty("مفيش موارد مسجلة.")]));
  }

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
          node("span", "incident-id", assignment.unit_id),
          node("span", "", `${number(assignment.distance_km)} كم · ${number(assignment.eta_minutes_estimate)} د تقريبًا`),
        );
        row.append(copy);
        const href = point(resource) ? directions(incident, resource) : null;
        if (href) row.append(mapLink(href, "الاتجاهات"));
        const replacements = operations.units.filter((unit) => unit.kind === assignment.kind && unit.status === "Available" && !assigned.has(unit.id));
        if (replacements.length) {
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
        copy.append(node("strong", "", plan.hospital.name), node("span", "", `${number(plan.hospital.beds_reserved)} سرير في الخطة`));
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
    button.addEventListener("click", () => refreshOperations().catch((error) => notify(error.message, true)));
  }
  setText("#hero-date", new Intl.DateTimeFormat("ar-EG", {
    timeZone: "Africa/Cairo", weekday: "long", day: "numeric", month: "long", year: "numeric",
  }).format(new Date()));
  updateReportPin(null);
  updateReportCount();
  setView();
  renderIncidentList();
  refreshOperations().catch((error) => {
    $("#incident-list")?.replaceChildren(empty(error.message));
    notify(error.message, true);
  });
}

if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", wireInteractions, { once: true });
else wireInteractions();
