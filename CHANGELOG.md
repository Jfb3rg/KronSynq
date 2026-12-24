# Ändringslogg
## 0.2.0-dev
- Beloppen för Transport och Skattereserv kan ändras direkt i månadsöversikten.
- Gemensamt sparkonto för fordonsskatt och linser, fler separata reserver, avstämning, valfri saldouppföljning, sparförslag och tolv månaders prognos.
- Skilda rörelser på lönekontot, sparkontot och i samlat kassaflöde. H14 och H15 kan betalas från samma konto och särredovisas på året.
- Skydd mot dubbelimport från föregående version och möjlighet att flytta tidigare importerade linsräkningar.
- Valutasuffix för EUR, USD och GBP med daterad kurs, lokala alternativ och bevarat underlag i månadsposter.
- Automatisk säkerhetskopia före uppgradering till databasschema 2.
- Utvecklingsversion cd6059a verifierad med 147 tester lokalt och i GitHub Actions, därefter installerad och kontrollerad på Unraid.

## 0.1.0-dev
- Första utvecklingsversionen av KronSynq med svensk månadsbudget, årsvy, avtal, konton, kalkyler och lokal Excel-hantering.
- Förhandsgranskning, urval, komplettering och ångra vid månadsbyte. Ursprunglig förfallodag återkommer efter korta månader.
- Separat faktiskt kassaflöde, årsprognos, betalningsfilter, synlig kalender och kompakt mobilredigering.
- Skydd för senare ändringar vid ångra, lika namngivna rader och Excel-återimport av sparande, lån och övriga reserver.
- Isolerad utvecklingsavbild, Compose, Unraid-mall och automatiska prov på dev.
- Granskning med Claude Code följdes av skydd mot inaktuella importer och dubbelräkning av avtal. Återkommande kreditkortsbetalningar behålls och reservkurser gäller bara aktuellt debiteringsdatum.
- Första utvecklingsleveransen f881439 verifierad med 127 tester i Actions, anonym registerhämtning och containerbyte på Unraid.
