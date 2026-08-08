const locale = "da-DK";
const currency = new Intl.NumberFormat(locale, {style: "currency", currency: "DKK", maximumFractionDigits: 0});
const decimal = new Intl.NumberFormat(locale, {minimumFractionDigits: 1, maximumFractionDigits: 1});
const percent = new Intl.NumberFormat(locale, {minimumFractionDigits: 1, maximumFractionDigits: 1});
const whole = new Intl.NumberFormat(locale, {maximumFractionDigits: 0});
const monthLong = new Intl.DateTimeFormat(locale, {month: "long", year: "numeric"});
const monthShort = new Intl.DateTimeFormat(locale, {month: "short"});
const fullDate = new Intl.DateTimeFormat(locale, {weekday: "long", day: "numeric", month: "long", year: "numeric"});
const parts = [
  {key: "morning", label: "Formiddag", range: "09:00–10:59"},
  {key: "lunch", label: "Frokost", range: "11:00–13:29"},
  {key: "afternoon", label: "Eftermiddag", range: "13:30–17:59"},
  {key: "evening", label: "Aften", range: "18:00–luk"}
];
const weekdayNames = ["Mandag", "Tirsdag", "Onsdag", "Torsdag", "Fredag", "Lørdag", "Søndag"];
const parseDate = value => new Date(`${value}T12:00:00`);
const today = () => new Intl.DateTimeFormat("sv-SE", {timeZone: "Europe/Copenhagen"}).format(new Date());
const sum = (rows, key) => rows.reduce((total, row) => total + (row[key] || 0), 0);
const mean = values => {
  const finite = values.filter(value => Number.isFinite(value));
  return finite.length ? finite.reduce((total, value) => total + value, 0) / finite.length : null;
};
const median = values => {
  const ordered = values.filter(value => Number.isFinite(value)).sort((a, b) => a - b);
  if (!ordered.length) return null;
  const middle = Math.floor(ordered.length / 2);
  return ordered.length % 2 ? ordered[middle] : (ordered[middle - 1] + ordered[middle]) / 2;
};
const timeLabel = minute => `${String(Math.floor(minute / 60)).padStart(2, "0")}:${String(minute % 60).padStart(2, "0")}`;
const iso = value => {
  const date = new Date(`${value}T00:00:00Z`);
  const weekday = date.getUTCDay() || 7;
  date.setUTCDate(date.getUTCDate() + 4 - weekday);
  const isoYear = date.getUTCFullYear();
  const start = new Date(Date.UTC(isoYear, 0, 1));
  const week = Math.ceil((((date - start) / 86400000) + 1) / 7);
  return {isoYear, week, weekday};
};

function svgElement(name, attributes = {}) {
  const node = document.createElementNS("http://www.w3.org/2000/svg", name);
  for (const [key, value] of Object.entries(attributes)) node.setAttribute(key, value);
  return node;
}

function addForecastHatch(svg, id, stroke) {
  const defs = svgElement("defs");
  const pattern = svgElement("pattern", {id, width: 7, height: 7, patternUnits: "userSpaceOnUse", patternTransform: "rotate(35)"});
  pattern.append(svgElement("line", {x1: 0, y1: 0, x2: 0, y2: 7, stroke, "stroke-width": 2, opacity: 0.72}));
  defs.append(pattern); svg.append(defs);
}

function activate(node, callback) {
  node.addEventListener("click", callback);
  node.addEventListener("keydown", event => {
    if (event.key === "Enter" || event.key === " ") { event.preventDefault(); callback(); }
  });
}

