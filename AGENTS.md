# Arbetsregler för KronSynq
Vid delegering till Claude Code via Happier för KronSynq väljer du Opus 5.6 med Effort High i varje körning. Ange `modelId=claude-opus-5-6`, `configOptions={"reasoning_effort":"high"}` och `permissionMode=auto`. Vid användningsgräns fortsätter huvudutvecklaren själv.

Arbeta direkt på main för godkända ändringar. Ägaren installerar och uppdaterar själv i Unraid. Rör aldrig servern, containrar, mappar eller ekonomi utan särskilt tillstånd. GitHub använder bara main. Ägaren har godkänt borttagningen av dev på GitHub. Behåll den lokala grenen och återskapa inte dev på GitHub. Läs STATUS.md och CHANGELOG.md samt START.md och KRAV.md i den separata referenskatalogen om den finns. Skriv svenska användartexter. En skribent per fil vid delegering. Använd enbart fiktiva data i tester. Skicka aldrig arbetsböcker, databaser, driftuppgifter, hemligheter eller skärmbilder till Git eller Docker. Granska filval före publicering.
Belopp är heltal i ören. Håll beräkningarna i Python. Förhandsvisningar ska vara läsande, skrivningar transaktionella. Säkerhetskopiera före migrering. Kör testerna enligt docs/utveckling.md och dokumentera utfall och avvikelser vid leverans.

Kör python -m tools.make_test_xlsx före unittest discover. Förnya aldrig testdata med en privat fil. Kontrollera både fullständigt testutfall och antal prov. Granska den faktiska avbildens filinnehåll. Håll maskinnamn, lokala driftkommandon och GUI-rapporter utanför Git. Använd tillfällig, isolerad provmiljö med fiktiva uppgifter på Debian.

## Från 0.2.0-dev
Håll lönekonto, separata reserver och samlat kassaflöde isär. En betald överföring till separat reserv går ut från lönekontot och in på reserven. Själva fakturan minskar reserven och det samlade kassaflödet. Ändra aldrig ett historiskt valutabelopp när en ny kurs hämtas. Ersätt alltid AUTO_FX_FETCHER med en attrapp i prov som anger valutasuffix. Koppla aldrig tester till den installerade databasen. Testa schema 1 till 2 med fiktiva data och kontrollera backup innan driftsättning.

## Kontroller från 0.2.1-dev
Prova Transport som enkelt månadsbelopp med både noll och positivt värde, inklusive komplettering efter import. Bevara en tidigare aktiverad transportreserv. Skilj vanlig kortinbetalning från kreditköp med separat faktura. Jämför både disponibelt och kassaflöde efter Excel-export och återimport. Kontrollera delsummor i betalningsfiltren, avstämningar vid ångra och dubblettkontroll för bokförda kalkyler.

## Kontroller från 0.3.0-dev
Prova Inkomster och Månad för samma period, med och utan tidigare lön, utfall, flera löner och inaktiva rader. Ändra aldrig lagrade rader när en grupp döljs eller liknande benämningar visas som ett val. Håll Excel-kontrollsummorna i BILL_GROUPS åtskilda från visningsgrupperna i display_kind. Stäm av delbelopp i månad, formel, år och underliggande poster. Prova hopfällning med filter och omladdning samt kopiering mellan befintliga månader över årsskifte. Kontrollera även att ändringar efter förhandsvisning kräver ny granskning.

## Kontroller från 0.3.1-dev
Grön månad kräver ett aktivt användarval. Testa status efter ändring och återställning av belopp, betalning, kopiering, ångra och radering. Kontrollera utlösarna i db.SCHEMA på både en befintlig och en ny databas. Status får aldrig ändra ekonomiska uppgifter. Kontrollera även månadsgruppens summa mot abonnemangsfliken, avtal som ligger i andra grupper, årsförfall, prognos, upprepad synkning och Excel-sammanfogning.

