# Installera och uppdatera KronSynq

[Nyinstallation på Unraid](../README.md#installera-på-unraid) · [Handbok](handbok.md)

## Om du fastnar

| Meddelande eller problem | Gör så här |
| --- | --- |
| Docker svarar inte | Kontrollera att arrayen är startad och att **Settings → Docker → Enable Docker** är aktiverat. |
| Porten är upptagen | Välj en annan ledig port. Exemplet nedan använder 8320. |
| Mallen finns redan | Öppna **Docker → Add Container → Template**. Kontrollera namn, port och mapp i den befintliga mallen. Finns containern redan väljer du den under **Docker**. |
| Datamappen finns redan | Avbryt nyinstallationen. Kontrollera om det finns en installation eller uppgifter att bevara. Använd aldrig samma mapp för två containrar. |
| Kontrollsumman är fel eller hämtningen misslyckades | Kontrollera internetanslutningen och kopiera hela kommandot från README igen. Hoppa aldrig över kontrollen. |
| Mallen syns inte | Kontrollera att terminalen visade **Klart!** Ladda om Docker-sidan och öppna **Add Container** på nytt. |
| Containern stannar | Öppna **Logs** via ikonen. Vid skrivfel ska **Data** peka på den förberedda katalogen. Ändra aldrig rättigheter rekursivt i appdata. |
| Du ser **Logga in** direkt | Kontrollera port och datamapp. Vid en nyinstallation ska du först få skapa ett konto. |

## Välj en annan port

Port **8316** är förvald. Om den är upptagen kan du lägga till en ledig port sist i [kommandot](../README.md#1-kopiera-kommandot). För port 8320 ändrar du slutet från `bash "$f")` till `bash "$f" 8320)`. Behåll resten av kommandot. Kontrollera porten igen när du klickar på **Apply**.

## Vad kommandot gör

Kommandot hämtar en kontrollerad revision av [install-unraid.sh](../install-unraid.sh) och verifierar dess SHA-256 innan den körs. Skriptet verifierar även XML-mallen. Mallen använder **ghcr.io/jfb3rg/kronsynq:latest**.

Unraids administratörsterminal behövs för att skriva mallen i `/boot/config/plugins/dockerMan/templates-user` och skapa en ny datamapp med behörighet 0700 åt användare 1000. KronSynq kör som användare 1000. Skriptet ändrar inga befintliga mappar eller containrar. Vid avbrott försöker det ta bort sin egen nya datamapp endast om den fortfarande är tom och mallen ännu inte sparats.

Om en äldre utvecklingsinstallation finns kvar ska du behålla dess data separat. Dela aldrig en öppen databas mellan två containrar. En ny installation startar tom.

## Välj kopiemapp

Har du redan en fungerande kopiemapp och vill aktivera [automatisk säkerhetskopiering](handbok.md#automatisk-säkerhetskopiering)? Behåll din nuvarande konfiguration. Uppdatera som vanligt och välj schemat i KronSynq.

KronSynq sparar normalt säkerhetskopior i `/data/backups`. Du kan välja en egen privat mapp på servern. Du behöver inte installera om eller flytta databasen. Inställningen hör till containern och ändras inte vid återställning.

1. Vid befintlig installation, skapa en kopia och ladda ned den först. [Uppdatera](#uppdatera) till en version med stöd för separat kopiemapp. Välj **Docker → kronsynq → Edit**. Behåll **Data**, port och övriga inställningar.
2. Välj en egen mapp under **Säkerhetskopior (valfritt)**. Om fältet saknas i en äldre mall väljer du **Add another Path, Port, Variable, Label or Device → Path**. Skriv **Säkerhetskopior** under **Name**, `/backup` under **Container Path** och välj din privata mapp under **Host Path**. Använd **Read/Write**.
3. Klicka på **Apply**. Öppna KronSynq och välj **Inställningar → Säkerhetskopior**. Kontrollera att destinationen är `/backup` och välj **Kontrollera mapp**. Provet skriver, läser och tar bort en tillfällig fil. Klicka sedan på **Skapa säkerhetskopia nu** och kontrollera tid och filnamn även i den valda servermappen.

Använd en separat, beständig mapp där bara avsedda användare har åtkomst. Den manuella mallen och Compose behöver läs- och skrivrätt för användare 1000. Ge aldrig åtkomst till en hel utdelning för att lösa ett behörighetsfel. Ändra bara den nya mappens behörigheter.

**Äldre kopior** ligger kvar där de skapades. Standardmappen visas tillsammans med den anslutna mappen. Om du byter mellan två externa mappar kan du bara se den som är ansluten. Kontrollera mapp, filnamn, datum och storlek före återställning. I en ny, tom installation skapar du först ett tillfälligt konto. [Så fungerar återställning](handbok.md#uppdatera-säkerhetskopiera-och-backa).

**Om mappen saknas** stoppar KronSynq nya säkerhetskopior och åtgärder som kräver en skyddskopia. Efter första anslutningen finns en markering i datamappen. Kontrollera **Host Path**, behörigheter och ledigt utrymme. Anslut mappen igen och välj **Försök igen** eller **Kontrollera mapp**. Om du avsiktligt går tillbaka till standardmappen tar du bort kopplingen till `/backup` i containerns inställningar och lägger till miljövariabeln `BACKUP_DIR` med värdet `/data/backups`. Ta bort variabeln när du vill använda `/backup` igen. Radera inga filer.

## Docker Compose

På Unraid rekommenderas [Docker-mallen](../README.md#installera-på-unraid). Om du väljer Compose i stället, kör följande i projektkatalogen på main för en ny installation.

```sh
docker compose pull && docker compose up -d
```

Öppna [KronSynq på värddatorn](http://127.0.0.1:8316). Som standard används en beständig Docker-volym och åtkomst från värddatorn. För lokalt nät anger du serverns lokala IP-adress i `BIND_IP`. Valfri port anges i `PORT`. För en egen värdmapp anger du dess absoluta sökväg i `DATA_PATH` och förbereder den med ägare 1000 och behörighet 0700. Vid HTTPS via omvänd proxy anger du `COOKIE_SECURE=1`. HTTP är okrypterat.

### Separat kopiemapp med Compose

Lägg `BACKUP_PATH` med den absoluta sökvägen till en befintlig, skrivbar mapp i projektets lokala `.env`. Behåll din tidigare `DATA_PATH` och övriga inställningar. Använd båda filerna även vid uppdateringar.

```sh
docker compose -f compose.yaml -f compose.backup.yaml pull
docker compose -f compose.yaml -f compose.backup.yaml up -d
```

Kontrollera `/backup` med **Kontrollera mapp** enligt [stegen ovan](#välj-kopiemapp). Compose skapar ingen saknad värdmapp i den här konfigurationen.

## Uppdatera

Har du redan `ghcr.io/jfb3rg/kronsynq:latest` och rätt mappar? Behåll dem. Du behöver bara uppdatera den befintliga containern. Installationskommandot är för nya installationer.

1. Skapa och ladda ned en säkerhetskopia under **Inställningar → Säkerhetskopior**. Förvara den skyddat på annan plats. Spara även eventuella lokala regler i `isk-namn.txt`. Anteckna version och datamapp.
2. Öppna **Docker** i Unraid och välj **Check for Updates**. Välj uppdateringen för **kronsynq** när du är redo. Undvik automatisk uppdatering av just KronSynq om du vill bestämma tidpunkten själv.
3. Öppna **WebUI** och kontrollera version, inloggning och sparade månader. Om du uppmanas att skapa ett nytt konto, stanna och kontrollera datamappen.

**Har du redan installerat med en fast version?** Välj **Docker → kronsynq → Edit**. Ändra endast **Repository** från exempelvis `ghcr.io/jfb3rg/kronsynq:v1.0.0` till `ghcr.io/jfb3rg/kronsynq:latest`. Behåll port och datamapp. Välj **Apply**. Det här behöver du bara göra en gång.

**Med Compose och separat kopiemapp** använder du [båda filerna](#separat-kopiemapp-med-compose). **Med enbart standardfilen** behåller du samma projekt, katalog, miljövariabler och volym. Använd `docker compose pull && docker compose up -d` när du vill uppdatera.

**Vid uppdatering till 1.0.4** skapar KronSynq automatiskt en skyddskopia med `foreschema4` i namnet före databasändringen. Se till att din vanliga kopiemapp är ansluten och skrivbar. Om skyddskopian misslyckas avbryts uppgraderingen. Kontrollera mappen och ledigt utrymme före nytt försök. Version 1.0.3 kan bara läsa databasen från före uppgraderingen.

**Vid återgång** behåller du den nyare databasen orörd. Använd föregående versionsmärkta avbild med en separat mapp och en verifierad kompatibel säkerhetskopia. Se [handboken](handbok.md#uppdatera-säkerhetskopiera-och-backa).
