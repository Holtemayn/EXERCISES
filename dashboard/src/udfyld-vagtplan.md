---
toc: false
---

# GastroPilot AI

<nav class="report-nav" aria-label="Rapporter">
  <a href="/">Salgsrapport</a>
  <a href="/forecast">Forecast</a>
  <a href="/staffing">Bemanding</a>
  <a href="/schedule">Vagtplan</a>
  <a class="active" href="/udfyld-vagtplan">Udfyld vagtplan</a>
</nav>

<aside class="demo-banner" role="note"><strong>DEMO</strong><span>Café Aurora, København · AI-BI til restauration · Syntetiske demo-data</span></aside>

<div class="dashboard-heading">
  <div><div class="eyebrow">12 ugers forhåndsvisning</div><h2>Udfyld vagtplan</h2><p>Planen starter på den første dag med 0 planlagte timer og viser hver uge, dag og foreslået vagt.</p></div>
</div>

<section class="fill-schedule-controls" aria-label="Indstillinger for vagtplan">
  <label>Omsætning pr. medarbejdertime <strong id="fill-schedule-target-value"></strong><input id="fill-schedule-target" type="range" min="400" max="1200" step="50"></label>
  <p><strong>Kun forhåndsvisning.</strong> Planen er ikke skrevet til Planday. Alle vagter er 6 eller 8 hele timer, og der planlægges altid mindst 2 medarbejdere i åbningstiden.</p>
</section>

<div id="fill-schedule-summary" class="fill-schedule-summary" aria-live="polite"></div>
<div id="fill-schedule-weeks" class="fill-schedule-weeks" aria-live="polite"></div>

```js
import {createFillSchedule} from "./components/fill-schedule.js";
const schedule = await FileAttachment("./data/schedule.json").json();
createFillSchedule(schedule);
```