## Kontroller från 0.3.2-dev
Spara månadsrader med den revision som klienten fick när raden visades. Kontrollera If-Match inom samma skrivtransaktion vid ändring, radering och täckning. Prova gammal flik och återanvänt radnummer, snabb inmatning, misslyckad sparning, byte av skärmbredd samt nästa anrop efter en säkerhetskopia. Testa avstämd negativ reserv med två betalningar och nytt försök. Håll uttryckligt nollutfall skilt från saknat utfall på lån.

Vid ändring av Excel-formatet ska både äldre arbetsböcker och nya exporter provas. Prova namnkrockar för lån, arkivering, flera egna reserver, sparande och utbetalningsdag med siffror i anteckningen. Kontrollera kontokopplingar efter Ersätt och hela utgångsläget efter Ångra. Visa alla nya importval på svenska. Förvara lokala granskningsrapporter och driftskript utanför repot.
Testa återkommande kreditkortsfaktura skilt från engångsfaktura, reservuttag och kreditköp. Testa förfallodag på andra sidan ett månadsskifte och bibehållet kursunderlag utan nätanrop. Kontrollera uttryckligt nollutfall, avvikande betalning och avläst saldo på lån samt årsvisning före kontots start. Kör hela sviten inklusive webbläsarprov före leverans.

## Kontroller från 0.3.3-dev
Skilj actual_balance och actual_as_of från planens balance på lån, sparkonton, extra bankkonton och reserver. Använd tax_actual för bokförd skatt. Det äldre tax_paid innehåller även plan. Jämför pris och kurs för nästa debitering mot kalendern. Prova fram- och tillbakabytet mellan kompakt och full vy. Versionsnumret i server.VERSION och Dockerfile ska stämma.

Testa kopieradering bara med fiktiva kopior i isolerad katalog. Kontrollera lösenord, CSRF, filrevision, sista kopian och avbruten bekräftelse. Prova glesa Excel-blad även i export, fler än 5 000 underlagsceller och sista sidan i båda cellistorna. Tomt radfält betyder automatiskt val. En ifylld rad är ett uttryckligt val även om den råkar ha samma nummer som i mallen.

## Kontroller från 0.3.4-dev
Prova kalenderåret på reservkortet, i Månad för månad, i årsöversikten och i Spar1. Jämför hela december före och efter registrering av planerade och bokförda januariposter. Kontrollera även att avstämningar före första ingångssaldo visas, att tomma månader inte skapar insättningar och att en senare månad inte ändrar historiska saldon eller aktiverar Transport bakåt. Vid uppgradering ska äldre odaterade saldon behålla sin beräkningsstart. Ändra aldrig ett verkligt saldo eller en betalmarkering för att få ett test att stämma.

Testa Excel med tvetydiga skatter, flera reserver, manuell kontokoppling och återimport. Förhandsgranska alltid tolkningen av H14 och H15. En avsättning och en betalning är skilda händelser och ett budgetbelopp intygar ingen genomförd betalning.

Prova uppehåll och återstart med olika priser. Kontrollera månadskopiering, förnyelse, synkning, registrerade belopp och kalender. Kontrollera versionsnumret i sidhuvudet på mobil, inloggningssidan och under Inställningar.

## Kontroller från 0.3.5-dev
Prova Starta igen på vanliga månadsrader och på schemalagda abonnemang var för sig. Kontrollera tom nollrad, nollutfall, betald rad, dubbla klick, inaktuell revision och uppehåll. Vid återstart utan rad ska betalsättet följa med. Kontrollera att kreditköp inte ger en extra utbetalning. Räkna aldrig ett framtida pris som tidigare pris.

Stäm av sparrader mot både plan, bokföring och räkningar. Testa två konton, en okopplad rad, samma namn vid kopiering och egna reservsyften genom Excel. Överföringar får aldrig kopplas till befintliga konton enbart utifrån beloppet.

