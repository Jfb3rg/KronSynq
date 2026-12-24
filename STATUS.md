# KronSynq 0.2.0-dev

## Utveckling 2026-12-24
Samlat konto för fordonsskatt och linser, redigerbara avsättningar, avstämning, reservprognos och valutainmatning. Claude Opus skrev kursmodulen och 14 tester samt granskade integrationen. Sammanfogning av äldre import och uppdelning av betalningar i Excel har särskilda prov. Kursuppslag vid uttryckligt valutasuffix är på som förval och kan stängas av. Samtliga 147 lokala prov godkända. Docker-byte från 0.1.0-dev testat med fiktiv databas och automatisk kopia.

## Tidigare leverans
Utvecklingsgren dev från 53d2ce4. Main och stabil publicering väntar på användarens godkännande.
Alla fyra underlag och GUI-rapporter granskade. 8313 är bas med 45 godkända ursprungliga prov. Claude Code skrev 74 regressionstester. Sju brister från basen rättades. Vid granskningen av integrerad kod identifierades ytterligare fyra fall kring kort, avtal, import och reservkurs. Alla har fått rättningar och tester. Lokal helkörning med Chromium gav 127 godkända prov utan undantag. Fiktiv arbetsbok, ändrad Excel-cell, återställning och beständig lagring efter containerbyte provade på Debian. GUI-rapport finns utanför Git.

## Verifierad utvecklingsleverans 2026-12-21
[Actions 50695211145](https://github.com/Jfb3rg/KronSynq/actions/runs/50695211145) körde 127 godkända tester och byggde f881439a00398aa436fa5ed92e74715571621bce. Både dev och revisionsetiketten pekade vid leveransen på `ghcr.io/jfb3rg/kronsynq@sha256:9c11477a30072ffe9d176b275a626556250806213d1356805c04079e097e125f`. Anonym hämtning verifierad. Unraid kör avbilden låst till denna digest. OCI-revision, hälsokontroll, beständig databas efter containerbyte, filrättigheter, nekad obehörig åtkomst och första kontovyn är verifierade. Inget konto skapades på servern.

## Nästa steg
Invänta användarprov och godkännande före stabil publicering. Prova särskilt verklig mobil, månadsbyte och Excel-mappning. Se README för avgränsningar. Inga privata kalkyler, externa valutaanrop eller riktiga aviseringar användes. Listning i Unraid Apps återstår.
