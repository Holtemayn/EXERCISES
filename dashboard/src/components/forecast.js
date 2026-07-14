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
      button.onclick = () => { selectedDate = day.date; renderCalendar(); renderDetail(); };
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
  renderHistory(data);
}