## Kontroller från 0.3.6-dev
Autogiro beräknas vid läsning. Skriv inte om paid eller actual för att aktivera gamla importer. Prova dagens datum, kommande dragningar, nollutfall, årsskifte, manuell betalmarkering, ångra import och avsaknad av en månad i prognosen. Kontrollera budget, betalfilter, kassaflöde, sparrader utan konto och kontosaldo separat. Stäm av årsvyn och dess underlag mot månadsvyn.

Prova Nytt sparkonto direkt på en sparrad, även när inga aktiva sparkonton finns. Kontrollera att inaktuell revision och felaktigt radinnehåll inte lämnar ett tomt konto. En koppling i vald månad får inte ändra andra befintliga månader. Prova även Excel med så många rader att summering krävs.

## Kontroller från 0.3.7-dev
Ett ISK lagras som savings med purpose isk. investment_values innehåller daterade avläsningar. Håll marknadsvärde och insättningar åtskilda i månadsflöde, årsvy, bokfört saldo, sparmål och Excel. Prova okänt värde, noll, två avläsningar i samma månad, en senare insättning, rättning, arkivering och ångra import. Kontrollera att en januarivärdering inte påverkar december.

Lokala namnregler i isk-namn.txt får bara ge förval på okopplade sparrader. Använd enbart fiktiva namn i tester. Verkliga namnregler ska aldrig finnas i Git eller i avbilden.

## Kontroller från 0.3.8-dev
Låt Inkomster sköta lönerna. Prova snabba ändringar av bruttolön och lönerad samt att länken Nettoinkomster behåller vald månad. Kontrollera kompakt vy, detaljer och en hopfälld spargrupp med flera rader. Redigera samma sparrad i Månad och i Skulder & sparande. Stäm av mot budgeten efter omladdning. Skilj gruppens filtrerade summa från insättningar och fondvärde.
Prova båda datumsätten för autogiro, nollutfall, byte av betalsätt, kopiering över februari och varning vid Excel-ersättning. Läsning får aldrig sätta betald eller utfall.

## Kontroller från 0.3.9-dev
Prova att fälla ihop alla grupper och välja Detaljerad, ändra en rad och ladda om. Kontrollera att Kompakt återställer sina egna grupper. Testa även Månadsvy under Inställningar och blockerad lokal lagring. Webbläsarens visningsval får aldrig blockera redigering eller ändra budgetuppgifter.

## Kontroller från 0.3.10-dev
Prova abonnemang med manuell betalning, automatisk dragning och separat kortfaktura i samma månad. Stäm av Kvar att betala själv mot Obetalda, formel, antal och påminnelser, även efter redigering och kopiering. Visa kommande dragningar separat. Rader på 0 kr ska kunna redigeras under Alla. Behåll betalmarkeringar och individuella val. Tolka aldrig betalningssätt från fri text eller symboler i en arbetsbok.

## Kontroller från 0.3.11-dev
Prova periodbyte direkt på nya och importerade abonnemang från båda vyerna. Säkerställ att bara betalningsmånaderna debiteras vid kopiering och synkning. Kontrollera gamla priser och betalningar, ändring i en annan flik, namnkonflikter, skottår och poster som redan finns i kommande månader. Databasschema 3 lägger till halvår. Vid uppgradering från schema 1 eller 2 ska säkerhetskopian, länkade poster, priser och främmande nycklar kontrolleras. Äldre programversion kräver en databas från före uppgraderingen.

## Kontroller från 0.3.12-dev
Årskopiering utgår från samma valda månad för januari–december nästa år. Hoppa över alla befintliga månader. Granska källans budget, uteslutna rader, ändrat underlag, engångsposter, automatisk betalning, korta månader, årsavgifter och avbrott mitt i transaktionen. Prova gemensam ångring efter ändrad rad, manuell status och avstämning. Behåll andra grupper och befintliga valutakurser.

