#!/usr/bin/env python3
"""
Einfaches Netzwerk-Monitoring
-----------------------------
- Prüft regelmäßig, ob Geräte per Ping erreichbar sind
- Prüft optional, ob bestimmte Ports offen sind (z. B. SSH, Web)
- Schreibt alles in eine Logdatei
- Schickt bei Statuswechsel (online -> offline und zurück) eine Telegram-Nachricht

Nur Standardbibliothek, keine Installation nötig.
Start:  python3 netzwerk_monitor.py
Stopp:  Strg + C
"""

import logging
import os
import platform
import socket
import subprocess
import time
import urllib.parse
import urllib.request
from datetime import datetime

# ================== KONFIGURATION ==================

# Name: (IP/Hostname, [Ports]) – leere Liste = nur Ping
GERAETE = {
    "FritzBox":    ("192.168.178.1",  [80, 443]),
    "Homelab":     ("192.168.178.50", [22]),
    "Repeater":    ("192.168.178.2",  []),
    "Google DNS":  ("8.8.8.8",        []),   # Test fürs Internet
}

INTERVALL_SEKUNDEN = 60      # wie oft geprüft wird
FEHLVERSUCHE_BIS_ALARM = 3   # erst nach X Fehlschlägen in Folge Alarm (gegen Fehlalarme)

LOGDATEI = "monitor.log"

# Telegram (optional): Zugangsdaten stehen NICHT im Code, sondern in einer
# separaten Datei ".env" neben dem Skript (wird per .gitignore nicht hochgeladen)
# oder in Umgebungsvariablen. Inhalt der .env:
#   TELEGRAM_TOKEN=123456:ABC-DEF...
#   TELEGRAM_CHAT_ID=987654321
ENV_DATEI = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env")


def env_datei_laden(pfad: str) -> None:
    """Liest KEY=WERT-Zeilen aus der .env-Datei in die Umgebungsvariablen."""
    if not os.path.exists(pfad):
        return
    with open(pfad, encoding="utf-8") as f:
        for zeile in f:
            zeile = zeile.strip()
            if not zeile or zeile.startswith("#") or "=" not in zeile:
                continue
            schluessel, wert = zeile.split("=", 1)
            # bereits gesetzte Umgebungsvariablen haben Vorrang
            os.environ.setdefault(schluessel.strip(), wert.strip().strip('"').strip("'"))


env_datei_laden(ENV_DATEI)
TELEGRAM_TOKEN = os.environ.get("TELEGRAM_TOKEN", "")
TELEGRAM_CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID", "")

# ===================================================

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-7s  %(message)s",
    handlers=[logging.FileHandler(LOGDATEI, encoding="utf-8"), logging.StreamHandler()],
)


def ping(host: str) -> bool:
    """Schickt einen Ping. Funktioniert unter Linux, macOS und Windows."""
    if platform.system().lower() == "windows":
        befehl = ["ping", "-n", "1", "-w", "2000", host]
    else:
        befehl = ["ping", "-c", "1", "-W", "2", host]
    try:
        ergebnis = subprocess.run(befehl, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=5)
    except FileNotFoundError:
        raise SystemExit("Fehler: 'ping' ist nicht installiert (z. B. 'sudo apt install iputils-ping').")
    except subprocess.TimeoutExpired:
        return False
    return ergebnis.returncode == 0


def port_offen(host: str, port: int, timeout: float = 2.0) -> bool:
    """Versucht eine TCP-Verbindung zum Port aufzubauen."""
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def telegram_senden(text: str) -> None:
    """Schickt eine Nachricht per Telegram, falls Token und Chat-ID gesetzt sind."""
    if not TELEGRAM_TOKEN or not TELEGRAM_CHAT_ID:
        return
    url = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage"
    daten = urllib.parse.urlencode({"chat_id": TELEGRAM_CHAT_ID, "text": text}).encode()
    try:
        urllib.request.urlopen(url, data=daten, timeout=10)
    except Exception as e:
        logging.warning(f"Telegram-Nachricht fehlgeschlagen: {e}")


def geraet_pruefen(host: str, ports: list[int]) -> tuple[bool, str]:
    """Gibt (alles ok?, Fehlergrund) zurück."""
    if not ping(host):
        return False, "kein Ping"
    geschlossen = [p for p in ports if not port_offen(host, p)]
    if geschlossen:
        return False, f"Ports zu: {geschlossen}"
    return True, ""


def main() -> None:
    status = {name: True for name in GERAETE}        # letzter bekannter Status
    fehler_zaehler = {name: 0 for name in GERAETE}

    logging.info(f"Monitoring gestartet – {len(GERAETE)} Geräte, Intervall {INTERVALL_SEKUNDEN}s")
    if TELEGRAM_TOKEN and TELEGRAM_CHAT_ID:
        logging.info("Telegram-Benachrichtigung aktiv")
    else:
        logging.info("Telegram nicht konfiguriert – es wird nur geloggt")

    while True:
        for name, (host, ports) in GERAETE.items():
            ok, grund = geraet_pruefen(host, ports)

            if ok:
                if not status[name]:
                    meldung = f"✅ {name} ({host}) ist wieder erreichbar"
                    logging.info(meldung)
                    telegram_senden(meldung)
                status[name] = True
                fehler_zaehler[name] = 0
            else:
                fehler_zaehler[name] += 1
                logging.warning(f"{name} ({host}): {grund} [{fehler_zaehler[name]}/{FEHLVERSUCHE_BIS_ALARM}]")

                if status[name] and fehler_zaehler[name] >= FEHLVERSUCHE_BIS_ALARM:
                    zeit = datetime.now().strftime("%H:%M")
                    meldung = f"🚨 {name} ({host}) ist ausgefallen – {grund} (seit ca. {zeit})"
                    logging.error(meldung)
                    telegram_senden(meldung)
                    status[name] = False

        time.sleep(INTERVALL_SEKUNDEN)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        logging.info("Monitoring beendet.")
