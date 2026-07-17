---
toc: false
---

# CafeCaster

<nav class="report-nav" aria-label="Rapporter">
  <a href="/">Salgsrapport</a>
  <a href="/forecast">Forecast</a>
  <a href="/staffing">Bemanding</a>
  <a class="active" href="/schedule">Vagtplan</a>
</nav>

<div class="dashboard-heading">
  <div><div class="eyebrow">Optimal bemandingsplan</div><h2>Vagtplan</h2></div>
</div>

<section class="schedule-intro">
  <div><h3>Planlæg efter det forventede timesalg</h3><p>Planen fordeler dagsforecastet efter de seneste 12 ugers POS-mønster for samme ugedag. Hver foreslået vagt er mindst 4 og højst 8 timer.</p></div>
  <div class="schedule-controls" aria-label="Vagtplansindstillinger">
    <div class="schedule-horizon"><button type="button" data-schedule-horizon="14" aria-pressed="true">14 dage · forecast og vejr</button><button type="button" data-schedule-horizon="84" aria-pressed="false">12 uger · langtidsplan</button></div>
    <label>Omsætning pr. medarbejdertime <strong id="schedule-target-value"></strong><input id="schedule-target" type="range" min="400" max="1200" step="50"></label>
  </div>
</section>

<div id="schedule-calendar" aria-live="polite"></div>
<section id="schedule-detail" class="schedule-detail" aria-live="polite"></section>

<section class="forecast-note"><h3>Sådan beregnes planen</h3><p>Forecastet fordeles på åbningstimerne kl. 08–22 med caféens faktiske POS-profil for den relevante ugedag. Timebehovet er det højeste af omsætning divideret med det valgte mål og minimumsbemandingen. Algoritmen indsætter vagter på 4–8 timer og minimerer betalte timer, mens hver time dækkes.</p><h3>Sådan beregnes det naive forecast</h3><div class="schedule-naive-evaluation"><span>MAE for det naive forecast · 2026 fra 1. marts</span><strong id="schedule-naive-mae"></strong><small id="schedule-naive-mae-context"></small></div><p>MAE er den gennemsnitlige absolutte forskel mellem forecastet og den faktiske dagsomsætning. Beregningen bruger afsluttede salgsdage fra 1. marts 2026 og sammenligningsdata fra tidligere hele kalenderår. Januar er udeladt, fordi caféen var lukket, og februar er udeladt som en atypisk åbningsmåned.</p><p>Efter de første 14 dage bruger 12-ugersplanen sammenlignelige POS-dage fra tidligere hele kalenderår. For hvert historisk år finder den samme ugedag omkring den kommende kalenderdato og tager et sæsonvindue på syv ugedage: tre uger før, den tilsvarende uge og tre uger efter. Med tre historiske år giver det op til 21 sammenlignelige salgsdage.</p><p>For hver ugedag beregnes samtidig den typiske årlige vækst i den gennemsnitlige dagsomsætning fra år til år. Væksten begrænses af et sæsonloft: 18 % om foråret, 10 % om sommeren, 12,5 % om efteråret og 15 % om vinteren. Hver historisk salgsdag fremskrives til forecaståret med den laveste af ugedagsvæksten og sæsonloftet. Prognosen sættes til 40-percentilen af de fremskrevne værdier i stedet for gennemsnittet, så høje enkeltdage ikke løfter grundplanen lige så meget. Dagsbeløbet fordeles derefter på kl. 08–22 efter POS-timeprofilen for samme ugedag fra de seneste 12 uger.</p><p>Det naive forecast tager højde for sæson, ugedag og historisk vækst, men ikke særskilt for kommende vejr, events eller ferier. Det skal derfor stadig betragtes som et konservativt kapacitetsestimat, som kan løftes af det korte vejrbaserede forecast.</p></section>

```js
import {createSchedule} from "./components/schedule.js";
const schedule = await FileAttachment("./data/schedule.json").json();
createSchedule(schedule);
```