## Kontroller från 0.3.13-dev
Prova ändring framåt via både formulär och direktinmatning. Skydda senare betalningar, nollutfall, egna belopp, avstämningar, klara månader, dubbla serier och nästa schemalagda pris. Kontrollera att ny granskning krävs efter samtidig ändring.
Prova båda rensningsvalen enbart i isolerad testdatabas. Kräv aktuellt underlag och lösenord. Ta och validera säkerhetskopian under skrivlåset. Avbryt vid fel. Kontrollera att bevarade budgetrader behåller datum, anteckningar och avstämningar, att autogiro fortfarande följer datumen och att angränsande månaders poster förblir orörda.

## Kontroller från 0.3.14-dev
Prova ångring med fiktiva uppgifter i båda månadsflikarna. Granska startmånad, direktinmatning med och utan mellanliggande ändring, senare prisperiod, ny debitering, passerat autogiro, dubbelt försök, separat återställning efter båda rensningsvalen och återanvända radnummer. Kontrollera status och ångring av kopiering efter återställning. Spara historiken i samma transaktion som ändringen. Stoppa hela ångringen vid konflikt. Historiken innehåller privata uppgifter och får bara finnas i den lokala databasen och dess säkerhetskopior.

## Kontroller från 0.4.0-dev
För en manuell utbetalning bestämmer Utfall beloppet och Betald när den räknas som betald. Testa både avbockning och borttagen bock mot kassaflöde, abonnemang, sparande, reserver och skuld. Skydda utfall, även noll, vid ändringar framåt. Behåll särreglerna för autogiro, kreditköp, interna avsättningar och inkomster.

Prova Månadsval från Budget, Kassaflöde och Inkomster, ångring av snabbfält, varning för osparade dialoger och länkar till rätt post efter filterbyte. Kontrollera första betalningsrutan i kompakt mobilvy, negativa belopp i båda teman och att Året är synligt. Prova schemaläggning med och utan direkt debitering, dubblettskydd och återaktivering av arkiverade lån utan månadsrader. Jämför förhandsgranskade och sparade poster för alla importval inklusive avsättningar. Använd enbart fiktiva testfiler.

## Kontroller från 0.4.1-dev
Prova att ångra en kopiering med gammal flik och efter statusbyte, ny avstämning, ny kopiering och passerat autogiro. Bekräftelsen gäller bara granskad version. Följ flera steg bakåt efter att en borttagen post och månad har fått nya nummer. Kontrollera samtidigt att en verklig konflikt fortfarande avbryter ångringen.

Verifiera att Ersätt avbryts om säkerhetskopian inte går att skapa och kontrollera. Jämför poster och manuella månadsval före och efter ångrad import. Använd fler autogiron och lån än vad som ryms i Excel-mallen och kontrollera summorna efter två sammanfogningar. Prova gammal och ny export med samma fiktiva innehåll.

Schema 3 får en valfri kolumn `subscriptions.anchor_day`. Testa säkerhetskopian före tillägget och ångersteg från tiden före uppgraderingen. Kontrollera pris före första giltiga datum, månadsbyte från den 31:a genom februari, uppsägningsfrister över nyår, återstart och överlappande scheman. Kör valutaprov med simulerade svar, inklusive framtida datum.

Jämför lönekonto och extrakonto före och efter ingångssaldo och arkivering. Prova ett ersättningskonto som skapats både före och efter arkiveringen. Följ sista amorteringen genom månads- och årskopiering och prognos, även med luckor över flera år och ett nytt avläst saldo. Kontrollera att en delvis ifylld månad står kvar med egna belopp och att prognosen för följande månader visar sitt underlag.

Kontrollera ikonen med båda Unraid-mallarna. Vid ändring av `static/icon.svg`, kör `python -m tools.render_icon` och granska `static/kronsynq.png` före publicering. PNG-filen är den enda bilden som undantas från filtret. Kontrollera vald gren, datakatalog och kanal för respektive mall. Följ publiceringsreglerna för main nedan.

