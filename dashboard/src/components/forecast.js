const locale = "da-DK";
const currency = new Intl.NumberFormat(locale, {style: "currency", currency: "DKK", maximumFractionDigits: 0});
const integer = new Intl.NumberFormat(locale, {maximumFractionDigits: 0});
const decimal = new Intl.NumberFormat(locale, {minimumFractionDigits: 1, maximumFractionDigits: 1});
const percent = new Intl.NumberFormat(locale, {style: "percent", minimumFractionDigits: 1, maximumFractionDigits: 1});
const shortDay = new Intl.DateTimeFormat(locale, {weekday: "short"});
const dayMonth = new Intl.DateTimeFormat(locale, {day: "numeric", month: "short"});
const fullDate = new Intl.DateTimeFormat(locale, {weekday: "long", day: "numeric", month: "long", year: "numeric"});
const dateTime = new Intl.DateTimeFormat(locale, {day: "numeric", month: "short", hour: "2-digit", minute: "2-digit", timeZone: "Europe/Copenhagen"});
const parseDate = value => new Date(`${value}T12:00:00`);
const weekdays = ["Mandag", "Tirsdag", "Onsdag", "Torsdag", "Fredag", "Lørdag", "Søndag"];
const byId = id => document.getElementById(id);
const staffingShifts = [
  {key: "08-12", label: "08–12", hours: 4},
  {key: "08-16", label: "08–16", hours: 8},
  {key: "12-16", label: "12–16", hours: 4},
  {key: "12-20", label: "12–20", hours: 8},
  {key: "16-22", label: "16–22", hours: 6}
];
const fallbackDaypartShares = {morning: 0.10, lunch: 0.28, afternoon: 0.48, evening: 0.14};
const defaultStaffingRules = {
  morning: {duration_hours: 2, minimum_average_headcount: 2},
  lunch: {duration_hours: 2.5, minimum_average_headcount: 3},
  afternoon: {duration_hours: 4.5, minimum_average_headcount: 2},
  evening: {duration_hours: 4, minimum_average_headcount: 2}
};
const escapeHtml = value => String(value).replace(/[&<>"']/g, character => ({
  "&": "&amp;", "<": "&lt;", ">": "&gt;", "\"": "&quot;", "'": "&#39;"
})[character]);

function mean(values) {
  return values.length ? values.reduce((total, value) => total + value, 0) / values.length : 0;
}

export function optimizeStaffingPlan(day, daypartRows = [], staffing = {}) {
  const target = staffing.target || 800;
  const forecastHours = (day.xgb || 0) / target;
  const plandayHours = staffing.planday_hours?.[day.date] ?? 0;
  const rules = {...defaultStaffingRules, ...(staffing.rules || {})};
  const actualRows = daypartRows.filter(row => row.date === day.date);
  const usedFallback = actualRows.length < 4;
  const revenue = Object.fromEntries(Object.keys(rules).map(part => {
    const row = actualRows.find(value => value.daypart === part);
    return [part, row?.predicted_net_sales ?? day.xgb * fallbackDaypartShares[part]];
  }));
  const needed = Object.fromEntries(Object.entries(rules).map(([part, rule]) => [part, Math.ceil(Math.max(
    rule.minimum_average_headcount || 0,
    revenue[part] / (target * rule.duration_hours)
  ))]));
  const blocks = [
    {key: "08-12", label: "08–12", hours: 4, required: Math.max(1, needed.morning, needed.lunch)},
    {key: "12-16", label: "12–16", hours: 4, required: Math.max(needed.lunch, needed.afternoon)},
    {key: "16-20", label: "16–20", hours: 4, required: Math.max(needed.afternoon, needed.evening)},
    {key: "20-22", label: "20–22", hours: 2, required: needed.evening}
  ];
  const theoreticalHours = 1 + Object.entries(rules).reduce((sum, [part, rule]) => sum + Math.max(
    rule.duration_hours * (rule.minimum_average_headcount || 0),
    revenue[part] / target
  ), 0);
  const maximum = Math.max(...blocks.map(block => block.required), 1) + 2;
  let best = null;
  for (let b = 0; b <= maximum; b += 1) {
    for (let d = 0; d <= maximum; d += 1) {
      for (let e = blocks[3].required; e <= maximum; e += 1) {
        if (d + e < blocks[2].required) continue;
        const a = Math.max(0, blocks[0].required - b);
        const c = Math.max(0, blocks[1].required - b - d);
        const counts = [a, b, c, d, e];
        const coverage = [a + b, b + c + d, d + e, e];
        const totalHours = counts.reduce((sum, count, index) => sum + count * staffingShifts[index].hours, 0);
        const totalShifts = counts.reduce((sum, count) => sum + count, 0);
        const score = totalHours * 1000 + totalShifts;
        if (!best || score < best.score) best = {score, counts, coverage, totalHours};
      }
    }
  }
  return {
    date: day.date, target, usedFallback, revenue, needed,
    shifts: staffingShifts.map((shift, index) => ({...shift, count: best.counts[index]})),
    blocks: blocks.map((block, index) => ({...block, planned: best.coverage[index]})),
    totalHours: best.totalHours,
    requiredHours: forecastHours,
    operationalHours: theoreticalHours,
    plandayHours,
    plandayDifference: plandayHours - forecastHours,
    excessHours: best.totalHours - theoreticalHours
  };
}

