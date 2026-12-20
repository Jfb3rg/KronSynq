# Ändringslogg
## 0.1.0-dev
- Första utvecklingsversionen av KronSynq med svensk månadsbudget, årsvy, avtal, konton, kalkyler och lokal Excel-hantering.
- Förhandsgranskning, urval, komplettering och ångra vid månadsbyte. Ursprunglig förfallodag återkommer efter korta månader.
- Separat faktiskt kassaflöde, årsprognos, betalningsfilter, synlig kalender och kompakt mobilredigering.
- Skydd för senare ändringar vid ångra, lika namngivna rader och Excel-återimport av sparande, lån och övriga reserver.
- Isolerad utvecklingsavbild, Compose, Unraid-mall och automatiska prov på dev.
- Granskning med Claude Code följdes av skydd mot inaktuella importer och dubbelräkning av avtal. Återkommande kreditkortsbetalningar behålls och reservkurser gäller bara aktuellt debiteringsdatum.
- Första utvecklingsleveransen f881439 verifierad med 127 tester i Actions, anonym registerhämtning och containerbyte på Unraid.
