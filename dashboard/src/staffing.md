---
toc: false
---

# CafeCaster

<nav class="report-nav" aria-label="Rapporter">
  <a href="/">Daglig rapport</a>
  <a href="/months">Månedsrapport</a>
  <a href="/weeks">Ugerapport</a>
  <a href="/events">Events / ferier</a>
  <a href="/forecast">Forecast</a>
  <a class="active" href="/staffing">Bemanding</a>
</nav>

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
    <div><h3 id="staffing-chart-title">Omsætning pr. medarbejdertime</h3><p>Historik bruger faktisk omsætning; fremtidige dage bruger forecast, når det findes. Dagsrytmen viser omsætning pr. medarbejdertime i hvert tidsrum. Målet er 600 kr. pr. time.</p></div>
  </div>
  <div id="staffing-daily-chart" class="chart"></div>
</section>

<div id="staffing-summary" class="selected-summary" aria-live="polite"></div>

<section id="staffing-parts-section">
  <div class="section-heading"><div><h3>Bemanding gennem dagen</h3><p>Vælg eller fravælg et tidsrum. Vagttimer er korrigeret for Planday-pauser.</p></div></div>
  <div id="staffing-parts" class="staffing-parts"></div>
</section>

<div class="details-grid staffing-exceptions-grid">
  <section><div class="section-heading"><div><h3>Lønprocent for høj</h3><p>Under 600 kr. i omsætning pr. planlagt medarbejdertime.</p></div></div><div id="staffing-high" class="staffing-exceptions"></div></section>
  <section><div class="section-heading"><div><h3>Lønprocent for lav</h3><p>Over 600 kr. pr. time; kan indikere for lav bemanding.</p></div></div><div id="staffing-low" class="staffing-exceptions"></div></section>
</div>

```js
import {createStaffingReport} from "./components/staffing.js";
const staffing = await FileAttachment("./data/staffing.json").json();
createStaffingReport(staffing);
```
