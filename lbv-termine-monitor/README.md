# LBV Hamburg Termin-Monitor

Überwacht automatisch die Online-Terminbuchungsseite des **Landesbetrieb
Verkehr (LBV) Hamburg** ([lbv-termine.de](https://www.lbv-termine.de/frontend/index.php),
betrieben über die Software von terminsysteme.de) auf freie Termine für eine
von dir gewählte Dienstleistung (z.B. "Fahrzeug ummelden", "Führerschein
umtauschen"). Sobald ein Termin verfügbar ist — oder ein **früherer** Termin
als der, den du bereits hast — bekommst du sofort eine Telegram-Nachricht.

```
🚨 Neuer LBV-Termin gefunden!

Dienstleistung: Fahrzeug ummelden

Datum: 15.03.2027

Uhrzeit: 09:30

Link: https://www.lbv-termine.de/frontend/terminauswahl.php?standortid=166
```

## Inhaltsverzeichnis

- [Wie es funktioniert](#wie-es-funktioniert)
- [Projektstruktur](#projektstruktur)
- [Voraussetzungen](#voraussetzungen)
- [Installation](#installation)
- [Konfiguration (.env)](#konfiguration-env)
- [Die Dienstleistung konfigurieren (IDs herausfinden)](#die-dienstleistung-konfigurieren-ids-herausfinden)
- [Telegram-Bot einrichten](#telegram-bot-einrichten)
- [Starten](#starten)
- [Tests ausführen](#tests-ausführen)
- [Dauerbetrieb](#dauerbetrieb)
  - [Cron (Linux/macOS)](#cron-linuxmacos)
  - [systemd (Linux-Server)](#systemd-linux-server)
  - [Docker / docker compose](#docker--docker-compose)
  - [GitHub Actions](#github-actions)
  - [Windows Aufgabenplanung](#windows-aufgabenplanung)
- [Wenn sich die Website ändert](#wenn-sich-die-website-ändert)
- [Rechtliche und faire Nutzung](#rechtliche-und-faire-nutzung)
- [Fehlerbehebung](#fehlerbehebung)

## Wie es funktioniert

1. Alle `CHECK_INTERVAL_SECONDS` (Standard/Vorgabe: 300s = 5 Minuten) ruft
   das Skript die Buchungsstrecke für die konfigurierte Dienstleistung auf.
2. **Zwei Scraping-Strategien**, automatisch gewählt (`SCRAPER_MODE=auto`):
   - Zuerst ein schneller, leichter HTTP-Request (`requests` +
     `BeautifulSoup`, kein Browser nötig).
   - Reicht das nicht aus — weil der Kalender per JavaScript aufgebaut wird
     oder eine Bot-Schutzmaßnahme die einfache Anfrage blockiert (z.B.
     HTTP 403) — wechselt das Skript automatisch auf einen echten,
     unveränderten Chromium-Browser (Playwright), der die Seite exakt wie
     ein menschlicher Besucher aufruft.
3. Der Seiteninhalt wird nach **zwei unabhängigen Heuristiken** ausgewertet
   (robust gegenüber kleineren Layout-Änderungen, siehe
   [Wenn sich die Website ändert](#wenn-sich-die-website-ändert)):
   - Enthält die Seite eine bekannte "keine Termine frei"-Formulierung?
   - Andernfalls: gibt es anklickbare Elemente mit einem Datum
     (TT.MM.JJJJ) und optional einer Uhrzeit (HH:MM), die nicht als
     ausgebucht/deaktiviert markiert sind?
4. Der **früheste gefundene Termin** wird mit dem zuletzt gemeldeten
   Termin (lokal in `data/last_seen.json` gespeichert) verglichen. Es wird
   nur benachrichtigt, wenn:
   - noch nie ein Termin gemeldet wurde, oder
   - ein **früherer** Termin gefunden wurde als der zuletzt gemeldete.
5. Bei Erfolg wird eine Telegram-Nachricht verschickt und der neue Termin
   gespeichert, damit er nicht erneut gemeldet wird.
6. Netzwerkfehler (Timeouts, DNS-Fehler, 5xx-Antworten) werden automatisch
   mit exponentiellem Backoff wiederholt, bevor ein Durchlauf als
   fehlgeschlagen geloggt wird. Ein einzelner fehlgeschlagener Durchlauf
   beendet das Skript nicht — beim nächsten Intervall wird erneut versucht.

## Projektstruktur

```
lbv-termine-monitor/
├── main.py                       # Einstiegspunkt (CLI)
├── requirements.txt               # Laufzeit-Abhängigkeiten
├── requirements-dev.txt           # zusätzlich: pytest
├── .env.example                   # Vorlage für die Konfiguration
├── lbv_monitor/
│   ├── config.py                  # Lädt & validiert die .env-Konfiguration
│   ├── logging_setup.py           # Rotierendes File- + Konsolen-Logging
│   ├── retry.py                   # Exponentielles Backoff für Netzwerkfehler
│   ├── models.py                  # Appointment-Datenmodell
│   ├── state_store.py             # Persistiert den zuletzt gemeldeten Termin
│   ├── telegram_notifier.py       # Versand der Telegram-Nachricht
│   ├── monitor.py                 # Haupt-Schleife / Orchestrierung
│   └── scraper/
│       ├── parsing.py             # DOM-unabhängige Erkennung freier Termine
│       ├── http_scraper.py        # Strategie 1: requests + BeautifulSoup
│       ├── browser_scraper.py     # Strategie 2: Playwright (Chromium)
│       ├── facade.py              # Wählt automatisch zwischen 1 und 2
│       └── exceptions.py
├── tests/                          # pytest-Tests (keine echten Netzwerkzugriffe)
└── deploy/
    ├── systemd/lbv-monitor.service
    ├── docker/{Dockerfile,docker-compose.yml}
    └── github-actions/monitor.yml
```

## Voraussetzungen

- Python **3.12** (das Skript funktioniert i.d.R. auch mit 3.10+, wurde
  aber für 3.12 entwickelt)
- Funktioniert unter **Linux, macOS und Windows** (reines Python +
  Playwright, keine plattformspezifischen Abhängigkeiten)
- Ein Telegram-Bot-Token und deine Chat-ID (siehe unten)

## Installation

```bash
# 1. Repository/Ordner öffnen
cd lbv-termine-monitor

# 2. Virtuelle Umgebung anlegen und aktivieren
python3.12 -m venv .venv

# Linux/macOS:
source .venv/bin/activate
# Windows (PowerShell):
.venv\Scripts\Activate.ps1

# 3. Abhängigkeiten installieren
pip install -r requirements.txt

# 4. Playwright-Browser installieren (einmalig, ca. 200-300 MB)
python -m playwright install chromium
```

## Konfiguration (.env)

```bash
cp .env.example .env
```

Öffne `.env` in einem Editor und trage mindestens ein:

| Variable | Pflicht | Beschreibung |
|---|---|---|
| `TELEGRAM_BOT_TOKEN` | ✅ | Token deines Telegram-Bots |
| `TELEGRAM_CHAT_ID` | ✅ | Chat-ID, an die Nachrichten gesendet werden |
| `LBV_SERVICE_NAME` | | Anzeigename der Dienstleistung für die Telegram-Nachricht |
| `LBV_KATEGORIE_ID` / `LBV_DIENSTLEISTUNG_ID` / `LBV_STANDORT_ID` | | Numerische IDs der gewünschten Dienstleistung/Standort (siehe unten) |
| `LBV_CURRENT_APPOINTMENT_DATE` | | Falls du bereits einen Termin hast: nur bei früheren Terminen benachrichtigen (Format `YYYY-MM-DD`) |
| `CHECK_INTERVAL_SECONDS` | | Prüf-Intervall in Sekunden (Vorgabe/empfohlen: 300 = alle 5 Minuten, Minimum 60) |
| `SCRAPER_MODE` | | `auto` (empfohlen), `http` oder `browser` |
| `HEADLESS` | | `false` zum Zusehen bei der Ersteinrichtung/Fehlersuche |

Alle Variablen sind ausführlich in [`.env.example`](.env.example) kommentiert.

## Die Dienstleistung konfigurieren (IDs herausfinden)

Die Website ist ein mehrstufiger Buchungsassistent
(Kategorie → Dienstleistung → Standort → Kalender). Anstatt fragil nach
sichtbarem Text zu suchen (der sich bei einem Redesign ändern kann), nutzt
dieses Projekt die **numerischen IDs**, die in der URL jedes Schritts
auftauchen — diese sind Datenbank-Primärschlüssel und bleiben auch bei
optischen Änderungen der Website stabil.

So findest du sie einmalig heraus:

1. Öffne <https://www.lbv-termine.de/frontend/index.php> in deinem Browser.
2. Klicke dich durch bis zur gewünschten Dienstleistung. Achte auf die
   Adresszeile:
   - `dienstleistungsauswahl.php?kategorieid=2` → `LBV_KATEGORIE_ID=2`
   - `onlinedienstleistung.php?dienstleistungsid=168` → `LBV_DIENSTLEISTUNG_ID=168`
3. Wähle anschließend den gewünschten Standort. Die URL sieht z.B. so aus:
   - `terminauswahl.php?standortid=166` → `LBV_STANDORT_ID=166`
4. Trage die gefundenen Zahlen in deine `.env` ein.

Nicht jede Dienstleistung benötigt alle drei IDs — lasse nicht benötigte
Felder einfach leer.

> Tipp: Starte einmal mit `HEADLESS=false`, damit du im sichtbaren Browser-
> fenster verfolgen kannst, ob das Skript automatisch bis zum Kalender
> durchklickt. Falls es an einer Stelle hängen bleibt, prüfe im Log
> (`logs/lbv_monitor.log`), welcher Navigationsschritt fehlgeschlagen ist.

## Telegram-Bot einrichten

1. Öffne in Telegram den Chat mit [@BotFather](https://t.me/BotFather).
2. Sende `/newbot` und folge den Anweisungen. Du erhältst einen
   **Bot-Token** (`TELEGRAM_BOT_TOKEN`).
3. Starte einen Chat mit deinem neuen Bot (suche ihn über seinen Namen und
   schreibe ihm eine beliebige Nachricht, z.B. `/start`).
4. Rufe im Browser auf:
   `https://api.telegram.org/bot<DEIN_TOKEN>/getUpdates`
   und lies deine `chat.id` aus der JSON-Antwort ab → `TELEGRAM_CHAT_ID`.

## Starten

```bash
# Dauerbetrieb (Endlosschleife, prüft alle CHECK_INTERVAL_SECONDS)
python main.py

# Nur eine einzelne Prüfung ausführen (z.B. für Cron, siehe unten)
python main.py --once

# Alternative Konfigurationsdatei verwenden
python main.py --env .env.produktion
```

Beende den Dauerbetrieb im Vordergrund mit `Strg+C`.

## Tests ausführen

Die Test-Suite prüft die Kernlogik (Terminerkennung, Duplikatsschutz)
gegen statische HTML-Fixtures — es wird **keine echte Netzwerkverbindung**
zur LBV-Website benötigt.

```bash
pip install -r requirements-dev.txt
pytest
```

## Dauerbetrieb

Das Skript bringt bereits eine eigene Endlosschleife mit (`python main.py`).
Für den produktiven Dauerbetrieb empfiehlt sich zusätzlich einer der
folgenden Mechanismen, damit das Skript nach einem Server-Neustart oder
Absturz automatisch wieder anläuft.

### Cron (Linux/macOS)

Cron eignet sich für den `--once`-Modus (eine Prüfung pro Aufruf).

```bash
crontab -e
```

Zeile hinzufügen (alle 5 Minuten, absolute Pfade verwenden!):

```
*/5 * * * * cd /pfad/zu/lbv-termine-monitor && /pfad/zu/.venv/bin/python main.py --once >> logs/cron.log 2>&1
```

### systemd (Linux-Server)

Für echten Dauerbetrieb (Skript bleibt am Laufen, automatischer Neustart
bei Absturz/Server-Reboot). Vorlage: [`deploy/systemd/lbv-monitor.service`](deploy/systemd/lbv-monitor.service).

```bash
sudo cp deploy/systemd/lbv-monitor.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now lbv-monitor.service
journalctl -u lbv-monitor.service -f   # Logs live ansehen
```

### Docker / docker compose

Vorlagen: [`deploy/docker/Dockerfile`](deploy/docker/Dockerfile) und
[`deploy/docker/docker-compose.yml`](deploy/docker/docker-compose.yml)
(basiert auf dem offiziellen Playwright-Image, Chromium ist bereits
enthalten).

```bash
# Aus dem Projekt-Wurzelverzeichnis:
docker compose -f deploy/docker/docker-compose.yml up -d --build
docker compose -f deploy/docker/docker-compose.yml logs -f
```

`data/` und `logs/` werden als Volumes eingebunden, damit der
Duplikatsschutz und die Logs einen Container-Neustart überleben.

### GitHub Actions

Vorlage: [`deploy/github-actions/monitor.yml`](deploy/github-actions/monitor.yml).
Kopiere sie in deinem (eigenen) Repository nach
`.github/workflows/lbv-monitor.yml`, hinterlege `TELEGRAM_BOT_TOKEN` und
`TELEGRAM_CHAT_ID` als **Repository Secrets** und die `LBV_*`-IDs optional
als **Repository Variables**.

> Hinweis: GitHub garantiert bei zeitgesteuerten Workflows (`schedule`)
> keine exakte Pünktlichkeit — bei hoher Auslastung kann sich der Start um
> mehrere Minuten verzögern. Für eine garantierte 5-Minuten-Taktung ist ein
> eigener Server (Cron/systemd/Docker) zuverlässiger.

### Windows Aufgabenplanung

1. `python main.py --once` in einer `.bat`-Datei kapseln, z.B. `run_once.bat`:
   ```bat
   cd /d C:\pfad\zu\lbv-termine-monitor
   .venv\Scripts\python.exe main.py --once
   ```
2. Aufgabenplanung öffnen → "Aufgabe erstellen" → Trigger "Alle 5 Minuten
   wiederholen" → Aktion: die `.bat`-Datei ausführen.

Alternativ kannst du `python main.py` (Dauerbetrieb, ohne `--once`) über
die Aufgabenplanung "beim Anmelden" starten lassen.

## Wenn sich die Website ändert

Dieses Projekt ist bewusst so gebaut, dass es **kleinere** Layout-
Änderungen übersteht:

- Die Erkennung "keine Termine frei" basiert auf einer Liste bekannter
  Textformulierungen (`lbv_monitor/scraper/parsing.py`,
  `DEFAULT_NO_SLOTS_PHRASES`), nicht auf CSS-Selektoren.
- Die Erkennung freier Termine sucht nach Datums-/Uhrzeitmustern in
  anklickbaren Elementen, nicht nach einer starren Selector-Kette.
- Die Navigation durch den Buchungsassistenten (Playwright) klickt anhand
  der stabilen numerischen IDs (`kategorieid`, `dienstleistungsid`,
  `standortid`) statt anhand von sichtbarem Text oder Position.

Falls die Website dennoch grundlegend umgebaut wird und das Skript keine
Termine mehr findet (obwohl du weißt, dass welche verfügbar sind):

1. Starte einmalig mit `HEADLESS=false`, um den Ablauf live zu beobachten.
2. Prüfe `logs/lbv_monitor.log` auf `NavigationError`- oder
   `RequiresBrowserError`-Meldungen — diese nennen genau den Schritt, der
   fehlgeschlagen ist.
3. Passe bei Bedarf `DEFAULT_NO_SLOTS_PHRASES` bzw. die Datums-/Zeit-Regex
   in `lbv_monitor/scraper/parsing.py` an die neue Formulierung/Struktur an.

## Rechtliche und faire Nutzung

- Das Skript ruft ausschließlich die öffentlich zugängliche
  Terminbuchungsseite auf — wie ein normaler Browser-Besuch — und umgeht
  keine Zugriffsbeschränkungen, Logins oder Captchas.
- Bitte informiere dich vor dem Dauerbetrieb über die Nutzungsbedingungen
  der Website und `robots.txt` und halte das Prüfintervall angemessen
  (Vorgabe/empfohlen: nicht öfter als alle 5 Minuten; ein technisches
  Minimum von 60 Sekunden ist im Code fest hinterlegt, um die Website nicht
  zu überlasten).
- Nutze das Skript ausschließlich für deinen eigenen, legitimen Bedarf
  (z.B. um frühere Termine für dich selbst zu finden), nicht um Termine im
  großen Stil automatisiert zu blockieren oder weiterzuverkaufen.

## Fehlerbehebung

| Problem | Lösung |
|---|---|
| `Konfigurationsfehler: ... TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID` | `.env` fehlt oder ist unvollständig — `.env.example` kopieren und ausfüllen |
| Keine Telegram-Nachricht kommt an, obwohl Termine gefunden wurden | Prüfe, ob du den Bot per `/start` kontaktiert hast; prüfe `TELEGRAM_CHAT_ID` erneut über `getUpdates` |
| `NavigationError: Kein Element mit 'dienstleistungsid=...' gefunden` | Die ID ist evtl. veraltet oder falsch — IDs erneut manuell im Browser nachschlagen |
| Playwright meldet, Chromium sei nicht installiert | `python -m playwright install chromium` ausführen |
| Skript findet nie einen Termin, obwohl auf der Website welche sichtbar sind | Mit `HEADLESS=false` starten und den Ablauf beobachten; ggf. `parsing.py` anpassen (siehe oben) |
| Es werden immer wieder Nachrichten für denselben Termin verschickt | Prüfe Schreibrechte auf `data/last_seen.json` (bzw. den in `STATE_FILE` konfigurierten Pfad) |

## Lizenz

MIT
