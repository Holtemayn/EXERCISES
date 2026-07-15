---
toc: false
---

# CafeCaster

<nav class="report-nav" aria-label="Rapporter">
  <a href="/">Salgsrapport</a>
  <a href="/events">Events / ferier</a>
  <a class="active" href="/forecast">Forecast</a>
  <a href="/staffing">Bemanding</a>
</nav>

<div class="dashboard-heading">
  <div><div class="eyebrow">15-dages prognose</div><h2 id="forecast-title">Forecastkalender</h2></div>
  <div id="forecast-coverage" class="freshness"></div>
</div>

<div id="forecast-summary" class="forecast-summary" aria-live="polite"></div>

<section aria-labelledby="forecast-calendar-title">
  <div class="section-heading forecast-section-heading">
    <div><h3 id="forecast-calendar-title">Forventet dagsomsætning</h3><p>Hovedforecast-XGB vises sammen med Sommer-XGB i sommersæsonen og TFT-alternativet. Vælg en dag for detaljer.</p></div>
    <div class="forecast-legend" aria-label="Modeller"><span><i class="xgb"></i>Hovedforecast-XGB</span><span><i class="summer-xgb"></i>Sommer-XGB</span><span><i class="tft"></i>TFT-alternativ</span></div>
  </div>
  <div id="forecast-calendar" class="forecast-calendar"></div>
</section>

<section class="forecast-comparison-section" aria-labelledby="forecast-comparison-title">
  <div class="section-heading forecast-section-heading">
    <div><h3 id="forecast-comparison-title">De tre forecasts sammenlignet</h3><p>Søjlerne viser modellernes forventede dagsomsætning side om side for hver af de 15 dage.</p></div>
    <div class="forecast-legend" aria-label="Modeller"><span><i class="xgb"></i>Hovedforecast-XGB</span><span><i class="summer-xgb"></i>Sommer-XGB</span><span><i class="tft"></i>TFT-alternativ</span></div>
  </div>
  <div id="forecast-comparison-chart" class="forecast-comparison-chart"></div>
</section>

<div id="forecast-detail" class="forecast-detail" aria-live="polite"></div>

<section class="forecast-staffing-section" aria-labelledby="forecast-staffing-title">
  <div class="section-heading">
    <div>
      <h3 id="forecast-staffing-title">Optimal vagtplan fra forecastet</h3>
      <p>Sammenlign forecastbehovet ved 800 kr. pr. medarbejdertime med timerne planlagt i Planday. Vagtforslaget kombinerer vagterne 08–12, 08–16, 12–16, 12–20 og 16–22.</p>
    </div>
  </div>
  <div id="forecast-staffing-plan" aria-live="polite"></div>
</section>

<section class="forecast-history-section" aria-labelledby="forecast-history-title">
  <div class="section-heading forecast-section-heading">
    <div>
      <h3 id="forecast-history-title">Så præcist ramte forecastet</h3>
      <p>Seneste afsluttede salgsdage sammenlignet med XGBoost-prognosen lavet 1, 3 og 10 dage før.</p>
    </div>
    <div class="forecast-history-legend" aria-label="Historiske serier">
      <span><i class="horizon-1"></i>1 dag</span>
      <span><i class="horizon-3"></i>3 dage</span>
      <span><i class="horizon-10"></i>10 dage</span>
      <span><i class="actual"></i>Faktisk</span>
    </div>
  </div>
  <div id="forecast-history-summary" class="forecast-history-summary" aria-live="polite"></div>
  <div id="forecast-history-chart" class="forecast-history-chart"></div>
</section>

<section class="forecast-note" aria-labelledby="forecast-method-title">
  <h3 id="forecast-method-title">Sådan skal forecastet læses</h3>
  <p>Alle tre modeller bruger det seneste Open-Meteo-vejr, kalender, ferieperioder og historisk cafétrend. Den viste gennemsnitlige CV-MAE er gennemsnittet på tværs af modellens tidsserie-folds og kan derfor være lavere end fejlen i en særlig vanskelig, nyere periode. Sommer-XGB er kun beregnet til 15. april–15. september og er trænet på sommerobservationer fra 2022–2026. XGBoost-forklaringerne viser eksakte TreeSHAP-bidrag i kroner omkring modellernes basisniveau. TFT-vægtene viser, hvilke variable og historiske dage netværket fokuserer på; de viser relevans, men ikke en kausal effekt eller retning. Registrerede eventdage vises som baselineprognoser: en særlig eventeffekt er ikke automatisk lagt oveni. Forskellen mellem modellerne er modelusikkerhed, ikke et statistisk konfidensinterval.</p>
</section>

```js
import {createForecastCalendar} from "./components/forecast.js";
const forecast = await FileAttachment("./data/forecast.json").json();
createForecastCalendar(forecast);
```
