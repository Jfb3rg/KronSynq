# <img src="static/kronsynq.png" alt="" width="44"> KronSynq

Din ekonomi, månad för månad. Svensk budget för egen server med Python, SQLite och ett lokalt webbgränssnitt. **1.0.0** är första stabila versionen och ges ut under [MIT-licensen](LICENSE). [Hämta utgåvan och Unraid-mallen](https://github.com/Jfb3rg/KronSynq/releases/tag/v1.0.0).

## Installera på Unraid

**Nyinstallation av 1.0.0** · [Hämta XML-mallen separat](https://github.com/Jfb3rg/KronSynq/releases/download/v1.0.0/kronsynq.xml)

KronSynq finns ännu inte i **Apps**. Du klistrar in ett block i Unraids terminal och gör sedan själva installationen under **Docker**. Du behöver inte hämta XML-filen själv.

### 1. Förbered mallen och datamappen

Kontrollera att Docker är igång, att **appdata** finns och att port **8316** är ledig. Använd bara ett betrott lokalt nät. Öppna aldrig porten mot internet. [Uppdaterar du en befintlig installation?](https://github.com/Jfb3rg/KronSynq#uppdatera-säkerhetskopiera-och-backa)

Öppna **Terminal** i Unraids övre meny. Kopiera hela blocket med kopieringsknappen, klistra in och tryck **Enter**. Blocket hämtar och kontrollerar XML-filen, sparar en mall för **1.0.0** på Unraids startdisk och skapar den tomma mappen `/mnt/user/appdata/kronsynq`. Du startar själv containern i steg 2. Inga uppgifter från dev följer med.

```bash
(
  set -eC
  mall=/boot/config/plugins/dockerMan/templates-user/my-kronsynq.xml
  data=/mnt/user/appdata/kronsynq
  [[ -f /etc/unraid-version && -d /mnt/user/appdata ]] || { echo "Stopp. Kontrollera Unraid och appdata."; exit 1; }
  for fil in "$mall" "$data"; do
    if [[ -e "$fil" || -L "$fil" ]]; then
      echo "Stopp. $fil finns redan. Inget har ändrats."
      exit 1
    fi
  done
  tmp=$(mktemp)
  trap 'rm -f -- "$tmp"' EXIT
  curl -fsSL https://github.com/Jfb3rg/KronSynq/releases/download/v1.0.0/kronsynq.xml -o "$tmp"
  echo "17383cb00fb5f4f8ef06f792134761d0ebce28e510968d8f99d731363f5db2f8  $tmp" | sha256sum -c -
  mkdir -p /boot/config/plugins/dockerMan/templates-user
  mkdir -m 700 "$data"
  chown 1000 "$data"
  sed 's|ghcr.io/jfb3rg/kronsynq:latest|ghcr.io/jfb3rg/kronsynq:v1.0.0|' "$tmp" > "$mall"
  echo "Klart. Gå till Docker i Unraid."
)
```

Fortsätt när du ser **Klart. Gå till Docker i Unraid.** Om terminalen visar **Stopp**, läs meddelandet. Radera aldrig en befintlig datamapp för att komma vidare.

### 2. Installera via Docker

1. Öppna **Docker** i Unraid. Ladda om sidan och klicka på **Add Container** längst ned.
2. Öppna **Template** och välj **kronsynq** under **User templates**. Mallen fyller i fälten.
3. Kontrollera att fälten stämmer med tabellen. Har du hämtat XML-filen separat behöver du själv ändra `:latest` till `:v1.0.0` i **Repository**.
4. Klicka på **Apply**. När hämtningen är klar väljer du **Done**. Slå på **Autostart** för **kronsynq** om du vill att den ska starta efter omstart av servern.

| Fält | Värde |
| --- | --- |
| Name | `kronsynq` |
| Repository | `ghcr.io/jfb3rg/kronsynq:v1.0.0` |
| Network Type | `Bridge` |
| Webbport | `8316` på Unraid → `8080` i containern (TCP) |
| Data | `/mnt/user/appdata/kronsynq` → `/data` med läs- och skrivrättighet |

### 3. Öppna KronSynq

Klicka på ikonen för **kronsynq** under **Docker** och välj **WebUI**. Du kan också öppna `http://DIN-SERVER:8316` med din Unraid-servers namn eller IP-adress i stället för `DIN-SERVER`.

Du ska se **Välkommen till KronSynq** och **Version 1.0.0**. Skapa kontot direkt eftersom den första besökaren får göra det. Ange användarnamn, skriv lösenordet två gånger (minst 10 tecken) och välj **Skapa konto och logga in**.

**Om du fastnar**

- **Mallen syns inte** – stäng formuläret, ladda om **Docker** och öppna **Add Container** igen. Kontrollera att terminalen visade **Klart**.
- **Containern stannar** – välj **Logs** på containerikonen. Vid skrivfel ska `/data` peka på den nya mappen som ägs av användare 1000 och har behörighet 700.
- **Du ser Logga in direkt** – kontrollera porten och datamappen innan du fortsätter. En ny installation ska vara tom. Använd aldrig utvecklingsversionens datamapp för den stabila versionen.

## Kom igång

Versionsnumret visas vid namnet KronSynq och på inloggningssidan.

Välj år och månad. Skapa en tom månad eller importera en XLSX-fil under Import/Export. Lägg in nettolön, räkningar, avsättningar och levnadsbudget. På mobil öppnar du beloppen under de tre nyckeltalen. Ange ingångssaldon under Skulder & sparande. Prova att öppna en summa med formelknappen eller via tabellen i årsvyn.

Färgen under varje månad visar hur långt du har kommit. Röd med streckad linje betyder **Ej påbörjad**, gul betyder **Påbörjad** och grön med en bock betyder **Klar**. Blå bakgrund visar vilken månad du tittar på. En tom månad är röd. Budgetbelopp, utfall, avbockning eller månadsanteckning gör den gul. Även kopierade och importerade budgetar med belopp börjar gula.

Välj själv **Klar** i menyn **Status** bredvid år och månad. Du kan också sätta en förberedd månad till **Ej påbörjad** eller öppna en klar månad genom att välja **Påbörjad**. Status ändrar inga belopp eller betalmarkeringar. När du ändrar månadens belopp eller betalningar behöver du markera den som klar igen.

Om en post har ändrats i en annan flik stoppas en äldre sparning. Ladda om månaden och kontrollera den nya raden innan du försöker igen. En ändrad klassificering mellan fordonsskatt och linser öppnar en klar månad för ny granskning.

Under **Inkomster** väljer du månad och fyller i lön efter skatt och övriga inkomster. Ange bruttolönen separat som information. Under **Månad** går länken **Nettoinkomster** till samma period i **Inkomster**. Om du har en enda lönerad går summan **Lön efter skatt** direkt till den. Ändra varje lön på dess rad eller välj **+ Lön** om du inte har någon lönerad ännu.

**Inaktiva inkomster** samlar övriga inkomster med noll i budget som saknar utfall och inte är avbockade. Välj ett namn och ange belopp. För att inaktivera en planerad inkomst öppnar du radens detaljer och bekräftar att just den månadens budget sätts till noll. Andra månader behålls. De två stavningarna av underhållsstöd visas som ett val. Sparade nollrader kan granskas separat.

I **Månad → Budget** väljer du **Kompakt** eller **Detaljerad** ovanför grupperna. Den markerade knappen visar aktuell vy. Tryck på **Detaljerad** för att öppna grupperna med poster och visa alla kolumner på datorn. När du går tillbaka till **Kompakt** återställs de grupper som var öppna där. I båda vyerna kan du öppna en grupp och välja **Ändra** på en rad. På datorn kan du också skriva direkt i beloppsfälten och trycka Enter.

På datorn syns nettoinkomster, räkningar, transport, skattereserv och levnadsbudget direkt under huvudbeloppen. På mindre skärmar finns de under **Månadens belopp**. Vyn kan också väljas i **Inställningar → Månadsvy**. Webbläsaren kommer ihåg valet direkt. Om lokal lagring är blockerad gäller det tills sidan laddas om. Utan sparat val börjar du i kompakt vy. Visningsvalen påverkar inga belopp.

Tryck på beloppet **Kvar att betala själv** för att se de obetalda posterna. Vid månadsbyte återgår filtret till **Alla**. Länkar från årsdetaljerna och abonnemangshistoriken öppnar rätt grupp och markerar raden. Klicka på antalet betalda poster eller på formelknapparna för att se hur beloppen räknats fram. Under **År** kan du öppna både vanliga årssummor och beloppen för skatt och linser. Årsjämförelsen använder bokförda skattebetalningar. **Bokfört** utgår från ingående saldo, avläsningar, avstämningar, autogiro och bekräftade betalningar. För manuella utgifter krävs en betalmarkering även när utfall finns. **Enligt plan** tar även med obetalda poster. Lönekontot följer det faktiska kassaflödet. En senare start för ingångssaldot flyttar inga inbetalningar till andra konton. Om du arkiverar lönekontot behåller befintliga extrakonton sina egna flöden. Om det nya kontot redan är upplagt väljer du **Använd som lönekonto** under **Skulder & sparande** när det gamla lönekontot har arkiverats. Valet gäller från januari det valda året. Det första bankkonto du skapar efter arkiveringen tar annars över automatiskt. Datumet vid bokfört saldo anger senaste underlagets månad när den är känd.

Tryck på en grupprubrik under **Månad** för att fälla ihop eller visa raderna. Summan syns även när gruppen är stängd. Webbläsaren minns ditt val. Lånebetalningar ligger under **Lån** och sparöverföringar under **Sparande**. Även räkningar och autogiron med tydliga namn som slutar på exempelvis ”lån” eller ”billån” visas under Lån. Detta påverkar bara grupperingen. Ange typen Lånebetalning och koppla en skuld när amorteringen ska minska skuldsaldot.

**Ångra i Månad och Inkomster**

- Välj **Ångra senaste** vid månadens namn. Granska ändringen och bekräfta. Fortsätt en ändring i taget för att gå längre tillbaka. Vanliga poster, betalmarkeringar, utfall, bruttolön, levnadsbudget, snabbfälten för transport och skattereserv, anteckning och månadsstatus stöds.
- **Ångra ändring framåt** finns i månaden där du började. Granska listan över månader och beloppet som ska återställas. En direktredigering följd direkt av ändring framåt hör ihop. Om du sparat något annat emellan visas vilka månader som faktiskt ingår. En tillhörande schemalagd prisändring ångras samtidigt.
- **Ångra rensning** finns även när månaden är tom. Välj den månad du rensade, kontrollera vad som återställs och bekräfta med lösenord. Tidigare betalningar, utfall, avstämningar, status och möjlighet att ångra en kopiering kommer tillbaka. Andra månaders poster ligger kvar. Saldon som förs vidare kan ändras.

Historiken finns i den lokala databasen och ingår i dess säkerhetskopior. Upp till tio ändringar sparas per startmånad från och med 0.3.14-dev. Senare ändringar i berörda månader eller kopplade uppgifter kan stoppa ångringen. Kontrollera alltid dragningsdatum för autogiro. Ångringen påverkar bara KronSynq.

Kopiering och Excel-import har egna ångrafunktioner. Kontoändringar, nya sparkonton som skapas samtidigt med en post och byten av abonnemangets betalningsperiod ingår inte i månadshistoriken. Återställning av en säkerhetskopia under Inställningar ersätter hela databasen.

**Ändra ett belopp framåt.** Välj **Ändra** på en återkommande rad, skriv ett nytt budgetbelopp och kryssa i **Ändra även kommande månader**. Granska månaderna och välj **Spara framåt**. Skriver du direkt i tabellen sparas den valda månaden först. Knappen **Ändra framåt…** visas då vid beloppet.

KronSynq följer samma rad i redan skapade månader, även över årsskiftet. Senare månader med egen summa, annan kurs, flera träffar, betalning, utfall, avstämning eller status Klar lämnas ifred. För schemalagda abonnemang i kronor uppdateras priset från betalningsdatumet fram till nästa prisändring. Hantera schemalagda priser i annan valuta under **Abonnemang**. Betalningar ur reserv och lån med uppdelad ränta och amortering ändras var för sig.

Vid månadens namn i Budget, Kassaflöde och Inkomster väljer du **Månadsval → Rensa månad** och sedan ett av två alternativ.

- **Behåll budgetraderna** nollställer betalmarkeringar och utfall. Belopp, datum, anteckningar och reservavstämningar finns kvar. Autogiro räknas fortfarande enligt dina inställningar.
- **Ta bort hela månadsbudgeten** tar bort månadens rader inklusive inkomster, månadsinställningar, anteckning och reservavstämningar. Du kan därefter skapa månaden på nytt.

Båda valen tar bort manuellt vald månadsstatus och möjligheten att ångra kopieringen till just den månaden. Konton, avlästa lånesaldon, fondvärden och betalningsscheman ligger kvar. Saldon som förs vidare kan påverkas. Kontrollera månaden och bekräfta med lösenord. En säkerhetskopia skapas och kontrolleras före ändringen. Återställning under **Inställningar** ersätter hela databasen.

Välj **Kopiera till** följt av nästa månads namn. Granska källmånad, mål, poster, betalningsscheman och belopp. Knappen visas också när nästa månad redan finns. Från mottagarmånaden kan du välja **Månadsval → Komplettera**. Hela budgeten utgår från återkommande poster och kan även ta med engångsposter. Välj poster kopierar enskilda rader. Betalningsscheman följer kalendern. Tom månad hoppar över schemalagda betalningar. Komplettera bevarar befintliga rader och månadsvärden. Ångra gäller senaste kopieringen till respektive månad och behåller senare ändrade rader. Granska vilka rader som tas bort och om hela månaden försvinner. Om någon ändrar underlaget krävs en ny granskning. Klara månader och månader med avstämd reserv, avläst lånesaldo eller fondvärde skyddas. Öppna en klar månad med Påbörjad om du vill ändra den. Om en befintlig månad saknar rader och har noll i både bruttolön och levnadsbudget kan du välja att fylla i dessa belopp från källan. Kontrollera förhandsgranskningen före bekräftelse.

**Kopiera till hela nästa år.** Öppna månaden du vill utgå från, välj **Kopiera till** och kryssa i **Hela nästa år**. Valet gäller januari till december året efter källmånaden. Redan skapade månader hoppas över, även tomma månader. Under **Välj återkommande poster** kan du kryssa ur rader som inte ska upprepas varje månad. Schemalagda abonnemang följer sina betalningsdatum. Granska beloppen och öppna en månad för att se enskilda poster. Välj sedan **Skapa** följt av antalet nya månader.

Varje månad utgår från samma budget med bruttolön och levnadsbudget. Engångsposter från källan, utfall, betalmarkeringar, månadsanteckning och status följer inte med. Kontrollera lån som tar slut och vanliga räkningar som bara betalas ibland. Ändringar i abonnemangsscheman efter kopieringen uppdaterar inte sparade månadsrader. Nya månader kan påverka saldon som förs vidare. Autogiro räknas vid månadens början eller valt datum, även vid kopiering till passerade månader.

Välj **Ångra kopiering** i en av de nya månaderna. Som standard gäller det bara den månaden. Kryssa i **Ångra årskopieringen** för att se exakt vilka orörda månader som kan tas bort tillsammans. Ändrade månader, månader med egen status, avstämningar eller avlästa värden och månader där en senare kopiering gjorts lämnas kvar vid gemensam ångring.

Budgeten räknar med angivet utfall när det finns. **Kassaflöde** visar vad som har hänt hittills, vad som återstår och hela månadens plan. För manuella utbetalningar avgör **Betald** när pengarna räknas som utbetalda. **Utfall** ändrar beloppet. Mottagna inkomster och interna avsättningar kan även bekräftas med ett utfall. Bocka även av mottagna inkomster. Första aktiva bankkontot följer lönekontots rörelser. Övriga bankkonton visar ingångssaldo. Reserv- och lånetabellerna visar beräknade saldon inklusive planerade poster. En betalning ur reserv minskar inte disponibelt igen. Om du registrerar varje kreditköp väljer du betalningssätt Kreditkort för köpen och typen Kreditkortsfaktura för fakturan. Köpen ingår i budgeten. Fakturan ingår i Kvar att betala och i kassaflödet. Om du bara registrerar inbetalningen använder du i stället en vanlig räkning med det betalningssätt du använder från banken. Filtren Betalda och Obetalda visar delsumman av de synliga betalningarna. I vyn Alla visas även enskilda kreditköp.

**Kopiering och kortfakturor.** Kreditkortsfaktura är normalt en engångspost. Markera den som återkommande för att ta med budgetbeloppet i kopiering och kassaflödesprognos. Betalstatus och utfall nollställs. En räkning som förfaller månaden före eller efter budgetmånaden behåller den förskjutningen. Ligger datumet längre bort visas ett förslag i målmånaden som behöver kontrolleras. Valutabelopp kopieras med ursprungligt kursunderlag. Skriv in beloppet på nytt om du vill hämta en annan kurs.

**Lånebetalningar.** Om du inte fyllt i utfall används planen. Utfall på 0 kr ger ingen amortering. Om ett annat utfall avviker från fördelningen mellan ränta och amortering blir beräknat saldo okänt. Kontrollera fördelningen i månaden eller registrera ett avläst saldo under Historik. Årsvyn visar inga saldon före kontots eller skuldens startår.

Årsprognosen visar sparade månader med deras registrerade belopp. Om en månad verkar delvis ifylld visas det i tabellen. För senare luckor används då den tidigare budgeten tillsammans med nya återkommande poster. Markera en månad som **Klar** om den är komplett och ska bli nytt underlag. För lån med känt saldo, amortering och ränta anpassas den sista betalningen vid kopiering och i prognosen. Om det finns luckor antar prognosen att amorteringen fortsätter genom luckorna, även över ett årsskifte. Kopieringsförslaget visar antagandet. Inga betalningar sparas för de saknade månaderna. En ny avläsning av skulden får företräde. Kontrollera räntan mot långivarens uppgifter. Sparande ingår i räkningar. Kontantflödet för planerade levnadskostnader uppskattas med levnadsbudgeten. Prognosen skapar inga poster.

## Autogiro

Välj **Ändra** på raden. Under **Räkna autogiro** väljer du **Från månadens början** eller **På valt datum**. Välj ett dragningsdatum för det senare alternativet. Båda fungerar utan avbockning. Byter du till månadens början tas radens dragningsdatum bort när du sparar. Befintliga datum och tomma datum behåller sin tidigare betydelse. Vid kopiering följer datumets dag med så långt månaden tillåter. En ändring på en schemalagd månadsrad gäller bara den månaden. Excel sparar inte dragningsdatum. Förhandsvisningen varnar om datum kan förloras vid Ersätt. KronSynq kontrollerar inte bankens dragningar. Ange utfall om beloppet avviker, även 0 kr om inget drogs. En uttrycklig betalmarkering eller ett utfall har företräde. För en tidigare manuellt betald rad finns markeringen kvar i detaljerna.

**Kvar att betala själv** och **Obetalda** visar samma manuella betalningar. Rader på 0 kr finns under **Alla** och räknas inte i betalningslistorna. Filtret visar även träffar i hopfällda grupper. **Kommande autogiro** visar planerade dragningar separat. De ingår redan i budgeten. I en framtida månad utan utfall eller betalmarkering finns de bara i planen. Prognosen för en ännu oskapad månad bokför inga betalningar.

## Sparande

Öppna **Månad → Sparande** och skriv beloppet på rätt rad under **Budget**. Tryck Enter för att spara. Om du anger **Utfall** används det beloppet i stället, även om det är noll. Lämna utfallet tomt för att använda budgeten. Gruppens summa följer de visade raderna och det valda filtret. Räkningarna tar med varje sparrad en gång, med utfall om det finns och annars budget. **Kan sparas extra** visar utrymmet efter levnadsbudgeten.

Under **Skulder & sparande** finns en månadsväljare med alla sparrader, även utan kontokoppling. Välj **Välj sparkonto**, **Koppla ISK** eller **Ändra** på raden. **Medräknat** omfattar avbockade överföringar och autogiron som räknats med enligt vald dag eller registrerat utfall. Skapa ett konto med **+ Nytt sparkonto** här eller via **Välj sparkonto** i **Månad → Sparande**. Ange eventuellt saldo före månadens överföringar. Kontot och kopplingen skapas tillsammans när du sparar raden. Nästa månadskopiering tar med kopplingen. Redan skapade månader lämnas orörda. En okopplad rad ingår i månadens sparande utan att ändra något saldo. För kontotypen Reserv kan du välja **Eget syfte** och skriva vad pengarna ska användas till.

### ISK och fonder

Under **Skulder & sparande** visas insättningar för vald månad och året. Kontots marknadsvärde kommer från en separat avläsning. Välj **ISK / fonder** när du skapar ett nytt konto. Använd **Marknadsvärde** för att spara hela värdet med datum. Du kan välja ett tidigare datum för att rätta eller ta bort en avläsning. Kontot visar det senast avlästa värdet med datum, eller okänt tills en avläsning finns. Insättningar läggs aldrig till det avlästa värdet. Ingen värdering eller fondkurs hämtas från banken.

Om en äldre arbetsbok saknar kontotyper kan servern läsa en valfri lokal textfil `isk-namn.txt` i datakatalogen. Ange ett helt namn på en sparrad per rad i UTF-8. Matchningen bortser från stora och små bokstäver samt extra blanksteg. Det ger en etikett och ett förval för okopplade sparrader. Inga konton skapas och inga belopp flyttas. En uttrycklig kontokoppling har företräde. Filen behöver förvaras privat och säkerhetskopieras separat. Värdehistoriken ingår i SQLite-kopian. En Excel-export visar senaste avläsning och datum på Spar1. Återimport av månadsblad återskapar inte värdehistoriken.

## Abonnemang och prenumerationer

Gruppen **Abonnemang** i Månad hette tidigare Kortabonnemang. Fliken **Abonnemang** visar samma poster och summa för vald månad. Registrera varje kostnad en gång. Du kan ändra posten i båda vyerna. Excel-poster visas direkt. Debiteringar som hör till andra grupper visas separat.

Välj ett abonnemang i **Abonnemang** eller tryck på **Ändra** vid raden i **Månad**. I fältet **Hur betalas abonnemanget?** väljer du vad som ska hända.

- **Jag betalar själv** låter beloppet stå kvar tills du markerar Betald. Ett manuellt utfall ändrar beloppet. För en importerad post utan valt betalsätt gäller samma regel.
- **Dras automatiskt** räknar beloppet från månadens början eller på valt datum. Kommande dragningar visas separat. KronSynq hämtar ingen betalstatus från banken.
- **På kortfaktura** tar med köpet i budgeten. Registrera den samlade fakturan en gång som **Kreditkortsfaktura** när den ska betalas. Ingen fakturarad skapas automatiskt.

Betalningsscheman med samma namn måste ha skilda perioder. Om du startar igen efter ett uppehåll behålls luckan. Vid byte av intervall följer ordinarie betalningsdag med, även om den senaste månaden var kortare. En missad uppsägningsfrist kan gälla en förnyelse nästa år. Kostnaden ligger kvar på sitt betalningsår. Om priset saknas visas det i kalendern. Lägg in ett giltigt pris innan du synkar. Ett framtida pris används först från startdatumet.

**Hur ofta betalar du?** finns på själva abonnemanget, även efter Excel-import. Öppna betalningsmånaden i **Abonnemang** och tryck på namnet, eller välj **Ändra** på raden i **Månad**. Ange hela avgiften i **Budget**. Välj **Varje månad**, **Var tredje månad**, **Varje halvår**, **En gång per år** eller **Engångsbetalning**. Spara. Om en årsavgift betalas i april kommer den med nästa april när du kopierar månaden. I en befintlig månad kan du hämta saknade avgifter med **Synka abonnemang**. Befintliga rader och betalmarkeringar ligger kvar, även om samma namn finns i flera importerade månader.

Vanliga månadsrader följer med vid kopiering och engångsposter hoppas över som standard. För längre intervall skapas ett betalningsschema när du sparar. Vald månad är första betalningsmånad. Utan angivet datum används den första dagen i månaden för schemat. Periodbyte på en schemalagd rad gäller från den valda månaden. Tidigare månader behåller sin period. Vid periodbyte på månadsposten väljer du vilka planerade prisändringar som fortfarande gäller. Inga är förvalda. Byter du från månadsavgift till årsavgift ska du alltså bara markera kommande priser som avser ett helt år. Redigerar du i stället hela betalningsschemat med flera priser får du bekräfta att samtliga priser ska gälla den nya perioden.

Valutan behålls när du enbart byter period. Skriv exempelvis **90 EUR** i Budget när du byter till en årsavgift i euro. Månadens belopp räknas om till kronor. Nästa debitering använder den kurs som då gäller. Om du samtidigt byter från ett valutapris till ett nytt fast belopp i kronor får du bekräfta bytet.

Betalsättet följer med vid kopiering av en återkommande rad till en ny månad. Befintliga månader behåller sina uppgifter. För abonnemang med betalningsschema ändrar du själva schemat för att påverka framtida debiteringar.

På en vanlig rad med 0 kr utan betalmarkering och utan utfall finns **Starta igen**. Välj pris och om raden ska följa med när du kopierar månaden. Om raden saknas helt kan du öppna **Tidigare abonnemang** under listan. Senaste tidigare belopp med samma namn föreslås när det finns. Starta igen påverkar bara budgeten i vald månad. Du sköter själva tjänsten hos leverantören.

Tabellen **Abonnemang månad för månad** summerar bokförda belopp och återstående plan var för sig. Ett streck betyder att det saknas ett belopp. Ett uttryckligt nollutfall finns kvar. Öppna ett belopp för att gå till rätt månad.

Under **Nytt abonnemang** väljer du en månadspost eller ett betalningsschema. För ett nytt schema som förfaller i vald månad kan du lägga in betalningen direkt om månaden finns. Kontrollera valet innan du sparar. En befintlig post med samma namn behålls.

**Nytt betalningsschema** är valfritt. Där kan du planera prisändringar och uppsägning eller låta ett schema styra betalningarna. En årsavgift fördelas på tolv månader i jämförelsen men debiteras bara när den förfaller. Ange sista giltighetsdag vid uppsägning. Välj **Starta igen** på det avslutade schemat och kontrollera nytt pris och datum för första debitering. En tjänst som slutar i februari och börjar igen i augusti skapar inga debiteringar under mars–juli. Befintliga månadsposter ändras aldrig automatiskt vid uppsägning.

Nästa debitering och uppsägningsfrist räknas från vald månads början. Nästa uppsägningsfrist gäller den första förnyelse som fortfarande går att stoppa enligt dina uppgifter. En passerad frist för nästa debitering visas separat.

Använd **Synka abonnemang** i en befintlig månad för att hämta saknade debiteringar. Nya månader som skapas genom kopiering får schemalagda debiteringar direkt. En befintlig månadspost med samma namn behåller belopp och betalmarkering. Använd olika namn för skilda tjänster. Stavningsskillnader kan göra att programmet ser två olika kostnader. Kontrollera alltid förhandsgranskningen.

### Excel och reservkonton

Vid osäker tolkning av skatt eller reservbetalning visar förhandsgranskningen ett val av konto och typ. Kontrollera särskilt blad med flera reserver. Kolumnerna AP–AR anger reservtyp, namn och referens för standardcellerna C22, C23, H14 och H15 i nya exporter. Äldre mallar kan fortfarande läsas. Befintliga importer ändras inte vid uppgradering.

## Transport och Fordonsskatt & linser

Ändra Transport och Skattereserv i månadens beloppsöversikt. På mobil öppnar du Belopp. Enter eller byte av fält sparar i vald månad. Vid flera rader väljer du vilken du vill ändra. Ett angivet utfall går före budgeten. När en månad kopieras följer budgetbeloppet med, utfall och avbockning nollställs.

Transport är normalt ett månadsbelopp. Ange 0 om kostnaden redan ingår i en räkning. Under knappen ⋯ kan du bland annat kontrollera om ett utfall styr beloppet. Om du redan använder ett särskilt transportkonto med egen saldouppföljning eller betalningar behålls kontots översikt. Komplettera behåller befintliga transportbelopp även när radnamnet skiljer sig. Äldre importer kan sakna en särskild rad för noll. Använd Välj poster om du vill lägga till en sådan saknad transportpost.

Öppna Fordonsskatt & linser under nyckeltalen. Kontot är en separat reserv. Bocka av avsättningen när du överfört pengar. Välj Ny betalning och ange fordonsskatt eller linser när en faktura betalas därifrån. En överföring belastar lönekontot och månadens disponibla belopp. Fakturan minskar reserven och det samlade kassaflödet. Den dras inte en gång till från lönekontot. Fler konton skapas som Reserv under Skulder & sparande. Inställningen Separat sparkonto gäller hela kontots historik.

**Välj kalenderår.** Fordonsskatt & linser och Månad för månad visar januari–december. Du kan också växla år under Skulder & sparande. Insättningar och uttag syns även för månader före första kända saldo. I dessa månader står det okänt tills ett saldo finns. Tomma månader skapar inga insättningar. Decembers slutsaldo förs vidare till januari. Nya poster i januari ändrar inte december.

**Läs saldot.** Bokfört tar med avbockade rader, interna avsättningar med utfall och automatiskt medräknade autogiron. För ett manuellt uttag krävs betalmarkering. Uttag visas med minustecken, namn och status. Förändring är insatt minus uttaget under månaden. Under bokfört visas planen där den skiljer sig. Där ingår även öppna rader. Till exempel visar en bekräftad överföring på 400 kr och en obetald faktura på 150 kr en bokförd ökning på 400 kr och en planerad ökning på 250 kr. Ett importerat belopp i Excel bekräftar inte att en betalning är genomförd.

**Saldots datum.** Ange år och månad för ett nytt ingångssaldo. Startmånaden för ett känt saldo är låst. Stäm av saldo gäller vid månadens slut och förs vidare utan att skapa transaktioner. Ett senare daterat ingångssaldo gäller från den månad det avser. För lån finns avläst saldo i Historik. Äldre odaterade saldon behåller sin tidigare beräkningsstart när äldre månader tillkommer. Beräknad årskostnad under Ändra konto ger ett sparförslag. Utan angiven kostnad används registrerade uttag för valt år.

Om ett avstämt slutsaldo är negativt, välj **Kontrollera avstämning**. En ny avsättning ändrar inte ett låst slutsaldo. Behåll saldot om det var korrekt. Ändra eller ta bort avstämningen bara om den var felaktig. Kontrollera beloppet innan du använder **Täck från disponibelt**.

Ange fler än noll månader och minst noll dagar i kalkylerna. Om du bokför samma kalkyl igen i samma månad får du granska de befintliga posterna före en eventuell extra bokning. Det gäller även kopierade kalkylposter.

### Valuta
Skriv exempelvis 15eur eller 9,50 GBP i Budget eller Utfall. Vid ett valutasuffix hämtas senast publicerade referenskurser via [Frankfurter](https://frankfurter.dev/v1/) eller en egen aktiverad kurstjänst. Standardanropet hämtar en fast tabell för EUR, USD och GBP utan belopp eller namn. Kurser sparas i minnet i högst 15 minuter. Du kan stänga av hämtningen i Inställningar. Lokal kurs eller manuell reservkurs kan användas vid avbrott. Kontrollera kursdatumet och bekräfta varningen. På månadsposten sparas det omräknade kronbeloppet och kursunderlaget. Bankens slutliga debitering kan anges som utfall. På abonnemang ger suffix ett fast pris i kronor. Välj valuta i listan med ett rent sifferbelopp för schemalagda betalningar i utländsk valuta.

## Kör lokalt

### Alternativ installation med Docker Compose

Installera Docker med Compose. Kör från en separat kopia av taggen `v1.0.0` med en egen datakatalog. Kontrollera särskilt DATA_PATH om du redan kör dev.

```sh
docker compose up -d
```

Öppna http://127.0.0.1:8316 och skapa ett eget konto direkt. Första besökaren kan skapa kontot. Håll tjänsten på ett betrott nät. För nätverksåtkomst anges BIND_IP och valfri PORT i miljön. Använd HTTPS via omvänd proxy och COOKIE_SECURE=1 vid HTTPS. Inbyggd HTTP är okrypterad. Dev och stabil har olika kaknamn men kakor delas mellan portar på samma värd. Använd separata värdnamn vid behov av isolering.

### Unraid

För nyinstallation via Unraids Docker-flik följer du [steg 1–3](#installera-på-unraid) högst upp. Vid separat användning av Compose anger du värddatorns absoluta sökväg i DATA_PATH och den lokala nätadressen i BIND_IP. Använd en egen datamapp med ägare UID 1000 och behörighet 0700 per installation.

Unraid hämtar kronan från huvudgrenen. Den finns även i avbilden på `/kronsynq.png`. För att bygga om PNG-filen från `static/icon.svg`, installera testverktygen och kör `python -m tools.render_icon`.

Den stabila versionen använder `CHANNEL=stable` och port 8316. Utvecklingsversionen använder `CHANNEL=dev`, port 8315 och egen datamapp. Installationerna synkar inte med varandra.

Vid övergång från dev ska du använda en kontrollerad, kompatibel SQLite-kopia och en separat datakatalog. Ta med eventuell lokal `isk-namn.txt`. Kopiera aldrig en öppen databas som en vanlig fil. Kontrollera att du ser rätt uppgifter innan du börjar arbeta i den stabila versionen.

### Inställningar och sparande

Tema, månadsvy och antal veckor sparas direkt. Avancerade inställningar har en egen **Spara**. När du ändrar ett belopp på en månadsrad visar programmet om det sparades. Om du stänger en ändrad redigeringsdialog med Esc eller krysset får du först välja om du vill kasta ändringarna.

Lån kan återaktiveras under **Skulder & sparande → Lån, krediter och interna lån**. Lån utan poster under valt år visas i en egen arkivlista. Arkivering och borttagning av en sparad kalkyl kräver bekräftelse.

### Uppdatera, säkerhetskopiera och backa

1. Skapa en SQLite-kopia i Inställningar, ladda ned den och förvara skyddat på annan plats. Den innehåller ekonomi och kontouppgifter. Anteckna nuvarande bilddigest och revision.
2. Säkerhetskopiera alltid före migrering. Hämta vald revision och återskapa enbart den valda containern med samma /data. Kontrollera /api/health och logga in.
3. Vid återgång stoppar du den valda containern, bevarar datakatalogen och startar föregående digest med en separat katalog och kompatibel kopia. Återställ i Inställningar efter inloggning. KronSynq uppgraderar och kontrollerar först en arbetskopia. Innan databasen ersätts skapas och kontrolleras en säkerhetskopia av nuvarande uppgifter. En lyckad återställning loggar ut alla sessioner. Använd bara egna betrodda säkerhetskopior.

I **Inställningar → Säkerhetskopior** väljer du **Ta bort** vid en kopia. Kontrollera filnamnet, ange ditt lösenord och välj **Ta bort permanent**. Bekräftelsen gäller bara den valda serverkopian. Åtgärden går inte att ångra. Den sista kopian ger en extra varning. Ladda gärna ned en kopia först.

## Excel och begränsningar

Import sker lokalt med förhandsgranskning. Du ser antalet poster som väntas sparas inklusive avsättningar. Frågor som kräver svar samlas överst. Kontrollera flaggor, år och kolumnmappning. Sammanfoga behåller befintliga poster. Vid namnbyte eller annan oklar träff får du välja om raden ska läggas till. Kontrollera förhandsgranskningen för överhoppade rader. Tomma månadsblad hoppas normalt över. Ett inskrivet nollbelopp räknas som ett värde. Kontrollera flaggor för flyttade rader och ändra mappning om förslaget inte stämmer. Ersätt används bara när du vill byta ut en månad. Ångra kan stoppas om underlaget ändrats. Makron och externa länkar körs inte. Komplexa formler och avvikande layout kan behöva manuell hantering.

**Ersätt** visar vilka poster som tas bort, ändringar i utfall och betalmarkeringar samt berörda månadsfält. Om ett nytt val ändrar listan behöver du godkänna den igen. Innan något ersätts sparar och kontrollerar KronSynq en säkerhetskopia. **Sammanfoga** låter dig välja vid skillnader i bruttolön och levnadsbudget. Okända belopp kräver ett beslut. **Ångra import** visar vilka efterföljande ändringar som behölls. Vid ändrade poster efter en ersättning kan ångringen stoppas för att skydda dem.

Öppna **Kolumnmappning** och välj grupp för att ändra kolumner och rader. Tomma radfält använder automatisk sökning. Ange exempelvis 2–13, 16–32 för två radintervall. Efter en ändring behöver du förhandsgranska igen. Omappade celler och kompletterande blad visas med 100 celler per sida. **Mappa** öppnar en enskild post för granskning. Vid fler än 500 000 ifyllda celler i kompletterande blad avbryts hela importen före sparning. Äldre importer kan sakna uppgifter efter de första 5 000 cellerna per blad. Jämför i så fall med originalet.

Exporten är en beloppsöversikt med 19 blad. Synliga belopp läses tillbaka. C25 används för övriga avsättningar och Q–U för sparande och låneuppgifter. Rader utöver mallens utrymme summeras. Kolumnerna AT–BQ bevarar bland annat delposter och om en betalning är återkommande. Låt dem följa med om du flyttar rader. Äldre exporter kan sakna detaljerna bakom en totalsumma. Läs bladet **ÄNDRA!!** för information om summerade rader, ändrade kompletterande blad och uppgifter som saknas i exporten. C22 gäller transport, C23 gemensam avsättning, H14 fordonsskatt och H15 linser när etiketten bekräftar det. W–Z används för andra reservbetalningar och kortfakturor. AA–AC bevarar betalningssätt för fasta utgifter, abonnemang och autogiro. AA14 och AA15 gäller betalningar ur reserv. Om flera betalningar har olika betalsätt sparas de som delposter. BQ innehåller betalsätt för övriga reservuttag och kortfakturor. Förhandsgranskningen visar om en äldre export saknar dessa uppgifter. I äldre exporter kan du behöva ange kreditkort manuellt. Vid många rader summeras kreditköp och direktbetalningar var för sig. För äldre H15-rader som importerats som räkning erbjuds flytt i månadsvyn. Nya exporter använder även AD–AO för utbetalningsdag, konton, lån och uppdelning av reserver. Om flera lån har samma namn väljer du vilket lån varje saldo hör till. Om frågan gäller två olika lån ska de kopplas till var sitt lån. Vid Ersätt visas en varning om kopplingar riskerar att försvinna. Läs varningen innan du väljer att fortsätta. Om osynliga tecken tas bort vid export listas berörda celler i bladet ÄNDRA!!. Behåll originalfilen. Fullständig återställning av historik, kontokopplingar, betalningsscheman och betalstatus kräver SQLite-kopia. Importerade abonnemang blir månadsposter. Betalningsschema är valfritt. Aviseringar är lokala förhandsvisningar. Manuell uppdatering av kursregistret kräver en egen aktiverad HTTPS-källa. Använd SEK som bas eller lämna basen tom när svaret innehåller kronor per valutaenhet.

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
