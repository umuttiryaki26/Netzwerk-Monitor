# Netzwerk-Monitor mit Telegram-Bot

Python-Skript, das die Geräte in deinem Netzwerk überwacht und dich per Telegram
benachrichtigt, wenn etwas ausfällt – und wenn es wieder läuft. Über den Bot
kannst du jederzeit den Status abfragen.

Alles, was sich von Netzwerk zu Netzwerk unterscheidet, steht in einer
Konfigurationsdatei. **Am Skript selbst muss nichts geändert werden.**

Es gibt zwei Varianten:

- **Konsolen-Skript** (`netzwerk_monitor.py`) – ideal für einen Server oder Raspberry Pi ohne Bildschirm.
  Die Anleitung dazu steht direkt hier unten.
- **Desktop-App** (`netzwerk_monitor_app.py`) – mit Fenster für Linux, Windows und macOS,
  siehe [Desktop-App](#desktop-app-in-entwicklung). *Befindet sich noch im Aufbau.*

## Funktionen

- Prüft Geräte per **Ping** und optional, ob bestimmte **TCP-Ports** offen sind (z. B. SSH, Web, SMB)
- Erkennt **nicht auflösbare Hostnamen** (Tippfehler, DNS-Problem) als eigene Fehlerursache
- Alle Geräte werden **parallel** geprüft – auch bei vielen Geräten bleibt eine Runde kurz
- **Alarm erst nach mehreren Fehlversuchen** in Folge – keine Fehlalarme durch einzelne verlorene Pings
- **Telegram-Nachricht** bei Ausfall und Wiederherstellung (inkl. Ausfalldauer); fallen mehrere Geräte
  gleichzeitig aus, kommt nur eine Nachricht
- **Telegram-Bot** mit Befehlen: Status abfragen, sofort prüfen, einzelne Geräte anpingen, Alarme stummschalten
- Geräte, die Pings blockieren (z. B. Windows-PCs), können nur über Ports geprüft werden
- Läuft unter **Linux** (auch Raspberry Pi), **macOS** und **Windows**
- **Keine zusätzlichen Pakete** nötig – nur die Python-Standardbibliothek
- Logdatei mit automatischer Rotation (max. ca. 4 MB)

## Voraussetzungen

- Python **3.11** oder neuer (für Python 3.9/3.10 zusätzlich: `pip install tomli`)
- Das Programm `ping` (unter Linux ggf. `sudo apt install iputils-ping`)

## Einrichtung

### 1. Herunterladen

```bash
git clone https://github.com/umuttiryaki26/Netzwerk-Monitor.git
cd Netzwerk-Monitor
```

### 2. Geräte eintragen

```bash
cp config.beispiel.toml config.toml      # Windows: copy config.beispiel.toml config.toml
```

Öffne `config.toml` und trage deine Geräte ein. Für jedes Gerät gibt es einen eigenen Block:

```toml
[[geraet]]
name = "NAS"               # Anzeigename
host = "192.168.178.20"    # IP-Adresse oder Hostname
ports = [22, 445]          # optional: diese Ports müssen zusätzlich offen sein

[[geraet]]
name = "Windows-PC"
host = "192.168.178.40"
ping = false               # optional: Gerät blockiert Pings → nur Ports prüfen
ports = [3389]
```

Danach testen, ob alles stimmt:

```bash
python3 netzwerk_monitor.py --einmal
```

```
Prüfe 3 Gerät(e) ...

  [ OK ]    Router (192.168.178.1)
  [ OK ]    NAS (192.168.178.20)
  [FEHLER]  Drucker (192.168.178.30): keine Antwort auf Ping

2 von 3 Gerät(en) erreichbar.
```

### 3. Telegram einrichten (optional)

1. Schreibe in Telegram dem [@BotFather](https://t.me/BotFather) den Befehl `/newbot` und folge den
   Anweisungen. Am Ende bekommst du einen **Token** (sieht aus wie `123456789:AAH...`).
2. Zugangsdaten-Datei anlegen und den Token eintragen:
   ```bash
   cp zugangsdaten.beispiel.env zugangsdaten.env
   ```
   ```
   TELEGRAM_TOKEN=123456789:AAH...
   TELEGRAM_CHAT_ID=
   ```
3. **Chat-ID herausfinden:** Starte den Monitor (`python3 netzwerk_monitor.py`) und schreibe deinem Bot
   eine beliebige Nachricht. Solange noch keine Chat-ID eingetragen ist, antwortet er dir mit deiner
   Chat-ID. Trage sie in `zugangsdaten.env` ein und starte den Monitor neu.
   Mehrere Empfänger (oder eine Gruppe) trennst du mit Komma: `TELEGRAM_CHAT_ID=12345678,-100987654`
4. Testen:
   ```bash
   python3 netzwerk_monitor.py --telegram-test
   ```

Statt der Datei kannst du `TELEGRAM_TOKEN` und `TELEGRAM_CHAT_ID` auch als Umgebungsvariablen setzen;
diese haben Vorrang. Eine `.env` aus früheren Versionen wird weiterhin gelesen.

### 4. Starten

```bash
python3 netzwerk_monitor.py
```

Beenden mit `Strg + C`.

## Telegram-Befehle

| Befehl             | Funktion                                                     |
|--------------------|--------------------------------------------------------------|
| `/status`          | aktueller Status aller Geräte                                |
| `/pruefen`         | alle Geräte jetzt sofort prüfen (zählt nicht als Fehlversuch) |
| `/geraete`         | überwachte Geräte und ihre Prüfungen anzeigen                |
| `/ping <Name>`     | ein Gerät sofort prüfen, z. B. `/ping nas` (Teil des Namens reicht) |
| `/stumm [Minuten]` | Alarme pausieren, Standard 60 Minuten (z. B. bei Wartungsarbeiten); verpasste Meldungen kommen danach gesammelt |
| `/laut`            | Alarme wieder einschalten                                    |
| `/hilfe`           | Übersicht der Befehle                                        |

Der Bot antwortet **nur** den Chats, die in `TELEGRAM_CHAT_ID` eingetragen sind. Nachrichten von
anderen werden ignoriert und im Log vermerkt.

Beispiel für `/status`:

```
📊 Netzwerk-Status (05.12. 14:32)
2 online · 1 offline

✅ Router (192.168.178.1)
✅ NAS (192.168.178.20)
🚨 Drucker (192.168.178.30) – offline seit 13:58 (34 Min.): keine Antwort auf Ping

⏱ Monitor läuft seit 3 Tg. 2 Std. 5 Min.
```

## Alle Einstellungen

`config.toml`:

| Abschnitt     | Einstellung              | Standard        | Bedeutung                                              |
|---------------|--------------------------|-----------------|--------------------------------------------------------|
| `[allgemein]` | `intervall_sekunden`     | `60`            | wie oft alle Geräte geprüft werden (mind. 5)           |
|               | `fehlversuche_bis_alarm` | `3`             | Alarm erst nach so vielen Fehlschlägen in Folge        |
|               | `ping_timeout_sekunden`  | `2`             | Wartezeit auf eine Ping-Antwort                        |
|               | `port_timeout_sekunden`  | `2`             | Wartezeit beim Port-Test                               |
|               | `logdatei`               | `"monitor.log"` | relativ zum Ordner der Konfigurationsdatei; `""` = aus |
| `[telegram]`  | `aktiv`                  | `true`          | `false` = keine Telegram-Nachrichten, nur Log          |
|               | `start_stopp_nachricht`  | `true`          | Nachricht beim Starten und Beenden des Monitors        |
|               | `befehle`                | `true`          | Bot beantwortet Befehle wie `/status`                  |
| `[[geraet]]`  | `name`                   | –               | Anzeigename (eindeutig)                                |
|               | `host`                   | –               | IP-Adresse oder Hostname                               |
|               | `ports`                  | `[]`            | TCP-Ports, die offen sein müssen                       |
|               | `ping`                   | `true`          | `false` = nicht pingen, nur Ports prüfen               |

Tippfehler in Einstellungsnamen werden beim Start mit einer verständlichen Fehlermeldung abgefangen.

Kommandozeilen-Optionen (`python3 netzwerk_monitor.py --help`):

| Option              | Bedeutung                                                     |
|---------------------|---------------------------------------------------------------|
| `-c`, `--config`    | andere Konfigurationsdatei verwenden                          |
| `-e`, `--env`       | andere Datei mit Zugangsdaten verwenden                       |
| `--einmal`          | alle Geräte einmal prüfen, Ergebnis anzeigen, beenden         |
| `--telegram-test`   | Testnachricht an Telegram senden, beenden                     |
| `--debug`           | ausführlichere Ausgaben                                       |

## Automatisch starten

### Linux / Raspberry Pi (systemd)

Die Vorlage `netzwerk-monitor.service` liegt bei. Pfade und Benutzer darin anpassen, dann:

```bash
sudo cp netzwerk-monitor.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now netzwerk-monitor
journalctl -u netzwerk-monitor -f     # Ausgaben ansehen
```

### Windows

In der **Aufgabenplanung** eine Aufgabe „Beim Start“ anlegen, die
`pythonw.exe C:\Pfad\zu\Netzwerk-Monitor\netzwerk_monitor.py` ausführt.

## Sicherheit

- Telegram-Token und Chat-ID stehen nicht im Code, sondern in `zugangsdaten.env`.
- `zugangsdaten.env` und deine persönliche `config.toml` stehen in der `.gitignore` und werden
  nicht versehentlich hochgeladen.
- Der Bot reagiert nur auf freigegebene Chat-IDs. `/ping` funktioniert nur mit Geräten aus der
  Konfiguration – über den Bot lassen sich keine beliebigen Adressen ansprechen.
- Hostnamen werden beim Laden geprüft, damit kein Eintrag als Option an `ping` übergeben wird.

## Desktop-App (in Entwicklung)

Die Desktop-App nutzt dieselbe Prüflogik wie das Konsolen-Skript, die Geräte werden aber bequem im
Fenster verwaltet.

![Hauptfenster der Desktop-App](docs/app-hauptfenster.png)

<details>
<summary>Weitere Ansichten: dunkles Farbschema und Geräte-Dialog</summary>

![Hauptfenster im dunklen Farbschema](docs/app-hauptfenster-dunkel.png)

![Dialog zum Bearbeiten eines Geräts](docs/app-geraet-dialog.png)

</details>

### Starten

```bash
pip install -r requirements-app.txt     # einmalig: installiert PySide6 (Qt)
python3 netzwerk_monitor_app.py
```

### Was sie schon kann

- **Statusübersicht** oben im Fenster: alles in Ordnung, Störung oder Ausfall auf einen Blick
- **Gerätetabelle** mit Live-Status, Prüfart, Dauer des aktuellen Zustands und Fehlergrund;
  sortierbar (z. B. Probleme zuerst) und durchsuchbar
- Geräte **hinzufügen, bearbeiten und entfernen** – mit Eingabeprüfung, Vorschlägen für häufige Ports
  und einem Knopf **„Verbindung testen“**
- **Jetzt prüfen** (F5) und Einzeltest per Rechtsklick – manuelle Prüfungen zeigen den aktuellen
  Zustand sofort an, zählen aber nicht als Fehlversuch (so löst schnelles Klicken keinen Fehlalarm aus)
- **Import** einer vorhandenen `config.toml`
- Passt sich dem **hellen und dunklen Farbschema** des Systems an
- Merkt sich Fenstergröße und Spaltenbreiten; läuft immer nur einmal gleichzeitig

Noch nicht enthalten (kommt in den nächsten Schritten): Tray-Icon und Desktop-Benachrichtigungen,
Einstellungen samt Telegram, Netzwerk-Scan, Verlauf/Diagramme und fertige Installationspakete.
**Die App verschickt derzeit noch keine Telegram-Nachrichten** – dafür weiterhin das Konsolen-Skript nutzen.

### Tastenkürzel

| Kürzel          | Funktion                       |
|-----------------|--------------------------------|
| `Strg + N`      | Gerät hinzufügen               |
| `F2` / `Enter`  | ausgewähltes Gerät bearbeiten  |
| `Entf`          | ausgewählte Geräte entfernen   |
| `F5`            | alle Geräte jetzt prüfen       |
| `Strg + F`      | Suche                          |

(Auf dem Mac jeweils `⌘` statt `Strg`.)

### Wo die Einstellungen liegen

| System  | Ordner                                          |
|---------|-------------------------------------------------|
| Linux   | `~/.config/Netzwerk-Monitor/`                   |
| Windows | `%APPDATA%\Netzwerk-Monitor\`                   |
| macOS   | `~/Library/Application Support/Netzwerk-Monitor/` |

Dort stehen `einstellungen.json` (Geräte und Einstellungen) und `monitor.log`.
Über **Datei → Einstellungsordner öffnen** gelangst du direkt dorthin.

## Tests

```bash
python3 -m unittest discover -s tests
```

Die Tests der Desktop-App laufen ohne Bildschirm und werden übersprungen, wenn PySide6 nicht installiert ist.
