# Ändringslogg

## Publiceringsflöde · 2026-12-31

Nya programversioner får automatiskt en GitHub-utgåva efter godkända tester och verifierad Docker-publicering. Varje utgåva innehåller versionsinformation, uppdateringsråd, Unraid-mall, ikon och MIT-licens.

## 1.0.10 · Publicerad på main och latest 2026-12-31

[GitHub-utgåva med Unraid-mall, ikon och MIT-licens](https://github.com/Jfb3rg/KronSynq/releases/tag/v1.0.10)

- **Saldon.** Tomma extrakonton kan tas bort direkt på kontoraden. Lönekonton och konton med historik kan arkiveras. Om ett tomt konto hinner få poster avbryts borttagningen.
- **Abonnemang.** Filtrera efter betalsätt eller välj egna fliknamn för konton och kort. Se flikens månadssumma. Namnen följer med vid kopiering, återstart, nya schemalagda debiteringar och Excel-export.
- **Utseende.** Sju nya teman. Y2K Cyber, Synthwave och Aurora har valfria effekter. Minskad rörelse respekteras.
- **Uppgradering.** Automatisk säkerhetskopia före de nya flikfälten. Tidigare kopieringar och ångersteg stöds även utan fliknamn.

## 1.0.9 · Publicerad på main och latest 2026-12-28

- **Abonnemang.** En ny månadsavgift med samma namn som ett tidigare engångs- eller livstidsköp följer med vid kopiering och i årsprognosen.
- **Reserver.** Om det bokförda saldot blir negativt efter ett uttag trots att planen räcker kan du kontrollera befintliga avsättningar direkt.
- **Excel.** Nya exporter bevarar lön, bidrag och övriga inkomster var för sig. Vid sammanfogning får du granska möjliga dubbletter även när en äldre fil saknar inkomsttyp och beloppet har ändrats.
- **Mobil och surfplatta.** Under Månadens belopp visas både kvar att leva för och levnadsbudget per vecka med var sin formel.
- **Handbok.** Avsnitten om autogiro och Excel beskriver nu samma hantering av dragningsdatum.

## 1.0.8 · Publicerad på main och latest 2026-12-28

- **Lån och reserver** visar vilken skuld eller reserv du valt. Du kan bekräfta en lånebetalning utan skuldkoppling. Vid flera reserver krävs ett val för en ny rad.
- **Betalda** och automatiskt medräknade autogiron har egna räknare och filter. Efter avbockning i Obetalda behåller du platsen med tangentbordet.
- **Kopiera månadsbudget** samlar standardvalen. För hela nästa år ser du antal och summa per återkommande rad och kan välja enskilda månader.
- **Månad** visar engångsposter och betalningsscheman även i kompakt vy och på mobil. Mobilen har en kortare översikt med **Visa obetalda** och **Månadens belopp**. Rensning förklarar hur du ångrar dig.
- **Sparande** öppnar direkt på kontovalet. ISK och okända saldon framgår i summeringen. Månad och År använder samma namn på huvudbeloppen.
- **Abonnemang** skiljer mellan sista giltighetsdag och permanent borttagning av schema och prishistorik.

## 1.0.7 · Publicerad på main och latest 2026-12-27

- **Ångra import** behåller lån som du ändrat och visar orsaken. Konton från äldre importer behålls om ursprungsuppgifter saknas. Ett nytt konto ärver inte ett borttaget kontos roll.
- **Kopiera** och **Komplettera** skyddar klara och avstämda månader, låneavläsningar, fondvärden och interna överföringar. Ändringar framåt tar samma hänsyn till status och avläsningar. Underlaget kontrolleras på nytt när du sparar.
- **Sparande** varnar för äldre rader som går tillbaka till lönekontot. Nya sådana kopplingar stoppas. Vid Excel-import väljer du själv hur sparandet ska hanteras.
- **Abonnemang** kan ta med två skilda betalningsperioder under en månad. Nya scheman får egna nummer. Du väljer själv om en inaktiv nollrad ska ersättas med schemats belopp.
- För nya priser har ordinarie valutakurser företräde framför en gammal reservkurs. **Granska månadsrader** visar kursens källa och datum när de finns. Redan sparade betalningar behåller sitt belopp.
- **Årsprognos** behåller återkommande inkomster och utgifter när en delvis ifylld månad har fristående engångsposter.
- **Månad** uppdaterar autogiro, filter och summor vid dygnsskifte. En intern överföring ligger kvar när du ångrar vanliga radändringar. Formelknapparna har fått större tryckyta på mobil.

## 1.0.6 · Publicerad på main och latest 2026-12-27

- **Månad** visar förfallna manuella utgifter, kommande autogiron, kreditköp och interna avsättningar tydligare. Betalningsfiltren visar summan för urvalet. Öppna en grupp för att lägga till en post där.
- Under **Månadsval** kan du granska och ändra bruttolön eller levnadsbudget framåt. Du kan ångra hela ändringen i startmånaden och se vad historiken omfattar.
- **År** kan jämföra två valfria månader, även över årsskiftet. Du kan öppna ändrade poster och se hur många månader som ingår i varje år.
- **Årsprognos** visar underlaget för varje månad och förklarar när en tidigare levnadsbudget förs vidare.
- Nya kalkyler får egna nummer även efter borttagning. Underhåll visar resultatet före begränsning till noll för varje person.

## 1.0.5 · Publicerad på main och latest 2026-12-27

- Under Abonnemang kan du granska och välja ändringar i redan skapade månader efter prisbyte, uppsägning eller återstart. Du kan ångra de valda ändringarna tillsammans.
- Kalendern visar när schemats omräknade pris skiljer sig från sparat belopp. Låsta belopp ligger kvar. Engångsköp och livstidslicenser räknas inte som löpande kostnader.
- Jämförbar månadskostnad märks som delsumma vid saknade priser eller kurser. Nästa debitering visar referensdatum och en länk vid årsskifte.
- Den lokala förhandsvisningen av aviseringar utelämnar inkomster och undviker dubbla besked om synkade abonnemang.
- På små skärmar får betalningsscheman, kalender och valutakurser mer plats.

## 1.0.4 · Publicerad på main och latest 2026-12-27

- Stäm av månadens slutsaldo på bankkonton, sparkonton och barnsparande. Se differensen och ångra vid behov. Levnadsbudgeten ligger kvar i planen.
- Registrera och ångra interna överföringar mellan egna konton. Budget, inkomster och förbrukning är oförändrade.
- Arkiverade konton och reserver kan återaktiveras. Nya kopplingar till arkiverade konton och lån stoppas. Befintliga poster behåller sin historik. Vid Excel-export ligger tidigare års avsättningar för transport och skatt kvar på sina vanliga rader.
- Se vilka saldon som räknas in, hur långt det är kvar till sparmålet och hur slutbetalningen delas upp i amortering och ränta. Belopp och knappar ryms även på smala skärmar.
- Databasen uppgraderas till schema 4 efter automatisk skyddskopia. För återgång till 1.0.3 krävs en kopia från före uppgraderingen.

## 1.0.3 · Publicerad på main och latest 2026-12-27

- Jämför innehållet i en serverkopia eller uppladdad fil med din nuvarande ekonomi innan du bekräftar. En ändrad kopia kräver ny granskning.
- KronSynq varnar vid motstridiga ändringar av konton, lån, avlästa saldon, abonnemang, priser, kalkyler och inställningar i flera flikar.
- Hälsokontrollen läser ekonomins tabeller. Tomma, felaktiga och för stora uppladdningar avvisas.
- Separata installationsprov kontrollerar mallar, skript, kontrollsummor och Compose utan att publicera.

## 1.0.2 · Publicerad på main och latest 2026-12-27

- Schemalägg kopior dagligen, veckovis eller månadsvis i serverns lokala tid. Schemat är avstängt tills du själv aktiverar det.
- Se nästa tid, senaste lyckade automatiska kopia och eventuella fel under Inställningar. Efter omstart tas en missad körning igen.
- Välj frivilligt antal automatiska kopior att behålla. Granska antal och utrymme före bekräftelse med lösenord. Gallring kräver en ny verifierad kopia och gäller endast registrerade, oförändrade automatiska kopior i aktuell mapp.
- En separat schemafil skyddar inställningarna vid återställning av ekonomin. Ingen ändring av ekonomidatabasens schema eller befintliga Docker-monteringar.

## 1.0.1 · Publicerad på main och latest 2026-12-26

- Bankkonton och använda konton skyddas mot typbyte. Reservens syfte och val av separat konto låses när historik finns. Planen på lönekontot räknar även med obetalda utgifter.
- Felaktig siffergruppering avvisas vid inmatning och Excel-import. Formler utan sparat resultat använder exakt bråkräkning och hoppar över tomma cellreferenser i medelvärde, minimum och maximum.
- Excel bevarar dragningsregel och datum för autogiro. Förhandsgranskningen varnar om informationen saknas i en äldre export.
- Båda Unraid-mallarna och Compose stöder en valfri servermapp. Inställningar visar mappar, senaste verifierade kopia, skriv- och läsprov samt återställning direkt från servern. Tidigare kopior ligger kvar.
- Problem med kopiemappen visas lokalt. En saknad separat montering stoppar nya kopior och åtgärder som kräver en skyddskopia. Återställning från dator stöder Unicode-lösenord.

## En installation med latest · 2026-12-26

- Installationsskriptet, Docker Compose och Unraid-mallarna använder latest. Användaren väljer själv när containern ska uppdateras.
- Utveckling och tester utgår från main i en tillfällig lokal miljö. Testade programändringar med högre versionsnummer får en egen avbild innan latest uppdateras.
- Separera godkända GitHub-utgåvor från automatiska Docker-byggen. Behåll tidigare versionsmärkta avbilder för återgång.

## Installationsstöd på main · 2026-12-26

- Förbered en ny Unraid-installation med ett kommando. Skriptet kontrollerar Docker, ledig TCP-port, nedladdad mall och datamapp innan användaren går vidare under Docker.
- Separera stabil Docker Compose från dev och förbered en egen mall för granskning i Community Applications.
- Visa installationen först i README. Samla programfunktioner och återställning i handboken.

## 1.0.0 · 2026-12-25
- Första stabila versionen bygger på 0.4.2-dev med oförändrade beräkningar och databasschema.
- Separat stabil Docker-avbild, Compose och Unraid-mall med kronikonen.
- Versionsmärkta utgåvor med installationsmall och verifierad avbild.

## 0.4.2-dev
- Pröva återställningen i en separat databas. Verifiera förkopian innan den aktiva databasen ersätts. Vid avvisad återställning finns både uppgifter och inloggning kvar.
- Välj vilka prisändringar som ska följa med vid byte av betalningsperiod på en månadspost. Förhindra att ett planerat månadspris används som årsavgift i kalender, prognos och kopia.
- Behåll prisets valuta vid periodbyte och be om bekräftelse före övergång till ett nytt fast pris i kronor.
- Bevara betalsätt vid Excel-export och återimport av kortfakturor och betalningar ur reserver. Redovisa när betalsätt saknas i en äldre export.
- Visa begripliga fel för ogiltiga kalenderdatum, antal månader, år och saknade hänvisningar till konton, lån och abonnemang.

## Inför stabil release
- Dokumenterat fem öppna fel från releasegranskningen och kontrollen av Unraids ikoncache.
- Förberett inaktiva utkast till versionsinformation och arbetsflöde för godkända stabila versioner.

## 0.4.1-dev
- Visa vilka rader och månadsuppgifter Ångra kopiering påverkar. Stoppa ändrade underlag, klara månader och avlästa värden.
- Behåll tidigare ångersteg när databasen återanvänder radnummer i en annan månad.
- Skapa och kontrollera en säkerhetskopia före Ersätt. Kräv val av reserv vid registrering.
- Behåll lönekontots flöden när saldot är okänt. Skydda befintliga extrakonton vid arkivering och låt användaren välja ett av dem som nytt lönekonto. Kontrollera avsättningar mot samma reserv även om namnet har ändrats.
- Beräkna sista lånebetalningen vid kopiering och i prognosen, även över årsskiftet när månader saknas. Varna när underlaget saknas. Visa vilken budget som används efter en delvis ifylld månad.
- Stoppa överlappande betalningsscheman. Behåll betalningsdagen vid periodbyte även efter en kort månad. Respektera prisets startdatum och visa saknat pris.
- Visa missad uppsägningsfrist över årsskiftet och räkna frister från första förnyelsen. Samordna automatiska valutakurser med direktinmatning och avrundning i kalkyler med övriga belopp.
- Förhandsgranska ändrade poster och förlorade detaljer innan du ersätter en månad. Granska avvikande år, okända belopp och olika värden på månadsfält. Ångra återställer även månadsfält och tidigare status när underlaget är oförändrat.
- Bevara delposter, låneuppgifter och engångsval vid Excel-export. Undvik dubbelräkning av Övrigt. Redovisa skillnader för kompletterande blad och använd samma avrundning i Mappa som i importen.
- Lägg till KronSynqs krona med bock i webbläsaren, vid inloggningen och i Unraid. Förbered en separat installationsmall för framtida stabil version.

## 0.4.0-dev
- Manuella utbetalningar kräver Betald även med angivet utfall. Kassaflödet visar hittills, återstående belopp och hela månaden.
- Samla Rensa månad och Komplettera under Månadsval. Ångra även ändringar via snabbfälten för transport och skattereserv.
- Visa obetalda poster via kvarvarande belopp. Flytta frivillig saldouppföljning in i reserven. Visa underskott tydligt i båda teman.
- Markera rätt rad från år, lön och abonnemang. Håll årssumman synlig och undvik att jämföra ett år med sig självt.
- Lägg in en aktuell debitering från ett nytt schema direkt i månaden. Visa uppehåll i historiken.
- Skilj insättningar från saldon och fondvärden. Välj sparkonto direkt och återaktivera arkiverade lån.
- Ge direktredigering en synlig kvittens. Skydda osparade ändringar och bekräfta arkivering av lån och borttagning av kalkyler.
- Anpassa kalkyler till mobil och visa svenska fältnamn i felmeddelanden. Visa förväntat antal importerade poster inklusive avsättningar.
- Samla vanliga inställningar som sparas direkt och håll avancerade val med egen sparknapp separat.

## 0.3.14-dev
- Ångra upp till tio ändringar per startmånad. Vanliga månadsrader, månadsuppgifter, status och ändringar framåt kan återställas efter granskning.
- Återställ en rensad månad med lösenord även när den är tom. Bevara övriga månaders poster.
- Kontrollera senare ändringar, schemapriser och passerade autogirodatum. Skydda kopierade autogiron som börjat räknas efter kopieringen.
- Avbryt ångring av Excel-ersättning om den tidigare kopplingen till exempelvis ett sparkonto inte går att verifiera.

## 0.3.13-dev
- Ändra ett återkommande budgetbelopp i vald månad och granska vilka senare månader som kan följa med. Schemalagda priser i kronor får en daterad prisändring.
- Välj mellan att nollställa betalningar och utfall med budgetraderna kvar eller att ta bort hela månadsbudgeten.
- Båda rensningsvalen kräver lösenord, kontroll mot aktuell månad och en kontrollerad säkerhetskopia.

## 0.3.12-dev
- Kopiera en valfri månadsbudget till hela nästa kalenderår. Välj återkommande rader och granska kvar att leva för, belopp och datum månad för månad.
- Befintliga månader hoppas över. Års-, halvårs- och kvartalsabonnemang kommer med när de förfaller. Kopieringen sparas i en transaktion.
- Ångra en enskild kopiering eller ta bort de orörda månaderna i samma årskopiering tillsammans.

## 0.3.11-dev
- Välj hur ofta du betalar direkt på abonnemanget i Månad eller Abonnemang, även på importerade Excel-rader.
- Halvårsbetalning finns även i kalendern, prognosen och prisjämförelsen. För längre intervall visar redigeringen nästa betalningsmånad.
- En ändrad period gäller från betalningsmånaden. Redan sparade månadsbelopp och betalmarkeringar ligger kvar. Inaktuella periodändringar stoppas.
- Databasen uppgraderas till schema 3 för halvårsbetalning. En säkerhetskopia tas före uppgraderingen.

## 0.3.10-dev
- Varje abonnemang har ett tydligt val mellan egen betalning, automatisk dragning och separat kortfaktura. Befintliga betalningssätt och betalmarkeringar är kvar.
- Kvar att betala själv visar manuella betalningar. Kommande automatiska dragningar visas separat även på mobil i kompakt vy.
- Betalningsfilter visar träffar även när grupperna var hopfällda. Nollbelopp räknas bort från betalningslistorna och ligger kvar under Alla. Förfallopåminnelser hoppar över nollbelopp och köp som betalas via en kortfaktura.

## 0.3.9-dev
- Månad visar både Kompakt och Detaljerad. Tryck på Detaljerad för att öppna grupper med poster, även om alla tidigare var stängda. Kompakt minns sina egna grupper.
- Knappen Ändra på varje rad ersätter de tidigare symbolerna. Inmatningsfälten för budget och utfall har synliga ramar.
- Månadsvy finns även i Inställningar. Vid blockerad lokal lagring fungerar valet tills sidan laddas om.

## 0.3.8-dev
- Månad öppnas i kompakt vy om inget annat val har sparats. Nettoinkomster länkar till Inkomster. Löner och de två separata sparrutorna har tagits bort från månadens översikt.
- Sparande har tydliga beloppsfält. Ändra i Skulder & sparande öppnar samma månadsrad. Excel-cell och symbol visas i radens detaljer. Synka abonnemang visas i Månad när betalningsscheman finns.
- Välj när ett autogiro räknas med i radens detaljer. Ett tomt datumfält betyder månadens början. Ett valt datum följer med vid månadskopiering. Ersätt vid import varnar om dragningsdatum kan gå förlorade.
- Snabba ändringar sparas i ordning. Ett eget utfall har fortsatt företräde. Inga lagrade belopp, datum eller betalmarkeringar ändras vid uppgradering.

## 0.3.7-dev
- Skulder & sparande skiljer på överföringar och marknadsvärde. ISK och fonder visar senast registrerade värde med datum. Tidigare månader påverkas inte av senare värderingar.
- Ett ISK kan skapas från en sparrad eller kontolistan. Avläsningar kan rättas och tas bort. Ett saknat värde visas som okänt.
- Spar1 visar värdedatum. Kopplade ISK får egen typ i månadsbladens export. Lokala namnregler kan identifiera ISK-rader i äldre filer utan att ändra importerade uppgifter.

## 0.3.6-dev
- Autogiro räknas utan avbockning, även i befintliga importer och på sparrader. Datum styr när det räknas med. Utfall och tidigare betalmarkeringar har företräde. Kommande dragningar visas separat.
- Skulder & sparande visar alla sparrader för vald månad, även utan mottagarkonto. Plan, bokfört belopp och kontosaldo visas var för sig.
- Nytt sparkonto och barnsparande kan skapas direkt från sparraden. Konto och koppling sparas tillsammans.
- Excel-export med många poster skiljer på sparande, kreditköp, autogiro och manuella betalningar även på summerade rader.

## 0.3.5-dev
- Starta igen finns på vanliga tomma abonnemangsrader i både Månad och Abonnemang. Den befintliga raden används även vid Excel-import. Tidigare abonnemang som saknas i månaden kan hämtas med tidigare betalsätt. Betalningsschema är valfritt.
- Tomma nollrader räknas inte som obetalda. Registrerade utfall på noll finns kvar i historiken.
- Planerat och bokfört sparande visas separat. Välj sparkonto direkt på sparraden. Årsvyn visar också hur mycket av sparandet som ingår i räkningarna.
- Syfte visas bara för reserver. Eget syfte kan anges i text och följer med vid Excel-export av insättningar och uttag.

## 0.3.4-dev
- Versionen syns vid logotypen, vid inloggning och under Inställningar.
- Abonnemang visar registrerade belopp månad för månad. Starta igen skapar en ny avtalsperiod efter ett uppehåll. Avtal räknas i jämförelsen under de månader de gäller.
- Fordonsskatt & linser och kontohistoriken visar januari–december för valt år. Båda visar insättningar, namngivna uttag, förändring och saldo. Bokförda och planerade belopp visas separat.
- Skulder & sparande har en årsväljare. Tidigare saldon följer med framåt. Kommande år påverkar inte beräkningen för valt år. En tom månad skapar inga sparöverföringar.
- Äldre månader och avstämningar visas även före ett känt ingångssaldo. Nya saldon kräver en startmånad, som sedan är låst. Äldre odaterade saldon får en fast beräkningsstart i metadata. Arkivering bevarar tidigare år.
- Excel skiljer tydligare på fordonsskatt, linser, andra skatter och betalningar ur olika reserver. Exporten beskriver inte en planerad skatt som betald.

## 0.3.3-dev
- Skattejämförelsen följer betald skatt. Saldon för lån, sparande och reserver skiljer bokförda belopp från planen. Spar1 har båda kolumnerna.
- Nästa debitering använder pris och kurs för betalningsdagen. Engångs- och livstidsköp beskrivs som engångsdebiteringar.
- Fler månadsbelopp kan förklaras. Öppna brutto, skatt, linser, avsättningar och jämförelsens årssummor för att se underlaget.
- Kolumnmappning görs med vanliga fält. Alla omappade och sparade kompletterande celler kan bläddras fram. Stora underlag får en tydlig gräns före import. Glesa blad kan exporteras.
- Månad har kompakt vy och en knapp för att fälla ihop eller visa alla grupper. Versionsnumret syns vid logotypen och vid inloggning.
- En säkerhetskopia i taget kan tas bort efter lösenordsbekräftelse. Den sista kopian ger en särskild varning.
- Alla 348 tester godkända lokalt och i GitHub Actions. Utvecklingsversion 7932984 verifierad på Unraid.

## 0.3.2-dev
- Lånesaldon tar hänsyn till nollutfall och saknad fördelning av betalningen. Årsvyn döljer framtida ingångssaldon. Kalkyler med ogiltigt antal månader eller dagar stoppas.
- Återkommande kortfakturor ingår i kopiering och prognos. Förfallodag i angränsande månad och underlag för kopierade valutabelopp följer med.
- Abonnemang visar nästa möjliga uppsägningsdag. En kurstjänst med fel basvaluta avvisas.
- Äldre flikar kan inte skriva över nya betalningar. Misslyckade ändringar återställs och mobilkort och tabell visar samma uppgifter.
- Avstämt underskott skyddas mot upprepad täckning. En ändring mellan fordonsskatt och linser öppnar månaden igen.
- Inställningarna fungerar efter säkerhetskopiering, temavalet sparas och löner i årsvyn öppnar Inkomster.
- Excel-import skiljer lån med samma namn och varnar för förlorade kopplingar. Nya exporter bevarar fler uppgifter om sparande, reserver, autogiro, lån och utbetalningsdag.
- Alla 320 tester godkända lokalt och i GitHub Actions, inklusive nya fall för samtliga 22 granskningspunkter. Utvecklingsversion c5fda41 verifierad på Unraid. Ladda om öppna flikar före redigering.

## 0.3.1-dev
- Röd månad är ej påbörjad, gul är påbörjad och grön är klar. Markera själv månaden som klar i Status. Betalningar och belopp påverkas inte.
- Kortabonnemang heter nu Abonnemang. Månadens poster kan redigeras från båda flikarna. Avtal för schemalagda betalningar hanteras separat.
- Skydd vid upprepad kopiering, extra blanksteg och olika grupper för samma abonnemang. Årsavtal styr även månader utan debitering i kopiering och prognos. Vid sammanfogning med ett avtal i annan grupp krävs ett val.
- Alla 229 tester godkända lokalt och i GitHub Actions. Utvecklingsversion d3d8c9b verifierad på Unraid.

## 0.3.0-dev
- Egen flik Inkomster före Månad. Redigera lönen direkt i månadsöversikten. Inaktiva inkomster döljs och likvärdiga stavningar av underhållsstöd samlas i ett val.
- Kopiera till nästa månad visas även när den redan finns. Dialogen visar riktning, vad som tillkommer och om allt redan finns. Ändrade uppgifter kräver ny förhandsgranskning.
- Fäll ihop en grupp och behåll delsumman synlig. Lån och sparande redovisas var för sig i månad, år och formeln för räkningar. Inga ändringar i sparade belopp, betalningssätt eller databasschema.
- Enter och Skift+Enter hoppar över stängda grupper. 210 tester godkända lokalt och i GitHub Actions. Utvecklingsversion 28b740b verifierad på Unraid.

## 0.2.1-dev
- Transport visas som ett redigerbart månadsbelopp. Befintliga konton med egen saldouppföljning finns kvar. Komplettera skyddar angivna belopp, även noll.
- Betalda och Obetalda summerar synliga betalningar. Kreditköp ligger kvar i budgeten och räknas via fakturan i betalningslistan. Betalningssätt följer med i nya Excel-exporter.
- Tomma Excel-blad hoppas över som förval. Importen granskar flyttade summarader och visar konflikter vid sammanfogning. För en tidigare skapad tom månad går det att hämta bruttolön och levnadsbudget med ett separat val.
- Ångra kopiering skyddar avstämda månader. En andra bokning av samma kalkyl i samma månad kräver bekräftelse.
- Importformuläret väntar på sparandet innan nästa fil kan väljas. 200 tester godkända lokalt och i GitHub Actions. Utvecklingsversion 7da9861 verifierad på Unraid.

## 0.2.0-dev
- Beloppen för Transport och Skattereserv kan ändras direkt i månadsöversikten.
- Gemensamt sparkonto för fordonsskatt och linser, fler separata reserver, avstämning, valfri saldouppföljning, sparförslag och tolv månaders prognos.
- Skilda rörelser på lönekontot, sparkontot och i samlat kassaflöde. H14 och H15 kan betalas från samma konto och särredovisas på året.
- Skydd mot dubbelimport från föregående version och möjlighet att flytta tidigare importerade linsräkningar.
- Valutasuffix för EUR, USD och GBP med daterad kurs, lokala alternativ och bevarat underlag i månadsposter.
- Automatisk säkerhetskopia före uppgradering till databasschema 2.
- Utvecklingsversion cd6059a verifierad med 147 tester lokalt och i GitHub Actions, därefter installerad och kontrollerad på Unraid.

## 0.1.0-dev
- Första utvecklingsversionen av KronSynq med svensk månadsbudget, årsvy, avtal, konton, kalkyler och lokal Excel-hantering.
- Förhandsgranskning, urval, komplettering och ångra vid månadsbyte. Ursprunglig förfallodag återkommer efter korta månader.
- Separat faktiskt kassaflöde, årsprognos, betalningsfilter, synlig kalender och kompakt mobilredigering.
- Skydd för senare ändringar vid ångra, lika namngivna rader och Excel-återimport av sparande, lån och övriga reserver.
- Isolerad utvecklingsavbild, Compose, Unraid-mall och automatiska prov på dev.
- Granskning med Claude Code följdes av skydd mot inaktuella importer och dubbelräkning av avtal. Återkommande kreditkortsbetalningar behålls och reservkurser gäller bara aktuellt debiteringsdatum.
- Första utvecklingsleveransen f881439 verifierad med 127 tester i Actions, anonym registerhämtning och containerbyte på Unraid.