function signedHours(value) {
  return `${value >= 0 ? "+" : "−"}${decimal.format(Math.abs(value))} t`;
}

function differenceClass(value) {
  return value < -0.05 ? "under" : value > 0.05 ? "over" : "balanced";
}

function shiftSummary(plan) {
  return plan.shifts.filter(shift => shift.count).map(shift => `${shift.count}× ${shift.label}`).join(" · ") || "Ingen vagter";
}

function weekNumber(value) {
  const date = new Date(`${value}T00:00:00Z`);
  const weekday = date.getUTCDay() || 7;
  date.setUTCDate(date.getUTCDate() + 4 - weekday);
  const start = new Date(Date.UTC(date.getUTCFullYear(), 0, 1));
  return Math.ceil((((date - start) / 86400000) + 1) / 7);
}

function staffingWeeks(plans) {
  const byDate = new Map(plans.map(plan => [plan.date, plan]));
  const first = new Date(`${plans[0].date}T00:00:00Z`);
  first.setUTCDate(first.getUTCDate() - ((first.getUTCDay() + 6) % 7));
  const last = new Date(`${plans.at(-1).date}T00:00:00Z`);
  const weeks = [];
  for (const monday = new Date(first); monday <= last; monday.setUTCDate(monday.getUTCDate() + 7)) {
    const dates = Array.from({length: 7}, (_, index) => {
      const date = new Date(monday);
      date.setUTCDate(date.getUTCDate() + index);
      const key = date.toISOString().slice(0, 10);
      return {date: key, plan: byDate.get(key) || null};
    });
    weeks.push({week: weekNumber(dates[0].date), dates});
  }
  return weeks;
}

