const locale = "da-DK";
const currency = new Intl.NumberFormat(locale, {style: "currency", currency: "DKK", maximumFractionDigits: 0});
const decimal = new Intl.NumberFormat(locale, {minimumFractionDigits: 1, maximumFractionDigits: 1});
const percent = new Intl.NumberFormat(locale, {minimumFractionDigits: 1, maximumFractionDigits: 1});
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
      desiredHours: desiredRows.length ? desiredHours : null,
      staffingHoursGap: desiredRows.length ? hours - desiredHours : null,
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
    const chartPeriod = viewMode === "month" ? monthLong.format(parseDate(`${month}-01`))
      : viewMode === "weeks" ? `uger i ${year} år til dato` : `${weekdayNames[weekday - 1]}e i ${year}`;
    const svg = svgElement("svg", {viewBox: `0 0 ${width} ${height}`, role: "img", "aria-label": `Omsætning pr. medarbejdertime for ${chartPeriod}`});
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
      const group = svgElement("g", {role: "button", tabindex: "0", "aria-pressed": String(isSelected), "aria-label": `${itemLabel}: ${perHourLabel}`});
      group.append(svgElement("rect", {x, y: margin.top + innerHeight - barHeight, width: barWidth, height: Math.max(1, barHeight), rx: 3, fill: isSelected ? selected : primary, stroke: isSelected ? foreground : "none", "stroke-width": isSelected ? 2.5 : 0, class: "selectable-bar"}));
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
    const svg = svgElement("svg", {viewBox: `0 0 ${width} ${height}`, role: "img", "aria-label": `Omsætning pr. medarbejdertime fordelt på dagsrytmen for ${selectionPeriodLabel()}`});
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
      const group = svgElement("g", {role: "button", tabindex: "0", "aria-pressed": String(isSelected), "aria-label": `${value.label}, ${value.range}: ${perHourLabel}`});
      group.append(svgElement("rect", {x, y: margin.top + innerHeight - barHeight, width: barWidth, height: Math.max(1, barHeight), rx: 3, fill: isSelected ? selected : primary, stroke: isSelected ? foreground : "none", "stroke-width": isSelected ? 2.5 : 0, class: "selectable-bar"}));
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
      <div><span>Afvigelse fra ønsket</span><strong>${value.staffingHoursGap === null ? "—" : `${value.staffingHoursGap >= 0 ? "+" : ""}${decimal.format(value.staffingHoursGap)} timer`}</strong></div>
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

  function renderExceptions() {
    const candidates = scopeRows().filter(row => row.hours > 0 && row.actual !== null
      && (selectedWeek === null || row.week === selectedWeek)
      && (selectedPart === null || row.part === selectedPart));
    const renderList = (container, input, direction) => {
      const ordered = input.sort((a, b) => direction * ((effectivePerHour(a) || 0) - (effectivePerHour(b) || 0))).slice(0, 8);
      container.replaceChildren(...ordered.map(row => {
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
      }));
      if (!ordered.length) container.innerHTML = `<p class="staffing-empty">Ingen historiske perioder i denne kategori.</p>`;
    };
    renderList(byId("staffing-high"), candidates.filter(row => row.actualPerHour < data.target), 1);
    renderList(byId("staffing-low"), candidates.filter(row => row.actualPerHour > data.target), -1);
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
    renderDailyChart(); renderSummary(); renderParts(); renderExceptions();
  }
  const observer = new ResizeObserver(() => { cancelAnimationFrame(resizeFrame); resizeFrame = requestAnimationFrame(render); });
  observer.observe(document.querySelector("#observablehq-main"));
  render();
}
