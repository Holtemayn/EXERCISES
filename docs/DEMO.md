# GastroPilot AI-demo

Demoens produktnavn er **GastroPilot AI** med beskrivelsen **AI-BI til
restauration**. Den viste virksomhed er den fiktive **Café Aurora, København**.
Ingen af navnene stammer fra produktionskunden.

## Isolation

Demoen er en separat, statisk Railway-service bygget fra `demo`-branchen med
`Dockerfile.demo`. Docker-buildet genererer en ny DuckDB fra kode og bygger
Observable-siderne til statiske filer. Runtime-imaget er et lille Nginx Alpine-
image, som kun indeholder de byggede webfiler og en statisk serverkonfiguration.

Demoen har derfor:

- ingen kopi af produktionsdatabasen eller Railway-volume;
- ingen OnlinePOS- eller Planday-klient i runtime-imaget;
- ingen forecastmodel, scheduler eller daglig pipeline;
- ingen mail-, webhook- eller skriveintegrationer;
- en opstartsblokering, hvis kendte produktions-/integrationsvariable findes;
- en tydelig `DEMO`-markering på alle sider.

Brug et separat Railway-projekt for at undgå delte variable, services og
volumes ved en fejl. Nye Railway-services kan ikke længere tage den gamle
Config as Code-funktion i brug. Deploymentindstillingerne sættes derfor direkte
på demo-servicen, mens `Dockerfile.demo` fortsat er den versionerede build- og
runtime-definition.

## Opdatér demo-data

Demo-data er deterministiske. Skæringsdatoen styres af `DEMO_AS_OF_DATE`; samme
dato giver samme sæson-, uge- og timeprofil. `DEMO_FORWARD_DAYS=400` giver lidt
mere end ét års syntetisk dags- og daypart-forecast. Vagtplanens datagrundlag
styres af `CAFECASTER_SCHEDULE_HORIZON_DAYS=400`, mens den særskilte korttids-
forecastside fortsat viser de operationelt relevante første 15 dage. Kør lokalt
fra repositoryroden:

```bash
DEMO_MODE=true \
DEMO_FORWARD_DAYS=400 \
CAFECASTER_DB_PATH="$PWD/data/demo-cafecaster.duckdb" \
CAFECASTER_FORECAST_PATH="$PWD/data/demo-forecast.json" \
python scripts/generate_demo_data.py

DEMO_MODE=true \
CAFECASTER_SCHEDULE_HORIZON_DAYS=400 \
CAFECASTER_DB_PATH="$PWD/data/demo-cafecaster.duckdb" \
CAFECASTER_FORECAST_PATH="$PWD/data/demo-forecast.json" \
npm --prefix dashboard run build

python scripts/assert_demo_build_safe.py dashboard/dist \
  --fingerprints tests/demo_forbidden_fingerprints.json
```

Produkterne, events, lokationen og medarbejder-ID'erne defineres øverst i
`scripts/generate_demo_data.py`. Omsætningen dannes af en årlig sæsonkurve,
ugedagsniveauer, årlig vækst, en stabil daglig variation og eventløft. De samme
funktioner leverer forecast og bemandingsgrundlag. Daypart-forecast summerer til
dagsforecastet, og vagter dimensioneres ud fra samme omsætning og 800 DKK pr.
medarbejdertime.

Når produktionskildens navne eller credentials ændres, kan de irreversible
fingerprints opdateres read-only uden at gemme klartekst:

```bash
python scripts/create_demo_forbidden_fingerprints.py \
  /sikker/sti/cafecaster.duckdb tests/demo_forbidden_fingerprints.json \
  --dotenv /sikker/sti/.env
```

## Railway efter godkendelse

1. Opret et nyt Railway-projekt, fx. `GastroPilot AI Demo`.
2. Opret én service fra GitHub-repositoryet og vælg branchen `demo`.
3. Sæt servicevariablen `RAILWAY_DOCKERFILE_PATH=Dockerfile.demo`, så Railway
   bruger demoens flertrinsbuild.
4. Sæt `DEMO_MODE=true` og eventuelt `DEMO_AS_OF_DATE=2026-09-15`. Tilføj ingen
   andre applikationsvariable.
5. Tilføj ingen database, volume, shared variables eller reference variables.
6. Kontrollér, at `ONLINEPOS_*`, `PLANDAY_*` og `DATABASE_URL` ikke findes.
7. Sæt healthcheck til `/healthz`, timeout til 120 sekunder og restart-policy til
   `On Failure` med højst tre genstarter.
8. Aktivér Railway Serverless og redeploy, så servicen sover efter cirka 5–10 minutter uden
   outbound trafik og ikke bruger compute, mens den er inaktiv.
9. Brug én replica og start med højst 0,25 vCPU og 128 MB RAM som servicegrænser;
   hæv kun grænserne, hvis Railway-metrics viser behov.
10. Deaktivér PR-/ephemeral deployments for demoen, så branches ikke opretter
    ekstra betalende kopier.
11. Deploy uden domæne, verificér den indbyggede build-/leakagescan og Railways
    `/healthz`-kontrol, generér derefter et separat offentligt domæne og kør
    straks den eksterne endpoint-/leakagescan.

Railway har ikke en generel kontakt til at deaktivere al outbound IPv4. Det er
derfor applikationsarkitekturen, der håndhæver isolation: runtime-imaget
indeholder kun Nginx og de færdigbyggede statiske filer, ingen integrationskode,
credentials, database eller scheduler. Outbound IPv6 og statisk outbound-IP
skal forblive deaktiveret.

Serverless giver et kort cold start, og første request kan i sjældne tilfælde få
502. Åbn derfor demo-URL'en og genindlæs den kort før en præsentation. Nginx
sender ingen baggrundstrafik og kan derfor falde i sleep som forventet.

Railway afregner kørende RAM og CPU pr. minut. Der er ingen demo-volume og derfor
ingen storagebetaling; statiske assets er små, så egress er også begrænset. Et
workspace-hard-limit gælder hele workspace og kan lukke produktionen. Sæt derfor
ikke et lavt hard limit uden at medregne den eksisterende produktionsservice;
brug i stedet en passende workspace-emailadvarsel og demoens servicegrænser.

## Automatiske kontroller

- `tests/test_demo.py` kontrollerer demo-guard, credential-afvisning,
  forecast/daypart-afstemning og realistiske mønstre.
- `scripts/assert_demo_build_safe.py` scanner den byggede demo for kendte
  produktionsidentifikatorer, credentials, integrationsendpoints og forbudte
  databasemodel-filtyper. Klartekstbloklisten afviser desuden de tidligere
  kunde- og produktnavne, også hvis de dukker op i skjulte assets eller metadata.
- `tests/demo_forbidden_fingerprints.json` indeholder kun SHA-256-fingerprints,
  aldrig kundenavne, produktnavne eller credentials i klartekst.

## Resterende risici

- Nye identifikatorfelter i fremtidige datakilder kræver, at fingerprintlisten
  udvides.
- Et forkert Railway-projekt kan stadig få variable tilføjet manuelt; runtime-
  isolation og fraværet af integrationskode reducerer denne risiko.
- Tredjepartsfonts hentes fra Google Fonts. De er ikke en produktionsintegration,
  men kan self-hostes, hvis demoen skal have helt lukket outbound adgang i
  browseren.
- Serverless medfører cold start; varm demoen op før en præsentation.