## Kontroll inför stabil release
Prova återställning av en giltig kopia och en äldre kopia med bruten referens i en separat testmiljö. Vid avvisad återställning måste aktiv testdatabas och sessioner vara oförändrade. Kontrollera periodbyte med ett framtida pris, med och utan angivet belopp i utländsk valuta. Jämför prognos med årskopia. Kontrollera betalsätt efter Excel-återimport av kortfakturor och reservuttag.

Vid ikonbyte kan Unraid ha kvar den gamla bilden på disk och i minnet för samma containernamn. Verifiera bildformat och kontrollsumma för rätt container. Kontrollera även Docker-vyn separat från webbappen.

## Kontroller från 0.4.2-dev
Gör hela migreringen på en separat arbetskopia vid återställning. Sista skrivningen ska vara en atomär kopiering av den förberedda databasen. Testa även skadad förkopia och att originalfilen förblir oförändrad.

Kontrollera valda prisändringar vid periodbyte i första och senare månader. Prova ursprunglig valuta, oförändrat belopp i kronor, nytt valutabelopp och bekräftat byte till kronor. Stäm av mot nästa förfall med en ny fiktiv kurs. För H14 och H15 används AA och vid blandade betalsätt delposter. BQ hör till W–Z. Testa även arbetsböcker utan dessa uppgifter och giltig skottdag jämte ogiltiga datum.

## Arbetsflöde på main
Använd main och ghcr.io/jfb3rg/kronsynq:latest för installation. Publicera aldrig oförberedd programkod. Kontrollera filurval, Git-identitet, versionsnummer, testresultat och Docker-innehåll före push. Vid godkända programändringar höjs versionen i app/server.py och Dockerfile, och både CHANGELOG.md och tools/release/versionsinformation.md uppdateras. För beställda ändringar får du pusha till main utan ny fråga när hela den lokala testsviten och relevanta kontroller är godkända. Vid fel ska du rätta och testa igen före push. En push som ändrar avbildens innehåll startar tester och kan flytta latest. Följ GitHub Actions till avslut och verifiera att den publika versionsavbilden och latest har samma digest och rätt revision. Ägaren har godkänt att varje ny verifierad programversion på main automatiskt får en matchande Git-tagg och en stabil GitHub-utgåva. Kontrollera aktuell versionsinformation, Unraid-mall, ikon och MIT-licens före push och verifiera efteråt att GitHub visar rätt utgåva med rätt bilagor. Återuppta vid behov enligt docs/utveckling.md. Andra taggar och utgåvor, Apps-ansökan och borttagning av grenar kräver separat godkännande. Bevara tidigare utgåvor och bilagor.

Behåll installationsskriptets revisionslänk och SHA-256 i README i takt med ändringar. Kontrollera mallen mot versionskällan och prova normala och exklusiva utdelningar. Kontrollera befintliga mappar, mallar och stoppade containrar. Se docs/utveckling.md och docs/community-apps.md.

## Kontroller från 1.0.1

Testa alltid lönekontots plan och bokförda saldo separat före och efter betalning. Ett byte av kontotyp eller reservsyfte får aldrig flytta historik. Prova beloppsregler i både Chromium och Python samt tomma referenser, halva ören och autogirons datum i äldre och nyare Excel-filer.

Prova standardmappen och separat kopiemapp med enbart fiktiva uppgifter. Kontrollera källmapp och filrevision vid namnlikhet, bortfall av montering efter containerbyte, skrivskydd, full lagring, avbruten dialog och Unicode-lösenord. Läsning ska aldrig skapa en kopiemapp. Behåll markeringen för en separat montering i datamappen och utanför databasen. Testa manuella mallen och Apps-mallen med respektive användar-ID utan åtkomst till en verklig installation.

## Kontroller från 1.0.2

