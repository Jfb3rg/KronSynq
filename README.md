# <img src="static/kronsynq.png" alt="" width="44"> KronSynq

Svensk månadsbudget på din egen server. Följ inkomster, räkningar, abonnemang och sparande. Du kan börja med en tom månad eller importera din Excel-fil.

[Handbok](docs/handbok.md) · [Stäm av ett konto](docs/handbok.md#stäm-av-kontot-vid-månadens-slut) · [Uppdatering och backup](docs/installation.md#uppdatera) · [Docker Compose](docs/installation.md#docker-compose) · [MIT-licens](LICENSE)

## Installera på Unraid

**Installera den senaste stabila versionen.** KronSynq finns ännu inte under Apps. Du behöver bara kopiera ett kommando. Har du redan KronSynq? Följ [uppdateringsguiden](docs/installation.md#uppdatera) i stället.

### 1. Kopiera kommandot

Öppna **Terminal** överst i Unraid. Klicka på kopieringsknappen i kodrutan, klistra in och tryck **Enter**.

```bash
(f=$(mktemp) && trap 'rm -f -- "$f"' EXIT && curl -qfsS --max-time 45 https://raw.githubusercontent.com/Jfb3rg/KronSynq/3533f13fff9c15a38d97afc66422cc7c1af0249a/install-unraid.sh -o "$f" && echo "9279077535d8a091023cf18c0f2a7fbb9e787f699a103dffe2352d94f49f94e7  $f" | sha256sum -c - && bash "$f")
```

[Installationsskriptet](install-unraid.sh) kontrollerar Docker och port **8316**, lägger till mallen och skapar en tom, privat datamapp. Du startar själv den stabila versionen i nästa steg. Befintliga uppgifter lämnas orörda.

### 2. Installera

När terminalen visar **Klart!** öppnar du **Docker → Add Container**. Välj **kronsynq** under **Template**. Fälten är redan ifyllda.

Kontrollera att **Repository** är `ghcr.io/jfb3rg/kronsynq:latest`. Kontrollera port **8316** och mappen `/mnt/user/appdata/kronsynq`. Klicka på **Apply** och sedan **Done**.

### 3. Öppna KronSynq

Klicka på ikonen för **kronsynq** under **Docker** och välj **WebUI**. Du ska se **Välkommen till KronSynq**. Välj användarnamn och lösenord och klicka på **Skapa konto och logga in**.

Skapa kontot direkt, eftersom den första besökaren kan göra det. Använd ett betrott lokalt nät och håll porten stängd mot internet.

**Om du fastnar** följer du [hjälpen för port, mall och datamapp](docs/installation.md#om-du-fastnar). Radera aldrig en befintlig datamapp för att komma vidare.

## Säkerhetskopior på servern

Öppna **Inställningar → Säkerhetskopior**. Klicka på **Skapa säkerhetskopia nu**. Kopian sparas i datamappen om du lämnar **Säkerhetskopior (valfritt)** tomt vid installationen. [Så här väljer du en annan servermapp i Unraid](docs/installation.md#välj-kopiemapp).

Vill du slippa ta varje kopia själv? Öppna **Automatisk säkerhetskopiering**, välj intervall och tid och klicka på **Granska schema**. Bekräfta med **Spara schema**. [Läs om schema och valfri gallring](docs/handbok.md#automatisk-säkerhetskopiering).

Välj **Återställ** vid rätt kopia under **Återställ från server**. Du får först jämföra år, månader och antal poster. Du kan avbryta utan att ändra något. Efter en återställning loggar du in med uppgifterna från kopian. [Så här återställer du](docs/handbok.md#uppdatera-säkerhetskopiera-och-backa).

## Uppdatera i Unraid

När du vill uppdatera, [säkerhetskopiera först](docs/installation.md#uppdatera). Välj **Docker → Check for Updates** och klicka på **Update** för **kronsynq**. Du behöver bara en container.

## Mer information

- [Docker Compose och valfri port](docs/installation.md)
- [Förberedelser för Unraid Community Applications](docs/community-apps.md)
- [Utveckling och tester](docs/utveckling.md) · [Ändringslogg](CHANGELOG.md)
