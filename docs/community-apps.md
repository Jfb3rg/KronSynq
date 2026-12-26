# KronSynq i Unraid Apps

Målet är att du ska kunna välja **Apps → KronSynq → Install**, kontrollera port och datamapp och klicka på **Apply**. KronSynq är ännu inte listad. [Så här installerar du i dag](../README.md#installera-på-unraid).

## Underlag för granskning

[Unraids portal](https://ca.unraid.net/submit/help) rekommenderar ett gemensamt publikt förråd för utgivarens mallar. Katalogen [community-apps](../unraid/community-apps/) innehåller tre filer som ska ligga i roten av ett sådant förråd. Skicka bara det granskade innehållet. Projektets övriga XML-filer innehåller även utvecklingsversionen.

- `LICENSE` innehåller MIT-licensen.
- `ca_profile.xml` innehåller [utgivarprofilen](https://ca.unraid.net/submit/help/repository-info-xml).
- `kronsynq.xml` innehåller den [stabila Docker-mallen](https://ca.unraid.net/submit/help/repository-xml) med kategori, support, ikon och WebUI. [Konfigurationsfälten](https://ca.unraid.net/submit/help/xml-field-reference) har tomma värden och offentliga standardinställningar.

## Varför en särskild mall för Apps?

[Unraids Docker-hanterare](https://github.com/unraid/webgui/blob/master/emhttp/plugins/dynamix.docker.manager/include/Helpers.php) kan skapa en ny värdmapp och ge den ägare 99 och grupp 100. Apps-mallen använder samma identitet via `--user=99:100`. Den kör den stabila avbilden direkt, utan installationsskript, root eller åtkomst till Docker-uttaget. Programmet sätter umask 0077 före databasstart. Håll appdata privat. Andra processer med samma användar-ID kan ha åtkomst.

Den manuella mallen använder en separat förberedd mapp som ägs av 1000. Använd aldrig Apps-mallen som en direkt ersättare för en befintlig manuell installation. Välj en enda installationsmetod. Byt inte ägare rekursivt i befintliga mappar. En [exklusiv utdelning](https://docs.unraid.net/unraid-os/release-notes/6.12.0/) kan peka direkt på poolens appdata.

Prova även ett tomt fält för **Säkerhetskopior (valfritt)** och en separat privat mapp kopplad till `/backup`. Kör **Kontrollera mapp**, skapa en kopia och återställ den i en tom provinstallation med samma behörigheter. Verifiera att ett bortfall av monteringen visas under Inställningar.

## Innan en ansökan skickas

1. Kontrollera utgivarprofilen, supportlänken, den aktuella stabila avbilden och MIT-licensen. Publicera mallfilerna i ett godkänt mallförråd först efter ägarens godkännande.
2. Prova på en separat Unraid-testserver med en ny mapp och fiktiva uppgifter. Kontrollera ägare, behörighet, ikon, WebUI, inloggning och beständighet vid byte av container. Kontrollera även att portkrockar och befintliga mappar hanteras säkert. Granska den faktiska behörigheten för UID 99 på servern.
3. Kör **Validate** och sedan **Scan** i [inlämningsportalen](https://ca.unraid.net/submit) efter varje relevant ändring. Granska resultatet och eventuella dubbletter.
4. Skicka enbart efter separat godkännande. Listning kräver Unraids granskning. Se [Unraids anvisningar om publicering och underhåll](https://docs.unraid.net/unraid-os/manual/applications/).

För en enda container med en datamapp är Docker-mallen enklast. [Compose-paket i Apps](https://ca.unraid.net/submit/help) är ett alternativ från Unraid 8. Vanlig Docker Compose stöds redan [separat](installation.md#docker-compose).
