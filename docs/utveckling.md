# Utveckling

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

## Installationsprov

Kör `bash -n install-unraid.sh` och `python -m unittest tests.test_unraid -v`. Testerna använder isolerade kataloger, fiktiva Docker-svar och lokala kopior av XML-filerna. Kontrollera även att de publika mallarnas SHA-256 stämmer.

Förnya alltid den låsta revisionslänken och kontrollsumman i README efter en ändring av skriptet. Lägg själva skriptet i en egen commit innan dokumentationen uppdateras. Kontrollera att anvisningarna går att följa från en ren installation med fiktiva uppgifter. Förbered aldrig en befintlig installation på nytt.

För att bygga om PNG-ikonen från `static/icon.svg`, installera testverktygen och kör `python -m tools.render_icon`.
