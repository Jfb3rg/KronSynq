# <img src="static/kronsynq.png" alt="" width="44"> KronSynq

Svensk månadsbudget på din egen server. Följ inkomster, räkningar, abonnemang och sparande. Du kan börja med en tom månad eller importera din Excel-fil.

[Handbok](docs/handbok.md) · [Uppdatering och backup](docs/installation.md#uppdatera) · [Docker Compose](docs/installation.md#docker-compose) · [MIT-licens](LICENSE)

## Installera på Unraid

**Installera den senaste stabila versionen.** KronSynq finns ännu inte under Apps. Du behöver bara kopiera ett kommando. Har du redan KronSynq? Följ [uppdateringsguiden](docs/installation.md#uppdatera) i stället.

### 1. Kopiera kommandot

Öppna **Terminal** överst i Unraid. Klicka på kopieringsknappen i kodrutan, klistra in och tryck **Enter**.

```bash
(f=$(mktemp) && trap 'rm -f -- "$f"' EXIT && curl -qfsS --max-time 45 https://raw.githubusercontent.com/Jfb3rg/KronSynq/9cfe79d33b31026e0598cc03083366c69888d24c/install-unraid.sh -o "$f" && echo "d066264f95813f0c641049d08a6004df5ce79ea047cec5c3dcb0b7f5aa31bf49  $f" | sha256sum -c - && bash "$f")
```

[Installationsskriptet](install-unraid.sh) kontrollerar Docker och port **8316**, lägger till mallen och skapar en tom, privat datamapp. Du startar själv den stabila versionen i nästa steg. Befintliga uppgifter lämnas orörda.

### 2. Installera

När terminalen visar **Klart!** öppnar du **Docker → Add Container**. Välj **kronsynq** under **Template**. Fälten är redan ifyllda.

Kontrollera att **Repository** är `ghcr.io/jfb3rg/kronsynq:latest`. Kontrollera port **8316** och mappen `/mnt/user/appdata/kronsynq`. Klicka på **Apply** och sedan **Done**.

### 3. Öppna KronSynq

Klicka på ikonen för **kronsynq** under **Docker** och välj **WebUI**. Du ska se **Välkommen till KronSynq**. Välj användarnamn och lösenord och klicka på **Skapa konto och logga in**.

Skapa kontot direkt, eftersom den första besökaren kan göra det. Använd ett betrott lokalt nät och håll porten stängd mot internet.

**Om du fastnar** följer du [hjälpen för port, mall och datamapp](docs/installation.md#om-du-fastnar). Radera aldrig en befintlig datamapp för att komma vidare.

## Uppdatera i Unraid

När du vill uppdatera, [säkerhetskopiera först](docs/installation.md#uppdatera). Välj **Docker → Check for Updates** och klicka på **Update** för **kronsynq**. Du behöver bara en container.

## Mer information

- [Docker Compose och valfri port](docs/installation.md)
- [Förberedelser för Unraid Community Applications](docs/community-apps.md)
- [Utveckling och tester](docs/utveckling.md) · [Ändringslogg](CHANGELOG.md)