function renderStaffingPlan(data, days, selectedDate, onSelect) {
  const plans = days.map(day => optimizeStaffingPlan(day, data.dayparts || [], data.staffing || {}));
  const plan = plans.find(value => value.date === selectedDate) || plans[0];
  const shiftCards = plan.shifts.map(shift => `<article class="forecast-shift${shift.count ? " active" : ""}">
    <span>${shift.label}</span><strong>${shift.count}</strong><small>${shift.count === 1 ? "medarbejder" : "medarbejdere"} · ${shift.count * shift.hours} timer</small>
  </article>`).join("");
  const coverageRows = plan.blocks.map(block => `<tr>
    <th>${block.label}</th><td>${block.required}</td><td>${block.planned}</td><td class="${block.planned === block.required ? "staffing-positive" : ""}">${block.planned - block.required >= 0 ? "+" : ""}${block.planned - block.required}</td>
  </tr>`).join("");
  const weekGrids = staffingWeeks(plans).map(week => {
    const available = week.dates.filter(value => value.plan);
    const range = `${dayMonth.format(parseDate(available[0].date))}–${dayMonth.format(parseDate(available.at(-1).date))}`;
    const headers = weekdays.map(label => `<span class="forecast-roster-weekday">${label.slice(0, 3)}</span>`).join("");
    const cells = week.dates.map(value => {
      if (!value.plan) return `<span class="forecast-roster-day empty" aria-hidden="true"></span>`;
      const date = parseDate(value.date);
      const shifts = value.plan.shifts.filter(shift => shift.count).map((shift, index) => `
        <span class="forecast-roster-shift shift-${shift.key.replaceAll("-", "")}"><b>${shift.count}×</b> ${shift.label}</span>`).join("");
      return `<button type="button" class="forecast-roster-day${value.date === plan.date ? " active" : ""}" data-date="${value.date}" aria-pressed="${value.date === plan.date}" aria-label="${fullDate.format(date)}. Forecastet behov ${decimal.format(value.plan.requiredHours)} timer. Planlagt i Planday ${decimal.format(value.plan.plandayHours)} timer. Difference ${signedHours(value.plan.plandayDifference)}. Forslag: ${escapeHtml(shiftSummary(value.plan))}.">
        <span class="forecast-roster-day-heading"><span><b>${shortDay.format(date)}</b> ${date.getDate()}</span></span>
        <span class="forecast-roster-metrics">
          <span><span>Behov</span><strong>${decimal.format(value.plan.requiredHours)} t</strong></span>
          <span><span>Planday</span><strong>${decimal.format(value.plan.plandayHours)} t</strong></span>
          <span class="${differenceClass(value.plan.plandayDifference)}"><span>Difference</span><strong>${signedHours(value.plan.plandayDifference)}</strong></span>
        </span>
        <span class="forecast-roster-shifts">${shifts}</span>
      </button>`;
    }).join("");
    return `<section class="forecast-roster-week"><div class="forecast-roster-week-heading"><h4>Uge ${week.week}</h4><span>${range}</span></div><div class="forecast-week-grid">${headers}${cells}</div></section>`;
  }).join("");
  const legend = staffingShifts.map(shift => `<span><i class="shift-${shift.key.replaceAll("-", "")}"></i>${shift.label}</span>`).join("");
  byId("forecast-staffing-plan").innerHTML = `
    <div class="forecast-staffing-heading"><div><span>Valgt dag</span><strong>${fullDate.format(parseDate(plan.date))}</strong></div><div><span>Forecastet behov</span><strong>${decimal.format(plan.requiredHours)} timer</strong><small>${currency.format(plan.target)} pr. medarbejdertime</small></div><div><span>Planlagt i Planday</span><strong>${decimal.format(plan.plandayHours)} timer</strong></div><div class="forecast-staffing-difference ${differenceClass(plan.plandayDifference)}"><span>Difference</span><strong>${signedHours(plan.plandayDifference)}</strong><small>Planday − behov</small></div></div>
    <div class="forecast-shift-grid">${shiftCards}</div>
    <div class="forecast-roster-heading"><h4>Ugeplan</h4><div class="forecast-roster-legend" aria-label="Vagttyper">${legend}</div></div>
    <div class="forecast-roster-weeks">${weekGrids}</div>
    <div class="forecast-coverage-detail"><h4>Dækning på den valgte dag</h4><div class="staffing-table-wrap"><table class="staffing-pattern-table forecast-coverage-table"><thead><tr><th>Tidsrum</th><th>Behov</th><th>Planlagt</th><th>Buffer</th></tr></thead><tbody>${coverageRows}</tbody></table></div></div>
    <p class="forecast-staffing-note">Forecastet behov = forventet dagsomsætning ÷ ${currency.format(plan.target)} pr. medarbejdertime. Difference = timer planlagt i Planday − forecastet behov; plus betyder flere planlagte timer, og minus betyder færre. Vagtforslaget bruger desuden dagpartsfordelingen og minimumsbemandingen. ${plan.usedFallback ? "Denne dag bruger en midlertidig standardfordeling, fordi dagpartsforecastet mangler. " : ""}Forslaget tager endnu ikke højde for medarbejdernes tilgængelighed, kompetencer, pauser eller individuelle arbejdstidsregler.</p>`;
  byId("forecast-staffing-plan").querySelectorAll(".forecast-roster-day[data-date]").forEach(button => {
    button.onclick = () => onSelect(button.dataset.date);
  });
}

