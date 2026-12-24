# KronSynq 0.2.0-dev

## Utveckling 2026-12-24
Samlat konto för fordonsskatt och linser, redigerbara avsättningar, avstämning, reservprognos och valutainmatning. Claude Opus skrev kursmodulen och 14 tester samt granskade integrationen. Sammanfogning av äldre import och uppdelning av betalningar i Excel har särskilda prov. Kursuppslag vid uttryckligt valutasuffix är på som förval och kan stängas av. Samtliga 147 lokala prov godkända. Docker-byte från 0.1.0-dev testat med fiktiv databas och automatisk kopia.

## Verifierad utvecklingsleverans 2026-12-24
[Actions 51496951781](https://github.com/Jfb3rg/KronSynq/actions/runs/51496951781) godkände 147 tester och byggde cd6059a9aed3015a615c68fb9fd24d6d425e70c2. Revisionsetiketten och dev pekade vid leveransen på `ghcr.io/jfb3rg/kronsynq@sha256:c8cced0ddd04455b34ea462b78a9edf39cb4f8063919485a28935d4b259630a5`. Anonym hämtning och kontrollsummor för programfilerna verifierade. Unraid kör denna avbild med beständig lagring. Säkerhetskopia validerad före bytet. Automatisk migreringskopia, schema 2, databasintegritet, filrättigheter, hälsokontroll, inloggningsvy och nekad obehörig åtkomst verifierade efter bytet.

## Tidigare leverans
Utvecklingsgren dev från 53d2ce4. Main och stabil publicering väntar på användarens godkännande.
Alla fyra underlag och GUI-rapporter granskade. 8313 är bas med 45 godkända ursprungliga prov. Claude Code skrev 74 regressionstester. Sju brister från basen rättades. Vid granskningen av integrerad kod identifierades ytterligare fyra fall kring kort, avtal, import och reservkurs. Alla har fått rättningar och tester. Lokal helkörning med Chromium gav 127 godkända prov utan undantag. Fiktiv arbetsbok, ändrad Excel-cell, återställning och beständig lagring efter containerbyte provade på Debian. GUI-rapport finns utanför Git.

## Verifierad utvecklingsleverans 2026-12-21
[Actions 50695211145](https://github.com/Jfb3rg/KronSynq/actions/runs/50695211145) körde 127 godkända tester och byggde f881439a00398aa436fa5ed92e74715571621bce. Både dev och revisionsetiketten pekade vid leveransen på `ghcr.io/jfb3rg/kronsynq@sha256:9c11477a30072ffe9d176b275a626556250806213d1356805c04079e097e125f`. Anonym hämtning verifierad. Unraid körde då avbilden låst till denna digest. OCI-revision, hälsokontroll, beständig databas efter containerbyte, filrättigheter, nekad obehörig åtkomst och första kontovyn är verifierade. Inget konto skapades på servern.

## Granskning 2026-12-24
Koden i 4bad661 granskades tillsammans med Claude Code. Samtliga 147 befintliga tester godkändes. Extra prov med fiktiva data visade avvikelser vid komplettering av avsättningar, återimport av kortköp, ändrad Excel-layout, sammanfogning, tomma blad, ångra efter avstämning, bokföring av kalkyl, kreditkortsfakturor och filtrering. Rapport och reproducerbara prov finns utanför Git under granskning-4bad661 i den lokala GUI-katalogen. Inga rättningar eller driftändringar har genomförts i denna granskning.

## Nästa steg
Prioritera testfall för dubbelräkning, överhoppade rader, tomma månadsblad och saldon innan nya funktioner införs. Förenkla månadsvyn så att avsättning och saldo är lätta att skilja åt.
Prova ändring av Transport och Skattereserv, betalning från sparkonto, eventuell flytt av äldre linsräkningar och valutainmatning på fysisk mobil. Kursuppslag har provats med simulerade svar. Ingen verklig kurstjänst eller avisering anropades under testerna. Se README för avgränsningar. Listning i Unraid Apps återstår. Invänta användarprov och godkännande före sammanslagning till main och stabil publicering.
