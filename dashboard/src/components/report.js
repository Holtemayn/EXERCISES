const locale = "da-DK";
const currency = new Intl.NumberFormat(locale, {style: "currency", currency: "DKK", maximumFractionDigits: 0});
const purchaseValue = new Intl.NumberFormat(locale, {style: "currency", currency: "DKK", maximumFractionDigits: 2});
const number = new Intl.NumberFormat(locale, {maximumFractionDigits: 0});
const decimal = new Intl.NumberFormat(locale, {minimumFractionDigits: 1, maximumFractionDigits: 1});
const monthLong = new Intl.DateTimeFormat(locale, {month: "long", year: "numeric"});
const monthOnly = new Intl.DateTimeFormat(locale, {month: "long"});
const monthShort = new Intl.DateTimeFormat(locale, {month: "short"});
const fullDate = new Intl.DateTimeFormat(locale, {weekday: "long", day: "numeric", month: "long", year: "numeric"});
const weekdayNames = ["Mandag", "Tirsdag", "Onsdag", "Torsdag", "Fredag", "Lørdag", "Søndag"];
const weekdayPlural = ["mandage", "tirsdage", "onsdage", "torsdage", "fredage", "lørdage", "søndage"];
const dayparts = [
  {key: "morning", label: "Formiddag", range: "09:00–10:59"},
  {key: "lunch", label: "Frokost", range: "11:00–13:29"},
  {key: "afternoon", label: "Eftermiddag", range: "13:30–17:59"},
  {key: "evening", label: "Aften", range: "18:00–luk"},
  {key: "other", label: "Øvrig tid", range: "Før 09:00"}
];
const weatherTypeLabels = {
  clear: "Klart", cloudy: "Overskyet", fog: "Tåge", drizzle: "Støvregn",
  rain: "Regn", showers: "Byger", snow: "Sne", thunderstorm: "Torden"
};

const parseDate = value => new Date(`${value}T12:00:00`);
const monthLabel = value => monthLong.format(parseDate(`${value}-01`));
const currentCopenhagenDate = () => {
  const parts = Object.fromEntries(new Intl.DateTimeFormat("en", {
    timeZone: "Europe/Copenhagen", year: "numeric", month: "2-digit", day: "2-digit"
  }).formatToParts(new Date()).map(part => [part.type, part.value]));
  return `${parts.year}-${parts.month}-${parts.day}`;
};
const iso = value => {
  const date = new Date(`${value}T00:00:00Z`);
  const weekday = date.getUTCDay() || 7;
  date.setUTCDate(date.getUTCDate() + 4 - weekday);
  const year = date.getUTCFullYear();
  const start = new Date(Date.UTC(year, 0, 1));
  const week = Math.ceil((((date - start) / 86400000) + 1) / 7);
  return {year, week, weekday};
};
const partForSlot = slot => slot < 18 ? "other" : slot < 22 ? "morning" : slot < 27 ? "lunch" : slot < 36 ? "afternoon" : "evening";
const add = (map, key, revenue, units) => {
  const value = map.get(key);
  if (value) { value.revenue += revenue; value.units += units; }
  else map.set(key, {revenue, units});
};

function svgElement(name, attributes = {}) {
  const node = document.createElementNS("http://www.w3.org/2000/svg", name);
  for (const [key, value] of Object.entries(attributes)) node.setAttribute(key, value);
  return node;
}

function appendText(svg, text, x, y, attributes = {}) {
  const node = svgElement("text", {x, y, ...attributes});
  node.textContent = text;
  svg.append(node);
  return node;
}

function activate(group, callback) {
  group.addEventListener("click", callback);
  group.addEventListener("keydown", event => {
    if (event.key === "Enter" || event.key === " ") {
      event.preventDefault();
      callback();
    }
  });
}