function eventLabels(day) {
  return [day.calendar_events, day.business_events].filter(Boolean);
}

function weatherLabel(day) {
  const pieces = [];
  if (day.temperature_max !== null) pieces.push(`${integer.format(day.temperature_max)}°`);
  if (day.precipitation_sum !== null && day.precipitation_sum > 0) pieces.push(`${integer.format(day.precipitation_sum)} mm`);
  if (day.sunshine_hours !== null) pieces.push(`${integer.format(day.sunshine_hours)} t sol`);
  return pieces.join(" · ") || "Vejr afventer";
}

function modelValues(day) {
  return [day.xgb, day.summer_xgb, day.tft].filter(value => value !== null && value !== undefined);
}

function spreadLabel(day) {
  const values = modelValues(day);
  const absolute = Math.max(...values) - Math.min(...values);
  const midpoint = mean(values);
  return `${currency.format(absolute)} · ${percent.format(midpoint ? absolute / midpoint : 0)}`;
}

function renderXgbExplanation(title, explanation) {
  if (!explanation?.available) {
    return `<article class="forecast-explanation xgb"><h4>${escapeHtml(title)} · TreeSHAP</h4><p>Forklaring afventer næste forecastkørsel.</p></article>`;
  }
  const contributions = (explanation.contributions || []).slice(0, 6).map(item => `
    <li><span>${escapeHtml(item.feature)}</span><strong class="${item.direction}">${item.contribution >= 0 ? "+" : ""}${currency.format(item.contribution)}</strong></li>`).join("");
  return `<article class="forecast-explanation xgb">
    <h4>${escapeHtml(title)} · TreeSHAP</h4>
    <p>${escapeHtml(explanation.summary)}</p>
    <ul>${contributions}</ul>
    <small>Basisniveau ${currency.format(explanation.baseline)}. Bidragene viser, hvor meget hver feature flytter dagens prognose.</small>
  </article>`;
}

function renderTftExplanation(explanation) {
  if (!explanation?.available) {
    return `<article class="forecast-explanation tft"><h4>TFT-alternativ · Variable selection</h4><p>Forklaring afventer næste forecastkørsel.</p></article>`;
  }
  const variables = (explanation.variable_selection || []).slice(0, 6).map(item => `
    <li><span>${escapeHtml(item.label)}</span><strong>${percent.format(item.weight)}</strong></li>`).join("");
  const attention = (explanation.attention || []).slice(0, 3).map(item =>
    `${dayMonth.format(parseDate(item.date))} (${percent.format(item.weight)})`
  ).join(" · ");
  return `<article class="forecast-explanation tft">
    <h4>TFT-alternativ · Variable selection og attention</h4>
    <p>${escapeHtml(explanation.summary)}</p>
    <ul>${variables}</ul>
    <small>${attention ? `Historiske dage med størst attention: ${escapeHtml(attention)}.` : "Ingen temporal attention tilgængelig."} Vægte er relevans, ikke positive eller negative kronebidrag.</small>
  </article>`;
}

function historyMetric(data, horizon) {
  return data.history?.metrics?.[String(horizon)] || {};
}

