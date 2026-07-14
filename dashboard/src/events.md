---
toc: false
---

# CafeCaster

<nav class="report-nav" aria-label="Rapporter">
  <a href="/">Daglig rapport</a>
  <a href="/months">Månedsrapport</a>
  <a href="/weeks">Ugerapport</a>
  <a class="active" href="/events">Events / ferier</a>
  <a href="/forecast">Forecast</a>
  <a href="/staffing">Bemanding</a>
</nav>

<div class="dashboard-heading">
  <div><div class="eyebrow">Separat eventanalyse</div><h2 id="report-title"></h2></div>
  <div id="coverage" class="freshness"></div>
</div>

<div class="period-selector" aria-label="Vælg år og eventtype">
  <label class="year-control"><span>År</span><select id="year-select" aria-label="År"></select></label>
  <div id="event-type-choices" class="choice-row"></div>
</div>

<section aria-labelledby="primary-title">
  <div class="section-heading">
    <div><h3 id="primary-title">Omsætning på eventdage</h3><p>Eventdagene holdes adskilt fra baseline-træningen. Vælg eller fravælg en event.</p></div>
    <div id="period-total" class="metric-inline"></div>
  </div>
  <div id="primary-chart" class="chart"></div>
</section>

<div id="selected-summary" class="selected-summary" aria-live="polite"></div>

<div class="details-grid">
  <section><div class="section-heading"><div><h3>Salg pr. time</h3><p>Vælg en time for at filtrere hele rapporten.</p></div></div><div id="hour-chart" class="chart"></div></section>
  <section><div class="section-heading"><div><h3>Tidssplit</h3><p>Formiddag, frokost, eftermiddag og aften.</p></div></div><div id="daypart-chart" class="chart"></div></section>
</div>

<div class="details-grid">
  <section><div class="section-heading"><div><h3>Produktgrupper</h3><p>Det særlige salgsmix på den valgte eventdag.</p></div></div><div id="group-chart" class="chart"></div></section>
  <section><div class="section-heading"><div><h3>Særlige produkter</h3><p>Produkter der fylder mest på eventdagen.</p></div></div><div id="product-chart" class="chart"></div></section>
</div>

<section class="weather-section" aria-labelledby="weather-title">
  <div class="section-heading">
    <div><h3 id="weather-title">Vejret i den valgte periode</h3><p>Historisk vejr for hele åbningstiden kl. 08–22.</p></div>
    <div id="weather-coverage" class="freshness"></div>
  </div>
  <div id="weather-summary" class="weather-grid" aria-live="polite"></div>
  <div class="section-heading weather-parts-heading"><div><h3>Dagsvejr</h3><p>Venstre søjle viser solskinstimer (0–15), og højre søjle viser regn i mm (0–40).</p></div></div>
  <div id="weather-metrics-chart" class="weather-metrics-chart"></div>
</section>

```js
import {createReport} from "./components/report.js";
const [data, eventData, weather] = await Promise.all([
  FileAttachment("./data/crossfilter.json").json(),
  FileAttachment("./data/events.json").json(),
  FileAttachment("./data/weather.json").json()
]);
createReport(data, "events", {events: eventData.events, weather});
```
