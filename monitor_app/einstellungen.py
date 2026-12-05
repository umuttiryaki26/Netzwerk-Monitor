"""Speichert die Einstellungen der Desktop-App als JSON-Datei im Benutzerordner.

Speicherort:
    Linux:    ~/.config/Netzwerk-Monitor/einstellungen.json
    Windows:  %APPDATA%\\Netzwerk-Monitor\\einstellungen.json
    macOS:    ~/Library/Application Support/Netzwerk-Monitor/einstellungen.json

Die Datei enthält dieselben Abschnitte wie config.toml des Konsolen-Skripts
und wird mit derselben Prüfung eingelesen.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
from datetime import datetime
from pathlib import Path

import netzwerk_monitor as nm

from . import APP_NAME

DATEINAME = "einstellungen.json"
FORMAT_VERSION = 1


def konfig_ordner() -> Path:
    """Ordner für Einstellungen und Logdatei, je nach Betriebssystem."""
    if sys.platform == "win32":
        basis = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
    elif sys.platform == "darwin":
        basis = str(Path.home() / "Library" / "Application Support")
    else:
        basis = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(basis) / APP_NAME


def leere_konfiguration() -> nm.Konfiguration:
    return nm.konfiguration_auswerten({}, geraete_pflicht=False)


def konfiguration_als_dict(konfig: nm.Konfiguration) -> dict:
    return {
        "allgemein": {
            "intervall_sekunden": konfig.intervall_sekunden,
            "fehlversuche_bis_alarm": konfig.fehlversuche_bis_alarm,
            "ping_timeout_sekunden": konfig.ping_timeout_sekunden,
            "port_timeout_sekunden": konfig.port_timeout_sekunden,
            "logdatei": konfig.logdatei,
        },
        "telegram": {
            "aktiv": konfig.telegram_aktiv,
            "start_stopp_nachricht": konfig.start_stopp_nachricht,
            "befehle": konfig.bot_befehle,
        },
        "geraet": [
            {"name": g.name, "host": g.host, "ports": list(g.ports), "ping": g.ping}
            for g in konfig.geraete
        ],
    }


class EinstellungsSpeicher:
    def __init__(self, ordner: Path | None = None):
        self.ordner = Path(ordner) if ordner else konfig_ordner()
        self.pfad = self.ordner / DATEINAME

    def laden(self) -> nm.Konfiguration:
        """Lädt die Einstellungen. Gibt es noch keine Datei, ist die Geräteliste leer.
        Wirft KonfigFehler, wenn die Datei beschädigt ist."""
        try:
            text = self.pfad.read_text(encoding="utf-8")
        except FileNotFoundError:
            return leere_konfiguration()
        except OSError as fehler:
            raise nm.KonfigFehler(f"'{self.pfad}' kann nicht gelesen werden: {fehler}") from None
        try:
            daten = json.loads(text)
        except ValueError as fehler:
            raise nm.KonfigFehler(f"'{self.pfad}' ist beschädigt: {fehler}") from None
        if not isinstance(daten, dict) or not isinstance(daten.get("monitor"), dict):
            raise nm.KonfigFehler(f"'{self.pfad}' hat ein unbekanntes Format.")
        return nm.konfiguration_auswerten(daten["monitor"], geraete_pflicht=False)

    def speichern(self, konfig: nm.Konfiguration) -> None:
        """Prüft die Konfiguration und schreibt sie atomar (erst Hilfsdatei, dann
        umbenennen) – ein Absturz beim Schreiben kann die Datei nie halb zerstören."""
        monitor_daten = konfiguration_als_dict(konfig)
        nm.konfiguration_auswerten(monitor_daten, geraete_pflicht=False)  # wirft KonfigFehler
        inhalt = json.dumps({"version": FORMAT_VERSION, "monitor": monitor_daten}, ensure_ascii=False, indent=2)

        self.ordner.mkdir(parents=True, exist_ok=True)
        fd, hilfspfad = tempfile.mkstemp(prefix=".einstellungen-", suffix=".tmp", dir=self.ordner)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as datei:
                datei.write(inhalt + "\n")
                datei.flush()
                os.fsync(datei.fileno())
            os.replace(hilfspfad, self.pfad)
        except BaseException:
            try:
                os.unlink(hilfspfad)
            except OSError:
                pass
            raise

    def beschaedigte_datei_sichern(self) -> Path | None:
        """Benennt eine unlesbare Einstellungsdatei um, damit neu begonnen werden kann."""
        if not self.pfad.exists():
            return None
        ziel = self.pfad.with_name(f"{DATEINAME}.defekt-{datetime.now():%Y%m%d-%H%M%S}")
        os.replace(self.pfad, ziel)
        return ziel


def geraete_zusammenfuehren(vorhanden: list[nm.Geraet],
                            neu: list[nm.Geraet]) -> tuple[list[nm.Geraet], list[nm.Geraet]]:
    """Hängt neue Geräte an; Namen, die es schon gibt, werden übersprungen.
    Gibt (neue Gesamtliste, übersprungene Geräte) zurück."""
    namen = {g.name.casefold() for g in vorhanden}
    ergebnis, uebersprungen = list(vorhanden), []
    for geraet in neu:
        if geraet.name.casefold() in namen:
            uebersprungen.append(geraet)
        else:
            namen.add(geraet.name.casefold())
            ergebnis.append(geraet)
    return ergebnis, uebersprungen