function renderHistoryMetric(horizon, metric) {
  if (!metric.observations || metric.mae === null) {
    return `<article class="forecast-stat"><span>${horizon}-dages forecast</span><strong>Afventer</strong><small>Ingen afsluttede sammenligninger endnu</small></article>`;
  }
  return `<article class="forecast-stat horizon-${horizon}"><span>${horizon}-dages forecast</span><strong>${currency.format(metric.mae)} MAE</strong><small>WAPE ${percent.format(metric.wape)} · ${metric.observations} dage</small></article>`;
}

function renderHistory(data) {
  const history = data.history || {days: [], metrics: {}, stored_forecasts: 0};
  byId("forecast-history-summary").innerHTML = `
    ${renderHistoryMetric(1, historyMetric(data, 1))}
    ${renderHistoryMetric(3, historyMetric(data, 3))}
    ${renderHistoryMetric(10, historyMetric(data, 10))}
    <article class="forecast-stat"><span>Gemte prognoser</span><strong>${integer.format(history.stored_forecasts || 0)}</strong><small>Bevares med modelversion og forecasttidspunkt</small></article>`;

  const container = byId("forecast-history-chart");
  const days = history.days || [];
  if (!days.length) {
    container.innerHTML = `<p class="staffing-empty">Historikken er slået til. Diagrammet vises, når et gemt forecast har fået en efterfølgende faktisk salgsdag.</p>`;
    return;
  }

  const series = [
    {key: "forecast_1", label: "1-dags forecast", className: "horizon-1"},
    {key: "forecast_3", label: "3-dages forecast", className: "horizon-3"},
    {key: "forecast_10", label: "10-dages forecast", className: "horizon-10"},
    {key: "actual", label: "Faktisk", className: "actual"}
  ];
  const values = days.flatMap(day => series.map(item => day[item.key]).filter(value => value !== null));
  const maxValue = Math.max(...values, 1) * 1.12;
  const width = Math.max(1040, days.length * 88);
  const height = 430;
  const margin = {top: 28, right: 18, bottom: 62, left: 68};
  const plotWidth = width - margin.left - margin.right;
  const plotHeight = height - margin.top - margin.bottom;
  const groupWidth = plotWidth / days.length;
  const barWidth = Math.min(16, Math.max(7, (groupWidth - 12) / 4));
  const barsWidth = barWidth * 4 + 6;
  const y = value => margin.top + plotHeight - value / maxValue * plotHeight;
  const tickCount = 4;
  const grid = Array.from({length: tickCount + 1}, (_, index) => {
    const value = maxValue * index / tickCount;
    const position = y(value);
    return `<line x1="${margin.left}" x2="${width - margin.right}" y1="${position}" y2="${position}" class="forecast-history-grid"/><text x="${margin.left - 10}" y="${position + 4}" text-anchor="end" class="forecast-history-axis">${integer.format(value / 1000)}k</text>`;
  }).join("");
  const groups = days.map((day, dayIndex) => {
    const groupStart = margin.left + dayIndex * groupWidth + (groupWidth - barsWidth) / 2;
    const bars = series.map((item, seriesIndex) => {
      const value = day[item.key];
      if (value === null) return "";
      const x = groupStart + seriesIndex * (barWidth + 2);
      const top = y(value);
      const barHeight = margin.top + plotHeight - top;
      const actualLabel = item.key === "actual"
        ? `<text x="${x + barWidth / 2}" y="${Math.max(12, top - 6)}" text-anchor="middle" class="forecast-history-value">${integer.format(value / 1000)}k</text>`
        : "";
      return `<rect x="${x}" y="${top}" width="${barWidth}" height="${barHeight}" rx="2" class="forecast-history-bar ${item.className}"><title>${fullDate.format(parseDate(day.date))} · ${item.label}: ${currency.format(value)}</title></rect>${actualLabel}`;
    }).join("");
    const center = margin.left + (dayIndex + 0.5) * groupWidth;
    return `${bars}<text x="${center}" y="${height - 34}" text-anchor="middle" class="forecast-history-date">${dayMonth.format(parseDate(day.date))}</text>`;
  }).join("");
  container.innerHTML = `<div class="forecast-history-scroll"><svg viewBox="0 0 ${width} ${height}" role="img" aria-label="Søjlediagram med 1-, 3- og 10-dages forecasts sammenlignet med faktisk omsætning">${grid}${groups}</svg></div>`;
}