export function createReport(raw, initialMode, options = {}) {
  const byId = id => document.getElementById(id);
  let mode = initialMode;
  const eventRows = options.events || [];
  const weatherRows = (options.weather?.rows || []).map(row => ({
    date: row[0], hour: row[1], temperature: row[2], precipitation: row[3], sunshineSeconds: row[4],
    cloudCover: row[5], windSpeed: row[6], windGust: row[7], weatherType: row[8], thunder: row[9]
  }));
  const weatherByDate = new Map();
  for (const row of weatherRows) {
    const values = weatherByDate.get(row.date);
    if (values) values.push(row); else weatherByDate.set(row.date, [row]);
  }
  const eventByDate = new Map(eventRows.map(event => [event.date, event]));
  const entities = raw.entities.map(([id, name, group]) => ({id, name, group, key: String(id)}));
  const metas = raw.dates.map(date => {
    const context = iso(date);
    return {date, month: date.slice(0, 7), calendarYear: date.slice(0, 4), ...context};
  });
  const availableYears = () => [...new Set((mode === "events" ? eventRows : metas).map(row =>
    mode === "weeks" ? String(row.year) : (row.calendarYear || row.date.slice(0, 4))
  ))];
  const today = currentCopenhagenDate();
  const todayMeta = {date: today, month: today.slice(0, 7), calendarYear: today.slice(0, 4), ...iso(today)};
  const latestMeta = metas[metas.length - 1];
  const preferredYear = mode === "weeks" ? String(todayMeta.year) : todayMeta.calendarYear;
  let year = availableYears().includes(preferredYear) ? preferredYear : availableYears().at(-1);
  let month = metas.some(meta => meta.month === todayMeta.month) ? todayMeta.month : latestMeta.month;
  let weekday = todayMeta.weekday;
  let weekView = "week";
  let primary = null;
  let selectedGroup = null;
  let selectedProduct = null;
  let selectedTime = null;
  let selectedEventType = null;
  let resizeFrame;

  function inBase(meta) {
    if (mode === "daily") return (year === "all" || meta.calendarYear === year) && meta.month.slice(5) === month.slice(5);
    if (mode === "months") return year === "all" || meta.calendarYear === year;
    if (mode === "years") return true;
    if (mode === "weekdays") return year === "all" || meta.calendarYear === year;
    if (mode === "events") {
      const event = eventByDate.get(meta.date);
      return meta.calendarYear === year && event &&
        (selectedEventType === null || event.types.includes(selectedEventType));
    }
    return (year === "all" || String(meta.year) === year) && (weekView === "week" || meta.weekday === weekday);
  }

  function primaryKey(meta) {
    if (mode === "weeks" && weekView === "week") return String(meta.week);
    if (mode === "years") return meta.calendarYear;
    if (mode === "weekdays") return String(meta.weekday);
    if (mode === "months") return year === "all" ? meta.month.slice(5) : meta.month;
    if (mode === "daily") return year === "all" ? meta.date.slice(8) : meta.date;
    return meta.date;
  }

  if (mode === "daily") year = month.slice(0, 4);

  function clearPrimary() {
    primary = null;
  }

  function syncPeriodToMode() {
    const years = availableYears();
    const preferred = mode === "weeks" ? String(todayMeta.year) : todayMeta.calendarYear;
    if (year !== "all" && !years.includes(year)) year = years.includes(preferred) ? preferred : years.at(-1);
    if (mode === "daily") {
      const months = [...new Set(metas.filter(meta => year === "all" || meta.calendarYear === year).map(meta => meta.month.slice(5)))];
      const preferredMonth = month.slice(5);
      const selectedMonth = months.includes(preferredMonth) ? preferredMonth : months.at(-1);
      month = `${year === "all" ? todayMeta.calendarYear : year}-${selectedMonth}`;
    }
    clearPrimary();
  }

  function timeMatches(slot) {
    if (!selectedTime) return true;
    if (selectedTime.type === "hour") return Math.floor(slot / 2) === selectedTime.value;
    return partForSlot(slot) === selectedTime.value;
  }

  function aggregate() {
    const result = {
      primary: new Map(), groups: new Map(), products: new Map(), hours: new Map(), parts: new Map(),
      summary: {revenue: 0, units: 0}
    };
    for (const [dateIndex, slot, entityIndex, revenue, units] of raw.rows) {
      const meta = metas[dateIndex];
      if (!inBase(meta)) continue;
      const entity = entities[entityIndex];
      const matchesPrimary = primary === null || primaryKey(meta) === primary;
      const matchesGroup = selectedGroup === null || entity.group === selectedGroup;
      const matchesProduct = selectedProduct === null || entity.key === selectedProduct;
      const matchesTime = timeMatches(slot);
      if (matchesGroup && matchesProduct && matchesTime) add(result.primary, primaryKey(meta), revenue, units);
      if (matchesPrimary && matchesProduct && matchesTime) add(result.groups, entity.group, revenue, units);
      if (matchesPrimary && matchesGroup && matchesTime) add(result.products, entity.key, revenue, units);
      if (matchesPrimary && matchesGroup && matchesProduct) {
        add(result.hours, Math.floor(slot / 2), revenue, units);
        add(result.parts, partForSlot(slot), revenue, units);
      }
      if (matchesPrimary && matchesGroup && matchesProduct && matchesTime) {
        result.summary.revenue += revenue;
        result.summary.units += units;
      }
    }
    return result;
  }

  function aggregateReference() {
    const result = {primary: new Map()};
    for (const [dateIndex, , , revenue, units] of raw.rows) {
      const meta = metas[dateIndex];
      if (inBase(meta)) add(result.primary, primaryKey(meta), revenue, units);
    }
    return result;
  }

  function remapPrimary(value, comparisonYear) {
    if (value === null) return null;
    if (mode === "daily") return comparisonYear === "all" ? value.slice(-2) : `${comparisonYear}${value.slice(4)}`;
    if (mode === "months") return comparisonYear === "all" ? value.slice(-2) : `${comparisonYear}${value.slice(4)}`;
    return value;
  }

  function comparisonAggregates() {
    if (year === "all" || mode === "years" || mode === "events") return null;
    const selectedYear = Number(year);
    const previousYear = String(selectedYear - 1);
    const years = availableYears().filter(value => value !== "all");
    const savedYear = year, savedPrimary = primary;
    const run = comparisonYear => {
      year = comparisonYear;
      primary = remapPrimary(savedPrimary, comparisonYear);
      return aggregate();
    };
    try {
      const last = years.includes(previousYear) ? run(previousYear) : null;
      const all = run("all");
      return {last, all, allDivisor: Math.max(1, years.length), previousYear};
    } finally {
      year = savedYear;
      primary = savedPrimary;
    }
  }

  function withComparisons(rows, comparisons, mapName, primarySeries = false) {
    if (!comparisons) return rows;
    return rows.map(row => {
      const lastKey = primarySeries ? remapPrimary(row.key, comparisons.previousYear) : row.key;
      const allKey = primarySeries ? remapPrimary(row.key, "all") : row.key;
      return {
        ...row,
        lastYear: comparisons.last?.[mapName].get(lastKey)?.revenue,
        allYears: comparisons.all[mapName].get(allKey)?.revenue / comparisons.allDivisor,
      };
    });
  }

  function weatherPartForHour(hour) {
    if (hour < 9) return "other";
    if (hour < 11) return "morning";
    if (hour < 14) return "lunch";
    if (hour < 18) return "afternoon";
    return "evening";
  }

  function selectedWeatherDates() {
    return metas.filter(meta => inBase(meta) && (primary === null || primaryKey(meta) === primary)).map(meta => meta.date);
  }

  function aggregateWeather({part = null, applyTime = false} = {}) {
    const dates = selectedWeatherDates();
    const rows = dates.flatMap(date => weatherByDate.get(date) || []).filter(row => {
      if (part !== null) return weatherPartForHour(row.hour) === part;
      if (!applyTime || !selectedTime) return true;
      if (selectedTime.type === "hour") return row.hour === selectedTime.value;
      return weatherPartForHour(row.hour) === selectedTime.value;
    });
    const present = rows.filter(row => row.temperature !== null);
    const average = key => {
      const values = rows.map(row => row[key]).filter(value => value !== null);
      return values.length ? values.reduce((sum, value) => sum + value, 0) / values.length : null;
    };
    const total = key => rows.reduce((sum, row) => sum + (row[key] || 0), 0);
    const types = new Map();
    for (const row of rows) if (row.weatherType) types.set(row.weatherType, (types.get(row.weatherType) || 0) + 1);
    const weatherType = [...types].sort((a, b) => b[1] - a[1])[0]?.[0] || null;
    return {
      dates: new Set(rows.map(row => row.date)).size,
      hours: rows.length,
      temperature: present.length ? average("temperature") : null,
      precipitation: total("precipitation"),
      sunshineHours: total("sunshineSeconds") / 3600,
      cloudCover: average("cloudCover"),
      windSpeed: average("windSpeed"),
      windGust: Math.max(...rows.map(row => row.windGust).filter(value => value !== null), 0),
      thunder: rows.some(row => row.thunder),
      weatherType
    };
  }

  function palette() {
    const style = getComputedStyle(document.documentElement);
    const read = (name, fallback) => style.getPropertyValue(name).trim() || fallback;
    return {
      foreground: read("--theme-foreground", "currentColor"),
      muted: read("--theme-foreground-muted", "currentColor"),
      grid: read("--theme-foreground-faintest", "currentColor"),
      primary: read("--theme-foreground-focus", "currentColor"),
      selected: read("--cc-selected", "gold"),
      lastYear: "#e98224",
      allYears: "#e765a7",
      weatherSun: read("--cc-weather-sun", "currentColor"),
      weatherRain: read("--cc-weather-rain", "currentColor")
    };
  }

  function widthOf(container) {
    return Math.max(300, Math.floor(container.getBoundingClientRect().width));
  }

  function verticalChart(container, rows, options) {
    const width = widthOf(container);
    const height = width < 520 ? 260 : 320;
    const hasSubLabels = rows.some(row => row.subLabel);
    const margin = {
      top: 18,
      right: 12,
      bottom: hasSubLabels ? 64 : 48,
      left: width < 520 ? 45 : 66
    };
    const innerWidth = width - margin.left - margin.right;
    const innerHeight = height - margin.top - margin.bottom;
    const max = Math.max(options.maximum || 0, ...rows.flatMap(row => [row.revenue, row.lastYear, row.allYears].filter(Number.isFinite).map(value => Math.max(0, value))), 1);
    const step = innerWidth / Math.max(rows.length, 1);
    const hasComparisons = rows.some(row => Number.isFinite(row.lastYear) || Number.isFinite(row.allYears));
    const groupWidth = step * 0.78;
    const barWidth = Math.max(2.5, hasComparisons ? Math.min(18, (groupWidth - 4) / 3) : step * 0.68);
    const colors = palette();
    const svg = svgElement("svg", {viewBox: `0 0 ${width} ${height}`, role: "img", "aria-label": options.aria});
    for (let tick = 0; tick <= 4; tick += 1) {
      const value = max * tick / 4;
      const y = margin.top + innerHeight - innerHeight * tick / 4;
      svg.append(svgElement("line", {x1: margin.left, x2: width - margin.right, y1: y, y2: y, stroke: colors.grid, "stroke-width": 1}));
      appendText(svg, `${Math.round(value / 1000)}k`, margin.left - 7, y + 4, {"text-anchor": "end", fill: colors.muted, class: "axis-label"});
    }
    rows.forEach((row, index) => {
      const center = margin.left + (index + 0.5) * step;
      const x = hasComparisons ? center - (barWidth * 1.5 + 2) : center - barWidth / 2;
      const barHeight = innerHeight * Math.max(0, row.revenue) / max;
      const y = margin.top + innerHeight - barHeight;
      const selected = row.key === options.selected;
      const group = svgElement("g", {role: row.selectable ? "button" : "img", tabindex: row.selectable ? "0" : "-1", "aria-pressed": String(selected), "aria-label": `${row.longLabel || row.label}: ${currency.format(row.revenue)}${selected ? ". Valgt" : ""}`});
      const rect = svgElement("rect", {
        x, y, width: barWidth, height: Math.max(1, barHeight), rx: 3,
        fill: selected ? colors.selected : row.selectable ? colors.primary : colors.grid,
        stroke: selected ? colors.foreground : "none", "stroke-width": selected ? 2.5 : 0,
        class: row.selectable ? "selectable-bar" : "empty-bar"
      });
      rect.append(svgElement("title"));
      rect.firstChild.textContent = `${currency.format(row.revenue)} · ${number.format(row.units)} enheder`;
      group.append(rect);
      if (hasComparisons) {
        [[row.lastYear, colors.lastYear, "Sidste år"], [row.allYears, colors.allYears, "Gns. alle år"]].forEach(([value, fill, label], comparisonIndex) => {
          if (!Number.isFinite(value)) return;
          const comparisonHeight = innerHeight * Math.max(0, value) / max;
          const comparison = svgElement("rect", {x: x + (comparisonIndex + 1) * (barWidth + 2), y: margin.top + innerHeight - comparisonHeight, width: barWidth, height: Math.max(1, comparisonHeight), rx: 3, fill});
          const title = svgElement("title"); title.textContent = `${label}: ${currency.format(value)}`; comparison.append(title); group.append(comparison);
        });
      }
      if (row.selectable) activate(group, () => options.onSelect(selected ? null : row.key));
      svg.append(group);
      if (index % options.labelEvery(width) === 0 || index === rows.length - 1) {
        appendText(svg, row.label, center, height - (hasSubLabels ? 34 : 19), {"text-anchor": "middle", fill: colors.muted, class: "axis-label"});
        if (row.subLabel) {
          appendText(svg, row.subLabel, center, height - 19, {"text-anchor": "middle", fill: colors.muted, class: "axis-label daypart-range-label"});
        }
      }
    });
    appendText(svg, options.axis, margin.left + innerWidth / 2, height - 1, {"text-anchor": "middle", fill: colors.muted, class: "axis-label"});
    container.replaceChildren(svg);
  }

  function horizontalChart(container, rows, options) {
    const width = widthOf(container);
    const labelWidth = Math.min(155, Math.max(98, width * 0.34));
    const margin = {top: 7, right: 76, bottom: 7, left: labelWidth};
    const hasComparisons = rows.some(row => Number.isFinite(row.lastYear) || Number.isFinite(row.allYears));
    const rowHeight = hasComparisons ? 46 : 34;
    const height = Math.max(116, rows.length * rowHeight + margin.top + margin.bottom);
    const innerWidth = width - margin.left - margin.right;
    const max = Math.max(...rows.flatMap(row => [row.revenue, row.lastYear, row.allYears].filter(Number.isFinite).map(value => Math.max(0, value))), 1);
    const colors = palette();
    const svg = svgElement("svg", {viewBox: `0 0 ${width} ${height}`, role: "img", "aria-label": options.aria});
    rows.forEach((row, index) => {
      const y = margin.top + index * rowHeight;
      const barWidth = innerWidth * Math.max(0, row.revenue) / max;
      const selected = row.key === options.selected;
      const label = row.label.length > (width < 480 ? 19 : 27) ? `${row.label.slice(0, width < 480 ? 18 : 26)}…` : row.label;
      appendText(svg, label, margin.left - 9, y + (hasComparisons ? 25 : 21), {"text-anchor": "end", fill: colors.foreground, class: "category-label"});
      const group = svgElement("g", {role: "button", tabindex: "0", "aria-pressed": String(selected), "aria-label": `${row.label}: ${currency.format(row.revenue)}${selected ? ". Valgt" : ""}`});
      const rect = svgElement("rect", {
        x: margin.left, y: y + 4, width: Math.max(1, barWidth), height: hasComparisons ? 10 : 22, rx: 3,
        fill: selected ? colors.selected : colors.primary,
        stroke: selected ? colors.foreground : "none", "stroke-width": selected ? 2.5 : 0,
        class: "selectable-bar"
      });
      const title = svgElement("title");
      title.textContent = `${row.label} · ${currency.format(row.revenue)} · ${number.format(row.units)} enheder`;
      rect.append(title);
      group.append(rect);
      if (hasComparisons) {
        [[row.lastYear, colors.lastYear, "Sidste år"], [row.allYears, colors.allYears, "Gns. alle år"]].forEach(([value, fill, label], comparisonIndex) => {
          if (!Number.isFinite(value)) return;
          const width = innerWidth * Math.max(0, value) / max;
          const comparison = svgElement("rect", {x: margin.left, y: y + 17 + comparisonIndex * 12, width: Math.max(1, width), height: 9, rx: 3, fill});
          const title = svgElement("title"); title.textContent = `${row.label} · ${label}: ${currency.format(value)}`; comparison.append(title); group.append(comparison);
        });
      }
      activate(group, () => options.onSelect(selected ? null : row.key));
      svg.append(group);
      appendText(svg, currency.format(row.revenue), margin.left + barWidth + 7, y + (hasComparisons ? 13 : 21), {fill: colors.muted, class: "value-label"});
    });
    if (!rows.length) {
      appendText(svg, "Ingen salg matcher valget", 8, 38, {fill: colors.muted, class: "category-label"});
    }
    container.replaceChildren(svg);
  }

  function renderControls() {
    const reportViewChoices = byId("report-view-modes");
    if (reportViewChoices) {
      const currentView = mode;
      const views = [
        ["years", "År"],
        ["months", "Måned"],
        ["weeks", "Uge"],
        ["weekdays", "Ugedag"],
        ["daily", "Dag"],
        ["events", "Events / ferier"]
      ];
      reportViewChoices.replaceChildren(...views.map(([value, label]) => {
        const button = document.createElement("button");
        button.type = "button";
        button.className = `period-choice${currentView === value ? " active" : ""}`;
        button.textContent = label;
        button.setAttribute("aria-pressed", String(currentView === value));
        button.onclick = () => {
          mode = value;
          weekView = "week";
          syncPeriodToMode();
          render();
        };
        return button;
      }));
    }
    const weekViewChoices = byId("week-view-modes");
    if (weekViewChoices) {
      weekViewChoices.replaceChildren(...[["week", "Uge"], ["weekday", "Ugedag"]].map(([value, label]) => {
        const button = document.createElement("button");
        button.type = "button";
        button.className = `period-choice${weekView === value ? " active" : ""}`;
        button.textContent = label;
        button.setAttribute("aria-pressed", String(weekView === value));
        button.onclick = () => { weekView = value; clearPrimary(); render(); };
        return button;
      }));
    }
    const select = byId("year-select");
    select.closest(".year-control").hidden = mode === "years";
    const yearOptions = reportViewChoices ? ["all", ...availableYears()] : availableYears();
    select.replaceChildren(...yearOptions.map(value => {
      const option = document.createElement("option");
      option.value = value; option.textContent = value === "all" ? "Alle år" : value; option.selected = value === year;
      return option;
    }));
    select.onchange = event => {
      year = event.target.value;
      if (mode === "daily") {
        const yearMonths = [...new Set(metas.filter(meta => year === "all" || meta.calendarYear === year).map(meta => meta.month.slice(5)))];
        const selectedMonth = yearMonths.includes(month.slice(5)) ? month.slice(5) : yearMonths.at(-1);
        month = `${year === "all" ? todayMeta.calendarYear : year}-${selectedMonth}`;
      }
      clearPrimary();
      render();
    };
    const monthChoices = byId("month-choices");
    if (monthChoices) {
      monthChoices.hidden = mode !== "daily";
      const monthsWithData = new Set(metas.filter(meta => year === "all" || meta.calendarYear === year).map(meta => meta.month.slice(5)));
      monthChoices.replaceChildren(...Array.from({length: 12}, (_, index) => {
        const monthNumber = String(index + 1).padStart(2, "0");
        const key = `${year === "all" ? todayMeta.calendarYear : year}-${monthNumber}`;
        const button = document.createElement("button");
        button.type = "button"; button.className = `period-choice${monthNumber === month.slice(5) ? " active" : ""}`;
        button.textContent = monthShort.format(parseDate(`${key}-01`)).replace(".", "");
        button.disabled = !monthsWithData.has(monthNumber); button.setAttribute("aria-pressed", String(monthNumber === month.slice(5)));
        button.onclick = () => { month = key; clearPrimary(); render(); };
        return button;
      }));
    }
    const weekdayChoices = byId("weekday-choices");
    if (weekdayChoices) {
      weekdayChoices.hidden = mode !== "weeks" || weekView !== "weekday";
      weekdayChoices.replaceChildren(...weekdayNames.map((name, index) => {
        const value = index + 1;
        const button = document.createElement("button");
        button.type = "button"; button.className = `period-choice${value === weekday ? " active" : ""}`;
        button.textContent = name.slice(0, 3); button.setAttribute("aria-label", name);
        button.setAttribute("aria-pressed", String(value === weekday));
        button.onclick = () => { weekday = value; clearPrimary(); render(); };
        return button;
      }));
    }
    const eventTypeChoices = byId("event-type-choices");
    if (eventTypeChoices) {
      eventTypeChoices.hidden = mode !== "events";
      const labels = {
        public_holiday: "Helligdage", day_off: "Fridage", observance: "Mærkedage",
        school_holiday: "Skoleferier", football_screening: "Fodbold",
        cultural_event: "Kultur", business_event: "Lokale events"
      };
      const types = [...new Set(eventRows.flatMap(event => event.types))];
      eventTypeChoices.replaceChildren(...[null, ...types].map(value => {
        const button = document.createElement("button");
        button.type = "button";
        button.className = `period-choice${value === selectedEventType ? " active" : ""}`;
        button.textContent = value === null ? "Alle" : (labels[value] || value.replaceAll("_", " "));
        button.setAttribute("aria-pressed", String(value === selectedEventType));
        button.onclick = () => {
          selectedEventType = value;
          if (value !== null && !eventRows.some(event => event.date.startsWith(`${year}-`) && event.types.includes(value))) {
            year = eventRows.filter(event => event.types.includes(value)).at(-1)?.date.slice(0, 4) || year;
          }
          clearPrimary();
          render();
        };
        return button;
      }));
    }
  }

  function primaryRows(values) {
    if (mode === "events") {
      const availableDates = new Set(metas.map(meta => meta.date));
      return eventRows
        .filter(event => event.date.startsWith(`${year}-`) && availableDates.has(event.date))
        .filter(event => selectedEventType === null || event.types.includes(selectedEventType))
        .map(event => ({
          key: event.date,
          label: event.date.slice(8) + "/" + event.date.slice(5, 7),
          longLabel: `${event.names}, ${fullDate.format(parseDate(event.date))}`,
          selectable: true,
          ...(values.get(event.date) || {revenue: 0, units: 0})
        }));
    }
    if (mode === "daily") {
      const monthNumber = Number(month.slice(5));
      const days = new Date(year === "all" ? 2024 : Number(year), monthNumber, 0).getDate();
      const available = new Set(metas.filter(inBase).map(meta => year === "all" ? meta.date.slice(8) : meta.date));
      return Array.from({length: days}, (_, index) => {
        const day = String(index + 1).padStart(2, "0");
        const key = year === "all" ? day : `${month}-${day}`;
        const value = values.get(key) || {revenue: 0, units: 0};
        const longLabel = year === "all" ? `${index + 1}. ${monthOnly.format(parseDate(`2024-${month.slice(5)}-01`))} på tværs af alle år` : fullDate.format(parseDate(key));
        return {key, label: String(index + 1), longLabel, selectable: available.has(key), ...value};
      });
    }
    if (mode === "months") {
      const available = new Set(metas.filter(inBase).map(meta => year === "all" ? meta.month.slice(5) : meta.month));
      return Array.from({length: 12}, (_, index) => {
        const monthNumber = String(index + 1).padStart(2, "0");
        const key = year === "all" ? monthNumber : `${year}-${monthNumber}`;
        const value = values.get(key) || {revenue: 0, units: 0};
        const date = parseDate(`2024-${monthNumber}-01`);
        const longLabel = year === "all" ? `${monthOnly.format(date)} på tværs af alle år` : monthLabel(key);
        return {key, label: monthShort.format(date).replace(".", ""), longLabel, selectable: available.has(key), ...value};
      });
    }
    if (mode === "years") {
      const years = [...new Set(metas.map(meta => meta.calendarYear))];
      return years.map(key => ({
        key, label: key, longLabel: `Året ${key}`, selectable: true,
        ...(values.get(key) || {revenue: 0, units: 0})
      }));
    }
    if (mode === "weekdays") {
      const available = new Set(metas.filter(inBase).map(meta => meta.weekday));
      return weekdayNames.map((label, index) => {
        const key = String(index + 1);
        return {
          key, label: label.slice(0, 3), longLabel: year === "all" ? `${weekdayPlural[index]} på tværs af alle år` : `${weekdayPlural[index]} i ${year}`,
          selectable: available.has(index + 1),
          ...(values.get(key) || {revenue: 0, units: 0})
        };
      });
    }
    const available = new Map(metas.filter(inBase).map(meta => [meta.week, meta.date]));
    return Array.from({length: 53}, (_, index) => {
      const week = index + 1;
      const key = weekView === "week" ? String(week) : available.get(week) || `week-${week}`;
      const value = available.has(week) ? values.get(key) || {revenue: 0, units: 0} : {revenue: 0, units: 0};
      const longLabel = !available.has(week) ? `Uge ${week}`
        : weekView === "week" ? year === "all" ? `ISO-uge ${week} på tværs af alle år` : `ISO-uge ${week} i ${year}` : `Uge ${week}, ${fullDate.format(parseDate(key))}`;
      return {key, label: String(week), longLabel, selectable: available.has(week), ...value};
    });
  }

  function topRows(map, type, limit) {
    const rows = [...map].map(([key, value]) => ({
      key,
      label: type === "product" ? (entities.find(entity => entity.key === key)?.name || key) : key,
      ...value
    })).sort((a, b) => b.revenue - a.revenue);
    const selected = type === "product" ? selectedProduct : selectedGroup;
    const top = rows.slice(0, limit);
    if (selected && !top.some(row => row.key === selected)) {
      const active = rows.find(row => row.key === selected);
      if (active) top.splice(Math.max(0, top.length - 1), 1, active);
    }
    return top;
  }

  function renderHeader(aggregated) {
    const baseRows = primaryRows(aggregated.primary);
    const total = baseRows.reduce((sum, row) => sum + row.revenue, 0);
    const activeDays = metas.filter(inBase).length;
    const primaryTitle = byId("primary-title");
    const primaryDescription = byId("primary-description");
    if (mode === "daily") {
      const selectedMonth = monthOnly.format(parseDate(`2024-${month.slice(5)}-01`));
      byId("report-title").textContent = year === "all" ? `${selectedMonth} på tværs af alle år` : monthLabel(month);
      byId("coverage").textContent = year !== "all" && month === raw.latestDate.slice(0, 7) ? `Data til og med ${fullDate.format(parseDate(raw.latestDate))}` : `${activeDays} salgsdage`;
      primaryTitle.textContent = "Daglig omsætning";
      if (primaryDescription) primaryDescription.textContent = "Alle dage i den valgte måned. Vælg en søjle for at filtrere resten af rapporten.";
    } else if (mode === "months") {
      byId("report-title").textContent = year === "all" ? "Måneder på tværs af alle år" : `Måneder i ${year}`;
      byId("coverage").textContent = `${new Set(metas.filter(inBase).map(meta => meta.month.slice(5))).size} måneder med data`;
      primaryTitle.textContent = "Omsætning pr. måned";
      if (primaryDescription) primaryDescription.textContent = "Alle årets måneder. Vælg en søjle for at filtrere resten af rapporten.";
    } else if (mode === "years") {
      byId("report-title").textContent = "Omsætning pr. år";
      byId("coverage").textContent = `${new Set(metas.map(meta => meta.calendarYear)).size} år med data`;
      primaryTitle.textContent = "Omsætning pr. år";
      if (primaryDescription) primaryDescription.textContent = "Alle år med salgsdata. Vælg en søjle for at filtrere resten af rapporten.";
    } else if (mode === "weekdays") {
      byId("report-title").textContent = year === "all" ? "Ugedage på tværs af alle år" : `Ugedage i ${year}`;
      byId("coverage").textContent = `${activeDays} salgsdage med data`;
      primaryTitle.textContent = "Omsætning pr. ugedag";
      if (primaryDescription) primaryDescription.textContent = "Alle ugens syv dage. Vælg en søjle for at filtrere resten af rapporten.";
    } else if (mode === "events") {
      byId("report-title").textContent = `Events og ferier i ${year}`;
      byId("coverage").textContent = `${activeDays} eventdage med salgsdata`;
    } else {
      byId("report-title").textContent = weekView === "week"
        ? year === "all" ? "Uger på tværs af alle år" : `Uger i ${year}`
        : year === "all" ? `${weekdayNames[weekday - 1]}e på tværs af alle år` : `${weekdayNames[weekday - 1]}e i ${year}`;
      byId("coverage").textContent = weekView === "week"
        ? `${new Set(metas.filter(inBase).map(meta => meta.week)).size} uger med data`
        : `${activeDays} ${weekdayPlural[weekday - 1]} med data`;
      primaryTitle.textContent = weekView === "week" ? "Omsætning pr. uge" : "Omsætning på ugedagen gennem årets uger";
      if (primaryDescription) primaryDescription.textContent = weekView === "week"
        ? "Hver søjle samler alle salgsdage i én ISO-uge. Vælg eller fravælg en uge."
        : "Hver søjle er den valgte ugedag i én ISO-uge. Vælg eller fravælg en uge.";
      const groupDescription = byId("week-group-description");
      if (groupDescription) groupDescription.textContent = weekView === "week"
        ? "De produktgrupper der fylder mest i den valgte uge."
        : "De produktgrupper der fylder mest på den valgte ugedag.";
      const productDescription = byId("week-product-description");
      if (productDescription) productDescription.textContent = weekView === "week"
        ? "De produkter der fylder mest i den valgte uge."
        : "De produkter der fylder mest på den valgte ugedag.";
    }
    byId("period-total").innerHTML = `<strong>${currency.format(total)}</strong><span>i grafen efter aktive filtre</span>`;
  }

  function renderSummary(summary) {
    let period = mode === "weeks" ? (primary
      ? weekView === "week" ? year === "all" ? `ISO-uge ${primary} på tværs af alle år` : `ISO-uge ${primary} i ${year}` : fullDate.format(parseDate(primary))
      : weekView === "week" ? year === "all" ? "Alle uger på tværs af alle år" : `Alle uger i ${year}` : `Alle ${weekdayPlural[weekday - 1]} i ${year}`)
      : mode === "months" ? (primary
        ? year === "all" ? `${monthOnly.format(parseDate(`2024-${primary}-01`))} på tværs af alle år` : monthLabel(primary)
        : year === "all" ? "Alle måneder på tværs af alle år" : `Hele ${year}`)
      : mode === "years" ? (primary ? `Året ${primary}` : "Alle år")
      : mode === "weekdays" ? (primary
        ? year === "all" ? `${weekdayPlural[Number(primary) - 1]} på tværs af alle år` : `${weekdayPlural[Number(primary) - 1]} i ${year}`
        : year === "all" ? "Alle ugedage på tværs af alle år" : `Alle ugedage i ${year}`)
      : mode === "daily" ? (primary
        ? year === "all" ? `${Number(primary)}. ${monthOnly.format(parseDate(`2024-${month.slice(5)}-01`))} på tværs af alle år` : fullDate.format(parseDate(primary))
        : year === "all" ? `${monthOnly.format(parseDate(`2024-${month.slice(5)}-01`))} på tværs af alle år` : monthLabel(month))
      : primary ? (mode === "events" ? `${eventByDate.get(primary)?.names || "Event"} · ${fullDate.format(parseDate(primary))}` : fullDate.format(parseDate(primary)))
      : mode === "events" ? `Alle events i ${year}` : `Alle ${weekdayPlural[weekday - 1]} i ${year}`;
    const filters = [selectedGroup, selectedProduct && entities.find(entity => entity.key === selectedProduct)?.name,
      selectedTime && (selectedTime.type === "hour" ? `kl. ${String(selectedTime.value).padStart(2, "0")}` : dayparts.find(part => part.key === selectedTime.value)?.label)
    ].filter(Boolean);
    byId("selected-summary").innerHTML = `
      <div><span>Valgt periode</span><strong>${period}</strong></div>
      <div><span>Nettoomsætning</span><strong>${currency.format(summary.revenue)}</strong></div>
      <div><span>Enheder</span><strong>${number.format(summary.units)}</strong></div>
      <div><span>Gns. købsværdi</span><strong>${summary.units ? purchaseValue.format(summary.revenue / summary.units) : "—"}</strong></div>
      <div><span>Aktive detailfiltre</span><strong>${filters.length ? filters.join(" · ") : "Ingen"}</strong></div>`;
  }

  function renderWeather() {
    const summary = aggregateWeather();
    const coverage = byId("weather-coverage");
    const container = byId("weather-summary");
    const metricsContainer = byId("weather-metrics-chart");
    if (!coverage || !container || !metricsContainer) return;
    coverage.textContent = summary.hours ? `${summary.dates} dage · ${summary.hours} vejrtimer` : "Ingen vejrdata i valget";
    if (!summary.hours) {
      container.innerHTML = `<p class="weather-empty">Der er ingen historiske vejrmålinger for den valgte periode.</p>`;
    } else {
      const type = summary.thunder ? "Torden" : (weatherTypeLabels[summary.weatherType] || summary.weatherType || "Ukendt");
      const metrics = [
        ["Vejrtype", type, "mest udbredte forhold"],
        ["Temperatur", `${decimal.format(summary.temperature)} °C`, "gennemsnit"],
        ["Nedbør", `${decimal.format(summary.precipitation)} mm`, "samlet i valget"],
        ["Solskin", `${decimal.format(summary.sunshineHours)} timer`, "kl. 08–22"],
        ["Vind", `${decimal.format(summary.windSpeed)} km/t`, `vindstød op til ${decimal.format(summary.windGust)} km/t`],
        ["Skydække", `${number.format(summary.cloudCover)} %`, "gennemsnit"]
      ];
      container.replaceChildren(...metrics.map(([label, value, context]) => {
        const element = document.createElement("div");
        element.className = "weather-stat";
        element.innerHTML = `<span>${label}</span><strong>${value}</strong><small>${context}</small>`;
        return element;
      }));
    }

    const rows = selectedWeatherDates().map(date => {
      const hours = weatherByDate.get(date) || [];
      return {
        date,
        hours: hours.length,
        sunshineHours: hours.reduce((sum, row) => sum + (row.sunshineSeconds || 0), 0) / 3600,
        precipitation: hours.reduce((sum, row) => sum + (row.precipitation || 0), 0)
      };
    }).filter(row => row.hours);

    if (!rows.length) {
      metricsContainer.innerHTML = `<p class="weather-empty">Ingen dagsmålinger at vise.</p>`;
      return;
    }

    const width = widthOf(metricsContainer);
    const height = width < 520 ? 300 : 340;
    const margin = {top: 54, right: width < 520 ? 48 : 66, bottom: 48, left: width < 520 ? 48 : 66};
    const innerWidth = width - margin.left - margin.right;
    const innerHeight = height - margin.top - margin.bottom;
    const step = innerWidth / rows.length;
    const pairWidth = Math.min(step * 0.74, 36);
    const gap = Math.max(1.5, Math.min(4, pairWidth * 0.12));
    const barWidth = Math.max(2, (pairWidth - gap) / 2);
    const sunMaximum = 15;
    const rainMaximum = 40;
    const sunY = value => margin.top + innerHeight * (1 - Math.min(value, sunMaximum) / sunMaximum);
    const rainY = value => margin.top + innerHeight * (1 - Math.min(value, rainMaximum) / rainMaximum);
    const colors = palette();
    const svg = svgElement("svg", {
      viewBox: `0 0 ${width} ${height}`,
      role: "img",
      "aria-label": `Dagsvejr for ${rows.length} dage kl. 08–22. Guld viser solskinstimer på en fast skala fra 0 til 15 timer, og blå viser regn på en fast skala fra 0 til 40 millimeter.`
    });
    const title = svgElement("title");
    title.textContent = "Solskinstimer og regn pr. dag";
    svg.append(title);

    const legendY = 17;
    svg.append(svgElement("rect", {x: margin.left, y: legendY - 9, width: 13, height: 10, rx: 2, fill: colors.weatherSun}));
    appendText(svg, "Solskinstimer", margin.left + 19, legendY, {fill: colors.foreground, class: "axis-label"});
    const rainLegendX = margin.left + (width < 520 ? 108 : 132);
    svg.append(svgElement("rect", {x: rainLegendX, y: legendY - 9, width: 13, height: 10, rx: 2, fill: colors.weatherRain}));
    appendText(svg, "Regn", rainLegendX + 19, legendY, {fill: colors.foreground, class: "axis-label"});

    for (let tick = 0; tick <= 4; tick += 1) {
      const y = margin.top + innerHeight * (1 - tick / 4);
      svg.append(svgElement("line", {x1: margin.left, x2: width - margin.right, y1: y, y2: y, stroke: colors.grid, "stroke-width": 1}));
      appendText(svg, decimal.format(sunMaximum * tick / 4), margin.left - 7, y + 4, {"text-anchor": "end", fill: colors.muted, class: "axis-label"});
      appendText(svg, decimal.format(rainMaximum * tick / 4), width - margin.right + 7, y + 4, {"text-anchor": "start", fill: colors.muted, class: "axis-label"});
    }
    appendText(svg, "Soltimer", margin.left, margin.top - 13, {fill: colors.muted, class: "axis-label"});
    appendText(svg, "Regn (mm)", width - margin.right, margin.top - 13, {"text-anchor": "end", fill: colors.muted, class: "axis-label"});

    const labelEvery = width < 520 ? Math.max(1, Math.ceil(rows.length / 5)) : Math.max(1, Math.ceil(rows.length / 12));
    rows.forEach((row, index) => {
      const center = margin.left + step * (index + 0.5);
      const sunX = center - gap / 2 - barWidth;
      const rainX = center + gap / 2;
      const sunTop = sunY(row.sunshineHours);
      const rainTop = rainY(row.precipitation);
      const sunBar = svgElement("rect", {x: sunX, y: sunTop, width: barWidth, height: Math.max(1, margin.top + innerHeight - sunTop), rx: 2, fill: colors.weatherSun, class: "weather-sun-bar"});
      const sunTitle = svgElement("title");
      sunTitle.textContent = `${fullDate.format(parseDate(row.date))}: ${decimal.format(row.sunshineHours)} soltimer`;
      sunBar.append(sunTitle);
      svg.append(sunBar);
      if (row.sunshineHours > sunMaximum) svg.append(svgElement("line", {x1: sunX, x2: sunX + barWidth, y1: margin.top, y2: margin.top, stroke: colors.foreground, "stroke-width": 2, class: "weather-overflow-marker"}));
      const rainBar = svgElement("rect", {x: rainX, y: rainTop, width: barWidth, height: Math.max(1, margin.top + innerHeight - rainTop), rx: 2, fill: colors.weatherRain, class: "weather-rain-bar"});
      const rainTitle = svgElement("title");
      rainTitle.textContent = `${fullDate.format(parseDate(row.date))}: ${decimal.format(row.precipitation)} mm regn`;
      rainBar.append(rainTitle);
      svg.append(rainBar);
      if (row.precipitation > rainMaximum) svg.append(svgElement("line", {x1: rainX, x2: rainX + barWidth, y1: margin.top, y2: margin.top, stroke: colors.foreground, "stroke-width": 2, class: "weather-overflow-marker"}));
      if (index % labelEvery === 0 || index === rows.length - 1) {
        appendText(svg, `${row.date.slice(8, 10)}/${row.date.slice(5, 7)}`, center, height - 17, {"text-anchor": "middle", fill: colors.muted, class: "axis-label"});
      }
    });

    metricsContainer.replaceChildren(svg);
  }

  function render() {
    renderControls();
    const aggregated = aggregate();
    const comparisons = comparisonAggregates();
    const comparisonLegend = byId("sales-comparison-legend");
    if (comparisonLegend) comparisonLegend.hidden = !comparisons;
    const reference = aggregateReference();
    renderHeader(aggregated);
    const mainRows = withComparisons(primaryRows(aggregated.primary), comparisons, "primary", true);
    const referenceRows = primaryRows(reference.primary);
    const stableMaximum = Math.max(...referenceRows.map(row => Math.max(0, row.revenue)), 1);
    const currentMaximum = Math.max(...mainRows.map(row => Math.max(0, row.revenue)), 0);
    verticalChart(byId("primary-chart"), mainRows, {
      selected: primary,
      maximum: stableMaximum,
      aria: mode === "daily" ? "Daglig omsætning" : mode === "months" ? "Omsætning pr. måned" : mode === "years" ? "Omsætning pr. år" : mode === "weekdays" ? "Omsætning pr. ugedag" : mode === "events" ? "Omsætning på eventdage" : "Omsætning pr. ISO-uge",
      axis: mode === "daily" ? "Dag i måneden" : mode === "months" ? "Måned" : mode === "years" ? "År" : mode === "weekdays" ? "Ugedag" : mode === "events" ? "Eventdato" : "ISO-uge",
      labelEvery: width => mode === "weeks" ? (width < 520 ? 5 : 2) : mode === "daily" ? (width < 520 ? 5 : 2) : mode === "events" ? (width < 520 ? 2 : 1) : (width < 520 ? 2 : 1),
      onSelect: value => { primary = value; render(); }
    });
    const focus = byId("primary-focus");
    const focusChart = byId("primary-focus-chart");
    if (focus && focusChart) {
      const positiveRows = mainRows.filter(row => row.revenue > 0);
      const showFocus = positiveRows.length >= 2 && currentMaximum > 0 && currentMaximum < stableMaximum * 0.35;
      focus.hidden = !showFocus;
      if (showFocus) {
        verticalChart(focusChart, mainRows, {
          selected: primary,
          aria: "Forstørret sammenligning af de aktuelle værdier",
          axis: mode === "daily" ? "Dag i måneden" : mode === "months" ? "Måned" : mode === "years" ? "År" : mode === "weekdays" ? "Ugedag" : mode === "events" ? "Eventdato" : "ISO-uge",
          labelEvery: width => mode === "weeks" ? (width < 520 ? 5 : 2) : mode === "daily" ? (width < 520 ? 5 : 2) : mode === "events" ? (width < 520 ? 2 : 1) : (width < 520 ? 2 : 1),
          onSelect: value => { primary = value; render(); }
        });
      } else {
        focusChart.replaceChildren();
      }
    }
    renderSummary(aggregated.summary);
    horizontalChart(byId("group-chart"), withComparisons(topRows(aggregated.groups, "group", 8), comparisons, "groups"), {
      selected: selectedGroup, aria: "Produktgrupper efter omsætning",
      onSelect: value => { selectedGroup = value; render(); }
    });
    horizontalChart(byId("product-chart"), withComparisons(topRows(aggregated.products, "product", 10), comparisons, "products"), {
      selected: selectedProduct, aria: "Særlige produkter efter omsætning",
      onSelect: value => { selectedProduct = value; render(); }
    });
    const hourRows = Array.from({length: 24}, (_, hour) => ({
      key: hour, label: String(hour).padStart(2, "0"), selectable: (aggregated.hours.get(hour)?.revenue || 0) !== 0,
      ...(aggregated.hours.get(hour) || {revenue: 0, units: 0})
    }));
    verticalChart(byId("hour-chart"), withComparisons(hourRows, comparisons, "hours"), {
      selected: selectedTime?.type === "hour" ? selectedTime.value : null,
      aria: "Omsætning pr. klokkeslæt", axis: "Klokkeslæt", labelEvery: width => width < 520 ? 3 : 2,
      onSelect: value => { selectedTime = value === null ? null : {type: "hour", value}; render(); }
    });
    const partRows = dayparts.map(part => ({
      key: part.key, label: part.label, subLabel: part.range,
      longLabel: `${part.label}, ${part.range}`,
      selectable: (aggregated.parts.get(part.key)?.revenue || 0) !== 0,
      ...(aggregated.parts.get(part.key) || {revenue: 0, units: 0})
    }));
    verticalChart(byId("daypart-chart"), withComparisons(partRows, comparisons, "parts"), {
      selected: selectedTime?.type === "part" ? selectedTime.value : null,
      aria: "Omsætning fordelt på dagens dele", axis: "Del af dagen", labelEvery: () => 1,
      onSelect: value => { selectedTime = value === null ? null : {type: "part", value}; render(); }
    });
    renderWeather();
  }

  const observer = new ResizeObserver(entries => {
    cancelAnimationFrame(resizeFrame);
    resizeFrame = requestAnimationFrame(render);
  });
  observer.observe(document.querySelector("#observablehq-main"));
  render();
  return {render};
}