Använd aldrig installationsdata i schemaprov. Testa omstart, missad körning, korta månader, sommartid, full kopie- och datamapp, trasig verifiering, ändrad fil och avbruten registrering separat. Prova sparat schema och gallring med tillfälliga kopior utan inloggad användare i en isolerad container. Håll schemat utanför ekonomidatabasen så att en återställning aldrig aktiverar gallring.

Starta enbart schemat i serverns main. Ta alltid db.WRITE_LOCK före backup.FILE_LOCK om båda behövs. Den automatiska kopieringen får inte hålla ekonomins skrivlås vid filåtkomst. Behåll standardvalen avstängd automatik och ingen gallring. Granska exakt vilka filer en ny verifierad kopia får ersätta. Val av gallring kräver förhandsvisning och lösenord.

## Kontroller från 1.0.3

Kontrollera serverkopians mapp och filrevision samt innehållet som granskades före återställning. Prova ändrad fil, avbruten granskning, ny installation och inloggning med kopians konto. Håll granskningen fri från ändringar i den aktiva ekonomin. Prova även tom, för stor och avbruten uppladdning.

Testa motstridiga ändringar i två flikar. Kontrollera den lästa versionen i skrivtransaktionen även vid borttagning. Hantera ett avläst nollsaldo separat från ett saknat saldo. Prova att läsfel i ekonomidatabasen ger fel i hälsokontrollen medan fel i kopiemappen redovisas separat. Behåll installationsproven utan publiceringsrätt.

Prova prisändring och borttagning från en äldre abonnemangsflik. Kontrollera sessionen i skrivtransaktionen även efter väntan på återställning. Provkör långsam hämtning utan att skicka ett andra svar efter påbörjad nedladdning. En granskning i en privat arbetskopia får aldrig ta ekonomins skrivlås medan den håller kopiemappens lås.

## Kontroller från 1.0.4

Levnadsbudgeten är planerad. Följ upp vardagsutgifter enbart genom månadens saldoavstämning. Behåll känt sparande minus skulder med bankkonton utanför. Prova okända saldon, noll, årsskifte, ändrat underlag i en annan flik och ångrad avstämning. ISK använder enbart marknadsvärden för saldo.

Registrera interna flyttar en gång i account_transfers. Prova båda saldona, lönekontots kassaflöde, oförändrad budget och förbrukning, återställning, kopiering, båda rensningsvalen och ångra. Verifiera skyddskopia före övergång från schema 3 till 4 i isolerad miljö. Uppgradering får aldrig starta skrivning av nytt schema om kopieringen misslyckas.

Kontrollera arkivering av extrakonto både före och efter lönekontot. Återaktivering får inte flytta historiska löner eller välja ett extrakonto som lönekonto. Prova även ett äldre arkiv utan årtal med och utan ersättare. En senare arkivering ska lämna tidigare års C22 och C23 i Excel-exporten oförändrade. Skydda även kopplingar vid Excel-import, snabbfält, kopiering och ändring framåt. Prova sparmål med okänt saldo, tom månad och nollställd sparplan samt slutbetalning med flera amorteringar och avläst saldo.

## Kontroller från 1.0.5

Prova Abonnemang med engångsköp, livstidslicens, saknat pris, äkta nollpris och nästa debitering över årsskiftet. Kontrollera att en ändrad kurs visas separat från det låsta kronbeloppet, även vid återstart till samma utländska pris. Aviseringar är enbart lokala. Samma debitering ska ge högst ett betalningsbesked.

Granskningen av månadsrader ska läsa utan att skriva och pröva urval och underlag igen i samma transaktion som sparandet. Kontrollera uppehåll, återstart, flytt till nästa år, kreditköp, samtidiga ändringar och ångring över flera månader med återanvända radnummer. Kontrollera att varken historik, betalda rader, utfall, avstämningar eller klara månader skrivs över. Prova pris, kurs, sparat belopp och kalender på smal mobil.

## Kontroller från 1.0.6

