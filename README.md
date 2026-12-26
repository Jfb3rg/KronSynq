# <img src="static/kronsynq.png" alt="" width="44"> KronSynq

Svensk månadsbudget på din egen server. Följ inkomster, räkningar, abonnemang och sparande. Du kan börja med en tom månad eller importera din Excel-fil.

[Handbok](docs/handbok.md) · [Uppdatering och backup](docs/installation.md#uppdatera) · [Docker Compose](docs/installation.md#docker-compose) · [MIT-licens](LICENSE)

## Installera på Unraid

**Nyinstallation av stabila 1.0.0.** KronSynq finns ännu inte under Apps. Du behöver bara kopiera ett kommando. Har du redan KronSynq? Följ [uppdateringsguiden](docs/installation.md#uppdatera) i stället.

### 1. Kopiera kommandot

Öppna **Terminal** överst i Unraid. Klicka på kopieringsknappen i kodrutan, klistra in och tryck **Enter**.

```bash
(f=$(mktemp) && trap 'rm -f -- "$f"' EXIT && curl -qfsS --max-time 45 https://raw.githubusercontent.com/Jfb3rg/KronSynq/aa964d09bce2428230796af3931491ff3e217c3d/install-unraid.sh -o "$f" && echo "01329cc68da3de0128d1e77a185f936866ab40873bf1d37b6cfb8bd5514e90d5  $f" | sha256sum -c - && bash "$f" stable)
```

[Installationsskriptet](install-unraid.sh) kontrollerar Docker och port **8316**, lägger till mallen och skapar en tom, privat datamapp. Du startar själv den stabila versionen i nästa steg. Befintliga uppgifter lämnas orörda.

### 2. Installera

När terminalen visar **Klart!** öppnar du **Docker → Add Container**. Välj **kronsynq** under **Template**. Fälten är redan ifyllda.

Kontrollera att **Repository** är `ghcr.io/jfb3rg/kronsynq:v1.0.0`. Kontrollera port **8316** och mappen `/mnt/user/appdata/kronsynq`. Klicka på **Apply** och sedan **Done**.

### 3. Öppna KronSynq

Klicka på ikonen för **kronsynq** under **Docker** och välj **WebUI**. Du ska se **Välkommen till KronSynq**. Välj användarnamn och lösenord och klicka på **Skapa konto och logga in**.

Skapa kontot direkt, eftersom den första besökaren kan göra det. Använd ett betrott lokalt nät och håll porten stängd mot internet.

**Om du fastnar** följer du [hjälpen för port, mall och datamapp](docs/installation.md#om-du-fastnar). Radera aldrig en befintlig datamapp för att komma vidare.

## Andra sätt att köra KronSynq

- [Docker Compose och valfri port](docs/installation.md)
- [Förberedelser för Unraid Community Applications](docs/community-apps.md)
- [Utveckling och tester](docs/utveckling.md) · [Ändringslogg](CHANGELOG.md)
