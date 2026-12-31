# KronSynq · 1.0.10 publicerad på main och latest

## Automatisk publicering från nästa version · 2026-12-31

Ägaren har godkänt automatisk Git-tagg och stabil GitHub-utgåva för varje ny programversion efter godkända tester och verifierad publicering av versionsavbilden och latest. Endast aktuell versionsinformation och gemensamma uppdateringsråd följer med. Arbetsflödet hämtar bilagorna från samma revision som avbilden. Manuell återhämtning finns kvar enligt [utvecklingsguiden](docs/utveckling.md).

Samtliga 933 lokala tester godkändes för [61dcc6d](https://github.com/Jfb3rg/KronSynq/commit/61dcc6d5ea5e121c142d82b7896ee84d627c9f55). Båda arbetsflödena klarade actionlint. Testerna använde tillfälliga Git-repon och simulerade skrivningar. Ett läsprov mot den publika avbilden och utgåvan v1.0.10 bekräftade att flödet lämnar befintliga utgåvor orörda. På GitHub startade endast [Installationsprov](https://github.com/Jfb3rg/KronSynq/actions/runs/52934743685) och alla steg godkändes.

Ändringen gäller publiceringsflödet. Version 1.0.10 och tidigare utgåvor lämnas orörda. Första automatiska publiceringen sker vid nästa programversion.

## Slutkontroll 2026-12-31

[Revision c621f52](https://github.com/Jfb3rg/KronSynq/commit/c621f522fb8f61cb61bed3bab3ee09423a9921a2) publicerades efter ägarens godkännande. [GitHub Actions](https://github.com/Jfb3rg/KronSynq/actions/runs/52920217288) godkände samtliga 927 tester, Dockerbygget och provet med tom datamapp.

Docker-taggarna `v1.0.10` och `latest` verifierades utan inloggning i GHCR. Båda pekade på `sha256:8388bbd210534b28f04f49a5f2461a0c4cab883a14275407aee5e4dc197b6fab`. Alla 40 filer under `/app` i den hämtade avbilden stämde med revisionen. Version, MIT-licens, ikon, körning som användaren kronsynq och tom databas kontrollerades utan nätanslutning.

Efter separat godkännande publicerades [GitHub-utgåvan v1.0.10](https://github.com/Jfb3rg/KronSynq/releases/tag/v1.0.10) med Git-taggen på c621f52. Den första körningen avbröts för att kontrollera publiceringsrutinen. [Omkörningen](https://github.com/Jfb3rg/KronSynq/actions/runs/52923462677/attempts/2) godkände samtliga 927 tester och skapade utgåvan utan att bygga om avbilden. GitHub visar v1.0.10 som senaste stabila utgåva. Unraid-mallen, ikonen och MIT-licensen hämtades utan inloggning och stämde byte för byte med revisionen. Utgåvan v1.0.0 och dess bilagor finns kvar.

GitHub har enbart main. Behåll den lokala dev-grenen. Fortsatta beställda ändringar får pushas till main efter godkända tester och kontroller enligt AGENTS.md. Ägaren uppdaterar själv i Unraid. Unraid Apps ligger på vänt.

- Under Saldon visas Ta bort för tomma konton och Arkivera för lönekonton och konton med historik. Även vid en samtidig ändring skyddas sparade uppgifter.
- Abonnemang visas på flikar efter betalsätt eller eget namn på konto eller kort. Flikarna sorterar bara visningen. Ingen saldokoppling eller ändring av betalningssätt görs automatiskt. Fliknamnen följer med vid kopiering, återstart, nya schemalagda debiteringar och Excel-export i BX–CA.
- Sju nya teman under Inställningar. Y2K Cyber, Synthwave och Aurora har valfria effekter som är avstängda från början.

Efter en avbruten körning inför publiceringen kördes hela testsviten om i tolv isolerade grupper på Debian. Samtliga 927 tester godkändes med fiktiva uppgifter. Två anslutningar i testerna för säkerhetskopiering stängs nu uttryckligen. Alla 27 berörda prov godkändes vid omkörning utan resursvarningar. Webbläsarprov kördes i 320, 390, 768 och 1 440 pixlar.

Den lokala Docker-avbilden stämde med samtliga 40 programfiler och kördes som kronsynq utan nätanslutning. Tom databas och uppgradering från 1.0.9 kontrollerades. Säkerhetskopian validerades och årsskifte, sparkontosaldo och ångring av en tidigare kopiering verifierades. Inga ändringar på Unraid.

## 1.0.9 publicerad på main och latest

## Slutgranskning 2026-12-28

Efter ägarens godkännande publicerades [8b35edd](https://github.com/Jfb3rg/KronSynq/commit/8b35edde8da83f491d85eaa56326561bfac65d7d) på main. [GitHub Actions](https://github.com/Jfb3rg/KronSynq/actions/runs/52401792957) godkände alla 914 tester, Docker-bygget och provet med tom datamapp.

Docker-taggarna `v1.0.9` och `latest` verifierades utan inloggning i GHCR. Båda pekade på `sha256:9c825cd1b4febdc413824dafc938d45834de66609455dcbc496c8073fbaed924`. Alla 40 filer under `/app` stämde med den publicerade revisionen. Versionsnummer, MIT-licens och körning som användaren kronsynq kontrollerades.

Ingen ny GitHub-utgåva eller Git-tagg skapades. Ägaren uppdaterar själv i Unraid. Unraid Apps ligger på vänt.

1. Ett äldre engångs- eller livstidsköp blockerar inte en senare månadsavgift med samma namn. I köpmånaden har schemat företräde. För en återkommande rad som kopieringen tillfälligt hoppade över sparas en hänvisning i kopieringshistoriken. Den används för nästa förslag om källraden och kopplingen fortfarande stämmer. Ingen extra betalning registreras. Redan kopierade budgetar lämnas orörda.
2. Betalt reservuttag med negativt bokfört saldo och täckning i planen ger en separat varning med möjlighet att kontrollera avsättningen. Det skapas ingen ny avsättning för en väntande insättning.
3. Excel bevarar inkomsttyp per rad i BW och läser även typen på delposter. Okänd typ går att välja i förhandsgranskningen. Vid sammanfogning kräver en möjlig dubblett med annat belopp och annan kategori ett val. Äldre filer utan uppgiften tolkas utifrån namnet. Granska tidigare importer manuellt vid behov.
4. Månadens belopp visar båda veckobeloppen med formler på mobil och surfplatta. Första skärmen förblir kompakt.
5. Handboken beskriver hur dragningsdatum och regeln för månadens början bevaras i BR–BV. Äldre exporter kan sakna uppgifterna.

### Kontroller på Debian

- Alla 914 unika tester godkändes i sex grupper utan överhoppade tester. 28 nya prov ingår. Slutversionens programfiler och tester jämfördes med den isolerade kopian. Årskopiering genom API med två återanvända namn och ett nytt engångsköp gav förväntat belopp i alla tolv månader utan kopierade betalmarkeringar.
- Claude Code arbetade med Excel och granskade integrationen. Nya tester finns i test_income109 och test_review109. Ett äldre prov använder nu en fil utan BW för att kontrollera den tidigare tvetydigheten och kontrollerar även att den nya exporten känns igen.
- Alla 208 jämförelser mellan periodernas summor och deras underlag stämde. En betalning i januari påverkade inte föregående år. Chromium visade veckobeloppen vid sex bredder från 320 till 1 440 pixlar i ljust och mörkt läge.
- Isolerade lokala Docker-prov med fiktiva uppgifter omfattade tom databas, uppgradering från 1.0.8, omstart, ångring och återställning med standardmapp och separat kopiemapp. Databasschema 4 är oförändrat. Alla 40 filer i avbilden stämde. En arbetsbok från 1.0.8 gick att läsa och en ny export till ett annat år bevarade alla tre inkomsttyper.

## Användarvänlighet 2026-12-28

Efter ägarens godkännande publicerades [d6eda8d](https://github.com/Jfb3rg/KronSynq/commit/d6eda8d7c6d36e3d4af91d9af87c5906970a8976) på main. Alla 886 tester, bygget och provet med tom datamapp godkändes i [GitHub Actions](https://github.com/Jfb3rg/KronSynq/actions/runs/52225078017).

Docker-taggarna `v1.0.8` och `latest` verifierades utan inloggning i GHCR. Båda pekade på `sha256:760ab6dfd1598930296b72b216061c8ef460a4f519b8ef93d8c6103260aefcf8`. Alla 40 filer under `/app` stämde med den publicerade revisionen. Versionsnummer, MIT-licens och körning som användaren kronsynq kontrollerades.

Ingen ny GitHub-utgåva eller Git-tagg skapades. Ägaren uppdaterar själv i Unraid. Unraid Apps ligger på vänt.

1. Lån utan vald skuld visar konsekvensen och kräver bekräftelse i formuläret. Kopplad amortering minskar rätt skuld.
2. En ny avsättning eller betalning med flera möjliga reserver kräver ett aktivt val. Förval från en specifik reserv behålls.
3. Medräknade autogiron har eget filter, antal och belopp. Betalda omfattar manuellt bekräftade poster samt autogiron med utfall eller betalmarkering. Kassaflödet är oförändrat.
4. Årskopieringen som Claude Code arbetade med visar antal, årssumma och månadsval per återkommande rad. Servern räknar om förslaget före sparning. Betalningsscheman följer kalendern.
5. Månadens belopp styr detaljer på mobil och surfplatta. Kompakt och Detaljerad styr kolumner på dator.
6. Fokus följer nästa kryssruta eller Visa alla poster efter avbockning. Filterknappar behåller fokus.
7. Kopiera månadsbudget ersätter två likvärdiga val. Kopiera hela månaden på Inkomster anger omfattningen även på mobil.
8. Engång, Styrs av schema, abonnemangslänkar och förklaringen vid betalning ur reserv syns i de mindre vyerna.
9. Månadsval har samma namn på alla skärmar. Rensning vägleder till ångring. Dialoger utan knappar visar ingen tom fot.
10. Kontoval visar månad och belopp samt val för nytt sparkonto och ISK. Det går att fortsätta till hela raden med inmatningen kvar.
11. Saldoöversikten nämner ISK och visar antalet okända saldon. År och Månad använder samma begrepp för kvar att leva för och extra sparutrymme.
12. Visa obetalda syns vid huvudbeloppet. På smala skärmar finns Idag och eventuell synkning under Månadsval.
13. Ett abonnemang kan avslutas med sista giltighetsdag. Permanent borttagning namnger tjänsten och förklarar vad som händer med schemat, priserna och månadsraderna.

### Kontroll av 1.0.8 på Debian

- 886 av 886 unika tester godkändes i sex grupper med 148, 148, 148, 148, 147 och 147 tester. Inga hoppades över. 14 nya tester ingår. Programfilerna och testerna jämfördes mot de provade kopiorna.
- Under arbetet identifierades äldre testantaganden om knappar och texter samt ett för tidigt återöppnande av ett ändrat schema. De berörda proven kördes om efter rättning. En körning av hela sviten avbröts med kod 143. Ovanstående resultat gäller den kompletta omkörningen.

- 208 avstämningar av belopp mot underliggande poster stämde. En reservbetalning i januari ändrade inget i föregående år.
- Chromium visade åtta huvudvyer i båda temana vid 320, 390, 768 och 1 440 pixlar. Inga skriptfel eller sidöverflöden i de 64 proven. Första räkningen i den fiktiva januaribudgeten började vid 759, 742, 793 respektive 621 pixlar. Vid 320 × 720 behövs fortfarande rullning till första raden. Inga prov på fysisk mobil.
- Nätisolerad Docker med och utan separat kopiemapp. Tom installation, uppgradering från lokalt byggd 1.0.7, omstart, ångring, återställning, historik, konton, årsbelopp och databasintegritet kontrollerades. Databasschema 4 är oförändrat. Alla 40 programfiler i avbilden stämde.
- Drift utan root, hälsokontroll, nytt konto, utloggning, inloggning och månadsanrop via HTTP godkändes. JavaScript och installationsskript klarade syntaxkontrollen. Compose validerades med båda alternativen för kopiemapp.

## 1.0.7 publicerad på main och latest

## Uppföljning av granskningen 2026-12-27

Alla tio fel och tre observationer i granskningen av 1.0.6 har fått åtgärder. Claude Code arbetade med Excel-importen och ångringen av lån och konton. Utvecklingen sker på main. Unraid Apps ligger på vänt.

Efter ägarens godkännande publicerades [e1cbda6](https://github.com/Jfb3rg/KronSynq/commit/e1cbda6c5630ce25577f424faf9c1848e221cd87) på main. Alla 872 tester, bygget och provet med tom datamapp godkändes i [GitHub Actions](https://github.com/Jfb3rg/KronSynq/actions/runs/52169316455).

Docker-taggarna `v1.0.7` och `latest` verifierades utan inloggning i GHCR. Båda pekade på `sha256:59a6a3ca6bd87800b81333735c699072a8e50c810c9944aa2be82c08f11a24e6`. Samtliga 40 filer i `/app` stämde med den publicerade koden. Ingen Git-tagg eller GitHub-utgåva skapades. Unraid och dev är orörda. Ägaren uppdaterar själv i Unraid.

### Genomförda rättningar

1. Ångrad import jämför nya lån med uppgifterna vid importen. Ändrade eller osäkra lån behålls och redovisas. Äldre konton utan jämförelseunderlag lämnas kvar.
2. Kopiering och komplettering kontrollerar målmånaden vid granskning och sparande, även vid kopiering av ett helt år. En intern överföring skyddar också målmånaden.
3. Två skilda abonnemangsperioder kan ge var sin betalning samma månad. Upprepad synkning skapar ingen dubblett.
4. Fristående engångsposter i en delvis ifylld månad slår inte ut återkommande poster i prognosen.
5. Sparande till årets eget lönekonto stoppas vid ny koppling och byte av lönekonto. Importen erbjuder ett val. Befintliga felkopplingar kan fortfarande påverka saldot tills användaren granskat varningen i Månad.
6. Ett nytt pris använder en ordinarie kurs före en gammal reservkurs. Kursens källa och datum visas vid granskningen när de finns. Redan låsta kurser ersätts inte.
7. Nya scheman får nummer som tar hänsyn till tidigare kopplingar i månadsrader, ångerhistorik och importer.
8. När ett nytt konto får samma nummer som ett borttaget konto rensas gamla kontoroller för numret. Konton som användaren valt som lönekonto efter importen behålls.
9. Framåtriktade ändringar skyddar klara och avstämda månader, avlästa lånesaldon och fondvärden.
10. Månadens autogiron, filter och summor uppdateras vid ny dag. Pågående inmatning skyddas.
11. Inaktiva abonnemang på noll behålls tills användaren väljer att ersätta raden med schemats belopp.
12. En intern överföring ligger kvar vid vanlig ångring. Rensning och kopiering har fortsatt särskilda skydd.
13. Formelknappar är minst 40 × 40 CSS-pixlar på smal skärm och vid grov pekare.

### Kontroll av 1.0.7 på Debian

- 872 av 872 unika tester godkändes i sex grupper med 146, 146, 145, 145, 145 och 145 tester. Inga hoppades över. 35 nya tester ingår. Alla JavaScript-filer klarade syntaxkontrollen.
- Vid en tidigare körning avbröts provningen. En senare bakgrundskörning ignorerade SIGINT och fick fel i avbrottsprovet för installation. Provet godkändes i förgrunden och i slutkörningen med normal signalhantering. Installationsskriptet är oförändrat.
- Alla 208 avstämningar mellan summor och underliggande poster stämde med fiktiva testposter. En reservbetalning i januari ändrade inget i föregående år.
- Chromium visade åtta huvudvyer i båda temana vid 320, 390, 768 och 1 440 pixlar. Inga skriptfel eller sidöverflöden i de 64 proven. En granskning av ett pris i utländsk valuta visade båda kurskällorna och datumen vid 320 pixlar. Det sparade beloppet stämde med förslaget.
- I den provade månaden var samtliga åtta synliga formelknappar minst 40 × 40 på de tre smalare skärmarna och minst 28 × 28 på dator. Inga överlapp med andra knappar eller inmatningsfält. Vissa andra länkar och kryssrutor har mindre mått. Proven utgör ingen fullständig tillgänglighetsgranskning.
- Nätisolerade Docker-prov med både standardmapp och separat kopiemapp. Uppgradering från 1.0.6, omstart, ångring, återställning av tidigare säkerhetskopia, konton, årsbelopp, historik och databasens integritet godkändes. Alla 40 programfiler i avbilden stämde. Databasschema 4 är oförändrat.
- Tom datamapp, drift utan root, hälsokontroll, nytt konto, utloggning, inloggning och månadsanrop via HTTP godkändes. Installationsskriptet klarade syntaxkontrollen och Compose validerades med båda alternativen för kopiemapp.

## 1.0.6 publicerad på main och latest

## Månad, prognos, jämförelse och kalkyler 2026-12-27

Punkt 30–35 är genomförda. Av arbetslistans 42 punkter återstår punkt 42, underlaget för Unraid Community Applications. Efter ägarens godkännande publicerades [5fa1fa9](https://github.com/Jfb3rg/KronSynq/commit/5fa1fa97ac4d92ea553eba99ebaa02ad21d02c7f) på main. Alla 837 tester, bygget och provet med tom datamapp godkändes i [GitHub Actions](https://github.com/Jfb3rg/KronSynq/actions/runs/52134344533).

Docker-taggarna `v1.0.6` och `latest` verifierades anonymt i GHCR. Båda pekade på `sha256:f4980cb5dac2cf4259c750d60f6de57bed5b7e9bd2600c41a86b3b41297a403a`. Alla 40 filer i `/app` stämde med den publicerade koden. Ingen Git-tagg eller GitHub-utgåva skapades. Unraid och dev är orörda. Ägaren uppdaterar själv i Unraid.

- **Månadsval → Ändra belopp framåt** för bruttolön och levnadsbudget skyddar klara och avstämda månader samt egna belopp. Förhandsgranskning och sparande har skilda knappar. Ångra gäller hela ändringen från startmånaden.
- **År → Jämför månader** skiljer saknad månad från noll. Prognosen visar källmånader och när en äldre levnadsbudget används. Beräkningsregeln är oförändrad.
- Kalkylnummer reserveras även utifrån äldre bokningar och ångerhistorik. Om samma nummer redan återanvänts kan det vara omöjligt att skilja ett namnbyte från en borttagen kalkyl. Då visas fortfarande en varning med ursprungsnamnet när det går att läsa ut. Historiska poster skrivs inte om.
- Alla 837 tester godkändes i tre grupper med 279 unika prov vardera. Inga hoppades över. 23 nya tester ingår.
- Chromium på 320, 390, 768 och 1 440 pixlar i ljust och mörkt tema. Samtliga 32 vyer för månad, ändring framåt, jämförelse och prognos öppnades utan registrerade sidfel eller sidöverflöde. Alla JavaScript-filer klarade syntaxkontrollen.
- Nätisolerade Docker-prov med fiktiva uppgifter från 1.0.5 och med tom datamapp. Både standardmapp och separat kopiemapp provades. Omstart, ångring, återställning, konton, historik, årssummor och alla 40 programfiler verifierades. Databasschema 4 är oförändrat. Även start utan root, hälsokontroll, ikon, nytt konto, jämförelse och årsprognos via HTTP godkändes.

## 1.0.5 publicerad på main och latest

## Abonnemang, valuta och aviseringar 2026-12-27

Punkt 24–29 är genomförda. Sju av 42 punkter återstår i arbetslistan, nummer 30–35 och 42. Nästa område är månad, år, Excel och kalkyler. Efter ägarens godkännande publicerades [a2f026c](https://github.com/Jfb3rg/KronSynq/commit/a2f026cd786598ffd7fe6dad6d912bffa6373d23) på main. Alla 814 tester, bygget och provet med tom datamapp godkändes i [GitHub Actions](https://github.com/Jfb3rg/KronSynq/actions/runs/52050530617).

Docker-taggarna `v1.0.5` och `latest` verifierades anonymt i GHCR. Båda pekade på `sha256:5b5b0b58254bb8fc54bb9a841d3390aa563aa58f0f8b31f3d4fcb990783fcdb3`. Alla 40 filer i `/app` stämde med den publicerade koden. Ingen Git-tagg eller GitHub-utgåva skapades. Unraid och dev är orörda. Ägaren uppdaterar själv i Unraid.

- [Granska månadsrader](docs/handbok.md#granska-månadsrader-efter-en-schemaändring) visar möjliga ändringar i redan skapade månader från vald månad, tidigast i dag, till december. Användaren väljer själv varje ändring. Ångra återställer de valda raderna tillsammans och lämnar schemat kvar.
- Engångsköp och livstidslicenser har egna statusar. Okända priser och kurser markeras i jämförelsen. Nästa debitering visar referensdagen. Kalendern skiljer sparat belopp från aktuell beräkning. Aviseringar är enbart lokala.
- Claude genomförde punkt 24–27 och 29 och granskade även den samlade lösningen. Regressionstester täcker flytt av startdatum till nästa år, återanvända radnummer i senare månader, egna kategorier och förslag utan synliga skillnader. Även vid återstart till samma utländska pris behålls den låsta kursen.
- Alla 814 tester godkändes på Debian med enbart fiktiva uppgifter i tre grupper med 272, 271 och 271 tester utan överhopp. Chromium provades i ljust och mörkt läge vid 320, 390, 768 och 1 440 pixlar. Bildrapporten med 24 vyer ligger utanför Git. Ett separat mobilprov sparade ett nytt pris, uppdaterade endast en vald månad och ångrade efter omladdning.
- Isolerade Docker-prov från 1.0.4 till 1.0.5 med standardmapp och separat kopiemapp godkändes. Databasschema 4 är oförändrat. Proven omfattade hälsa, granskning av tidigare säkerhetskopia, låst valutakurs, förhandsvisning av avisering, prisändring, omstart och ångring. Alla 40 filer i avbildens `/app` stämde med källkoden.

## 1.0.4 publicerad på main och latest

## Konton, sparande och lån 2026-12-27

Punkt 17–23 är genomförda. 13 av 42 punkter återstår i arbetslistan, nummer 24–35 och 42. Nästa område är abonnemang, valuta och aviseringar. Efter ägarens godkännande publicerades [ff6b82b](https://github.com/Jfb3rg/KronSynq/commit/ff6b82b135aba44f12252b0a7e4701074c3557e8) på main. Alla 780 tester, bygget och provet med tom datamapp godkändes i [GitHub Actions](https://github.com/Jfb3rg/KronSynq/actions/runs/52041213385). Även [installationsprovet](https://github.com/Jfb3rg/KronSynq/actions/runs/52041213340) godkändes.

Docker-taggarna `v1.0.4` och `latest` verifierades anonymt i GHCR. Båda pekade på `sha256:50ea90616bf5c060ed027319bc4048fa3d2059a5420e29034dad06362f1d3448`. Alla 37 filer i `/app` stämde med den publicerade koden. Ingen Git-tagg eller GitHub-utgåva skapades. Unraid och dev är orörda. Ägaren uppdaterar själv i Unraid.

- Ägaren valde månadsvis saldoavstämning för vardagsutgifter och oförändrad beräkning av känt sparande minus skulder. Underlaget visar vilka konton som ingår och vilka saldon som är okända. [Handboken](docs/handbok.md#stäm-av-kontot-vid-månadens-slut) visar hur man stämmer av, ångrar och registrerar en intern överföring.
- Arkiverade konton och reserver kan återaktiveras. Vid granskningen hittade Claude två fall där återaktivering kunde ändra lönekontots roll och ett fall där en senare arkivering flyttade skatteavsättningen i en äldre Excel-export. Alla tre har rättats och täcks av regressionstester. Sparmål utgår från den senaste återkommande insättningen i årets plan utan antagen avkastning. Slutbetalning av lån visar amortering och ränta var för sig.
- Vid uppgradering från 1.0.3 skapas en skyddskopia före övergången till databasschema 4. För att gå tillbaka till 1.0.3 krävs en kopia från före uppgraderingen. Se [installationsguiden](docs/installation.md).
- Alla 780 tester godkändes på Debian med enbart fiktiva uppgifter i tre grupper med 260 tester vardera utan överhopp. Chromium provades vid 320, 390, 768 och 1 440 pixlar i ljust och mörkt läge. Bildrapporten med 24 vyer ligger utanför Git.
- Isolerade Docker-prov från 1.0.3 till 1.0.4 med standardmapp respektive separat kopiemapp godkändes. Proven omfattade omstart, hälsa, granskning av skyddskopian och årsskifte. Alla 37 filer i avbildens `/app` stämde med källkoden.
- När den separata kopiemappen avsiktligt kopplades från i testmiljön stannade uppgraderingen med schema 3 och befintliga poster kvar. Återgång till 1.0.3 med skyddskopian i en separat datamapp provades med båda kopiemapparna. Saldon och rader stämde i båda fallen.

## 1.0.3 publicerad på main och latest

## Återställning och dataskydd 2026-12-27

Punkt 13, 16 och 36–41 är genomförda. 20 av 42 punkter återstår i arbetslistan, nummer 17–35 och 42. Efter ägarens godkännande publicerades [d35a7c8](https://github.com/Jfb3rg/KronSynq/commit/d35a7c81663bc80c2a1bd2f702cb84964736d0fc) på main. Alla 743 tester godkändes i [GitHub Actions](https://github.com/Jfb3rg/KronSynq/actions/runs/52033632494). Även bygget och provet med tom datamapp lyckades.

Docker-taggarna `v1.0.3` och `latest` verifierades anonymt i GHCR. Båda pekade på `sha256:ac7ac5b54be6f12d472058ea708d30c6e976b5ae08360b5662a99e1b04de49fe`. Alla 37 filer i `/app` stämde med den publicerade koden. Ingen Git-tagg eller GitHub-utgåva skapades. Unraid och dev är orörda. Ägaren uppdaterar själv i Unraid.

- Före återställning visar KronSynq [en jämförelse med kopian](docs/handbok.md#uppdatera-säkerhetskopiera-och-backa). Granskningen använder en privat arbetskopia. Vid bekräftelse kontrolleras kopians innehåll på nytt och en skyddskopia verifieras. Inga ändringar av ekonomidatabasens schema.
- Hälsokontrollen läser tabellerna utan att skapa en saknad fil. Uppladdningar får tydliga fel vid ogiltig storlek och avbrott. Filhämtning provades med 42 172 416 byte under 81 sekunder och identisk kontrollsumma.
- Skydd mot ändringar från äldre flikar för konton, lån, avlästa saldon, kalkyler, abonnemang, priser och inställningar. Väntande ändringar nekas när återställningen har avslutat sessionen. Ladda om öppna flikar efter uppdatering.
- Claude granskade ändringarna och tog fram installationsflödet med läsrätt. Lokalt verifierades skalkommandon, versionslänkar, kontrollsummor, avbrott, portkrock och Compose. Även [första körningen på GitHub](https://github.com/Jfb3rg/KronSynq/actions/runs/52033632559) lyckades med alla 21 installationsprov.
- Alla 743 tester godkända på Debian i tre grupper med 248, 248 och 247 tester utan överhopp. Testservern loggade att en lokal klient stängde en anslutning mellan anrop. Återställning provad i Chromium vid 320, 390, 768 och 1 440 pixlar i ljust och mörkt läge. Lokal bildrapport utanför Git.
- Docker-prov med enbart fiktiv ekonomi från koden i v1.0.0. Fyra uppgraderingar med standardmapp respektive separat kopiemapp via Compose och med den vanliga Unraid-mallens inställningar. Inloggning, konton, årsskifte, månadsbelopp, årssummor, historik och återställning kontrollerade. Den nya delposten för lönekontots planerade utbetalningar från 1.0.1 kontrollerades separat. Tom installation med tidigare kopiemapp provad för båda alternativen. Körning utan root, ikon och alla 37 filer i `/app` verifierade. Inga prov på en verklig Unraid-server.

## 1.0.2 publicerad på main och latest


## Automatisk säkerhetskopiering 2026-12-27

Efter ägarens godkännande publicerades [3bd6bab](https://github.com/Jfb3rg/KronSynq/commit/3bd6bab442397e77fd631fd5151021cd38d1a9b2) på main. Alla 722 tester godkändes även i [GitHub Actions](https://github.com/Jfb3rg/KronSynq/actions/runs/52021731028). Bygget och provet med tom datamapp lyckades. Docker-taggarna `v1.0.2` och `latest` verifierades anonymt i GHCR. Båda pekade på `sha256:bf780a6b32238742ee9967668144a8971f7165de2c37250bf11aef4e46d950f5`. Alla 37 filer i `/app` stämde med den publicerade koden.

Ingen Git-tagg eller GitHub-utgåva skapades. Utvecklingsgrenen och Unraid är orörda. Ägaren uppdaterar själv i Unraid och väljer sedan schema i KronSynq.

- Punkt 14–15 i granskningen har genomförts och granskats tillsammans med Claude. [Handboken](docs/handbok.md#automatisk-säkerhetskopiering) visar hur man aktiverar schema och valfri gallring. Båda är avstängda från början. En befintlig montering av `/backup` kan användas direkt.
- Schemat och registret ligger i `/data/backup_schedule.sqlite` utanför ekonomidatabasen. Gallring kräver en ny verifierad kopia. Manuella kopior, skyddskopior och ändrade filer lämnas kvar.
- Alla 722 tester godkända på Debian i tre grupper med 241, 241 och 240 tester utan överhopp. Av dessa gäller 21 nya tester automatiken. Gränssnittet provat vid 320, 390, 768 och 1 440 pixlar i ljust och mörkt läge.
- Isolerade Docker-prov med fiktiva uppgifter och användar-ID 1000 och 99. Alla 37 förväntade filer i `/app` kontrollerade. Schemat körde utan webbläsare vid valt klockslag. Omstarter, missad körning, bortkopplad eller skrivskyddad mapp och återställning i en tom installation provades.


## Högprioriterade rättningar 2026-12-26

Den tidigare [utgåvan 1.0.0](https://github.com/Jfb3rg/KronSynq/releases/tag/v1.0.0) är oförändrad. Inget byte av databasschema. Ägaren uppdaterar själv i Unraid. Efter ägarens godkännande klarade [d78a7e6](https://github.com/Jfb3rg/KronSynq/commit/d78a7e63a9c60989e9144973a38bf33ac42e6a1d) alla 701 tester i [GitHub Actions](https://github.com/Jfb3rg/KronSynq/actions/runs/52007121820). Docker-taggarna `v1.0.1` och `latest` verifierades med anonym läsning från GHCR. Båda avsåg samma avbild med digest `sha256:180c6b7fbdb778de994a375b67fe6869d9cee5ea162b2cdbeeeb7e302509a14d`. Ingen Git-tagg eller GitHub-utgåva skapades.

- 01–03 är åtgärdade. Bankkonton och använda konton skyddas mot omklassning. Lönekontots plan och bokförda saldo har egna flöden.
- 04–07 är åtgärdade. Beloppsreglerna stämmer överens i Python och Chromium. Tomma referenser, halva ören och dragningsdatum för autogiro har provats vid Excel-import och återimport.
- 08–12 är åtgärdade. Den frivilliga mappen `/backup` fungerar tillsammans med `/data/backups`. Återställning kan göras från båda. Inställningar hanterar fel i kopiemappen separat. Uppladdning med Unicode-lösenord har provats i Chromium.
- Verifierat på Debian med enbart fiktiva uppgifter. Alla 701 tester godkända i tre grupper med 234, 234 och 233 tester utan överhopp. Kontroll av installationsskript, mallar, låsta revisioner, kontrollsummor samt båda Compose-konfigurationerna godkänd.
- Lokal Docker-avbild granskad mot alla 35 förväntade filer i `/app`. Körning utan root med användare 1000 och separat prov med 99 för Apps. Kopia återställd i ny container med tom datamapp. Bortkopplad och skrivskyddad montering provade. Full lagring simulerad i test.
- Ägaren kan nu uppdatera i Unraid och prova gränssnittet samt behörigheter för vald servermapp. [Installationsguiden](docs/installation.md#välj-kopiemapp) gäller även befintliga mallar. Listning i Apps återstår. Övriga punkter i granskningen hanteras separat.

## Övergång till main och latest 2026-12-26

Arbetet fortsätter på main. Den tidigare utvecklingsgrenen ligger kvar i väntan på ägarens installationsprov och godkännande av borttagning. Ägaren sköter själv Unraid. Befintliga utgåvor och installationer lämnas orörda.

[Installationsguiden](README.md#installera-på-unraid), båda Unraid-mallarna och Compose använder `ghcr.io/jfb3rg/kronsynq:latest`. Vid övergången pekade latest och v1.0.0 på samma avbild. Vid övergången var installationsskriptet låst till revision 9cfe79d. För 1.0.1 hänvisar README till skriptet i 3533f13 som hämtar mallen i c6da94c. Programändringar med högre versionsnummer går genom test och bygge före uppdatering av latest. GitHub-utgåvor skapas separat efter godkännande.

Isolerade prov på Debian omfattar installation, portar, filskydd, lokala tester och simulerad publicering. Verklig installation i Unraids gränssnitt, nästa godkända publicering och Apps-granskningen återstår. Se [utvecklingsguiden](docs/utveckling.md) och [checklistan för Apps](docs/community-apps.md).

## Historik från utvecklingsversionen 0.4.2-dev

## Verifierad utvecklingsleverans 2026-12-25

Revision `cd870eca3e3b011e2c8be8ee6be775a63e7166b0` körs som 0.4.2-dev. Samtliga 630 tester godkändes lokalt och i [GitHub Actions 51841530900](https://github.com/Jfb3rg/KronSynq/actions/runs/51841530900). Avbilden `ghcr.io/jfb3rg/kronsynq@sha256:94f0bcce66b362b1c780e5c57680dc27aedd00790d63f242e0f8b7d66f961b76` kunde hämtas anonymt. Både revisionsetiketten och dev pekade vid leveransen på samma digest. Alla 34 programfiler stämde med källan.

Uppgradering från 0.4.1-dev och återgång med tidigare kopia provades med fiktiva uppgifter. Ett isolerat prov på Unraid bekräftade normal återställning, avvisad trasig kopia med bibehållen session, årsavgift och validering. Driftens säkerhetskopia verifierades före bytet. Ekonomitabellerna efter uppdateringen stämde med förkopian. Databas, hälsokontroll, nekad obehörig åtkomst, ikonfiler och inloggningsvy är kontrollerade. Lokal GUI-rapport under release-042 med 210 bilder från testsviten och en extra bild av valutavalet. Belopp sparat före periodbyte provades även efter omladdning i mobilbredd.

Nästa steg är ägarens prov av utvecklingsversionen. Inga ändringar på main eller stabil publicering före godkännande. Listning i Unraid Apps och visuell kontroll av den inloggade Docker-vyn återstår.

## Rättningar efter releasegranskningen 2026-12-25

De fem fynden från 0.4.1-dev har fått rättningar och riktade prov. Testerna finns i test_restore042, test_period042, test_period042_ui, test_excel042 och test_inputs042. Håll privata arbetsböcker utanför testerna. Vid periodbyte på en månadspost väljs framtida prisändringar var för sig. Redigering av ett helt betalningsschema med flera priser kräver bekräftelse vid ändrad period. Äldre exporter som saknar betalsätt kan inte automatiskt återskapa denna uppgift.

## Releasegranskning av 0.4.1-dev 2026-12-25

Vänta med stabil release. Vid granskningen av 3fb3cf6 tillsammans med Claude Code godkändes samtliga 594 befintliga tester. Kompletterande prov med fiktiva uppgifter visade fem avvikelser.

1. En avvisad återställning från en äldre kopia kan ersätta den aktiva databasen före misslyckad migrering. Detta stoppar release.
2. En framtida månadsavgift kan ersätta en ny årsavgift vid periodbyte i både prognos och kopia. Detta stoppar release.
3. Vid periodbyte med belopp kan ett valutapris övergå till fast pris i kronor utan att det framgår.
4. Excel-återimport av kortfaktura och reservuttag kan tappa autogiro.
5. Ogiltiga datum och vissa saknade referenser kan ge internt fel.

Lokal rapport för denna granskning finns i GUI-katalogen under release-041. Ren start, rätt ikonfil, separat kaka och vanlig återställning är provade isolerat på Unraid med utvecklingsavbilden. Två gamla ikonkopior för utvecklingscontainern är ersatta och verifierade. Kontroll i inloggad Docker-vy återstår.

Utkasten i tools/release är inaktiva. YAML och skalsyntax är kontrollerade lokalt. Efter nya prov och uttryckligt godkännande behövs granskad versionsinformation, stabilt versionsnummer i app och avbild, skydd för miljön stable och en godkänd tagg på main. Utkastet förutsätter att versionsinformationen sparas utan suffixet .example och att arbetsflödet aktiveras separat. Stabil installation och listning i Unraid Apps återstår.

## Verifierad utvecklingsleverans 2026-12-25

Revision `3fb3cf60ab3f575cd468ae9303dec0d2046b3929` är installerad som 0.4.1-dev. [GitHub Actions 51812090001](https://github.com/Jfb3rg/KronSynq/actions/runs/51812090001) godkände samtliga 594 prov och publicerade utvecklingsavbilden med digest `sha256:f21d0907b305a1b715acd6eebe9ec3b9cc92ce7b6afd13b0e085862775b23abe`. Anonym hämtning och alla 34 programfiler verifierades för den publicerade avbilden.

Säkerhetskopian kontrollerades före bytet. Efter installationen stämde ekonomitabellerna med kopian från före databasuppgraderingen. Databaskontroll, hälsostatus, nekad obehörig åtkomst och inloggningsvy godkändes. Ikonens adress på containern och filen från GitHub kontrollerades från Unraid. Visuell bekräftelse i Unraids egen Docker-vy återstår.

## Lokala prov och spårbarhet
Alla 594 prov är godkända lokalt. Kontrollerna omfattade 320, 390, 768 och 1 440 pixlar i ljust och mörkt tema. Alla 34 programfiler i det lokala Docker-bygget stämde med källan. Uppgradering från 0.4.0-dev och återgång med tidigare kopia provades med fiktiva uppgifter.

De 28 punkterna från granskningen av 0.4.0-dev har behandlats. Prov med fiktiva uppgifter finns i följande filer.

| Område | Punkter | Prov |
| --- | --- | --- |
| Konton, lån, prognos, reserver och avrundning | 1–3, 9, 28 | `test_flow041.py`, `test_calendar.py`, `test_copy_ui.py` |
| Import och export | 4–8, 14–18, 23–26 | `test_excel041.py`, `test_excel041_ui.py` |
| Betalningsscheman, kurser och frister | 10, 13, 20–22, 27 | `test_subs041.py`, `test_subs041_ui.py` |
| Ångra kopiering och tidigare ändringar | 11–12, 19 | `test_undo041.py`, `test_copy_ui.py` |

KronSynqs ikon finns som SVG och PNG. `test_icon041.py` kontrollerar båda filerna och Unraid-mallarna. Stabil version och publicering på main inväntar godkännande. Ingen listning i Community Applications.

Vid uppgradering från 0.4.0-dev sparas en säkerhetskopia före tillägget av den valfria betalningsdagen i abonnemangstabellen. Schema 3 behålls. Vid återgång används en kontrollerad kopia från före uppgraderingen. Äldre Excel-filer kan sakna detaljer om summerade poster. Prognosen uppskattar om en månad är delvis ifylld. Markering som Klar gäller alltid före den bedömningen.

## KronSynq 0.4.0-dev

## Verifierad utvecklingsleverans 2026-12-25

Revision `d973cb54719a4209ccb5ae3af797889debd592a9` är installerad som 0.4.0-dev. [GitHub Actions 51787512528](https://github.com/Jfb3rg/KronSynq/actions/runs/51787512528) och lokala prov godkände samtliga 479 tester. Avbildens digest är `sha256:3c8f116e45f2ee4d6530863679d5c25e8f6a43c369e9259934e3086fe36cc86d`. Alla 33 programfiler stämde med revisionen.

Årstabellen fick en extra kontroll efter första CI-provet. Beloppen hålls på en rad och ören visas när de finns. Kontrollerna omfattade 320, 390, 768 och 1 440 pixlar i Chromium samt ljust och mörkt tema med fiktiva uppgifter. Isolerad uppgradering från 0.3.14-dev, säkerhetskopiering och ångring godkändes. Efter installationen kontrollerades databas, åtkomstskydd, inloggningsvy, stilmallar, skript och hälsostatus. En skrivskyddad jämförelse mot kopian visade oförändrade ekonomitabeller. Tidigare månadsberäkningar gav samma resultat före och efter versionsbytet.

## Gränssnitt och betalningar

Åtgärderna efter granskningen omfattar alla åtta flikar. Månadsval finns vid månadens namn. Behåll säkerhetskopiering och lösenordskontroll för rensning och återställning. För manuella utgifter gäller att utfall anger belopp och Betald bekräftar betalningen. Befintliga markeringar och belopp lämnas orörda. Databasschemat är fortsatt version 3.

Regressionsprov finns i test_review040, test_ui040, test_overview040 och test_forms040. Granska även manuell användning i egen webbläsare. Fysisk telefon och bankkoppling ingår inte i provningen. Stabil version och sammanslagning med main väntar på ägarens godkännande.

## Historik för 0.3.14-dev

## Verifierad utvecklingsleverans 2026-12-25
[GitHub Actions 51755229670](https://github.com/Jfb3rg/KronSynq/actions/runs/51755229670) godkände samtliga 445 prov för `30f87e2133c3441b2bee5729fe2c900b6c5f5a35`. Installerad avbild `ghcr.io/jfb3rg/kronsynq@sha256:57a3eb0a87329f461b0836be9aa67d6ef2f0f4084fbff83b83518188708fdb6b`. Båda etiketterna, anonym hämtning och alla 31 programfiler kontrollerade. 19 riktade prov godkända i den publicerade avbilden. Uppgraderat från 0.3.13-dev med verifierad säkerhetskopia. Hälsa, revision, databas, åtkomst, rättigheter, inloggningsvy och levererade filer godkända på Unraid. Alla tio jämförda ekonomitabeller var oförändrade. Rensning och ångring provades i isolerad miljö. Knappen Rensa månad kontrollerad i kompakt och detaljerad budgetvy. Stabil version väntar på godkännande.

## Ångra månadsändringar
Månad och Inkomster visar ångring för den senaste stödda ändringen. Historiken sparas i samma transaktion i lokal databas, upp till tio steg per startmånad. Vanliga rader, månadsuppgifter, status, ändring framåt och båda typerna av rensning ingår. Direktinmatning och omedelbar ändring framåt slås ihop. Ångra rensning kräver lösenord och återställer även tidigare möjlighet att ångra kopiering. Andra månaders rader lämnas kvar. Nya konton och ändrad betalningsperiod hanteras separat. Ingen historik byggs bakåt för äldre ändringar.

Hela ångringen avbryts om en berörd månad, en kontokoppling eller prisschemat har ändrats. En äldre ändring kan inte alltid ångras efter återanvändning av radnummer. En tidigare Excel-ersättning med kopplingar kan stoppas om underlaget saknas. Visar berörda månader och kräver ny granskning om en automatisk dragning hunnit börja räknas.

Claude Code granskade riskerna med återanvända nummer, autogiro, prisperioder och direktredigering. 445 lokala prov godkända i fyra grupper (23, 16, 170 och 236). Kontrollerat båda rensningsvalen, återställd betalmarkering, ångring framåt över tolv månader och separat bruttolöneändring. Testat återställningsrutan i båda teman vid 320, 390, 768 och 1440 px. Isolerad start, 19 riktade prov och uppgradering från 0.3.13-dev i Docker godkända. Oförändrat databasschema.

## Historik för 0.3.13-dev

## Verifierad utvecklingsleverans 2026-12-25
[GitHub Actions 51748410031](https://github.com/Jfb3rg/KronSynq/actions/runs/51748410031) godkände samtliga 431 prov för `f43b411f172100df186b606e161d52a8de3eb0a4`. Installerad avbild `ghcr.io/jfb3rg/kronsynq@sha256:37aad08511b5bc439ad8a1126b86f5f4ea0707a1b091c0c469046379c0f93781`. Båda etiketterna, anonym hämtning och alla 30 programfiler kontrollerade. Sex nya serverprov även godkända i den publicerade avbilden med fiktiva uppgifter. Uppgraderat från 0.3.12-dev med kontrollerad säkerhetskopia. Hälsa, revision, databas, åtkomst, rättigheter, inloggningsvy och levererade filer godkända på Unraid. Alla tio jämförda ekonomitabeller var oförändrade. Inloggad redigering och rensning provades i isolerad miljö. Stabil version väntar på godkännande.

## Ändra framåt och rensa månad
Ändring framåt är frivillig per budgetrad. Kontrollera förhandsvisningen före sparning. Samma serie eller abonnemang krävs. Behåll tidigare månader, egna belopp och kurser, betalda poster, registrerade utfall, avstämda och klara månader. Prisscheman i SEK får en ny prisperiod. Direktinmatning sparar först den valda månaden. En ändring framåt saknar separat ångraknapp.

Rensa månad finns under anteckningen i Månad, Budget. Inget förvalt val. Behåll raderna och nollställ betalmarkeringar och utfall eller ta bort hela månadsbudgeten inklusive reservavstämningar. Båda valen tar bort manuellt vald status och månadens möjlighet att ångra kopieringen. Avlästa lånesaldon och fondvärden finns kvar. Bekräfta med lösenord. Samtidiga ändringar eller misslyckad säkerhetskopiering avbryter åtgärden. Återställning ersätter hela databasen.

Claude Code granskade risker med serier, betalda rader, prisperioder, avstämningar och säkerhetskopiering. 431 lokala prov godkända i fyra grupper (23, 16, 248 och 144). Dialogerna provade i båda teman vid 320, 390, 768 och 1440 px. Isolerad Docker-start och byte från 0.3.12-dev godkända. Oförändrat databasschema.

## Historik för 0.3.12-dev

## Verifierad utvecklingsleverans 2026-12-25
[GitHub Actions 51745835187](https://github.com/Jfb3rg/KronSynq/actions/runs/51745835187) godkände samtliga 424 prov för `4cc5dec0e9ddc00a7909d1a88f16aa614f6c59e9`. Installerad avbild `ghcr.io/jfb3rg/kronsynq@sha256:217e7539123ad193778c5f67705d78afb75e5ea54e8fbb083b4843aa2fc86be1`. Kontrollerat båda etiketterna, anonym hämtning och alla 29 programfiler. Uppgraderat från 0.3.11-dev med verifierad säkerhetskopia. Hälsa, revision, databas, åtkomst, rättigheter, inloggningsvy och levererade filer godkända på Unraid. Alla tio jämförda ekonomitabeller var oförändrade. Förhandsvisning kontrollerad med skrivskyddad anslutning. Kopiering och ångring provades i isolerad miljö med fiktiva uppgifter. Stabil version väntar på godkännande.

## Kopiera till hela nästa år
Välj en månad som mall. Förslaget visar disponibelt belopp per månad och en lista över återkommande poster som kan väljas bort. Bara nya månader skapas. Hela kopieringen har gemensam revisionskontroll och skrivtransaktion. Ångring kan ske per månad eller gemensamt för orörda kopior.

Claude Code granskade bland annat betalningsdatum, vanliga årsräkningar, valuta, lånebetalningar och ångring. 424 godkända lokala prov i fyra grupper (23, 16, 156 och 229). Testat årsskifte, redan sparad månad, dubbletter, halvår och år, skottår, ändrad källa och ändrat mål, bortvalda poster, avbrott, ångring och uppgradering från 0.3.11-dev. Ingen datamigrering.

## Historik för 0.3.11-dev

## Verifierad utvecklingsleverans 2026-12-25
[GitHub Actions 51743191248](https://github.com/Jfb3rg/KronSynq/actions/runs/51743191248) godkände samtliga 418 prov för `05d1061e3a8dbe747e538a9e5600060981b750fc`. Installerad avbild `ghcr.io/jfb3rg/kronsynq@sha256:28926ac88978ccab67d6bbf8928c23176c376ea9d53db7df30d1f8775aff62ea`. Kontrollerat båda etiketterna, anonym hämtning och alla 29 programfiler. Uppgraderat från 0.3.10-dev på Unraid. Verifierat säkerhetskopior, 17 oförändrade tabeller, främmande nycklar och att bara schemaversionen ändrats i meta. Hälsa, revision, rättigheter, inloggningsvy och levererade filer godkända. Redigeringen provades lokalt med fiktiva uppgifter. Stabil version väntar på godkännande.

## Betalningsperiod på abonnemang
Välj intervall direkt i Månad och Abonnemang. Vanliga månadsrader följer med vid kopiering. Engångsposter hoppas över som standard. För längre intervall skapas betalningsschemat tillsammans med raden. Ett byte i en senare månad bevarar tidigare perioder. En befintlig Excel-rad med samma namn behåller belopp och betalmarkering vid synkning. Schemat sparas i databasen och ingår i SQLite-kopian.

Claude Code granskade bland annat överlappande scheman, importerade rader och kopiering. 418 godkända lokala prov i fyra grupper (23, 16, 234 och 145). Provat nyinstallation, byte från 0.3.10-dev, automatisk kopia före schema 3, skottår, prisändringar, upprepad synkning och redigering i båda vyer med fiktiva uppgifter.

## Historik för 0.3.10-dev

## Verifierad utvecklingsleverans 2026-12-24
[GitHub Actions 51678449384](https://github.com/Jfb3rg/KronSynq/actions/runs/51678449384) godkände samtliga 411 prov för `66f45a6f63495e17c17071a6faab4512eb8f0df5`. Den första körningen ersattes efter långsam hämtning av teckensnitt. Samma 411 prov godkändes även lokalt i en ren kopia.

Installerad avbild `ghcr.io/jfb3rg/kronsynq@sha256:972fab9d4222c4a57def40223a373bfccafd84cd0297ccbd4d40a0d171f2868f`. Kontrollerat båda etiketterna, anonym hämtning och alla 29 programfiler. Uppgraderat från 0.3.9-dev med kontrollerad säkerhetskopia. Hälsa, revision, databas, åtkomst, rättigheter, inloggningsvy och levererade filer godkända på Unraid. Alla tio jämförda ekonomitabeller var oförändrade. Inloggad redigering provades lokalt med fiktiva uppgifter. Stabil version väntar på godkännande.

## Betalning per abonnemang
411 godkända lokala prov i fyra grupper (22, 144, 85 och 160). Kontrollerat nyinstallation och byte från 0.3.9-dev med fiktiva uppgifter. Claude Code granskade bland annat betalningsfilter, förfallopåminnelser, kortfakturor och månadskopiering.

Månad och Abonnemang ändrar samma betalningssätt. Ett manuellt abonnemang ingår i Kvar att betala själv tills det markerats som betalt. En automatisk betalning syns separat före dragningen. Kreditköp ligger kvar i budgeten och kortfakturan kräver en egen rad. Valet finns också på betalningsschemat för nya debiteringar. Ingen datamigrering eller automatisk omklassificering av importerade uppgifter. Prov med tre betalningssätt, ändring i båda vyer, nollutfall, aviseringar, datumgräns, årsskifte och separat faktura.

## Historik för 0.3.9-dev

## Verifierad utvecklingsleverans 2026-12-24
[GitHub Actions 51672190119](https://github.com/Jfb3rg/KronSynq/actions/runs/51672190119) godkände samtliga 409 prov för `043ba3248c9cad6128f655167fda2f3aade2366b`. Installerad avbild `ghcr.io/jfb3rg/kronsynq@sha256:a48d86feb0df64cee89d27e2ffcc1ff02d2a7e15da300dee43fb7fe35eea68b4`. Kontrollerat båda etiketterna, anonym hämtning och alla 29 programfiler. Uppgraderat från 0.3.8-dev med kontrollerad säkerhetskopia. Hälsa, revision, databas, åtkomst, rättigheter, inloggningsvy och levererade filer godkända på Unraid. Alla tio jämförda ekonomitabeller var oförändrade. Inloggad redigering provades lokalt med fiktiva uppgifter. Stabil version väntar på godkännande.

## Redigera med hopfällda grupper
409 lokalt godkända prov i fyra grupper (21, 144, 85 och 159). Kontrollerat nyinstallation och byte från 0.3.8-dev med fiktiva uppgifter. Claude Code granskade vybyte, webbläsarlagring och åtkomst till fälten på mobil.

I föregående version kunde alla rader förbli dolda efter byte av vy. När användaren trycker på Detaljerad öppnas nu grupper med poster. Kompakt behåller sina gruppval. Knappen Ändra öppnar radens formulär i båda vyerna. Månadsvy finns även i Inställningar. Nekad läsning eller skrivning i webbläsarens lokala lagring hindrar inte byte av vy. Ingen ändring av beräkningar eller databasformat.

## Historik för 0.3.8-dev

## Verifierad utvecklingsleverans 2026-12-24
[GitHub Actions 51669923657](https://github.com/Jfb3rg/KronSynq/actions/runs/51669923657) godkände alla 407 prov för `93f89fc3b15e31e7366038c0b1cdf4f855484684`. Installerad utvecklingsavbild `ghcr.io/jfb3rg/kronsynq@sha256:d157478df74e9739cd9cb98f10511728f1437e02dad12d533d3a24b832744ebf`. Båda etiketterna, anonym hämtning och alla 29 programfiler kontrollerade. Uppgradering från 0.3.7-dev på Unraid med verifierad säkerhetskopia. Hälsa, databas, behörigheter, inloggningsvy och levererade filer godkända. Alla tio jämförda ekonomitabeller var oförändrade. Sparandet stämde mellan Månad, Skulder & sparande och År på båda sidor om årsskiftet. Inloggad redigering provades med fiktiva uppgifter lokalt. Ingen stabil publicering.

## Förenklad månadsvy och autogiro
407 lokalt godkända prov i fyra grupper (21, 144, 83 och 159). Provad nyinstallation och uppgradering från 0.3.7-dev i isolerade containrar med fiktiva uppgifter. Kontrollerat beloppsändring i en hopfälld spargrupp efter öppning, sparande från två vyer, snabba löneändringar, datumval på mobil och dator samt kopiering över februari. Claude Code granskade bland annat snabba ändringar, mobilvisning, förfallodatum och betalningssätt.

Kompakt vy är förval när inget sparat val finns. Inkomster sköter lönerna. Sparande visar ett gruppbelopp. I Skulder & sparande redigerar Ändra samma post. Autogiro använder befintligt datum eller månadens början. Ett betalningsschema styr kommande schemarader. Ingen datamigrering krävs. Stabil version väntar på godkännande.

## Historik för 0.3.7-dev

## Verifierad utvecklingsleverans 2026-12-24
[GitHub Actions 51665219929](https://github.com/Jfb3rg/KronSynq/actions/runs/51665219929) godkände samtliga 404 prov för `9f3829f785d6e623a952ae25bd61b1d247362e2f`. Installerad avbild `ghcr.io/jfb3rg/kronsynq@sha256:62f82a1876c09b2f356fedb88752fd522b63773426b2c95f838586464888c2f7`. Kontrollerat båda etiketterna, anonym hämtning och alla 29 programfiler. Direkt uppgradering från 0.3.5-dev med verifierad säkerhetskopia. Hälsa, revision, databas, åtkomst, rättigheter, inloggningsvy och levererade filer godkända på Unraid. Nio befintliga ekonomitabeller var oförändrade vid kontrollen efter installationen.

Sparande för vald månad stämde mellan Månad, Skulder & sparande, År och dess underlag på båda sidor om årsskiftet. Inloggade webbläsarprov med fiktiva uppgifter på Debian i fyra skärmbredder och två teman. Invänta användarens godkännande före stabil version.

## ISK och marknadsvärden
404 lokalt godkända prov (20, 144, 82 och 158). Claude Code granskade bland annat värdedatum, arkivering, borttagning och Excel-export. Nyinstallation och direkt uppgradering från 0.3.5-dev provade med fiktiva uppgifter. Mellanbygget 0.3.6-dev godkändes i [GitHub Actions 51663741244](https://github.com/Jfb3rg/KronSynq/actions/runs/51663741244) med 399 prov. Funktionerna ingår i 0.3.7-dev.

Kontrollera att sparraderna i Skulder & sparande visar insättningar skilt från marknadsvärde. Ett oavläst fondvärde ska vara okänt. Namnregler hör hemma i den privata datakatalogen. Den separata tabellen investment_values skapas vid uppstart. Befintliga belopp och kontokopplingar ska vara oförändrade efter bytet.

# KronSynq 0.3.6-dev

## Autogiro och sparande
399 godkända prov lokalt (19, 144, 82 och 154). Efter justering av månadslänken kördes de två berörda webbläsarproven igen. Lokal Docker-nyinstallation och uppgradering från 0.3.5-dev godkända. Claude Code granskade bland annat beräkningsdatum, sparmarkeringar och kommande betalningar.

Autogiro härleds vid läsning, även för befintliga importer. Ingen bankkontakt. Utan förfallodatum används första dagen i den registrerade månaden. Uppgifter från enbart prognos bokförs aldrig. En okopplad sparrad syns direkt under Skulder & sparande. Ett nytt konto knyts till den valda raden först vid sparning.

# KronSynq 0.3.5-dev

## Verifierad utvecklingsleverans 2026-12-24
[GitHub Actions 51660167590](https://github.com/Jfb3rg/KronSynq/actions/runs/51660167590) godkände 391 prov för `8925409b7ee603ea79c05fb50caec4e87662c681`. Utvecklingsversionen installerades med `ghcr.io/jfb3rg/kronsynq@sha256:09e53cc7162f02de24de85b8b44b26fbc76cfecff7a6f8bd4fe42d86b22e1cb3`. Båda etiketterna kontrollerade. Anonym hämtning och alla 29 programfiler verifierade. Isolerad nyinstallation och byte från 0.3.4-dev godkända. Kontrollerad säkerhetskopia före installation. Oförändrade ekonomitabeller bekräftade efter installationen.

Unraid klarade kontroll av hälsa, rättigheter, databas, åtkomst utan inloggning, levererade filer och versionsnummer i Chromium vid 320, 390, 768 och 1 440 pixlar. Inloggade prov utfördes på Debian med enbart fiktiva uppgifter. Invänta användarens godkännande före stabil version.

## Abonnemang och sparande
391 godkända prov lokalt i fyra grupper (17, 143, 82 och 149). Nyinstallation och uppgradering från 0.3.4-dev godkända med fiktiva uppgifter i isolerad Docker. Claude Code granskade bland annat betalsätt vid återstart, snabb inmatning, årsbelopp och egna syften vid återimport. Dessa områden har fått rättningar och utökade prov.

Starta igen gäller den valda månaden. För en schemalagd tjänst finns en separat återstart med datum. Kontrollera efter uppdatering att versionen visas i sidhuvudet. Ladda om öppna flikar. Konto väljs på sparraden och ingen historisk överföring flyttas vid installation.

# KronSynq 0.3.4-dev

## Kalenderår och reserver
[GitHub Actions 51657029067](https://github.com/Jfb3rg/KronSynq/actions/runs/51657029067) godkände samtliga 384 prov för `731e511fb81e414eae1c46140b23aeedbc974abe`. Samma antal godkända lokalt (16, 143, 81 och 144). Claude Code bidrog med rättningar och tester för Excel samt granskning av årsskiftet och arkivering.

Utvecklingsversion installerad och verifierad 2026-12-24. GHCR-taggarna dev och revisionen pekade på `ghcr.io/jfb3rg/kronsynq@sha256:f0df1013f2948ec014a5f5dea1aa723f43c681182ee56f6df2295b14db86ed98`. Anonym hämtning och alla 29 programfiler kontrollerade på Debian. Isolerad nyinstallation och byte från 0.3.3-dev godkända med fiktiva uppgifter. Validerad säkerhetskopia före byte. Samma filer på Unraid. Hälsa, revision, databas, rättigheter och oförändrade ekonomiposter kontrollerade. Inloggningens versionsnummer och levererade skript och stilmallar verifierade i Chromium vid 320, 390, 768 och 1 440 pixlar. Inloggade webbläsarprov använder bara fiktiva uppgifter på Debian.

Vid användarprov, ladda om äldre flikar och kontrollera att 0.3.4-dev visas. Kontrollera kalenderår i båda reservvyerna samt månadshistorik för abonnemang med uppehåll. Befintliga importer, planerade rader och betalmarkeringar ändras inte vid uppgradering. Invänta godkännande före eventuell stabil version.

# KronSynq 0.3.3-dev

## Verifierad utvecklingsleverans 2026-12-24
[Actions 51644825840](https://github.com/Jfb3rg/KronSynq/actions/runs/51644825840) körde 348 godkända prov och publicerade `79329845a14319593005f8b0bb255b7c91e557ae`. Både dev och revisionsetiketten pekade vid leveransen på `ghcr.io/jfb3rg/kronsynq@sha256:9c98d0c1b5a2a15b4ae49e216e0d922c1ab9f38248d3dc3ffbc1aad8a8b99845`. Avbilden hämtades anonymt. Samtliga 29 programfiler stämde med källkoden lokalt och på Unraid. Isolerad nyinstallation och byte från den publicerade 0.3.2-dev med fiktiva uppgifter godkända.

Säkerhetskopian validerades före bytet. Hälsa, filrättigheter, version, revision, databas och statusutlösare kontrollerades. Inloggningssidan med versionsnummer och levererade skript och stilmallar verifierades i Chromium vid 320, 390, 768 och 1 440 pixlar. Åtkomst till konton nekades utan inloggning. Borttagning av kopior testades bara i isolerad miljö. Ladda om öppna flikar.

## Uppföljning av KRAV.md 2026-12-24
Alla 348 tester godkända lokalt i två delar, 304 och 44. Docker-prov och uppgradering från 0.3.2-dev med fiktiva uppgifter godkända.

Samtliga sex granskningsområden har fått rättningar. Claude Code utvecklade aviseringarna och hanteringen av kompletterande Excel-blad samt granskade integrationen. Extra omprov omfattar bankkonton, manuella radval även på mallens rad, gles export och borttagning av en kopia efter återställning. Bokförda saldon och plan redovisas separat. Befintliga API-fält för plan behålls för kompatibilitet. Databasschema 2 är oförändrat.

Kompakt vy och fällbara grupper sparas i webbläsaren. Kontrollera på fysisk mobil att månadsvyn passar betalningsrutinen. Äldre importer kompletteras inte automatiskt. Ingen omimport krävs för uppdateringen.

## 0.3.2-dev

## Verifierad utvecklingsleverans 2026-12-24
[Actions 51637548776](https://github.com/Jfb3rg/KronSynq/actions/runs/51637548776) godkände samtliga 320 tester och byggde `c5fda414b008582ecaf2160662626db037bd5d51`. Både dev och revisionsetiketten pekade vid leveransen på `ghcr.io/jfb3rg/kronsynq@sha256:3feee27f82886c29dbae785a16f33c71d958aeb3ef3e960c6fc20cacda5ba782`. Avbilden hämtades anonymt. Alla 28 programfiler stämde med källkoden både lokalt och på Unraid. Den publicerade avbilden klarade isolerade prov med fiktiva uppgifter, inklusive uppgradering från 0.3.1-dev.

Säkerhetskopian validerades före bytet på Unraid. Efteråt verifierades revision, hälsa, databas, sex statusutlösare och filrättigheter. Inloggningssidan och levererade skript och stilmallar kontrollerades vid 390 och 1 440 pixlar. Konton krävde inloggning. Ladda om öppna flikar före redigering så att de skickar aktuell radversion. Ingen ny Excel-import behövs.

## Rättningar 2026-12-24
Granskningen omfattade 22 punkter. Radversioner skyddar ändring och borttagning. Avstämda saldon spärrar täckning. En ny SQLite-utlösare öppnar månaden när betalningsklass ändras. Databasschema 2 behålls. Webbläsarprov för två flikar, nätfel, säkerhetskopiering, mobilvisning och val mellan två likadant namngivna lån godkända. Claude Code utvecklade Excel-rättningar och beräkningar samt granskade integrationen. Slutgranskningen ledde till extra skydd för reservrader utan konto, bankkonton och okänt skuldsaldo vid återimport. Äldre test som uteslöt alla kortfakturor ersattes med ett prov som särskiljer återkommande faktura, engångsfaktura och reservuttag.

Samtliga 320 prov godkända lokalt i två delar, 290 och 30. Docker-byte från 0.3.1-dev och prov av säkerhetskopia med fiktiva uppgifter godkända. Behåll tidigare säkerhetskopior för kontroll av äldre importer. Historiska saldon ändras inte automatiskt i databasen.

## Verifierad utvecklingsleverans 2026-12-24
[Actions 51627571622](https://github.com/Jfb3rg/KronSynq/actions/runs/51627571622) godkände 229 tester och byggde d3d8c9b0ea240a091e4bf472bdf3fb0b08e0a3ec. Dev och revisionsetiketten pekade vid leveransen på `ghcr.io/jfb3rg/kronsynq@sha256:273b037780a399b4f886ba3f070f806e425987eea185392e929cd4163f3639e0`. Anonym hämtning och alla 28 programfiler verifierades. Den publicerade avbilden klarade separata prov med fiktiva uppgifter för status, årsskifte och årsavgift. Säkerhetskopian validerades före bytet på Unraid. Revision, databas, statusutlösare, filrättigheter, hälsa, nekad obehörig åtkomst och inloggningsvy kontrollerades efteråt.

## Utveckling 2026-12-24
Användaren markerar själv en månad som klar. Valet sparas per månad i meta. Fem SQLite-utlösare tar bort markeringen när underlaget ändras eller månaden tas bort. Tabellerna ligger kvar på schemaversion 2. Ingen omimport behövs. En ändring i ett annat fönster kräver ny granskning innan status sparas.

Fliken Abonnemang och gruppen i månaden visar samma poster. Avtal har egen översikt. Claude Code skrev åtta prov för överlappande poster och granskade sedan integrationen. Granskningen ledde bland annat till rättningar för årsavtal, sammanfogning från Excel, återställda betalmarkeringar och borttagna avtal. Befintliga möjliga dubbletter lämnas för manuell kontroll. Alla 229 tester godkända lokalt i två delar, 215 och 14. Webbläsarprov upptäckte ett visningsfel för avtal som rättades före omkörningen. Docker-uppgradering från 0.3.0-dev med fiktiva uppgifter godkänd.

## Verifierad utvecklingsleverans 2026-12-24
[Actions 51618527699](https://github.com/Jfb3rg/KronSynq/actions/runs/51618527699) godkände 210 tester och byggde 28b740b121e48b43033790b8074cb14192277008. Dev och revisionsetiketten pekade vid leveransen på `ghcr.io/jfb3rg/kronsynq@sha256:d29abd23630f20dbc916c8bfd279644ae7330b13f3dec9e203c2352e3e6ee315`. Anonym hämtning och alla 28 programfiler verifierades. Den publicerade avbilden klarade ett separat prov av årsskifte med fiktiva uppgifter. Säkerhetskopian validerades före bytet. På Unraid verifierades revision, databas, filrättigheter, hälsa, nekad obehörig åtkomst och inloggningsvy. Ingen Excel-import behövs vid uppdatering.

## Utveckling 2026-12-24
Månad är kvar som startsida. Inkomster följer samma period. Lön med utfall, flera löner, nollrader och snabbändring av lön har egna prov. Äldre räkningar och autogiron med lånebenämning grupperas vid visning utan att skapa amorteringar. Excel-kontrollsummorna behåller bladets tidigare uppdelning. Claude Code utvecklade kopieringsdialogen och webbläsarprov för nya och befintliga målmånader, årsskifte, mobil och samtidiga ändringar. Databasschema 2 är oförändrat. Alla 210 prov godkända lokalt i två delar, 198 och 12. Extra kontroll av tangentbordsnavigering över en stängd grupp ledde till rättning och nytt prov. Uppgradering från 0.2.1-dev testad med en fiktiv databas.

## Verifierad utvecklingsleverans 2026-12-24
[Actions 51518664076](https://github.com/Jfb3rg/KronSynq/actions/runs/51518664076) körde 200 godkända prov och byggde 7da9861495f409f0f782325ab84795d49d6f63b0. Den första Actions-körningen stoppade bygget när en andra import påbörjades för tidigt i ett webbläsarprov. Formuläret låses nu under sparandet och provet väntar på historikraden. Verifierat även med fördröjda svar. Dev och revisionsetiketten pekade vid leveransen på `ghcr.io/jfb3rg/kronsynq@sha256:3fa293fc2a2884c2ef682af6e3a08e481694ff67e0ad0455f4b560c8798221b6`. Anonym hämtning och alla 27 programfiler kontrollerade. Unraid kör den verifierade avbilden. Säkerhetskopia validerad före byte. Hälsokontroll, beständig databas, filrättigheter, inloggningsvy och nekad obehörig åtkomst verifierade.

## Rättningar i 0.2.1-dev
De nio avvikelserna i granskningen har fått rättningar och tester. Claude Code skrev sex transporttester samt importändringar och 34 importprov. En ny oberoende granskning gav tre ytterligare fall. Tom C22 hålls skild från noll genom export och återimport, äldre export med kortfaktura och saknade betalsätt ger varning, och möjliga dubbletter av manuella inkomst- och betalningsposter får en konfliktfråga. Tidigare importerade månader skrivs inte om automatiskt. Databasschemat förblir 2. Alla 200 lokala tester godkända. Docker-byte från 0.2.0-dev med fiktiv databas godkänt.

## Utveckling 2026-12-24
Samlat konto för fordonsskatt och linser, redigerbara avsättningar, avstämning, reservprognos och valutainmatning. Claude Opus skrev kursmodulen och 14 tester samt granskade integrationen. Sammanfogning av äldre import och uppdelning av betalningar i Excel har särskilda prov. Kursuppslag vid uttryckligt valutasuffix är på som förval och kan stängas av. Samtliga 147 lokala prov godkända. Docker-byte från 0.1.0-dev testat med fiktiv databas och automatisk kopia.

## Verifierad utvecklingsleverans 2026-12-24
[Actions 51496951781](https://github.com/Jfb3rg/KronSynq/actions/runs/51496951781) godkände 147 tester och byggde cd6059a9aed3015a615c68fb9fd24d6d425e70c2. Revisionsetiketten och dev pekade vid leveransen på `ghcr.io/jfb3rg/kronsynq@sha256:c8cced0ddd04455b34ea462b78a9edf39cb4f8063919485a28935d4b259630a5`. Anonym hämtning och kontrollsummor för programfilerna verifierade. Unraid kör denna avbild med beständig lagring. Säkerhetskopia validerad före bytet. Automatisk migreringskopia, schema 2, databasintegritet, filrättigheter, hälsokontroll, inloggningsvy och nekad obehörig åtkomst verifierade efter bytet.

## Tidigare leverans
Utvecklingsgren dev från 53d2ce4. Main och stabil publicering väntar på användarens godkännande.
Alla fyra underlag och GUI-rapporter granskade. 8313 är bas med 45 godkända ursprungliga prov. Claude Code skrev 74 regressionstester. Sju brister från basen rättades. Vid granskningen av integrerad kod identifierades ytterligare fyra fall kring kort, avtal, import och reservkurs. Alla har fått rättningar och tester. Lokal helkörning med Chromium gav 127 godkända prov utan undantag. Fiktiv arbetsbok, ändrad Excel-cell, återställning och beständig lagring efter containerbyte provade på Debian. GUI-rapport finns utanför Git.

## Verifierad utvecklingsleverans 2026-12-21
[Actions 50695211145](https://github.com/Jfb3rg/KronSynq/actions/runs/50695211145) körde 127 godkända tester och byggde f881439a00398aa436fa5ed92e74715571621bce. Både dev och revisionsetiketten pekade vid leveransen på `ghcr.io/jfb3rg/kronsynq@sha256:9c11477a30072ffe9d176b275a626556250806213d1356805c04079e097e125f`. Anonym hämtning verifierad. Unraid körde då avbilden låst till denna digest. OCI-revision, hälsokontroll, beständig databas efter containerbyte, filrättigheter, nekad obehörig åtkomst och första kontovyn är verifierade. Inget konto skapades på servern.

## Granskning 2026-12-24
Koden i 4bad661 granskades tillsammans med Claude Code. Samtliga 147 befintliga tester godkändes. Extra prov med fiktiva data visade avvikelser vid komplettering av avsättningar, återimport av kortköp, ändrad Excel-layout, sammanfogning, tomma blad, ångra efter avstämning, bokföring av kalkyl, kreditkortsfakturor och filtrering. Rapport och reproducerbara prov finns utanför Git under granskning-4bad661 i den lokala GUI-katalogen. Granskningen låg till grund för 0.2.1-dev.

## Nästa steg
Prova månadsstatus, abonnemang, Inkomster och kopiering till nästa månad på fysisk mobil. Kontrollera äldre importer och tidigare registrerade dubbletter manuellt. Undvik att ersätta befintliga månader med Excel för att uppdatera programmet. Vid osäker mappning ska förhandsgranskningen kontrolleras. Se även README. Ingen stabil publicering eller sammanslagning till main före användarens godkännande. Listning i Unraid Apps återstår.
