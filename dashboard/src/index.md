---
toc: false
---

# GastroPilot AI

<nav class="report-nav" aria-label="Rapporter">
  <a class="active" href="/">Salgsrapport</a>
  <a href="/forecast">Forecast</a>
  <a href="/staffing">Bemanding</a>
  <a href="/schedule">Vagtplan</a>
  <a href="/udfyld-vagtplan">Udfyld vagtplan</a>
</nav>

<aside class="demo-banner" role="note"><strong>DEMO</strong><span>Café Aurora, København · AI-BI til restauration · Syntetiske demo-data</span></aside>

<div class="dashboard-heading">
  <div><div class="eyebrow">Salgsrapport</div><h2 id="report-title"></h2></div>
  <div id="coverage" class="freshness"></div>
</div>

<div id="report-view-modes" class="report-view-modes" aria-label="Vælg rapportvisning"></div>

<div class="period-selector" aria-label="Vælg periode">
  <label class="year-control"><span class="sr-only">År</span><select id="year-select" aria-label="År"></select></label>
  <div id="month-choices" class="choice-row"></div>
  <div id="event-type-choices" class="choice-row"></div>
</div>

<section aria-labelledby="primary-title">
  <div class="section-heading">
    <div><h3 id="primary-title">Omsætning pr. måned</h3><p id="primary-description">Alle årets måneder. Vælg en søjle for at filtrere resten af rapporten.</p></div>
    <div id="period-total" class="metric-inline"></div>
  </div>
  <div id="sales-comparison-legend" class="sales-comparison-legend"><span><i class="current"></i>Valgt år</span><span><i class="last-year"></i>Sidste år</span><span><i class="all-years"></i>Gns. alle år</span></div>
  <div id="primary-chart" class="chart"></div>
  <div id="primary-focus" class="primary-focus" hidden>
    <div class="primary-focus-heading"><strong>Forstørret sammenligning</strong><span>Skalaen er tilpasset de aktuelle værdier. Hovedgrafen beholder sin faste y-akse.</span></div>
    <div id="primary-focus-chart" class="chart"></div>
  </div>
</section>

<div id="selected-summary" class="selected-summary" aria-live="polite"></div>

<div class="details-grid">
  <section><div class="section-heading"><div><h3>Salg pr. time</h3><p>Vælg en time for at filtrere hele rapporten.</p></div></div><div id="hour-chart" class="chart"></div></section>
  <section><div class="section-heading"><div><h3>Tidssplit</h3><p>Formiddag, frokost, eftermiddag og aften.</p></div></div><div id="daypart-chart" class="chart"></div></section>
</div>

<div class="details-grid">
  <section><div class="section-heading"><div><h3>Produktgrupper</h3><p>De produktgrupper der fylder mest i valget.</p></div></div><div id="group-chart" class="chart"></div></section>
  <section><div class="section-heading"><div><h3>Særlige produkter</h3><p>De produkter der fylder mest i valget.</p></div></div><div id="product-chart" class="chart"></div></section>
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
createReport(data, "months", {events: eventData.events, weather});
```
