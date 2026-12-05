# Netzwerk-Monitor

Python-Skript zur Überwachung von Geräten im Heimnetz.

## Funktionen
- Prüft per Ping, ob Geräte erreichbar sind
- Prüft, ob bestimmte Ports offen sind (z. B. SSH, HTTP)
- Alarm erst nach mehreren Fehlversuchen (keine Fehlalarme)
- Telegram-Benachrichtigung bei Ausfall und Wiederherstellung
- Logging in `monitor.log`

## Voraussetzungen
- Python 3.9+
- Keine zusätzlichen Pakete nötig

## Einrichtung
1. Repository klonen
2. Geräte und IPs oben im Skript unter `GERAETE` anpassen
3. Optional für Telegram: `zugangsdaten.beispiel.env` nach
   `zugangsdaten.env` kopieren und Token + Chat-ID eintragen
4. Starten: `python3 netzwerk_monitor.py`

## Sicherheit
Zugangsdaten werden nicht im Code gespeichert, sondern in
`zugangsdaten.env`, die per `.gitignore` vom Upload ausgeschlossen ist.
