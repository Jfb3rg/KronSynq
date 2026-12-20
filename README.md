# KronSynq

Din ekonomi, månad för månad. Svensk budget för egen server med Python, SQLite och ett lokalt webbgränssnitt. **0.1.0-dev** är avsedd för prov. Börja med fiktiva uppgifter.

## Kom igång

Välj år och månad. Skapa en tom månad eller importera en XLSX-fil under Import/Export. Lägg in nettolön, räkningar, avsättningar och levnadsbudget. På mobil öppnar du beloppen under de tre nyckeltalen. Ange ingångssaldon under Skulder & sparande. Prova att öppna en summa med formelknappen eller via tabellen i årsvyn.

Välj nästa månad och granska källmånad, poster, avtal och belopp. Hela budgeten utgår från återkommande poster och kan även ta med engångsposter. Välj poster kopierar enskilda rader. Avtal följer kalendern. Tom månad lägger inte in avtal. Komplettera bevarar befintliga rader och månadsvärden. Ångra gäller senaste kopieringen till respektive månad och behåller senare ändrade rader.

Budgeten räknar med angivet utfall när det finns. För faktiskt kassaflöde räknas angivet utfall eller avbockad post till budgetbeloppet. Bocka även av mottagna inkomster. Första aktiva bankkontot följer dessa rörelser. Övriga bankkonton visar ingångssaldo. Reserv- och lånetabellerna visar beräknade saldon inklusive planerade poster. En betalning ur reserv minskar inte disponibelt igen. För kreditkort bokförs köp med betalningssätt kreditkort och fakturan som separat kortfaktura.

Årsprognosen fyller luckor med senaste tidigare budgetens återkommande poster. Sparande ingår i räkningar. Kontantflödet för planerade levnadskostnader uppskattas med levnadsbudgeten. Prognosen skapar inga poster.

## Kör lokalt

Installera Docker med Compose. Från en kopia av grenen dev kan du bygga lokalt även utan åtkomst till GHCR.

```sh
docker compose up -d --build
```

Öppna http://127.0.0.1:8315 och skapa ett eget konto direkt. Första besökaren kan skapa kontot. Håll tjänsten på ett betrott nät. För nätverksåtkomst anges BIND_IP och valfri PORT i miljön. Använd HTTPS via omvänd proxy och COOKIE_SECURE=1 vid HTTPS. Inbyggd HTTP är okrypterad. Dev och stabil har olika kaknamn men kakor delas mellan portar på samma värd. Använd separata värdnamn vid behov av isolering.

### Unraid

Använd egen appdata-katalog med ägare UID 1000 och rättighet 0700, monterad på /data. Sätt DATA_PATH till den absoluta värdsökvägen vid Compose. Ange lokal nätadress med BIND_IP. Kör bara en instans per datakatalog. Mallen i unraid/kronsynq-dev.xml är för manuell installation, med intern port 8080. Begränsa portens exponering i Docker-inställningarna. Ingen listning i Community Applications ännu.

Actions testar innan avbilden byggs. Utvecklingsbyggen får dev och hela Git-revisionen som taggar under ghcr.io/jfb3rg/kronsynq. Kontrollera åtkomst före installation. Vid privat paket krävs läsrättighet eller lokalt bygge. Stabil latest och versionsetikett vX.Y.Z får tillkomma först efter godkännande på main. Stabil drift ska ha CHANNEL=stable, egen datakatalog och separat port 8316.

### Uppdatera, säkerhetskopiera och backa

1. Skapa en SQLite-kopia i Inställningar, ladda ned den och förvara skyddat på annan plats. Den innehåller ekonomi och kontouppgifter. Anteckna nuvarande bilddigest och revision.
2. Säkerhetskopiera alltid före migrering. Hämta vald revision och återskapa enbart utvecklingscontainern med samma /data. Kontrollera /api/health och logga in.
3. Vid återgång stoppar du utvecklingscontainern, bevarar datakatalogen och startar föregående digest med en separat katalog och kompatibel kopia. Återställ i Inställningar efter inloggning. Återställning ersätter databasen, tar en automatisk kopia och loggar ut alla sessioner. Använd bara egna betrodda säkerhetskopior.

## Excel och begränsningar

Import sker lokalt med förhandsgranskning. Kontrollera flaggor, år och kolumnmappning. Sammanfoga hoppar över matchande poster. Ersätt används bara när du vill byta ut en månad. Ångra kan stoppas om underlaget ändrats. Makron och externa länkar körs inte. Komplexa formler och avvikande layout kan behöva manuell hantering.

Exporten är en beloppsöversikt med 19 blad. Synliga belopp läses tillbaka. C25 används för övriga avsättningar och Q–U för sparande och låneuppgifter. Rader utöver mallens utrymme summeras. H15 kan samla flera betalningar. Fullständig historik, kontokopplingar, avtal och betalstatus kräver SQLite-kopia. Importerade abonnemang blir månadsposter. Registrera avtal separat om intervall behövs. Aviseringar är lokala förhandsvisningar. Kursuppdatering kräver att användaren aktiverar och anropar en egen HTTPS-källa.

## Utveckling och prov

```sh
python3 -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt -r requirements-dev.txt
python -m playwright install chromium
python -m tools.make_test_xlsx
python -m unittest discover
DATA_DIR=./data python -m app.server
```

Testerna använder fiktiva belopp, tillfälliga databaser och lokala portar. SCREENSHOT_DIR kan anges till en plats utanför repot. Egen kod distribueras under MIT. Körberoendet openpyxl har MIT-licens och installeras separat.
