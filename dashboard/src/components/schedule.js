const locale = "da-DK";
const currency = new Intl.NumberFormat(locale, {style: "currency", currency: "DKK", maximumFractionDigits: 0});
const decimal = new Intl.NumberFormat(locale, {minimumFractionDigits: 1, maximumFractionDigits: 1});
const fullDate = new Intl.DateTimeFormat(locale, {weekday: "long", day: "numeric", month: "long", year: "numeric"});
const shortDate = new Intl.DateTimeFormat(locale, {weekday: "short", day: "numeric", month: "short"});
const weekdays = ["Man", "Tir", "Ons", "Tor", "Fre", "Lør", "Søn"];
const parseDate = value => new Date(`${value}T12:00:00`);
const weekdayIndex = value => (parseDate(value).getDay() + 6) % 7;
const minutes = value => { const [hour, minute] = value.split(":").map(Number); return hour * 60 + minute; };
const clock = hour => `${String(hour).padStart(2, "0")}:00`;
const signedHours = value => `${value > 0 ? "+" : ""}${decimal.format(value)} t`;
const signedCurrency = value => `${value > 0 ? "+" : ""}${currency.format(value)}`;

function requirements(day, data, target) {
  const profile = data.hour_profiles[String(weekdayIndex(day.date))];
  return profile.map(share => Math.ceil(Math.max(data.minimum_staff ?? 2, day.revenue * share / target)));
}

export function optimizeHourlySchedule(day, data, target = data.target) {
  const required = requirements(day, data, target);
  const candidates = [];
  const shiftLengths = data.shift_lengths || [6, 8];
  for (let start = data.opening_hour; start <= data.closing_hour - Math.min(...shiftLengths); start += 1) {
    for (const length of shiftLengths) {
      if (start + length > data.closing_hour) continue;
      candidates.push({start, end: start + length, hours: length});
    }
  }
  const coverage = Array(required.length).fill(0);
  const minimumStaff = data.minimum_staff ?? 2;
  const maximumCoverage = required.map(value => Math.max(
    value + (value === minimumStaff ? 1 : 0),
    Math.floor(value * (1 + (data.max_overstaff_ratio ?? 0.20)))
  ));
  const overstaffPenalty = data.overstaff_penalty ?? 1.25;
  const chosen = [];
  for (let guard = 0; guard < 100 && coverage.some((value, index) => value < required[index]); guard += 1) {
    let best = null;
    for (const candidate of candidates) {
      let minimumDeficit = 0;
      let deficit = 0;
      let excess = 0;
      let exceedsLimit = false;
      for (let hour = candidate.start; hour < candidate.end; hour += 1) {
        const index = hour - data.opening_hour;
        if (coverage[index] + 1 > maximumCoverage[index]) {
          exceedsLimit = true;
          break;
        }
        if (coverage[index] < minimumStaff) minimumDeficit += 1;
        if (coverage[index] < required[index]) deficit += 1;
        else excess += 1;
      }
      if (exceedsLimit) continue;
      const score = minimumDeficit * 100000 + deficit * 100 - excess * 100 * overstaffPenalty - candidate.hours;
      if (deficit && score > 0 && (!best || score > best.score || (score === best.score && candidate.hours < best.hours))) best = {...candidate, score};
    }
    if (!best) break;
    chosen.push(best);
    for (let hour = best.start; hour < best.end; hour += 1) coverage[hour - data.opening_hour] += 1;
  }
  for (let index = chosen.length - 1; index >= 0; index -= 1) {
    const shift = chosen[index];
    const removable = Array.from({length: shift.hours}, (_, offset) => shift.start + offset)
      .every(hour => coverage[hour - data.opening_hour] - 1 >= required[hour - data.opening_hour]);
    if (removable) {
      chosen.splice(index, 1);
      for (let hour = shift.start; hour < shift.end; hour += 1) coverage[hour - data.opening_hour] -= 1;
    }
  }
  const grouped = new Map();
  for (const shift of chosen) {
    const key = `${shift.start}-${shift.end}`;
    const item = grouped.get(key) || {...shift, count: 0};
    item.count += 1;
    grouped.set(key, item);
  }
  const shifts = [...grouped.values()].sort((a, b) => a.start - b.start || a.end - b.end);
  const totalHours = shifts.reduce((sum, shift) => sum + shift.hours * shift.count, 0);
  return {required, maximumCoverage, coverage, shifts, totalHours, cost: totalHours * data.average_hourly_cost};
}

function plannedFor(date, data) {
  const shifts = data.planday_shifts.filter(shift => shift.date === date);
  const hours = shifts.reduce((sum, shift) => sum + (shift.hours || 0), 0);
  const cost = shifts.reduce((sum, shift) => sum + (shift.cost ?? shift.hours * data.average_hourly_cost), 0);
  return {shifts, hours, cost};
}

