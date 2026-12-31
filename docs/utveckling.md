# Utveckling

## Tillfälliga tester på Debian

```sh
python3 -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt -r requirements-dev.txt
python -m playwright install chromium
tools/test-local.sh
```

Testerna körs i en tillfällig kopia av den lokala committen med en fiktiv arbetsbok, tillfälliga databaser och lokala portar. Skriptet städar efter sig när provet avslutas. Använd `tools/test-local.sh --staged` för att testa det som förberetts med git add. Lägg till exempelvis `tests.test_unraid` för att köra bara en testmodul.

## Från main till latest

Arbeta på main. Höj programversionen i app/server.py och Dockerfile och uppdatera ändringsloggen vid godkända programändringar. Efter lokala prov kör GitHub Actions hela sviten när avbildens källor ändras. Den nya avbilden provas med tom datamapp och publiceras först med ett nytt versionsnummer. Efter kontroll av publik åtkomst och aktuell revision uppdateras latest. En ändrad installationsguide påverkar inte avbilden.

## Automatiska GitHub-utgåvor

Skriv versionsinformationen i `tools/release/versionsinformation.md` i samma commit som programändringen. Använd en unik rubrik som `## v1.2.3`. Ta med de gemensamma råden under `## Uppdatera`. Granska text och bilagor före push. Kontrollera urvalet lokalt med `bash tools/release/versionsinformation.sh v1.2.3` för motsvarande version.

Efter godkända tester och publicering på main kontrollerar arbetsflödet att versionsavbilden och `latest` har samma digest, rätt version och rätt revision. Därefter skapas Git-taggen och en stabil GitHub-utgåva med den aktuella versionens ändringar, uppdateringsråd, avbildens digest, Unraid-mall, ikon och MIT-licens. Enbart dokumentation eller ändringar av arbetsflöden skapar ingen utgåva.

Om avbilden publicerades men utgåvan saknas kan du köra om det misslyckade jobbet i GitHub Actions. Du kan även starta **KronSynq på main** från main med aktuell version inklusive v. Då körs testerna igen och bilagorna hämtas från avbildens revision. Efterföljande dokumentationsändringar går bra. Ändrad programkod, olika avbilder eller en tagg på fel revision stoppar publiceringen. Befintliga utgåvor och taggar skrivs aldrig över.

## Installationsprov

Arbetsflödet `installation.yml` kontrollerar installationen oberoende av publiceringen. Ändringar i enbart installationsfilerna kör installationsprov, kontrollerar låsta revisioner och validerar Compose. Flödet har läsrätt och saknar publiceringssteg. Vid en samtidig programändring gäller även det vanliga flödet på main.

Vid uppgraderingsprov, skapa fiktiva månader på var sin sida av ett årsskifte med den äldre versionen. Jämför historik, konton, månadsbelopp och årssummor efter containerbyte och efter återställning. Prova standardmapp och separat kopiemapp samt en tom installation med tillfälligt konto. Använd bara tillfälliga lokala containrar och isolerade kataloger.

Kör `bash -n install-unraid.sh` och `python -m unittest tests.test_unraid -v`. Testerna använder isolerade kataloger, fiktiva Docker-svar och lokala kopior av XML-filerna. Kontrollera även att de publika mallarnas SHA-256 stämmer.

Förnya alltid den låsta revisionslänken och kontrollsumman i README efter en ändring av skriptet. Lägg själva skriptet i en egen commit innan dokumentationen uppdateras. Kontrollera att anvisningarna går att följa från en ren installation med fiktiva uppgifter. Förbered aldrig en befintlig installation på nytt.

För att bygga om PNG-ikonen från `static/icon.svg`, installera testverktygen och kör `python -m tools.render_icon`.
