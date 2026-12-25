**Första stabila utgåvan.** KronSynq samlar månadsbudget, årsöversikt, abonnemang, lån, sparande och reserver på din egen server.

- Se vad som är kvar att betala, leva på och spara. Följ budget och kassaflöde för varje månad.
- Kopiera en månad eller ett helt år med förhandsgranskning. Följ lån, sparande och reserver över årsskiftet.
- Hantera olika betalningsintervall, valutor, autogiro och planerade prisändringar.
- Importera och exportera Excel lokalt och säkerhetskopiera databasen.

## Installation på Unraid

Avbilden finns som `ghcr.io/jfb3rg/kronsynq:v1.0.0` och `ghcr.io/jfb3rg/kronsynq:latest`. Använd den bifogade mallen `kronsynq.xml`. Kontrollera att port 8316 är ledig och att datakatalogen är separat från utvecklingsversionen. Mallen hämtar kronan från huvudgrenen. Vid nyinstallation skapar du det första kontot direkt i ett betrott nät. Mallen är avsedd för manuell installation. Listning i Unraid Apps återstår. För HTTPS finns instruktioner i README.

## Uppdatering och återgång

Spara en kontrollerad säkerhetskopia utanför datakatalogen före uppdateringen. Anteckna vilken avbild du använder. Kontrollera efteråt inloggning, sparade månader, saldon och nästa betalning. Vid återgång används föregående avbild med en separat kopia av databasen från före uppgraderingen. Behåll den nyare databasen tills allt har stämts av.

Excel-exporten är en beloppsöversikt. Använd programmets säkerhetskopia för att bevara historik och kopplingar.

## Licens

KronSynq ges ut under [MIT-licensen](https://github.com/Jfb3rg/KronSynq/blob/v1.0.0/LICENSE). Licenstexten finns även i Docker-avbilden i `/app/LICENSE`.