function weather(day) {
  if (day.source !== "forecast") {
    const growth = new Intl.NumberFormat(locale, {style: "percent", minimumFractionDigits: 1, maximumFractionDigits: 1, signDisplay: "always"}).format(day.growth_rate || 0);
    const years = day.reference_years?.length ? `${day.reference_years[0]}–${day.reference_years.at(-1)}` : "historiske år";
    return `Naivt forecast · ${day.reference_count || 0} sammenlignelige dage fra ${years} · ${growth} årlig vækst`;
  }
  if (day.temperature_max == null) return "Forecast · vejr ikke tilgængeligt";
  const parts = [`${Math.round(day.temperature_max)}°`];
  if (day.precipitation_sum > 0) parts.push(`${decimal.format(day.precipitation_sum)} mm regn`);
  if (day.sunshine_hours != null) parts.push(`${decimal.format(day.sunshine_hours)} t sol`);
  return parts.join(" · ");
}

function planDifference(day, data, target) {
  const optimal = optimizeHourlySchedule(day, data, target);
  const planned = plannedFor(day.date, data);
  return {optimal, planned, hours: optimal.totalHours - planned.hours, money: optimal.cost - planned.cost};
}

function weekNumber(value) {
  const date = new Date(`${value}T00:00:00Z`);
  const weekday = date.getUTCDay() || 7;
  date.setUTCDate(date.getUTCDate() + 4 - weekday);
  const start = new Date(Date.UTC(date.getUTCFullYear(), 0, 1));
  return Math.ceil((((date - start) / 86400000) + 1) / 7);
}

function calendar(days, data, target, selected, compact = false) {
  const padding = (parseDate(days[0].date).getDay() + 6) % 7;
  const cells = Array.from({length: padding}, () => `<span class="schedule-day empty"></span>`);
  for (const day of days) {
    const difference = planDifference(day, data, target);
    cells.push(`<button type="button" class="schedule-day${day.date === selected ? " active" : ""}" data-date="${day.date}" aria-pressed="${day.date === selected}">
      <span class="schedule-day-date"><strong>${shortDate.format(parseDate(day.date))}</strong><small>${day.source === "forecast" ? "Forecast" : "Naivt forecast"}</small></span>
      ${compact ? "" : `<span class="schedule-weather">${weather(day)}</span>`}
      <span class="schedule-day-hours"><span>Optimal <b>${decimal.format(difference.optimal.totalHours)} t</b></span><span>Planday <b>${decimal.format(difference.planned.hours)} t</b></span></span>
      ${compact
        ? `<span class="schedule-saving ${difference.hours > 0 ? "positive" : difference.hours < 0 ? "negative" : ""}">Difference ${signedHours(difference.hours)} · ${signedCurrency(difference.money)}</span>`
        : `<span class="schedule-saving ${difference.hours > 0 ? "positive" : difference.hours < 0 ? "negative" : ""}">${difference.hours > 0 ? `+${decimal.format(difference.hours)} t for få` : difference.hours < 0 ? `−${decimal.format(Math.abs(difference.hours))} t for mange` : "I balance"}</span>`}
    </button>`);
  }
  return `<div class="schedule-calendar${compact ? " compact" : ""}">${weekdays.map(day => `<span class="schedule-weekday">${day}</span>`).join("")}${cells.join("")}</div>`;
}

function expandOptimal(shifts) {
  return shifts
    .flatMap(shift => Array.from({length: shift.count}, () => ({
      start: clock(shift.start), end: clock(shift.end), hours: shift.hours
    })))
    .map((shift, index) => ({...shift, label: `Vagt ${index + 1}`}));
}

function timelineRows(label, shifts, kind, data) {
  const duration = (data.closing_hour - data.opening_hour) * 60;
  if (!shifts.length) return `<div class="schedule-lane"><strong>${label}</strong><span class="schedule-lane-empty">Ingen vagter</span></div>`;
  return `<div class="schedule-lane"><strong>${label}</strong><div class="schedule-lane-rows">${shifts.map(shift => {
    const visibleStart = Math.max(minutes(shift.start), data.opening_hour * 60);
    const visibleEnd = Math.min(minutes(shift.end), data.closing_hour * 60);
    const left = (visibleStart - data.opening_hour * 60) / duration * 100;
    const width = Math.max(0, visibleEnd - visibleStart) / duration * 100;
    return `<span class="schedule-time-row"><span class="schedule-time-bar ${kind}" style="left:${left}%;width:${width}%"><b>${shift.start}–${shift.end}</b><small>${shift.employee || shift.label}</small></span></span>`;
  }).join("")}</div></div>`;
}

