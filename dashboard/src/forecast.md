---
toc: false
---

# CafeCaster

<nav class="report-nav" aria-label="Rapporter">
  <a href="/">Daglig rapport</a>
  <a href="/months">Månedsrapport</a>
  <a href="/weeks">Ugerapport</a>
  <a href="/events">Events / ferier</a>
  <a class="active" href="/forecast">Forecast</a>
  <a href="/staffing">Bemanding</a>
</nav>

<div class="dashboard-heading">
  <div><div class="eyebrow">16-dages prognose</div><h2 id="forecast-title">Forecastkalender</h2></div>
  <div id="forecast-coverage" class="freshness"></div>
</div>

<div id="forecast-summary" class="forecast-summary" aria-live="polite"></div>

<section aria-labelledby="forecast-calendar-title">
  <div class="section-heading forecast-section-heading">
    <div><h3 id="forecast-calendar-title">Forventet dagsomsætning</h3><p>XGBoost er produktionskandidat; TFT kører parallelt som challenger. Vælg en dag for detaljer.</p></div>
    <div class="forecast-legend" aria-label="Modeller"><span><i class="xgb"></i>XGBoost</span><span><i class="tft"></i>TFT</span></div>
  </div>
  <div id="forecast-calendar" class="forecast-calendar"></div>
</section>

<div id="forecast-detail" class="forecast-detail" aria-live="polite"></div>

<section class="forecast-note" aria-labelledby="forecast-method-title">
  <h3 id="forecast-method-title">Sådan skal forecastet læses</h3>
  <p>Begge modeller bruger det seneste Open-Meteo-vejr, kalender, ferieperioder og historisk cafétrend. Registrerede eventdage vises som baselineprognoser: en særlig eventeffekt er ikke automatisk lagt oveni. Forskellen mellem modellerne er modelusikkerhed, ikke et statistisk konfidensinterval.</p>
</section>

```js
import {createForecastCalendar} from "./components/forecast.js";
const forecast = await FileAttachment("./data/forecast.json").json();
createForecastCalendar(forecast);
```
