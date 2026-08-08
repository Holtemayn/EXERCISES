import {optimizeHourlySchedule} from "./schedule.js";

const locale = "da-DK";
const currency = new Intl.NumberFormat(locale, {style: "currency", currency: "DKK", maximumFractionDigits: 0});
const decimal = new Intl.NumberFormat(locale, {minimumFractionDigits: 1, maximumFractionDigits: 1});
const fullDate = new Intl.DateTimeFormat(locale, {weekday: "long", day: "numeric", month: "long", year: "numeric"});
const shortDate = new Intl.DateTimeFormat(locale, {weekday: "short", day: "numeric", month: "short"});
const weekdays = ["Man", "Tir", "Ons", "Tor", "Fre", "Lør", "Søn"];
const parseDate = value => new Date(`${value}T12:00:00`);
const clock = hour => `${String(hour).padStart(2, "0")}:00`;

function plannedHours(date, data) {
  return data.planday_shifts
    .filter(shift => shift.date === date)
    .reduce((sum, shift) => sum + (shift.hours || 0), 0);
}

function weekNumber(value) {
  const date = new Date(`${value}T00:00:00Z`);
  const weekday = date.getUTCDay() || 7;
  date.setUTCDate(date.getUTCDate() + 4 - weekday);
  const start = new Date(Date.UTC(date.getUTCFullYear(), 0, 1));
  return Math.ceil((((date - start) / 86400000) + 1) / 7);
}

function groupByIsoWeek(days) {
  const groups = [];
  for (const item of days) {
    const date = new Date(`${item.day.date}T00:00:00Z`);
    const weekday = date.getUTCDay() || 7;
    date.setUTCDate(date.getUTCDate() + 4 - weekday);
    const key = `${date.getUTCFullYear()}-${weekNumber(item.day.date)}`;
    if (groups.at(-1)?.key === key) groups.at(-1).days.push(item);
    else groups.push({key, week: weekNumber(item.day.date), days: [item]});
  }
  return groups;
}

function buildPreview(data, target) {
  const firstIndex = data.days.findIndex(day => plannedHours(day.date, data) === 0);
  if (firstIndex < 0) return null;
  const days = data.days.slice(firstIndex, firstIndex + 84).map(day => ({
    day,
    plan: optimizeHourlySchedule(day, data, target),
  }));
  return {
    start: days[0]?.day.date,
    end: days.at(-1)?.day.date,
    days,
    shifts: days.reduce((sum, item) => sum + item.plan.shifts.reduce((count, shift) => count + shift.count, 0), 0),
    hours: days.reduce((sum, item) => sum + item.plan.totalHours, 0),
    cost: days.reduce((sum, item) => sum + item.plan.cost, 0),
  };
}

function dayCard(item) {
  const {day, plan} = item;
  const shiftCount = plan.shifts.reduce((sum, shift) => sum + shift.count, 0);
  return `<article class="fill-schedule-day">
    <div class="fill-schedule-day-heading"><div><strong>${shortDate.format(parseDate(day.date))}</strong><small>${day.source === "forecast" ? "Forecast" : "Naivt forecast"}</small></div><span>${currency.format(day.revenue)}</span></div>
    <div class="fill-schedule-day-summary"><span><b>${shiftCount}</b> vagter</span><span><b>${decimal.format(plan.totalHours)}</b> timer</span><span><b>${currency.format(plan.cost)}</b></span></div>
    <div class="fill-schedule-shifts">${plan.shifts.map(shift => `<span><b>${shift.count} ×</b> ${clock(shift.start)}–${clock(shift.end)} <small>${shift.hours} t</small></span>`).join("")}</div>
  </article>`;
}

export function createFillSchedule(data) {
  const params = new URLSearchParams(window.location.search);
  let target = Number(params.get("target")) || data.target || 800;
  const targetInput = document.getElementById("fill-schedule-target");
  const targetValue = document.getElementById("fill-schedule-target-value");
  const summary = document.getElementById("fill-schedule-summary");
  const weeks = document.getElementById("fill-schedule-weeks");

  function render() {
    const preview = buildPreview(data, target);
    targetValue.textContent = currency.format(target);
    if (!preview?.days.length) {
      summary.innerHTML = `<p>Der er ingen tom dag i den tilgængelige periode.</p>`;
      weeks.replaceChildren();
      return;
    }
    summary.innerHTML = `
      <article><span>Periode</span><strong>${fullDate.format(parseDate(preview.start))}</strong><small>til ${fullDate.format(parseDate(preview.end))}</small></article>
      <article><span>Dage</span><strong>${preview.days.length}</strong><small>op til 12 uger</small></article>
      <article><span>Vagter</span><strong>${preview.shifts}</strong><small>kun 6 eller 8 timer</small></article>
      <article><span>Timer</span><strong>${decimal.format(preview.hours)}</strong><small>mindst 2 på arbejde</small></article>
      <article><span>Estimeret løn</span><strong>${currency.format(preview.cost)}</strong><small>${currency.format(data.average_hourly_cost)} pr. time</small></article>`;
    weeks.innerHTML = groupByIsoWeek(preview.days).map(week => {
      const hours = week.days.reduce((sum, item) => sum + item.plan.totalHours, 0);
      const cost = week.days.reduce((sum, item) => sum + item.plan.cost, 0);
      const padding = (parseDate(week.days[0].day.date).getDay() + 6) % 7;
      return `<section class="fill-schedule-week"><div class="fill-schedule-week-heading"><div><h3>Uge ${week.week}</h3><span>${shortDate.format(parseDate(week.days[0].day.date))}–${shortDate.format(parseDate(week.days.at(-1).day.date))}</span></div><strong>${decimal.format(hours)} timer · ${currency.format(cost)}</strong></div><div class="fill-schedule-week-grid">${weekdays.map(day => `<span class="fill-schedule-weekday">${day}</span>`).join("")}${Array.from({length: padding}, () => `<span class="fill-schedule-day empty" aria-hidden="true"></span>`).join("")}${week.days.map(dayCard).join("")}</div></section>`;
    }).join("");
  }

  targetInput.value = target;
  targetInput.oninput = () => {
    target = Number(targetInput.value);
    const url = new URL(window.location.href);
    url.searchParams.set("target", String(target));
    window.history.replaceState({}, "", url);
    render();
  };
  render();
}