function comparisonWindow(days, selected) {
  if (days.length <= 14) return days;
  const selectedIndex = Math.max(0, days.findIndex(day => day.date === selected));
  const start = Math.min(Math.floor(selectedIndex / 14) * 14, Math.max(0, days.length - 14));
  return days.slice(start, start + 14);
}

function multiDayComparison(days, data, target, selected) {
  const comparisons = days.map(day => ({day, difference: planDifference(day, data, target)}));
  const allHours = data.days.flatMap(day => {
    const difference = planDifference(day, data, target);
    return [difference.planned.hours, difference.optimal.totalHours];
  });
  const ceiling = Math.max(10, Math.ceil(Math.max(...allHours) / 10) * 10);
  return `<section class="schedule-comparison"><div class="schedule-comparison-title"><div><h3>Planday vs. optimal · ${days.length} dage</h3><p>Timer pr. dag på samme skala. Vælg en dag for at se de konkrete vagter.</p></div><div class="schedule-comparison-legend"><span><i class="planned"></i>Planday</span><span><i class="optimal"></i>Optimal</span></div></div>
    <div class="schedule-comparison-scroll"><div class="schedule-comparison-chart" style="--schedule-ceiling:${ceiling}">
      ${comparisons.map(({day, difference}) => {
        const planned = difference.planned.hours;
        const optimal = difference.optimal.totalHours;
        return `<button type="button" class="schedule-comparison-day${day.date === selected ? " active" : ""}" data-schedule-compare-date="${day.date}" aria-pressed="${day.date === selected}" aria-label="${shortDate.format(parseDate(day.date))}: Planday ${decimal.format(planned)} timer, optimal ${decimal.format(optimal)} timer">
          <span class="schedule-comparison-bars"><i class="planned" style="height:${planned / ceiling * 100}%"><b>${decimal.format(planned)}</b></i><i class="optimal" style="height:${optimal / ceiling * 100}%"><b>${decimal.format(optimal)}</b></i></span>
          <strong>${shortDate.format(parseDate(day.date))}</strong>
        </button>`;
      }).join("")}
    </div></div></section>`;
}

function detail(day, days, data, target) {
  const difference = planDifference(day, data, target);
  const optimalRows = expandOptimal(difference.optimal.shifts);
  const duration = data.closing_hour - data.opening_hour;
  const ticks = Array.from({length: duration + 1}, (_, index) => `<span style="left:${index / duration * 100}%">${clock(data.opening_hour + index)}</span>`).join("");
  const shiftLabel = (data.shift_lengths || [6, 8]).join(" eller ");
  return `<div class="schedule-detail-heading"><div><span>Valgt dag</span><strong>${fullDate.format(parseDate(day.date))}</strong><small>${weather(day)}</small></div><div><span>Optimal plan</span><strong>${decimal.format(difference.optimal.totalHours)} timer</strong><small>${optimalRows.length} vagter · ${shiftLabel} timer</small></div><div><span>Planday</span><strong>${decimal.format(difference.planned.hours)} timer</strong><small>${difference.planned.shifts.length} planlagte vagter</small></div><div><span>${difference.hours > 0 ? "For få planlagte timer" : difference.hours < 0 ? "For mange planlagte timer" : "Timer i balance"}</span><strong class="${difference.hours > 0 ? "staffing-positive" : difference.hours < 0 ? "staffing-negative" : ""}">${signedHours(difference.hours)}</strong><small>${signedCurrency(difference.money)} mod optimal plan</small></div></div>
    ${multiDayComparison(comparisonWindow(days, day.date), data, target, day.date)}
    <h3 class="schedule-selected-title">Konkrete vagter · ${shortDate.format(parseDate(day.date))}</h3>
    <div class="schedule-timeline" style="--schedule-hours:${duration}" role="img" aria-label="Tidslinje med eksisterende Planday-vagter og optimal vagtplan for ${fullDate.format(parseDate(day.date))}">
      <div class="schedule-axis"><span class="schedule-axis-spacer" aria-hidden="true"></span><div class="schedule-axis-track">${ticks}</div></div>
      ${timelineRows("Planday", difference.planned.shifts, "planned", data)}
      ${timelineRows("Optimal", optimalRows, "optimal", data)}
    </div>
    <div class="schedule-coverage" style="--schedule-hours:${duration}"><h3>Forecastet timesalg og dækning</h3>${difference.optimal.required.map((required, index) => `<span><b>${clock(data.opening_hour + index)}</b><i style="height:${Math.min(100, required / Math.max(...difference.optimal.required) * 100)}%"></i><small>${required} på arbejde</small></span>`).join("")}</div>`;
}