function renderForecastComparison(days) {
  const container = byId("forecast-comparison-chart");
  const series = [
    {key: "xgb", label: "Hovedforecast-XGB", className: "xgb"},
    {key: "summer_xgb", label: "Sommer-XGB", className: "summer-xgb"},
    {key: "tft", label: "TFT-alternativ", className: "tft"}
  ];
  const values = days.flatMap(day => series.map(item => day[item.key]).filter(value => value != null));
  if (!values.length) {
    container.innerHTML = `<p class="staffing-empty">Forecastdata afventer.</p>`;
    return;
  }
  const maxValue = Math.max(...values, 1) * 1.12;
  const width = Math.max(1040, days.length * 78);
  const height = 420;
  const margin = {top: 24, right: 18, bottom: 64, left: 68};
  const plotWidth = width - margin.left - margin.right;
  const plotHeight = height - margin.top - margin.bottom;
  const groupWidth = plotWidth / days.length;
  const barWidth = Math.min(18, Math.max(8, (groupWidth - 14) / 3));
  const barsWidth = barWidth * 3 + 6;
  const y = value => margin.top + plotHeight - value / maxValue * plotHeight;
  const grid = Array.from({length: 5}, (_, index) => {
    const value = maxValue * index / 4;
    const position = y(value);
    return `<line x1="${margin.left}" x2="${width - margin.right}" y1="${position}" y2="${position}" class="forecast-comparison-grid"/><text x="${margin.left - 10}" y="${position + 4}" text-anchor="end" class="forecast-comparison-axis">${integer.format(value / 1000)}k</text>`;
  }).join("");
  const groups = days.map((day, dayIndex) => {
    const start = margin.left + dayIndex * groupWidth + (groupWidth - barsWidth) / 2;
    const bars = series.map((item, seriesIndex) => {
      const value = day[item.key];
      if (value == null) return "";
      const x = start + seriesIndex * (barWidth + 3);
      const top = y(value);
      return `<rect x="${x}" y="${top}" width="${barWidth}" height="${margin.top + plotHeight - top}" rx="2" class="forecast-comparison-bar ${item.className}"><title>${fullDate.format(parseDate(day.date))} · ${item.label}: ${currency.format(value)}</title></rect>`;
    }).join("");
    const center = margin.left + (dayIndex + 0.5) * groupWidth;
    return `${bars}<text x="${center}" y="${height - 34}" text-anchor="middle" class="forecast-comparison-date">${dayMonth.format(parseDate(day.date))}</text>`;
  }).join("");
  container.innerHTML = `<div class="forecast-comparison-scroll"><svg viewBox="0 0 ${width} ${height}" role="img" aria-label="Søjlediagram der sammenligner de tre forecasts for hver dato">${grid}${groups}</svg></div>`;
}

