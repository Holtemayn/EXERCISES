---
toc: false
---

# GastroPilot AI

<nav class="report-nav" aria-label="Rapporter">
  <a href="/">Salgsrapport</a>
  <a href="/forecast">Forecast</a>
  <a href="/staffing">Bemanding</a>
  <a class="active" href="/schedule">Vagtplan</a>
  <a href="/udfyld-vagtplan">Udfyld vagtplan</a>
</nav>

<aside class="demo-banner" role="note"><strong>DEMO</strong><span>Café Aurora, København · AI-BI til restauration · Syntetiske demo-data</span></aside>

<div class="dashboard-heading">
  <div><div class="eyebrow">Optimal bemandingsplan</div><h2>Vagtplan</h2></div>
</div>

<section class="schedule-intro">
  <div><h3>Planlæg efter det forventede timesalg</h3><p>Planen fordeler dagsforecastet efter de seneste 12 ugers POS-mønster for samme ugedag. Hver foreslået vagt er 6 eller 8 hele timer. Der er altid mindst to medarbejdere på arbejde, og planen foretrækker underbemanding frem for overbemanding.</p></div>
  <div class="schedule-controls" aria-label="Vagtplansindstillinger">
    <div class="schedule-horizon"><button type="button" data-schedule-horizon="14" aria-pressed="true">14 dage · forecast og vejr</button><button type="button" data-schedule-horizon="84" aria-pressed="false">12 uger · langtidsplan</button><button type="button" data-schedule-horizon="365" aria-pressed="false">12 måneder · syntetisk plan</button></div>
    <label>Omsætning pr. medarbejdertime <strong id="schedule-target-value"></strong><input id="schedule-target" type="range" min="400" max="1200" step="50"></label>
  </div>
</section>

<div id="schedule-calendar" aria-live="polite"></div>
<section id="schedule-detail" class="schedule-detail" aria-live="polite"></section>

<section class="schedule-fill-panel" aria-labelledby="schedule-fill-title">
  <div><div class="eyebrow">Udfyld vagtplan</div><h3 id="schedule-fill-title">Lav planen fra første tomme dag</h3><p id="schedule-fill-start"></p><p>Modulet finder den første dag med 0 planlagte timer og beregner derefter op til 12 uger med de aktive regler. Den fulde forhåndsvisning viser hver uge, dag og konkret vagt.</p></div>
  <button id="schedule-fill-button" type="button">Åbn fuld forhåndsvisning</button>
  <div id="schedule-fill-result" class="schedule-fill-result" aria-live="polite"></div>
</section>

<section class="schedule-rules-panel" aria-labelledby="schedule-rules-title">
  <div class="schedule-rules-heading"><div><div class="eyebrow">Modelregler</div><h3 id="schedule-rules-title">Regler for vagtforslaget</h3></div><p>De to hårde regler er, at der altid skal være mindst 2 medarbejdere på arbejde, og at hver foreslået vagt skal være præcis 6 eller 8 hele timer. Reglerne gælder i både 14-dagesplanen og 12-ugersplanen.</p></div>
  <dl class="schedule-rule-grid">
    <div><dt>Minimumsbemanding</dt><dd>Der skal altid være mindst 2 medarbejdere på arbejde i alle åbningstimer.</dd></div>
    <div><dt>Åbningstid</dt><dd>Kl. 08–23.</dd></div>
    <div><dt>Vagtlængder</dt><dd>En foreslået vagt må kun være præcis 6 eller 8 hele timer.</dd></div>
    <div><dt>Start og slut</dt><dd>Vagter starter og slutter på hele klokkeslæt.</dd></div>
    <div><dt>Standardmål</dt><dd>800 kr. i omsætning pr. medarbejdertime.</dd></div>
    <div><dt>Justerbart mål</dt><dd>400–1.200 kr. pr. medarbejdertime i trin på 50 kr.</dd></div>
    <div><dt>Timebehov</dt><dd>Forecastet timesalg divideres med det valgte mål og rundes op til hele medarbejdere. Behovet kan aldrig sættes lavere end 2.</dd></div>
    <div><dt>Maksimal overbemanding</dt><dd>Som udgangspunkt højst 20 % over timebehovet. Ved minimumsbemanding må én kort overlapstime bruges, når 6/8-timersreglen kræver det.</dd></div>
    <div><dt>Prioritering</dt><dd>Minimum 2 medarbejdere og vagtlængder på 6 eller 8 timer håndhæves først. Derefter straffes overbemanding 25 % hårdere end underbemanding.</dd></div>
    <div><dt>Kort plan</dt><dd>De første 14 dage bruger XGBoost-forecastet og den tilgængelige vejrudsigt.</dd></div>
    <div><dt>Lang plan</dt><dd>Op til 12 måneder bruger det konservative syntetiske langtidsforecast baseret på sammenlignelige ugedage, sæsonkurven og sæsonens vækstloft.</dd></div>
    <div><dt>Planday-sammenligning</dt><dd>Kun bemandede vagter med start- og sluttid medregnes. Åbne vagter uden medarbejder udelades.</dd></div>
    <div><dt>Omkostning</dt><dd>Planday bruger registreret lønomkostning, mens forslaget bruger den gennemsnitlige historiske timepris.</dd></div>
    <div><dt>Medarbejderfordeling</dt><dd>Forslaget beregner antal og tider, men tildeler endnu ikke vagterne til konkrete medarbejdere.</dd></div>
  </dl>
  <p class="schedule-rules-limit"><strong>Ikke indregnet endnu:</strong> medarbejdernes tilgængelighed, kompetencer, kontrakttimer, pauser, hviletid og individuelle arbejdsregler.</p>