function groupByIsoWeek(days) {
  const groups = [];
  for (const day of days) {
    const date = new Date(`${day.date}T00:00:00Z`);
    const weekday = date.getUTCDay() || 7;
    date.setUTCDate(date.getUTCDate() + 4 - weekday);
    const key = `${date.getUTCFullYear()}-${weekNumber(day.date)}`;
    const group = groups.at(-1);
    if (group?.key === key) group.days.push(day);
    else groups.push({key, week: weekNumber(day.date), days: [day]});
  }
  return groups;
}

function fillSchedule(data, target) {
  const firstIndex = data.days.findIndex(day => plannedFor(day.date, data).hours === 0);
  if (firstIndex < 0) return null;
  const days = data.days.slice(firstIndex, firstIndex + 84);
  const plans = days.map(day => optimizeHourlySchedule(day, data, target));
  return {
    start: days[0].date,
    end: days.at(-1).date,
    days: plans.length,
    shifts: plans.reduce((sum, plan) => sum + plan.shifts.reduce((count, shift) => count + shift.count, 0), 0),
    hours: plans.reduce((sum, plan) => sum + plan.totalHours, 0),
    cost: plans.reduce((sum, plan) => sum + plan.cost, 0),
  };
}

export function createSchedule(data) {
  let horizon = "14";
  let selected = data.days[0].date;
  let target = 800;
  const horizonButtons = document.querySelectorAll("[data-schedule-horizon]");
  const targetInput = document.getElementById("schedule-target");
  const targetValue = document.getElementById("schedule-target-value");
  const naiveEvaluation = data.naive_forecast_evaluation;
  const naiveMae = document.getElementById("schedule-naive-mae");
  const naiveMaeContext = document.getElementById("schedule-naive-mae-context");
  if (naiveEvaluation?.mae != null) {
    naiveMae.textContent = currency.format(naiveEvaluation.mae);
    const bias = naiveEvaluation.bias == null ? "" : ` · skævhed ${signedCurrency(naiveEvaluation.bias)} pr. dag`;
    naiveMaeContext.textContent = `${naiveEvaluation.observations} afsluttede salgsdage · ${shortDate.format(parseDate(naiveEvaluation.from_date))}–${shortDate.format(parseDate(naiveEvaluation.through_date))}${bias}`;
  } else {
    naiveMae.textContent = "Afventer data";
    naiveMaeContext.textContent = "Ingen sammenlignelige salgsdage i 2026 endnu";
  }
  function render() {
    const days = horizon === "14" ? data.days.slice(0, 14) : data.days.slice(0, 84);
    if (!days.some(day => day.date === selected)) selected = days[0].date;
    document.getElementById("schedule-calendar").innerHTML = horizon === "14"
      ? calendar(days, data, target, selected)
      : `<div class="schedule-long-weeks">${groupByIsoWeek(days).map(week => `<section><h3>Uge ${week.week}</h3>${calendar(week.days, data, target, selected, true)}</section>`).join("")}</div>`;
    document.getElementById("schedule-detail").innerHTML = detail(data.days.find(day => day.date === selected), days, data, target);
    document.getElementById("schedule-calendar").querySelectorAll("[data-date]").forEach(button => button.onclick = () => { selected = button.dataset.date; render(); });
    document.getElementById("schedule-detail").querySelectorAll("[data-schedule-compare-date]").forEach(button => button.onclick = () => { selected = button.dataset.scheduleCompareDate; render(); });
    horizonButtons.forEach(button => button.setAttribute("aria-pressed", button.dataset.scheduleHorizon === horizon));
    targetValue.textContent = currency.format(target);
    const fill = fillSchedule(data, target);
    const fillStart = document.getElementById("schedule-fill-start");
    const fillButton = document.getElementById("schedule-fill-button");
    if (fillStart) fillStart.textContent = fill ? `Første tomme dag er ${fullDate.format(parseDate(fill.start))}.` : "Der er ingen tom dag i de næste 12 uger.";
    if (fillButton) fillButton.disabled = !fill;
  }
  horizonButtons.forEach(button => button.onclick = () => { horizon = button.dataset.scheduleHorizon; render(); });
  targetInput.oninput = () => { target = Number(targetInput.value); render(); };
  targetInput.value = target;
  document.getElementById("schedule-fill-button").onclick = () => {
    const fill = fillSchedule(data, target);
    const output = document.getElementById("schedule-fill-result");
    if (!fill) { output.textContent = "Der er ingen tom dag at udfylde i perioden."; return; }
    output.innerHTML = `<strong>Plan klar som forhåndsvisning</strong><span>${fullDate.format(parseDate(fill.start))}–${fullDate.format(parseDate(fill.end))}</span><span>${fill.days} dage · ${fill.shifts} vagter · ${decimal.format(fill.hours)} timer · ${currency.format(fill.cost)}</span><small>Planen er ikke skrevet til Planday.</small>`;
  };
  render();
}
