---
toc: false
---

# GastroPilot AI

<nav class="report-nav" aria-label="Rapporter">
  <a href="/">Salgsrapport</a>
  <a href="/forecast">Forecast</a>
  <a class="active" href="/staffing">Bemanding</a>
  <a href="/schedule">Vagtplan</a>
  <a href="/udfyld-vagtplan">Udfyld vagtplan</a>
</nav>

<aside class="demo-banner" role="note"><strong>DEMO</strong><span>Café Aurora, København · AI-BI til restauration · Syntetiske demo-data</span></aside>

<div class="dashboard-heading">
  <div><div class="eyebrow">Planday og omsætning</div><h2 id="staffing-title"></h2></div>
  <div id="staffing-coverage" class="freshness"></div>
</div>

<div id="staffing-view-modes" class="staffing-view-modes" aria-label="Vælg periodevisning"></div>

<label class="staffing-rhythm-toggle"><input id="staffing-rhythm-toggle" type="checkbox"> <span>Vis dagsrytme</span></label>

<div class="period-selector" aria-label="Vælg periode">
  <label class="year-control"><span class="sr-only">År</span><select id="staffing-year" aria-label="År"></select></label>
  <div id="staffing-months" class="choice-row"></div>
  <div id="staffing-weekdays" class="choice-row"></div>
</div>

<section aria-labelledby="staffing-chart-title">
  <div class="section-heading">
    <div><h3 id="staffing-chart-title">Omsætning pr. medarbejdertime</h3><p>Historik bruger faktisk omsætning; fremtidige dage bruger forecast, når det findes. Dagsrytmen viser omsætning pr. medarbejdertime i hvert tidsrum. Målet er 800 kr. pr. time.</p></div>
  </div>
  <div class="staffing-source-legend"><span><i class="actual"></i>Faktisk omsætning</span><span><i class="forecast"></i>Forecast (skraveret)</span></div>
  <div id="staffing-daily-chart" class="chart"></div>
</section>

<div id="staffing-summary" class="selected-summary" aria-live="polite"></div>

<section id="staffing-parts-section">
  <div class="section-heading"><div><h3>Bemanding gennem dagen</h3><p>Vælg eller fravælg et tidsrum. Vagttimer er korrigeret for Planday-pauser.</p></div></div>
  <div id="staffing-parts" class="staffing-parts"></div>
</section>

<section class="staffing-insight-section" aria-labelledby="staffing-pattern-title">
  <div class="section-heading">
    <div><h3 id="staffing-pattern-title">Mønstre i den valgte periode</h3><p id="staffing-pattern-description">Medianomsætning og gennemsnitlig lønandel beregnes dynamisk ud fra faktisk omsætning og Planday-vagter.</p></div>
  </div>
  <div id="staffing-pattern-table" class="staffing-table-wrap"></div>
</section>

<section class="staffing-insight-section" aria-labelledby="staffing-coverage-chart-title">
  <div class="section-heading">
    <div><h3 id="staffing-coverage-chart-title">1. Bemanding mod behov gennem dagen</h3><p>Gennemsnitligt planlagt og nødvendigt antal medarbejdere i 30-minutters intervaller. Historik bruger faktisk omsætning; fremtid bruger forecast.</p></div>
  </div>
  <div class="staffing-chart-legend"><span><i class="planned"></i>Planlagt</span><span><i class="needed"></i>Nødvendigt</span></div>
  <div id="staffing-coverage-chart" class="chart"></div>
</section>

<section class="staffing-insight-section" aria-labelledby="staffing-heatmap-title">
  <div class="section-heading">
    <div><h3 id="staffing-heatmap-title">2. Heatmap: ugedag × tidspunkt</h3><p id="staffing-heatmap-description">Gennemsnitlig forskel mellem planlagt og nødvendigt antal medarbejdere for den valgte periode.</p></div>
  </div>
  <div id="staffing-heatmap" class="staffing-heatmap-wrap"></div>
</section>

<section class="staffing-insight-section" aria-labelledby="staffing-hours-title">
  <div class="section-heading">
    <div><h3 id="staffing-hours-title">3. Planlagte mod nødvendige timer</h3><p>Sammenligner vagtplanen med minimumsbemanding og omsætningsbehov ved 800 kr. pr. medarbejdertime.</p></div>
  </div>
  <div class="staffing-chart-legend"><span><i class="planned"></i>Planlagte timer</span><span><i class="needed"></i>Nødvendige timer</span><span><i class="forecast"></i>Forecastgrundlag</span></div>
  <div id="staffing-hours-chart" class="chart"></div>
</section>

<section class="staffing-insight-section" aria-labelledby="staffing-cost-title">
  <div class="section-heading">
    <div><h3 id="staffing-cost-title">4. Lønprocent gennem tiden</h3><p>Faktisk Planday-lønomkostning som andel af faktisk omsætning eller forecast. Dage uden komplette løn- og omsætningstal udelades.</p></div>
  </div>
  <div id="staffing-cost-chart" class="chart"></div>
</section>

<div class="details-grid staffing-exceptions-grid">
  <section><div class="section-heading"><div><h3>Lønprocent for høj</h3><p>Under 800 kr. i omsætning pr. planlagt medarbejdertime.</p></div></div><div id="staffing-high" class="staffing-exceptions"></div></section>
  <section><div class="section-heading"><div><h3>Lønprocent for lav</h3><p>Over 800 kr. pr. time; kan indikere for lav bemanding.</p></div></div><div id="staffing-low" class="staffing-exceptions"></div></section>
</div>

```js
import {createStaffingReport} from "./components/staffing.js";
const staffing = await FileAttachment("./data/staffing.json").json();
createStaffingReport(staffing);
```