</section>

<section class="forecast-note"><h3>Sådan beregnes planen</h3><p>Forecastet fordeles på åbningstimerne kl. 08–23 med caféens faktiske POS-profil for den relevante ugedag. Først håndhæves de to hårde regler: Der skal altid være mindst 2 medarbejdere på arbejde, og hver foreslået vagt skal være præcis 6 eller 8 hele timer med start og slut på hele klokkeslæt. Derefter sammenholdes timebehovet med omsætningen og det valgte mål pr. medarbejdertime. Overbemanding må som udgangspunkt ikke overstige 20 % af behovet i den enkelte time; ved minimumsbemanding kan én kort overlapstime dog være nødvendig for at overholde 6/8-timersreglen. Overbemanding straffes hårdere end underbemanding.</p><h3>Sådan beregnes det naive forecast</h3><div class="schedule-naive-evaluation"><span>MAE for det naive forecast · 2026 fra 1. marts</span><strong id="schedule-naive-mae"></strong><small id="schedule-naive-mae-context"></small></div><p><strong>Sådan læses tallene:</strong> MAE fortæller, hvor mange kroner forecastet i gennemsnit rammer ved siden af pr. dag, uanset om forecastet er for højt eller for lavt. Skævheden fortæller retningen efter over- og undervurderinger har udlignet hinanden. En negativ skævhed betyder derfor, at forecastet samlet set ligger for lavt. Det er bevidst: langtidsplanen skal være konservativ, så vi ikke binder for mange medarbejdertimer på usikkert salg.</p><p>Strategien er, at hvis 14-dagesforecastet senere melder godt vejr og dermed højere forventet salg, skal der findes flere medarbejdere til de berørte vagter.</p><p>Beregningen bruger afsluttede salgsdage fra 1. marts 2026 og sammenligningsdata fra tidligere hele kalenderår. Januar er udeladt, fordi caféen var lukket, og februar er udeladt som en atypisk åbningsmåned.</p><p>Efter de første 14 dage bruger 12-ugersplanen sammenlignelige POS-dage fra tidligere hele kalenderår. For hvert historisk år finder den samme ugedag omkring den kommende kalenderdato og tager et sæsonvindue på syv ugedage: tre uger før, den tilsvarende uge og tre uger efter. Med tre historiske år giver det op til 21 sammenlignelige salgsdage.</p><p>For hver ugedag beregnes samtidig den typiske årlige vækst i den gennemsnitlige dagsomsætning fra år til år. Væksten begrænses af et sæsonloft: 18 % om foråret, 10 % om sommeren, 12,5 % om efteråret og 15 % om vinteren. Hver historisk salgsdag fremskrives til forecaståret med den laveste af ugedagsvæksten og sæsonloftet. Prognosen sættes til 40-percentilen af de fremskrevne værdier i stedet for gennemsnittet, så høje enkeltdage ikke løfter grundplanen lige så meget. Dagsbeløbet fordeles derefter på kl. 08–23 efter POS-timeprofilen for samme ugedag fra de seneste 12 uger.</p><p>Det naive forecast tager højde for sæson, ugedag og historisk vækst, men ikke særskilt for kommende vejr, events eller ferier. Det skal derfor stadig betragtes som et konservativt kapacitetsestimat, som kan løftes af det korte vejrbaserede forecast.</p></section>

```js
import {createSchedule} from "./components/schedule.js";
const schedule = await FileAttachment("./data/schedule.json").json();
createSchedule(schedule);
```
