## v1.0.2

- Välj **Inställningar → Säkerhetskopior → Automatisk säkerhetskopiering**. Ange intervall och serverns klockslag, granska och spara. Schemat fungerar även när webbläsaren är stängd.
- Alla kopior behålls tills du uttryckligen väljer gallring. Äldre automatiska kopior kan tas bort först efter att en ny kopia har verifierats. Manuella kopior och skyddskopior behålls.
- Din befintliga kopiemapp fortsätter att fungera. Schemat är avstängt från början och lagras separat från ekonomin.

## Uppdatera

Skapa en säkerhetskopia och spara den på en skyddad plats innan du uppdaterar. Behåll datamapp och port. Den befintliga kopiemappen fungerar som tidigare. [Installationsguiden](https://github.com/Jfb3rg/KronSynq/blob/main/docs/installation.md) visar hur du ansluter en separat mapp även med en äldre mall.

Använd en SQLite-kopia för fullständig återställning. Säkerhetskopiera egna inställningsfiler separat. Behåll den nyare databasen orörd vid återgång till en tidigare version.

KronSynq ges ut under [MIT-licensen](https://github.com/Jfb3rg/KronSynq/blob/main/LICENSE).
