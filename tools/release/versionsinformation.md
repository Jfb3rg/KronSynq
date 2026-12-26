## v1.0.1

- Välj en separat servermapp för säkerhetskopior i Unraid eller Docker Compose. Kontrollera mappen i KronSynq och återställ direkt från servern. Du kan också ladda upp en kopia med samma lösenord som vid inloggning.
- Se planerat och bokfört saldo var för sig på lönekontot. Låsta kontotyper och reservinställningar skyddar historiken.
- Få tydliga fel vid felskrivna belopp. Excel-importen hanterar tomma referenser och avrundning till ören. Nya exporter bevarar autogirons dragningsdatum.

## Uppdatera

Skapa en säkerhetskopia och spara den på en skyddad plats innan du uppdaterar. Behåll datamapp och port. Den befintliga kopiemappen fungerar som tidigare. [Installationsguiden](https://github.com/Jfb3rg/KronSynq/blob/main/docs/installation.md) visar hur du ansluter en separat mapp även med en äldre mall.

Använd en SQLite-kopia för fullständig återställning. Säkerhetskopiera egna inställningsfiler separat. Behåll den nyare databasen orörd vid återgång till en tidigare version.

KronSynq ges ut under [MIT-licensen](https://github.com/Jfb3rg/KronSynq/blob/main/LICENSE).
