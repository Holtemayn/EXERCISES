const locale = "da-DK";
const currency = new Intl.NumberFormat(locale, {style: "currency", currency: "DKK", maximumFractionDigits: 0});
const integer = new Intl.NumberFormat(locale, {maximumFractionDigits: 0});
const percent = new Intl.NumberFormat(locale, {style: "percent", minimumFractionDigits: 1, maximumFractionDigits: 1});
const shortDay = new Intl.DateTimeFormat(locale, {weekday: "short"});
const dayMonth = new Intl.DateTimeFormat(locale, {day: "numeric", month: "short"});
const fullDate = new Intl.DateTimeFormat(locale, {weekday: "long", day: "numeric", month: "long", year: "numeric"});
const dateTime = new Intl.DateTimeFormat(locale, {day: "numeric", month: "short", hour: "2-digit", minute: "2-digit", timeZone: "Europe/Copenhagen"});
const parseDate = value => new Date(`${value}T12:00:00`);
const weekdays = ["Mandag", "Tirsdag", "Onsdag", "Torsdag", "Fredag", "Lørdag", "Søndag"];
const byId = id => document.getElementById(id);
const escapeHtml = value => String(value).replace(/[&<>"']/g, character => ({
  "&": "&amp;", "<": "&lt;", ">": "&gt;", "\"": "&quot;", "'": "&#39;"
})[character]);

function mean(values) {
  return values.length ? values.reduce((total, value) => total + value, 0) / values.length : 0;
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

function differenceLabel(day) {
  const absolute = Math.abs(day.difference);
  const midpoint = (day.xgb + day.tft) / 2;
  return `${currency.format(absolute)} · ${percent.format(midpoint ? absolute / midpoint : 0)}`;
}

export function createForecastCalendar(data) {
  const days = data.days || [];
  if (!days.length) {
    byId("forecast-calendar").innerHTML = `<p class="staffing-empty">Intet forecast er tilgængeligt.</p>`;
    return;
  }
  let selectedDate = days[0].date;

  byId("forecast-title").textContent = `${dayMonth.format(parseDate(data.forecast_from))}–${dayMonth.format(parseDate(data.forecast_through))}`;
  byId("forecast-coverage").textContent = `Vejr kørt ${dateTime.format(new Date(data.weather_run_at))} · trænet t.o.m. ${dayMonth.format(parseDate(data.training_through))}`;

  function renderSummary() {
    const xgbTotal = days.reduce((total, day) => total + day.xgb, 0);
    const tftTotal = days.reduce((total, day) => total + day.tft, 0);
    const spread = mean(days.map(day => Math.abs(day.difference)));
    const xgb = data.models.xgb;
    const tft = data.models.tft;
    byId("forecast-summary").innerHTML = `
      <article class="forecast-stat xgb"><span>${xgb.label}</span><strong>${currency.format(xgbTotal)}</strong><small>${xgb.role} · holdout MAE ${currency.format(xgb.latest_holdout_mae)}</small></article>
      <article class="forecast-stat tft"><span>${tft.label}</span><strong>${currency.format(tftTotal)}</strong><small>${tft.role} · holdout MAE ${currency.format(tft.latest_holdout_mae)}</small></article>
      <article class="forecast-stat"><span>Gns. modelspænd pr. dag</span><strong>${currency.format(spread)}</strong><small>Forskel mellem de to punktprognoser</small></article>
      <article class="forecast-stat"><span>Forecast-horisont</span><strong>${days.length} dage</strong><small>Open-Meteo · ${data.training_window_days} dages træningsvindue</small></article>`;
  }

  function renderCalendar() {
    const container = byId("forecast-calendar");
    const maxValue = Math.max(...days.flatMap(day => [day.xgb, day.tft]), 1);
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
      button.setAttribute("aria-label", `${fullDate.format(date)}. XGBoost ${currency.format(day.xgb)}. TFT ${currency.format(day.tft)}.`);
      button.innerHTML = `
        <span class="forecast-day-heading"><span><b>${date.getDate()}</b><small>${shortDay.format(date)}</small></span><em>+${day.horizon}</em></span>
        ${events.length ? `<span class="forecast-event-badge" title="${escapeHtml(events.join(" · "))}">Event</span>` : ""}
        <span class="forecast-model-row"><span>XGB</span><strong>${currency.format(day.xgb)}</strong></span>
        <span class="forecast-mini-bar"><i class="xgb" style="width:${day.xgb / maxValue * 100}%"></i></span>
        <span class="forecast-model-row"><span>TFT</span><strong>${currency.format(day.tft)}</strong></span>
        <span class="forecast-mini-bar"><i class="tft" style="width:${day.tft / maxValue * 100}%"></i></span>
        <span class="forecast-weather">${weatherLabel(day)}</span>`;
      button.onclick = () => { selectedDate = day.date; renderCalendar(); renderDetail(); };
      return button;
    });
    container.replaceChildren(...headers, ...padding, ...cards);
  }

  function renderDetail() {
    const day = days.find(value => value.date === selectedDate) || days[0];
    const events = eventLabels(day);
    const higher = day.difference >= 0 ? "TFT" : "XGBoost";
    byId("forecast-detail").innerHTML = `
      <div class="forecast-detail-heading"><div><span>Valgt dag</span><h3>${fullDate.format(parseDate(day.date))}</h3></div><strong>Dag +${day.horizon}</strong></div>
      <div class="forecast-detail-grid">
        <div><span>XGBoost</span><strong>${currency.format(day.xgb)}</strong><small>Produktionskandidat</small></div>
        <div><span>TFT</span><strong>${currency.format(day.tft)}</strong><small>Challenger</small></div>
        <div><span>Modelspænd</span><strong>${differenceLabel(day)}</strong><small>${higher} ligger højest</small></div>
        <div><span>Vejrudsigt</span><strong>${weatherLabel(day)}</strong><small>${day.is_vacation ? "Ferieperiode" : "Normal kalenderdag"}</small></div>
      </div>
      ${events.length ? `<div class="forecast-event-warning"><strong>Eventmarkering:</strong> ${escapeHtml(events.join(" · "))}. Tallene er baselineprognoser uden særskilt eventløft.</div>` : ""}`;
  }

  renderSummary();
  renderCalendar();
  renderDetail();
}
