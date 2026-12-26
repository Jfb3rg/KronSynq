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

## Välj port eller utvecklingsversion

Sista ordet i [kommandot](../README.md#1-kopiera-kommandot) är `stable`. Du kan ändra det innanför slutparentesen. Behåll resten av kommandot.

| Du vill ha | Kommandots slut | Container | Datamapp |
| --- | --- | --- | --- |
| Stabil 1.0.0 på 8316 | `stable)` | kronsynq | `/mnt/user/appdata/kronsynq` |
| Stabil 1.0.0 på 8320 | `stable 8320)` | kronsynq | Samma som ovan |
| Utveckling på 8315 | `dev)` | kronsynq-dev | `/mnt/user/appdata/kronsynq-dev` |

Använd fiktiva uppgifter i dev. Installationerna synkar inte. Kontrollera att porten fortfarande är ledig när du klickar på **Apply**. Portkontrollen reserverar ingen port.

## Vad kommandot gör

Kommandot hämtar en bestämd revision av [install-unraid.sh](../install-unraid.sh) i en tillfällig fil. Det kontrollerar SHA-256 före körning. Skriptet verifierar även den hämtade XML-mallen och låser den stabila avbilden till `ghcr.io/jfb3rg/kronsynq:v1.0.0`. Dev följer `:dev`.

Unraids administratörsterminal behövs för att skriva mallen i `/boot/config/plugins/dockerMan/templates-user` och skapa en ny datamapp med behörighet 0700 åt användare 1000. KronSynq kör som användare 1000. Skriptet ändrar inga befintliga mappar eller containrar. Om ett fel avbryter förberedelsen före publicering av mallen försöker skriptet ta bort sin egen nya datamapp endast om den fortfarande är tom.

## Docker Compose

Kör från projektkatalogen med Docker Compose. Välj en rad för den installation du vill starta. För nya installationer används separata Docker-volymer och projektnamn.

**Stabil 1.0.0** finns på [localhost, port 8316](http://127.0.0.1:8316).

```sh
docker compose -p kronsynq-stable -f compose.yaml up -d --no-build
```

**Utveckling** finns på [localhost, port 8315](http://127.0.0.1:8315).

```sh
docker compose -p kronsynq-dev -f compose.dev.yaml up -d
```

Båda lyssnar som standard bara på värddatorn. För lokalt nät anger du serverns lokala IP-adress i `BIND_IP`. Vid HTTPS via omvänd proxy anger du `COOKIE_SECURE=1`. HTTP är okrypterat. Skilda värdnamn ger bättre isolering eftersom webbläsarkakor kan delas mellan portar.

| Inställning | Stabil | Utveckling |
| --- | --- | --- |
| Port | `PORT` | `DEV_PORT` |
| Egen förberedd värdmapp | `DATA_PATH` | `DEV_DATA_PATH` |

På Unraid rekommenderas [Docker-mallen](../README.md#installera-på-unraid) för att lagra uppgifterna i appdata. Om du ändå väljer Compose använder du en egen tom mapp per installation med absolut sökväg, ägare 1000 och behörighet 0700. Låt aldrig en ny installation skriva till en gammal datamapp. En befintlig Compose-installation ska behålla sitt ursprungliga projektnamn, sin volym och sina inställningar.

## Uppdatera

1. Skapa och ladda ned en säkerhetskopia under **Inställningar → Säkerhetskopior**. Förvara den skyddat på annan plats. Spara även eventuella lokala regler i `isk-namn.txt`. Excel-exporten är en beloppsöversikt.
2. Anteckna nuvarande version och sökväg. I **Docker → kronsynq → Edit** visas **Repository**. En låst version som `:v1.0.0` byts först när du själv ändrar taggen till en ny publicerad version. Behåll port och datamapp. Välj **Apply**. För Compose behåller du samma projekt och volym, uppdaterar avbildens tagg och kör samma Compose-kommando igen.
3. Öppna **WebUI**. Kontrollera version, inloggning och sparade månader. Om du får frågan att skapa ett nytt konto, stanna och kontrollera att rätt mapp eller volym används.
4. Vid återgång behåller du den nyare databasen orörd. Använd föregående avbild med en separat mapp och en verifierad kompatibel säkerhetskopia. Se [handboken](handbok.md#uppdatera-säkerhetskopiera-och-backa).