Prova bokföring, borttagning och nytt kalkylnummer med äldre bokningar, ångerhistorik, kopior och återläst databas. Håll kvar varningen vid osäker äldre koppling. Ändra aldrig historiska rader utifrån en gissning om kalkylens namn. Prova underhåll med två personer och regeln Aldrig under 0 kr både på och av.

Kontrollera manuella förfallodagar, kommande autogiro, kreditköp, interna avsättningar med utfall, tangentbordsfokus och filterbelopp. Granskning framåt får aldrig spara vid dubbelklick eller Enter i beloppsfältet. Prova ändrat underlag, avstämning, klar månad, noll och gemensam ångring över årsskifte.

Stäm av prognosens underlag mot utfall, plan och levnadsbudget. Jämför december med januari, saknad månad, nollrad och flera likadana namn. Kontrollera länkar till rätt underlag på smal mobil och dator.

## Kontroller från 1.0.10

Kontrollera att ett tomt extra bankkonto går att ta bort och att nya kontokopplingar efter förhandsvisning stoppar borttagningen. Bevara lönekontots historik. Prova konton med ingångssaldo, överföringar, fondvärden och avstämningar.

Fliknamn för abonnemang sorterar bara visningen. Testa två kort med samma betalsätt, autogiro i en annan budgetgrupp, årsavgift, kopiering, återstart, ångring över en uppgradering och Excel med delposter. Kontrollera att inga betalningar flyttas mellan konton. Prova färgteman med och utan effekter på mobil och dator samt med minskad rörelse.

## Kontroller från 1.0.9

Prova att återanvända ett namn efter ett engångs- eller livstidsköp. Jämför månadskopiering, årskopiering och prognos med ett aktivt årsschema. Kontrollera att bokfört underskott med täckning i planen leder till den befintliga avsättningen och att månadsbudgeten är oförändrad efter bekräftelse.

Prova inkomsttyper med missvisande namn, samlingsrader och en äldre arbetsbok utan typkolumn. Vid sammanfogning ska en möjlig dubblett med ändrat belopp och annan kategori granskas. Kontrollera de två veckobeloppen och deras formler på båda sidor om gränsen vid 1 000 pixlar.

## Kontroller från 1.0.8

Kontrollera lånebetalning med och utan skuld samt betalning med två valbara reserver. Jämför bekräftade betalningar, automatisk medräkning och kommande autogiron. Prova tangentbord i filtrerade grupper ända till sista kryssrutan.

Stäm av förhandsvisade årssummor per rad mot de skapade månaderna. Kontrollera en enda vald månad, en slutamortering, befintliga och låsta månader, ett årsabonnemang, ändrat underlag och gemensam ångring. Gamla anrop med recurring ska fungera.

Prova både mobil och dator. Kontrollera val av konto, osparade fält vid övergång till hela raden, ISK, paus och permanent borttagning av schema. Håll terminalprov, Docker och skärmbilder isolerade med fiktiva uppgifter.

## Kontroller från 1.0.7

Prova ångring av import med orörda, ändrade och äldre lån samt borttaget extrakonto följt av ett nytt konto. Kontrollera årets lönekonto vid import, kopiering, ändrad sparrad och byte av lönekonto. Ändra aldrig historiska sparrader automatiskt.

Kontrollera låsningen av en månad både före och efter granskning av kopiering och ändringar framåt. Prova status Klar, kontoavstämning, lånesaldo, fondvärde och vid kopiering även intern överföring. Prova två ångringar med en överföring mellan ändringarna. Överföringen ska ligga kvar.

Kontrollera två skilda abonnemangsperioder samma månad, upprepad synkning, frikopplad rad efter borttagning och nytt schema, nollrad med och utan utfall samt ny prisberäkning efter en låst reservkurs. Jämför prognosen efter en fristående engångspost med en avslutad serie och ett uttryckligt nollbelopp. Prova dygnsskifte i öppen flik med osparad text och mät formelknapparna i Chromium.