export function createStaffingReport(data) {
  const rows = data.rows.map(row => ({
    date: row[0], part: row[1], hours: row[2], cost: row[3], shifts: row[4], employees: row[5],
    actual: row[6], forecast: row[7], target: row[8], actualPerHour: row[9], forecastPerHour: row[10],
    actualCostPercent: row[11], forecastCostPercent: row[12], actualStatus: row[13], forecastStatus: row[14],
    duration: row[15], minimumHeadcount: row[16], minimumHours: row[17],
    variableDesiredHours: row[18], desiredHours: row[19], desiredHeadcount: row[20],
    staffingHoursGap: row[21],
    ...iso(row[0])
  }));
  const currentDate = today();
  const intervalMinutes = data.intervalMinutes || 30;
  const intervalHours = intervalMinutes / 60;
  const intervals = (data.intervals || []).map(row => ({
    date: row[0], minute: row[1], hours: row[2], cost: row[3], employees: row[4],
    actual: row[5], forecast: row[6], minimumHeadcount: row[7], ...iso(row[0])
  }));
  const currentIso = iso(currentDate);
  const scheduledRows = rows.filter(row => row.hours > 0);
  const years = [...new Set((scheduledRows.length ? scheduledRows : rows).map(row => row.date.slice(0, 4)))];
  let year = years.includes(currentDate.slice(0, 4)) ? currentDate.slice(0, 4) : years.at(-1) || currentDate.slice(0, 4);
  let month = `${year}-${currentDate.slice(5, 7)}`;
  const monthsForYear = () => [...new Set(scheduledRows.filter(row => row.date.startsWith(`${year}-`)).map(row => row.date.slice(0, 7)))];
  if (!monthsForYear().includes(month)) month = monthsForYear().at(-1) || `${year}-${currentDate.slice(5, 7)}`;
  let viewMode = "month";
  let rhythmEnabled = false;
  let weekday = currentIso.weekday;
  let selectedWeek = null;
  let selectedDate = scheduledRows.some(row => row.date === currentDate) ? currentDate
    : scheduledRows.filter(row => row.date.startsWith(month)).at(-1)?.date || null;
  let selectedPart = null;
  const expandedExceptions = {high: false, low: false};
  let resizeFrame;
  const byId = id => document.getElementById(id);

  function monthRows() { return rows.filter(row => row.date.startsWith(month)); }
  function yearToDateRows() {
    return rows.filter(row => String(row.isoYear) === year && (year !== String(currentIso.isoYear) || row.date <= currentDate));
  }
  function weekdayRows() { return rows.filter(row => String(row.isoYear) === year && row.weekday === weekday); }
  function scopeRows() {
    if (viewMode === "weeks") return yearToDateRows();
    if (viewMode === "weekday") return weekdayRows();
    return monthRows();
  }
  function chooseDefaultSelection() {
    selectedDate = null;
    selectedWeek = null;
    if (viewMode === "weeks") {
      const weeks = [...new Set(scopeRows().filter(row => row.hours > 0).map(row => row.week))];
      selectedWeek = weeks.includes(currentIso.week) && year === String(currentIso.isoYear) ? currentIso.week : weeks.at(-1) || null;
      return;
    }
    const dates = [...new Set(scopeRows().filter(row => row.hours > 0).map(row => row.date))];
    selectedDate = dates.includes(currentDate) ? currentDate : dates.at(-1) || null;
  }
  function detailRows() {
    return scopeRows().filter(row =>
      (selectedWeek === null || row.week === selectedWeek) &&
      (selectedDate === null || row.date === selectedDate) &&
      (selectedPart === null || row.part === selectedPart)
    );
  }
  function effectiveRevenue(row) { return row.actual ?? row.forecast; }
  function effectivePerHour(row) { return row.actual !== null ? row.actualPerHour : row.forecastPerHour; }
  function aggregate(input) {
    const hours = sum(input, "hours");
    const actualRows = input.filter(row => row.actual !== null);
    const forecastRows = input.filter(row => row.actual === null && row.forecast !== null);
    const hasRevenue = actualRows.length > 0 || forecastRows.length > 0;
    const revenue = sum(actualRows, "actual") + sum(forecastRows, "forecast");
    const cost = sum(input, "cost");
    const desiredRows = input.filter(row => row.desiredHours !== null);
    const desiredHours = sum(desiredRows, "desiredHours");
    return {
      hours, revenue, cost,
      usesForecast: forecastRows.length > 0,
      revenueSource: forecastRows.length ? actualRows.length ? "blandet faktisk omsætning og forecast" : "forecast" : actualRows.length ? "faktisk omsætning" : "ingen omsætning",
      desiredHours: desiredRows.length ? desiredHours : null,
      staffingHoursGap: desiredRows.length ? desiredHours - hours : null,
      perHour: hasRevenue && hours ? revenue / hours : null,
      costPercent: hasRevenue && revenue ? cost / revenue * 100 : null
    };
  }
  function isComparable(row) { return effectiveRevenue(row) !== null; }
  function rhythmSelectionRows() {
    return scopeRows().filter(row =>
      row.hours > 0 &&
      (selectedWeek === null || row.week === selectedWeek) &&
      (selectedDate === null || row.date === selectedDate)
    );
  }
  function normalizeRhythmSelection() {
    if (rhythmSelectionRows().some(isComparable)) return;
    selectedDate = null;
    if (viewMode === "weeks") {
      const comparableWeeks = [...new Set(scopeRows().filter(row => row.hours > 0 && isComparable(row)).map(row => row.week))];
      selectedWeek = comparableWeeks.at(-1) || null;
    }
  }
  function chartRows() {
    const grouped = new Map();
    for (const row of scopeRows().filter(row => row.hours > 0 && (selectedPart === null || row.part === selectedPart))) {
      const key = viewMode === "weeks" ? row.week : row.date;
      const value = grouped.get(key) || {key, date: row.date, week: row.week, rows: []};
      value.rows.push(row); grouped.set(key, value);
    }
    return [...grouped.values()].map(value => ({...value, ...iso(value.date), ...aggregate(value.rows)}));
  }
  function selectedScopeDates() {
    const scheduledDates = new Set(scopeRows().filter(row => row.hours > 0).map(row => row.date));
    return new Set([...scheduledDates].filter(date => {
      const value = iso(date);
      return (selectedWeek === null || value.week === selectedWeek)
        && (selectedDate === null || date === selectedDate);
    }));
  }
  function intervalSelectionRows() {
    const dates = selectedScopeDates();
    return intervals.filter(row => dates.has(row.date));
  }
  function selectedIntervalBounds() {
    if (selectedPart === "morning") return [540, 660];
    if (selectedPart === "lunch") return [660, 810];
    if (selectedPart === "afternoon") return [810, 1080];
    if (selectedPart === "evening") return [1080, 1320];
    return [540, 1320];
  }
  function intervalRevenue(row) { return row.actual ?? row.forecast; }
  function intervalNeededHeadcount(row) {
    const revenue = intervalRevenue(row);
    if (revenue === null || revenue === undefined) return null;
    return Math.max(revenue / (data.target * intervalHours), row.minimumHeadcount || 0);
  }
  function plannedHeadcount(row) { return (row.hours || 0) / intervalHours; }
  function neededHours(row) {
    const revenue = effectiveRevenue(row);
    if (revenue === null || revenue === undefined) return null;
    return Math.max(revenue / data.target, row.minimumHours || 0);
  }

  function selectionPeriodLabel(includePart = false) {
    const base = selectedDate ? fullDate.format(parseDate(selectedDate))
      : viewMode === "month" ? monthLong.format(parseDate(`${month}-01`))
      : viewMode === "weeks" ? selectedWeek === null ? `Uger i ${year} · år til dato` : `ISO-uge ${selectedWeek} i ${year}`
      : `${weekdayNames[weekday - 1]}e i ${year}`;
    const part = includePart && selectedPart ? parts.find(value => value.key === selectedPart)?.label : null;
    return part ? `${base} · ${part}` : base;
  }

  function renderControls() {
    const yearSelect = byId("staffing-year");
    yearSelect.replaceChildren(...years.map(value => {
      const option = document.createElement("option"); option.value = value; option.textContent = value; option.selected = value === year; return option;
    }));
    yearSelect.onchange = event => {
      year = event.target.value;
      if (viewMode === "month") month = monthsForYear().at(-1) || `${year}-01`;
      chooseDefaultSelection();
      render();
    };
    byId("staffing-view-modes").replaceChildren(...[
      ["month", "Måneder"], ["weeks", "Uger"], ["weekday", "Ugedage"]
    ].map(([value, label]) => {
      const button = document.createElement("button");
      button.type = "button"; button.className = `period-choice${viewMode === value ? " active" : ""}`;
      button.textContent = label; button.setAttribute("aria-pressed", String(viewMode === value));
      button.onclick = () => { viewMode = value; selectedPart = null; chooseDefaultSelection(); render(); };
      return button;
    }));
    const available = new Set(scheduledRows.map(row => row.date.slice(0, 7)));
    const monthChoices = byId("staffing-months");
    monthChoices.hidden = viewMode !== "month";
    monthChoices.replaceChildren(...Array.from({length: 12}, (_, index) => {
      const key = `${year}-${String(index + 1).padStart(2, "0")}`;
      const button = document.createElement("button");
      button.type = "button"; button.className = `period-choice${key === month ? " active" : ""}`;
      button.textContent = monthShort.format(parseDate(`${key}-01`)).replace(".", "");
      button.disabled = !available.has(key); button.setAttribute("aria-pressed", String(key === month));
      button.onclick = () => { month = key; chooseDefaultSelection(); render(); };
      return button;
    }));
    const weekdayChoices = byId("staffing-weekdays");
    weekdayChoices.hidden = viewMode !== "weekday";
    weekdayChoices.replaceChildren(...weekdayNames.map((label, index) => {
      const value = index + 1;
      const button = document.createElement("button");
      button.type = "button"; button.className = `period-choice${weekday === value ? " active" : ""}`;
      button.textContent = label.slice(0, 3); button.setAttribute("aria-label", label);
      button.setAttribute("aria-pressed", String(weekday === value));
      button.onclick = () => { weekday = value; chooseDefaultSelection(); render(); };
      return button;
    }));
    const rhythmToggle = byId("staffing-rhythm-toggle");
    rhythmToggle.checked = rhythmEnabled;
    rhythmToggle.onchange = event => { rhythmEnabled = event.target.checked; selectedPart = null; render(); };
  }

  function renderDailyChart() {
    const container = byId("staffing-daily-chart");
    if (rhythmEnabled) {
      renderRhythmChart(container);
      return;
    }
    const values = chartRows();
    if (!values.length) {
      container.innerHTML = `<p class="staffing-empty">Ingen Planday-vagter matcher dette valg.</p>`;
      return;
    }
    const width = Math.max(300, Math.floor(container.getBoundingClientRect().width));
    const height = width < 520 ? 270 : 330;
    const margin = {top: 24, right: 12, bottom: 48, left: width < 520 ? 48 : 68};
    const innerWidth = width - margin.left - margin.right;
    const innerHeight = height - margin.top - margin.bottom;
    const max = Math.max(data.target * 1.25, ...values.map(row => row.perHour || 0));
    const step = innerWidth / values.length;
    const barWidth = Math.max(3, step * 0.68);
    const style = getComputedStyle(document.documentElement);
    const color = name => style.getPropertyValue(name).trim() || "currentColor";
    const foreground = color("--theme-foreground");
    const muted = color("--theme-foreground-muted");
    const grid = color("--theme-foreground-faintest");
    const primary = color("--theme-foreground-focus");
    const selected = color("--cc-selected");
    const forecastBrown = color("--cc-forecast-brown");
    const chartPeriod = viewMode === "month" ? monthLong.format(parseDate(`${month}-01`))
      : viewMode === "weeks" ? `uger i ${year} år til dato` : `${weekdayNames[weekday - 1]}e i ${year}`;
    const svg = svgElement("svg", {viewBox: `0 0 ${width} ${height}`, role: "img", "aria-label": `Omsætning pr. medarbejdertime for ${chartPeriod}`});
    addForecastHatch(svg, "staffing-daily-forecast-hatch", foreground);
    for (let tick = 0; tick <= 4; tick += 1) {
      const value = max * tick / 4, y = margin.top + innerHeight - innerHeight * tick / 4;
      svg.append(svgElement("line", {x1: margin.left, x2: width - margin.right, y1: y, y2: y, stroke: grid, "stroke-width": 1}));
      const label = svgElement("text", {x: margin.left - 7, y: y + 4, "text-anchor": "end", fill: muted, class: "axis-label"}); label.textContent = `${Math.round(value)} kr.`; svg.append(label);
    }
    const targetY = margin.top + innerHeight - innerHeight * data.target / max;
    svg.append(svgElement("line", {x1: margin.left, x2: width - margin.right, y1: targetY, y2: targetY, stroke: foreground, "stroke-width": 2}));
    const targetLabel = svgElement("text", {x: width - margin.right, y: targetY - 5, "text-anchor": "end", fill: foreground, class: "axis-label"}); targetLabel.textContent = `Optimal ${currency.format(data.target)}/time`; svg.append(targetLabel);
    values.forEach((row, index) => {
      const x = margin.left + index * step + (step - barWidth) / 2;
      const barHeight = innerHeight * Math.max(0, row.perHour || 0) / max;
      const isSelected = viewMode === "weeks" ? row.week === selectedWeek : row.date === selectedDate;
      const perHourLabel = row.perHour === null ? "afventer omsætning eller forecast" : `${currency.format(row.perHour)} pr. medarbejdertime`;
      const itemLabel = viewMode === "weeks" ? `ISO-uge ${row.week}` : fullDate.format(parseDate(row.date));
      const group = svgElement("g", {role: "button", tabindex: "0", "aria-pressed": String(isSelected), "aria-label": `${itemLabel}: ${perHourLabel}, baseret på ${row.revenueSource}`});
      const barAttributes = {x, y: margin.top + innerHeight - barHeight, width: barWidth, height: Math.max(1, barHeight), rx: 3};
      group.append(svgElement("rect", {...barAttributes, fill: row.usesForecast ? forecastBrown : isSelected ? selected : primary, stroke: isSelected ? foreground : "none", "stroke-width": isSelected ? 2.5 : 0, class: "selectable-bar"}));
      if (row.usesForecast) group.append(svgElement("rect", {...barAttributes, fill: "url(#staffing-daily-forecast-hatch)", class: "forecast-hatch", "pointer-events": "none"}));
      activate(group, () => {
        if (viewMode === "weeks") { selectedWeek = isSelected ? null : row.week; selectedDate = null; }
        else selectedDate = isSelected ? null : row.date;
        render();
      }); svg.append(group);
      const labelEvery = width < 520 ? 5 : 2;
      if (index % labelEvery === 0 || index === values.length - 1) {
        const label = svgElement("text", {x: x + barWidth / 2, y: height - 19, "text-anchor": "middle", fill: muted, class: "axis-label"}); label.textContent = viewMode === "weeks" ? row.week : row.date.slice(8); svg.append(label);
      }
    });
    const axis = svgElement("text", {x: margin.left + innerWidth / 2, y: height - 1, "text-anchor": "middle", fill: muted, class: "axis-label"}); axis.textContent = viewMode === "weeks" ? "ISO-uge" : "Dag i måneden"; svg.append(axis);
    container.replaceChildren(svg);
  }

  function renderRhythmChart(container) {
    const rhythmRows = rhythmSelectionRows().filter(isComparable);
    const values = parts.map(part => ({...part, ...aggregate(rhythmRows.filter(row => row.part === part.key))}));
    if (!values.some(value => value.perHour !== null)) {
      container.innerHTML = `<p class="staffing-empty">Ingen omsætning eller forecast matcher dette valg.</p>`;
      return;
    }
    const width = Math.max(300, Math.floor(container.getBoundingClientRect().width));
    const height = width < 520 ? 280 : 330;
    const margin = {top: 24, right: 12, bottom: 58, left: width < 520 ? 48 : 68};
    const innerWidth = width - margin.left - margin.right;
    const innerHeight = height - margin.top - margin.bottom;
    const maximum = Math.max(data.target * 1.25, ...values.map(value => value.perHour || 0));
    const step = innerWidth / values.length;
    const barWidth = Math.min(84, step * 0.58);
    const style = getComputedStyle(document.documentElement);
    const color = name => style.getPropertyValue(name).trim() || "currentColor";
    const foreground = color("--theme-foreground");
    const muted = color("--theme-foreground-muted");
    const grid = color("--theme-foreground-faintest");
    const primary = color("--theme-foreground-focus");
    const selected = color("--cc-selected");
    const forecastBrown = color("--cc-forecast-brown");
    const svg = svgElement("svg", {viewBox: `0 0 ${width} ${height}`, role: "img", "aria-label": `Omsætning pr. medarbejdertime fordelt på dagsrytmen for ${selectionPeriodLabel()}`});
    addForecastHatch(svg, "staffing-rhythm-forecast-hatch", foreground);
    for (let tick = 0; tick <= 4; tick += 1) {
      const value = maximum * tick / 4;
      const y = margin.top + innerHeight - innerHeight * tick / 4;
      svg.append(svgElement("line", {x1: margin.left, x2: width - margin.right, y1: y, y2: y, stroke: grid, "stroke-width": 1}));
      const label = svgElement("text", {x: margin.left - 7, y: y + 4, "text-anchor": "end", fill: muted, class: "axis-label"});
      label.textContent = `${Math.round(value)} kr.`; svg.append(label);
    }
    const targetY = margin.top + innerHeight - innerHeight * data.target / maximum;
    svg.append(svgElement("line", {x1: margin.left, x2: width - margin.right, y1: targetY, y2: targetY, stroke: foreground, "stroke-width": 2}));
    const targetLabel = svgElement("text", {x: width - margin.right, y: targetY - 5, "text-anchor": "end", fill: foreground, class: "axis-label"});
    targetLabel.textContent = `Optimal ${currency.format(data.target)}/time`; svg.append(targetLabel);
    values.forEach((value, index) => {
      const x = margin.left + index * step + (step - barWidth) / 2;
      const barHeight = innerHeight * Math.max(0, value.perHour || 0) / maximum;
      const isSelected = selectedPart === value.key;
      const perHourLabel = value.perHour === null ? "afventer omsætning eller forecast" : `${currency.format(value.perHour)} pr. medarbejdertime`;
      const group = svgElement("g", {role: "button", tabindex: "0", "aria-pressed": String(isSelected), "aria-label": `${value.label}, ${value.range}: ${perHourLabel}, baseret på ${value.revenueSource}`});
      const barAttributes = {x, y: margin.top + innerHeight - barHeight, width: barWidth, height: Math.max(1, barHeight), rx: 3};
      group.append(svgElement("rect", {...barAttributes, fill: value.usesForecast ? forecastBrown : isSelected ? selected : primary, stroke: isSelected ? foreground : "none", "stroke-width": isSelected ? 2.5 : 0, class: "selectable-bar"}));
      if (value.usesForecast) group.append(svgElement("rect", {...barAttributes, fill: "url(#staffing-rhythm-forecast-hatch)", class: "forecast-hatch", "pointer-events": "none"}));
      activate(group, () => { selectedPart = isSelected ? null : value.key; render(); });
      svg.append(group);
      const label = svgElement("text", {x: x + barWidth / 2, y: height - 25, "text-anchor": "middle", fill: muted, class: "axis-label"});
      label.textContent = width < 520 ? value.label.slice(0, 4) : value.label; svg.append(label);
      const range = svgElement("text", {x: x + barWidth / 2, y: height - 10, "text-anchor": "middle", fill: muted, class: "axis-label"});
      range.textContent = value.range; svg.append(range);
    });
    container.replaceChildren(svg);
  }

  function renderSummary() {
    const value = aggregate(rhythmEnabled ? detailRows().filter(isComparable) : detailRows());
    byId("staffing-summary").innerHTML = `
      <div><span>Valgt periode</span><strong>${selectionPeriodLabel(true)}</strong></div>
      <div><span>Planlagte medarbejdertimer</span><strong>${decimal.format(value.hours)} timer</strong></div>
      <div><span>Ønskede medarbejdertimer</span><strong>${value.desiredHours === null ? "—" : `${decimal.format(value.desiredHours)} timer`}</strong></div>
      <div><span>Afvigelse fra ønsket</span><strong class="${value.staffingHoursGap === null ? "" : value.staffingHoursGap >= 0 ? "staffing-positive" : "staffing-negative"}">${value.staffingHoursGap === null ? "—" : `${value.staffingHoursGap >= 0 ? "+" : "−"}${decimal.format(Math.abs(value.staffingHoursGap))} timer`}</strong><small>${value.staffingHoursGap === null ? "" : value.staffingHoursGap >= 0 ? "for få planlagte timer" : "for mange planlagte timer"}</small></div>
      <div><span>Omsætning pr. medarbejdertime</span><strong>${value.perHour === null ? "—" : currency.format(value.perHour)}</strong></div>
      <div><span>Planlagt lønandel</span><strong>${value.costPercent === null ? "—" : `${percent.format(value.costPercent)} %`}</strong></div>`;
  }

  function renderParts() {
    const base = scopeRows().filter(row =>
      (selectedWeek === null || row.week === selectedWeek) &&
      (selectedDate === null || row.date === selectedDate)
    );
    byId("staffing-parts").replaceChildren(...parts.map(part => {
      const value = aggregate(base.filter(row => row.part === part.key));
      const selected = selectedPart === part.key;
      const status = value.hours === 0 && value.desiredHours !== null ? "Ingen vagtplan" : value.perHour === null ? "Afventer omsætning/forecast" : value.perHour < data.target ? "Lønprocent for høj" : value.perHour > data.target ? "Lønprocent for lav" : "Optimal";
      const button = document.createElement("button");
      button.type = "button"; button.className = `staffing-part${selected ? " active" : ""}`; button.setAttribute("aria-pressed", String(selected)); button.disabled = value.hours === 0 && value.desiredHours === null;
      const desired = value.desiredHours === null ? "—" : `${decimal.format(value.desiredHours)} ønskede timer`;
      button.innerHTML = `<span><strong>${part.label}</strong><small>${part.range}</small></span><span>${decimal.format(value.hours)} planlagt · ${desired}</span><span>${value.perHour === null ? "—" : `${currency.format(value.perHour)}/time`}</span><span>${status}</span>`;
      button.onclick = () => { selectedPart = selected ? null : part.key; render(); };
      return button;
    }));
  }

  function renderPatternTable() {
    const actualRows = scopeRows().filter(row =>
      row.actual !== null && row.hours > 0 &&
      (viewMode !== "weeks" || selectedWeek === null || row.week === selectedWeek)
    );
    const body = parts.map(part => {
      const values = actualRows.filter(row => row.part === part.key);
      const revenuePerHour = median(values.map(row => row.actualPerHour));
      const laborCost = mean(values.map(row => row.actualCostPercent));
      const dates = new Set(values.map(row => row.date)).size;
      const difference = revenuePerHour === null ? null : revenuePerHour - data.target;
      return `<tr>
        <th scope="row"><strong>${part.label}</strong><small>${part.range}</small></th>
        <td>${whole.format(dates)}</td>
        <td>${revenuePerHour === null ? "—" : `${currency.format(revenuePerHour)}/time`}</td>
        <td>${laborCost === null ? "—" : `${percent.format(laborCost)} %`}</td>
        <td class="${difference === null ? "" : difference < 0 ? "staffing-negative" : "staffing-positive"}">${difference === null ? "—" : `${difference >= 0 ? "+" : "−"}${currency.format(Math.abs(difference))}`}</td>
      </tr>`;
    }).join("");
    const periodLabel = viewMode === "month" ? monthLong.format(parseDate(`${month}-01`))
      : viewMode === "weeks" && selectedWeek !== null ? `ISO-uge ${selectedWeek} i ${year}`
      : viewMode === "weeks" ? `år til dato i ${year}`
      : `${weekdayNames[weekday - 1]}e i ${year}`;
    byId("staffing-pattern-description").textContent = `Medianomsætning og gennemsnitlig lønandel for ${periodLabel}. Tabellen genberegnes automatisk, når periodefiltrene ændres.`;
    byId("staffing-pattern-table").innerHTML = `<table class="staffing-pattern-table">
      <thead><tr><th>Tidsrum</th><th>Dage</th><th>Median omsætning</th><th>Gennemsnitlig lønandel</th><th>Mod mål</th></tr></thead>
      <tbody>${body}</tbody>
    </table>`;
  }

  function chartColors() {
    const style = getComputedStyle(document.documentElement);
    const color = name => style.getPropertyValue(name).trim() || "currentColor";
    return {
      foreground: color("--theme-foreground"), muted: color("--theme-foreground-muted"),
      grid: color("--theme-foreground-faintest"), planned: color("--theme-foreground-focus"),
      needed: color("--cc-selected"), forecast: color("--cc-forecast-brown")
    };
  }

  function renderCoverageChart() {
    const container = byId("staffing-coverage-chart");
    const grouped = new Map();
    for (const row of intervalSelectionRows()) {
      const needed = intervalNeededHeadcount(row);
      if (needed === null) continue;
      const value = grouped.get(row.minute) || {minute: row.minute, planned: [], needed: []};
      value.planned.push(plannedHeadcount(row)); value.needed.push(needed); grouped.set(row.minute, value);
    }
    const values = [...grouped.values()].sort((a, b) => a.minute - b.minute).map(value => ({
      minute: value.minute,
      planned: sum(value.planned.map(number => ({number})), "number") / value.planned.length,
      needed: sum(value.needed.map(number => ({number})), "number") / value.needed.length
    }));
    if (!values.length) {
      container.innerHTML = `<p class="staffing-empty">Ingen sammenlignelige vagt- og omsætningstal matcher valget.</p>`;
      return;
    }
    const width = Math.max(320, Math.floor(container.getBoundingClientRect().width));
    const height = width < 520 ? 280 : 340;
    const margin = {top: 24, right: 18, bottom: 44, left: 48};
    const innerWidth = width - margin.left - margin.right, innerHeight = height - margin.top - margin.bottom;
    const maximum = Math.max(2, ...values.flatMap(value => [value.planned, value.needed])) * 1.12;
    const x = index => margin.left + index * innerWidth / Math.max(1, values.length - 1);
    const y = value => margin.top + innerHeight - value / maximum * innerHeight;
    const colors = chartColors();
    const svg = svgElement("svg", {viewBox: `0 0 ${width} ${height}`, role: "img", "aria-label": "Planlagt og nødvendigt antal medarbejdere gennem dagen"});
    for (let tick = 0; tick <= 4; tick += 1) {
      const value = maximum * tick / 4, py = y(value);
      svg.append(svgElement("line", {x1: margin.left, x2: width - margin.right, y1: py, y2: py, stroke: colors.grid}));
      const label = svgElement("text", {x: margin.left - 7, y: py + 4, "text-anchor": "end", fill: colors.muted, class: "axis-label"}); label.textContent = decimal.format(value); svg.append(label);
    }
    for (const [key, color] of [["planned", colors.planned], ["needed", colors.needed]]) {
      svg.append(svgElement("polyline", {points: values.map((value, index) => `${x(index)},${y(value[key])}`).join(" "), fill: "none", stroke: color, "stroke-width": 3, "stroke-linejoin": "round", "stroke-linecap": "round"}));
      values.forEach((value, index) => {
        const circle = svgElement("circle", {cx: x(index), cy: y(value[key]), r: 3, fill: color});
        const title = svgElement("title"); title.textContent = `${timeLabel(value.minute)} · ${key === "planned" ? "Planlagt" : "Nødvendigt"}: ${decimal.format(value[key])}`; circle.append(title); svg.append(circle);
      });
    }
    values.forEach((value, index) => {
      if (value.minute % 120 !== 0 && index !== values.length - 1) return;
      const label = svgElement("text", {x: x(index), y: height - 13, "text-anchor": "middle", fill: colors.muted, class: "axis-label"}); label.textContent = timeLabel(value.minute); svg.append(label);
    });
    container.replaceChildren(svg);
  }

  function renderHeatmap() {
    const container = byId("staffing-heatmap");
    const grouped = new Map();
    const [startMinute, endMinute] = selectedIntervalBounds();
    for (const row of intervalSelectionRows().filter(row => row.minute >= startMinute && row.minute < endMinute)) {
      const needed = intervalNeededHeadcount(row);
      if (needed === null) continue;
      const key = `${row.weekday}-${row.minute}`;
      const value = grouped.get(key) || [];
      value.push(plannedHeadcount(row) - needed); grouped.set(key, value);
    }
    byId("staffing-heatmap-description").textContent = `Gennemsnitlig forskel mellem nødvendigt og planlagt antal medarbejdere for ${selectionPeriodLabel(true)}. Grøn viser for få på arbejde (+); rød viser for mange (−).`;
    if (!grouped.size) {
      container.innerHTML = `<p class="staffing-empty">Ingen sammenlignelige intervaller matcher perioden.</p>`;
      return;
    }
    const minutes = Array.from({length: (endMinute - startMinute) / intervalMinutes}, (_, index) => startMinute + index * intervalMinutes);
    const averages = new Map([...grouped].map(([key, values]) => [key, values.reduce((a, b) => a + b, 0) / values.length]));
    const maximum = Math.max(1, ...[...averages.values()].map(Math.abs));
    const grid = document.createElement("div"); grid.className = "staffing-heatmap-grid";
    const corner = document.createElement("span"); corner.className = "staffing-heatmap-corner"; grid.append(corner);
    minutes.forEach(minute => {
      const label = document.createElement("span"); label.className = "staffing-heatmap-time";
      label.textContent = minute % 60 === 0 ? timeLabel(minute) : ""; grid.append(label);
    });
    weekdayNames.forEach((weekdayName, weekdayIndex) => {
      const label = document.createElement("strong"); label.className = "staffing-heatmap-day"; label.textContent = weekdayName.slice(0, 3); grid.append(label);
      minutes.forEach(minute => {
        const value = averages.get(`${weekdayIndex + 1}-${minute}`);
        const cell = document.createElement("span"); cell.className = "staffing-heatmap-cell";
        if (value !== undefined) {
          const opacity = 0.14 + Math.min(1, Math.abs(value) / maximum) * 0.72;
          const ownerGap = -value;
          cell.style.background = ownerGap > 0 ? `rgba(42, 137, 72, ${opacity})` : `rgba(205, 55, 48, ${opacity})`;
          cell.textContent = Math.abs(ownerGap) >= 0.45 ? `${ownerGap > 0 ? "+" : "−"}${decimal.format(Math.abs(ownerGap))}` : "·";
          cell.title = `${weekdayName} ${timeLabel(minute)}: ${ownerGap > 0 ? "+" : "−"}${decimal.format(Math.abs(ownerGap))} (${ownerGap > 0 ? "for få" : "for mange"})`;
          cell.setAttribute("aria-label", cell.title);
        }
        grid.append(cell);
      });
    });
    container.replaceChildren(grid);
  }

  function renderHoursChart() {
    const container = byId("staffing-hours-chart");
    const values = chartRows().map(value => {
      const comparable = value.rows.map(neededHours).filter(number => number !== null);
      return {...value, needed: comparable.length ? comparable.reduce((a, b) => a + b, 0) : null};
    }).filter(value => value.needed !== null);
    if (!values.length) {
      container.innerHTML = `<p class="staffing-empty">Ingen timer og omsætning matcher perioden.</p>`;
      return;
    }
    const width = Math.max(320, Math.floor(container.getBoundingClientRect().width));
    const height = width < 520 ? 280 : 340;
    const margin = {top: 24, right: 12, bottom: 48, left: 48};
    const innerWidth = width - margin.left - margin.right, innerHeight = height - margin.top - margin.bottom;
    const maximum = Math.max(...values.flatMap(value => [value.hours, value.needed])) * 1.12;
    const step = innerWidth / values.length, barWidth = Math.max(2, Math.min(18, step * 0.34));
    const colors = chartColors();
    const svg = svgElement("svg", {viewBox: `0 0 ${width} ${height}`, role: "img", "aria-label": "Planlagte og nødvendige medarbejdertimer"});
    addForecastHatch(svg, "staffing-hours-forecast-hatch", colors.foreground);
    for (let tick = 0; tick <= 4; tick += 1) {
      const value = maximum * tick / 4, py = margin.top + innerHeight - value / maximum * innerHeight;
      svg.append(svgElement("line", {x1: margin.left, x2: width - margin.right, y1: py, y2: py, stroke: colors.grid}));
      const label = svgElement("text", {x: margin.left - 7, y: py + 4, "text-anchor": "end", fill: colors.muted, class: "axis-label"}); label.textContent = decimal.format(value); svg.append(label);
    }
    values.forEach((value, index) => {
      const center = margin.left + (index + 0.5) * step;
      [{number: value.hours, color: colors.planned, offset: -barWidth, forecast: false}, {number: value.needed, color: value.usesForecast ? colors.forecast : colors.needed, offset: 0, forecast: value.usesForecast}].forEach(({number, color, offset, forecast}) => {
        const barHeight = number / maximum * innerHeight;
        const attributes = {x: center + offset, y: margin.top + innerHeight - barHeight, width: barWidth, height: barHeight, rx: 2};
        const rect = svgElement("rect", {...attributes, fill: color});
        const title = svgElement("title"); title.textContent = `${viewMode === "weeks" ? `Uge ${value.week}` : value.date}: ${decimal.format(number)} timer`; rect.append(title); svg.append(rect);
        if (forecast) svg.append(svgElement("rect", {...attributes, fill: "url(#staffing-hours-forecast-hatch)", "pointer-events": "none"}));
      });
      const labelEvery = width < 520 ? Math.ceil(values.length / 6) : Math.ceil(values.length / 12);
      if (index % labelEvery === 0 || index === values.length - 1) {
        const label = svgElement("text", {x: center, y: height - 15, "text-anchor": "middle", fill: colors.muted, class: "axis-label"}); label.textContent = viewMode === "weeks" ? value.week : value.date.slice(8); svg.append(label);
      }
    });
    container.replaceChildren(svg);
  }

  function renderCostChart() {
    const container = byId("staffing-cost-chart");
    const values = chartRows().filter(value => value.costPercent !== null && value.costPercent >= 0);
    if (!values.length) {
      container.innerHTML = `<p class="staffing-empty">Ingen komplette løn- og omsætningstal matcher perioden.</p>`;
      return;
    }
    const width = Math.max(320, Math.floor(container.getBoundingClientRect().width));
    const height = width < 520 ? 280 : 340;
    const margin = {top: 24, right: 18, bottom: 48, left: 48};
    const innerWidth = width - margin.left - margin.right, innerHeight = height - margin.top - margin.bottom;
    const targetCostPercent = sum(scopeRows(), "cost") / Math.max(sum(scopeRows(), "hours"), 1) / data.target * 100;
    const maximum = Math.max(30, targetCostPercent * 1.25, ...values.map(value => value.costPercent)) * 1.08;
    const x = index => margin.left + index * innerWidth / Math.max(1, values.length - 1);
    const y = value => margin.top + innerHeight - value / maximum * innerHeight;
    const colors = chartColors();
    const svg = svgElement("svg", {viewBox: `0 0 ${width} ${height}`, role: "img", "aria-label": "Lønprocent gennem perioden"});
    for (let tick = 0; tick <= 4; tick += 1) {
      const value = maximum * tick / 4, py = y(value);
      svg.append(svgElement("line", {x1: margin.left, x2: width - margin.right, y1: py, y2: py, stroke: colors.grid}));
      const label = svgElement("text", {x: margin.left - 7, y: py + 4, "text-anchor": "end", fill: colors.muted, class: "axis-label"}); label.textContent = `${whole.format(value)} %`; svg.append(label);
    }
    const targetY = y(targetCostPercent);
    svg.append(svgElement("line", {x1: margin.left, x2: width - margin.right, y1: targetY, y2: targetY, stroke: colors.needed, "stroke-width": 2, "stroke-dasharray": "6 5"}));
    const targetLabel = svgElement("text", {x: width - margin.right, y: targetY - 6, "text-anchor": "end", fill: colors.muted, class: "axis-label"}); targetLabel.textContent = `Mål ca. ${percent.format(targetCostPercent)} %`; svg.append(targetLabel);
    svg.append(svgElement("polyline", {points: values.map((value, index) => `${x(index)},${y(value.costPercent)}`).join(" "), fill: "none", stroke: colors.planned, "stroke-width": 2.5, "stroke-linejoin": "round"}));
    values.forEach((value, index) => {
      const point = svgElement("circle", {cx: x(index), cy: y(value.costPercent), r: 3, fill: colors.planned});
      const title = svgElement("title"); title.textContent = `${viewMode === "weeks" ? `Uge ${value.week}` : value.date}: ${percent.format(value.costPercent)} %`; point.append(title); svg.append(point);
      const labelEvery = width < 520 ? Math.ceil(values.length / 6) : Math.ceil(values.length / 12);
      if (index % labelEvery === 0 || index === values.length - 1) {
        const label = svgElement("text", {x: x(index), y: height - 15, "text-anchor": "middle", fill: colors.muted, class: "axis-label"}); label.textContent = viewMode === "weeks" ? value.week : value.date.slice(8); svg.append(label);
      }
    });
    container.replaceChildren(svg);
  }

  function renderExceptions() {
    const candidates = scopeRows().filter(row => row.hours > 0 && row.actual !== null
      && (selectedWeek === null || row.week === selectedWeek)
      && (selectedPart === null || row.part === selectedPart));
    const renderList = (container, input, direction, kind) => {
      const ordered = input.sort((a, b) => direction * ((effectivePerHour(a) || 0) - (effectivePerHour(b) || 0)));
      const visible = ordered.slice(0, expandedExceptions[kind] ? 50 : 8);
      const items = visible.map(row => {
        const button = document.createElement("button");
        const selected = row.date === selectedDate && row.part === selectedPart;
        button.type = "button"; button.className = `staffing-exception${selected ? " active" : ""}`; button.setAttribute("aria-pressed", String(selected));
        button.innerHTML = `<span><strong>${row.date.slice(8)}/${row.date.slice(5, 7)} · ${parts.find(part => part.key === row.part)?.label}</strong><small>${decimal.format(row.hours)} timer</small></span><span><strong>${currency.format(effectivePerHour(row) || 0)}/time</strong><small>${currency.format((effectiveRevenue(row) || 0) - row.hours * data.target)} mod optimal</small></span>`;
        button.onclick = () => {
          selectedDate = selected ? null : row.date;
          selectedWeek = viewMode === "weeks" && !selected ? row.week : selected ? null : selectedWeek;
          selectedPart = selected ? null : row.part;
          render();
        };
        return button;
      });
      if (ordered.length > 8) {
        const toggle = document.createElement("button");
        toggle.type = "button";
        toggle.className = "staffing-expand-button";
        toggle.setAttribute("aria-expanded", String(expandedExceptions[kind]));
        const expandedCount = Math.min(50, ordered.length);
        toggle.textContent = expandedExceptions[kind]
          ? "Vis færre"
          : ordered.length > 50 ? `Vis op til 50 (${whole.format(ordered.length)} i alt)` : `Vis alle ${whole.format(expandedCount)}`;
        toggle.onclick = () => { expandedExceptions[kind] = !expandedExceptions[kind]; renderExceptions(); };
        items.push(toggle);
      }
      container.replaceChildren(...items);
      if (!ordered.length) container.innerHTML = `<p class="staffing-empty">Ingen historiske perioder i denne kategori.</p>`;
    };
    renderList(byId("staffing-high"), candidates.filter(row => row.actualPerHour < data.target), 1, "high");
    renderList(byId("staffing-low"), candidates.filter(row => row.actualPerHour > data.target), -1, "low");
  }

  function render() {
    if (rhythmEnabled) normalizeRhythmSelection();
    renderControls();
    byId("staffing-title").textContent = viewMode === "month" ? monthLong.format(parseDate(`${month}-01`))
      : viewMode === "weeks" ? `Uger i ${year} · år til dato`
      : `${weekdayNames[weekday - 1]}e i ${year}`;
    byId("staffing-chart-title").textContent = rhythmEnabled ? `Gennemsnitlig dagsrytme · ${selectionPeriodLabel()}`
      : viewMode === "month" ? "Omsætning pr. medarbejdertime"
      : viewMode === "weeks" ? "Bemanding gennem årets uger"
      : "Bemanding på ugedagen gennem årets uger";
    byId("staffing-coverage").textContent = scheduledRows.length ? `${new Set(scheduledRows.map(row => row.date)).size} dage med Planday-vagter` : "Planday er endnu ikke synkroniseret";
    byId("staffing-parts-section").hidden = rhythmEnabled;
    renderDailyChart(); renderSummary(); renderParts(); renderPatternTable();
    renderCoverageChart(); renderHeatmap(); renderHoursChart(); renderCostChart(); renderExceptions();
  }
  const observer = new ResizeObserver(() => { cancelAnimationFrame(resizeFrame); resizeFrame = requestAnimationFrame(render); });
  observer.observe(document.querySelector("#observablehq-main"));
  render();
}