export function createForecastCalendar(data) {
  const days = (data.days || []).slice(0, 15);
  if (!days.length) {
    byId("forecast-calendar").innerHTML = `<p class="staffing-empty">Intet forecast er tilgængeligt.</p>`;
    return;
  }
  let selectedDate = days[0].date;

  function selectDate(value) {
    selectedDate = value;
    renderCalendar();
    renderDetail();
    renderStaffingPlan(data, days, selectedDate, selectDate);
  }

  byId("forecast-title").textContent = `${dayMonth.format(parseDate(days[0].date))}–${dayMonth.format(parseDate(days[days.length - 1].date))}`;
  byId("forecast-coverage").textContent = `Vejr kørt ${dateTime.format(new Date(data.weather_run_at))} · trænet t.o.m. ${dayMonth.format(parseDate(data.training_through))}`;

  function renderSummary() {
    const xgbTotal = days.reduce((total, day) => total + day.xgb, 0);
    const hasSummerForecast = days.some(day => Object.prototype.hasOwnProperty.call(day, "summer_xgb"));
    const summerDays = days.filter(day => day.summer_xgb !== null && day.summer_xgb !== undefined);
    const summerTotal = summerDays.reduce((total, day) => total + day.summer_xgb, 0);
    const tftTotal = days.reduce((total, day) => total + day.tft, 0);
    const spread = mean(days.map(day => Math.max(...modelValues(day)) - Math.min(...modelValues(day))));
    const xgb = {
      ...data.models.xgb, label: "Hovedforecast-XGB", role: "Hovedforecast",
      average_mae: data.models.xgb.average_mae ?? 5227.1784,
      average_evaluation: data.models.xgb.average_evaluation ?? "10 tidsserie-folds"
    };
    const summerSource = data.models.summer_xgb || {
      label: "Sommer-XGB", role: "Afventer næste forecastkørsel",
      average_mae: 6638.0868, average_evaluation: "14 balancerede sommer-folds"
    };
    const summer = {
      ...summerSource,
      average_mae: summerSource.average_mae ?? 6638.0868,
      average_evaluation: summerSource.average_evaluation ?? "14 balancerede sommer-folds"
    };
    const tft = {
      ...data.models.tft, label: "TFT-alternativ", role: "Alternativt forecast",
      average_mae: data.models.tft.average_mae ?? 4536.2142,
      average_evaluation: data.models.tft.average_evaluation ?? "8 tidsserie-folds"
    };
    byId("forecast-summary").innerHTML = `
      <article class="forecast-stat xgb"><span>${xgb.label}</span><strong>${currency.format(xgbTotal)}</strong><small>${xgb.role} · gns. CV-MAE ${currency.format(xgb.average_mae)} · ${xgb.average_evaluation}</small></article>
      <article class="forecast-stat summer-xgb"><span>${summer.label}</span><strong>${summerDays.length ? currency.format(summerTotal) : hasSummerForecast ? "Uden for sæson" : "Afventer næste kørsel"}</strong><small>${summer.role} · ${summerDays.length}/${days.length} dage · gns. CV-MAE ${currency.format(summer.average_mae)} · ${summer.average_evaluation}</small></article>
      <article class="forecast-stat tft"><span>${tft.label}</span><strong>${currency.format(tftTotal)}</strong><small>${tft.role} · gns. CV-MAE ${currency.format(tft.average_mae)} · ${tft.average_evaluation}</small></article>
      <article class="forecast-stat"><span>Gns. modelspænd pr. dag</span><strong>${currency.format(spread)}</strong><small>Afstand mellem laveste og højeste punktprognose</small></article>`;
  }

  function renderCalendar() {
    const container = byId("forecast-calendar");
    const maxValue = Math.max(...days.flatMap(modelValues), 1);
    const firstWeekday = (parseDate(days[0].date).getDay() + 6) % 7;
    const headers = weekdays.map(label => {
      const node = document.createElement("div");
      node.className = "forecast-weekday";
      node.textContent = label.slice(0, 3);
      return node;
    });
    const padding = Array.from({length: firstWeekday}, () => {
      const node = document.createElement("div");
      node.className = "forecast-calendar-pad";
      node.setAttribute("aria-hidden", "true");
      return node;
    });
    const cards = days.map(day => {
      const date = parseDate(day.date);
      const events = eventLabels(day);
      const button = document.createElement("button");
      button.type = "button";
      button.className = `forecast-day${selectedDate === day.date ? " active" : ""}${events.length ? " event" : ""}`;
      button.setAttribute("aria-pressed", String(selectedDate === day.date));
      button.setAttribute("aria-label", `${fullDate.format(date)}. Hovedforecast-XGB ${currency.format(day.xgb)}. Sommer-XGB ${day.summer_xgb == null ? "uden for sæson" : currency.format(day.summer_xgb)}. TFT-alternativ ${currency.format(day.tft)}.`);
      button.innerHTML = `
        <span class="forecast-day-heading"><span><b>${date.getDate()}</b><small>${shortDay.format(date)}</small></span><em>+${day.horizon}</em></span>
        ${events.length ? `<span class="forecast-event-badge" title="${escapeHtml(events.join(" · "))}">Event</span>` : ""}
        <span class="forecast-model-row"><span>Hoved-XGB</span><strong>${currency.format(day.xgb)}</strong></span>
        <span class="forecast-mini-bar"><i class="xgb" style="width:${day.xgb / maxValue * 100}%"></i></span>
        <span class="forecast-model-row"><span>Sommer-XGB</span><strong>${day.summer_xgb == null ? "—" : currency.format(day.summer_xgb)}</strong></span>
        <span class="forecast-mini-bar"><i class="summer-xgb" style="width:${day.summer_xgb == null ? 0 : day.summer_xgb / maxValue * 100}%"></i></span>
        <span class="forecast-model-row"><span>TFT-alt.</span><strong>${currency.format(day.tft)}</strong></span>
        <span class="forecast-mini-bar"><i class="tft" style="width:${day.tft / maxValue * 100}%"></i></span>
        <span class="forecast-weather">${weatherLabel(day)}</span>`;
      button.onclick = () => selectDate(day.date);
      return button;
    });
    container.replaceChildren(...headers, ...padding, ...cards);
  }

  function renderDetail() {
    const day = days.find(value => value.date === selectedDate) || days[0];
    const hasSummerForecast = Object.prototype.hasOwnProperty.call(day, "summer_xgb");
    const events = eventLabels(day);
    const available = [
      {label: "Hovedforecast-XGB", value: day.xgb},
      {label: "Sommer-XGB", value: day.summer_xgb},
      {label: "TFT-alternativ", value: day.tft}
    ].filter(item => item.value !== null && item.value !== undefined);
    const higher = available.reduce((best, item) => item.value > best.value ? item : best);
    byId("forecast-detail").innerHTML = `
      <div class="forecast-detail-heading"><div><span>Valgt dag</span><h3>${fullDate.format(parseDate(day.date))}</h3></div><strong>Dag +${day.horizon}</strong></div>
      <div class="forecast-detail-grid">
        <div><span>Hovedforecast-XGB</span><strong>${currency.format(day.xgb)}</strong><small>Helårs-hovedforecast</small></div>
        <div><span>Sommer-XGB</span><strong>${day.summer_xgb == null ? hasSummerForecast ? "Uden for sæson" : "Afventer næste kørsel" : currency.format(day.summer_xgb)}</strong><small>15. april–15. september</small></div>
        <div><span>TFT-alternativ</span><strong>${currency.format(day.tft)}</strong><small>Neuralt alternativ</small></div>
        <div><span>Modelspænd</span><strong>${spreadLabel(day)}</strong><small>${higher.label} ligger højest</small></div>
      </div>
      <div class="forecast-explanations">
        ${renderXgbExplanation("Hovedforecast-XGB", day.explanations?.xgb)}
        ${day.summer_xgb == null ? "" : renderXgbExplanation("Sommer-XGB", day.explanations?.summer_xgb)}
        ${renderTftExplanation(day.explanations?.tft)}
      </div>
      ${events.length ? `<div class="forecast-event-warning"><strong>Eventmarkering:</strong> ${escapeHtml(events.join(" · "))}. Tallene er baselineprognoser uden særskilt eventløft.</div>` : ""}`;
  }

  renderSummary();
  renderCalendar();
  renderForecastComparison(days);
  renderDetail();
  renderStaffingPlan(data, days, selectedDate, selectDate);
  renderHistory(data);
}
