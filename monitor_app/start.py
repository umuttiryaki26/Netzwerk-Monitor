"""Startpunkt der Desktop-App."""

from __future__ import annotations

import logging
import logging.handlers
import shutil
import sys
from pathlib import Path

from PySide6.QtCore import QLockFile
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QApplication, QMessageBox

import netzwerk_monitor as nm

from . import APP_NAME, APP_VERSION
from .einstellungen import EinstellungsSpeicher, leere_konfiguration
from .hauptfenster import Hauptfenster
from .symbole import app_icon

log = logging.getLogger("netzwerk_monitor")


def logging_einrichten(ordner: Path) -> None:
    handler: list[logging.Handler] = []
    if sys.stderr is not None:  # fehlt bei Windows-Apps ohne Konsole
        handler.append(logging.StreamHandler())
    try:
        handler.append(logging.handlers.RotatingFileHandler(
            ordner / "monitor.log", maxBytes=1_000_000, backupCount=3, encoding="utf-8"))
    except OSError:
        pass  # ohne Logdatei weitermachen
    logging.basicConfig(level=logging.INFO, format="%(asctime)s  %(levelname)-7s  %(message)s",
                        datefmt="%Y-%m-%d %H:%M:%S", handlers=handler, force=True)


def einstellungen_laden(speicher: EinstellungsSpeicher) -> nm.Konfiguration:
    try:
        return speicher.laden()
    except nm.KonfigFehler as fehler:
        log.error("Einstellungen nicht lesbar: %s", fehler)
        try:
            sicherung = speicher.beschaedigte_datei_sichern()
            ort = f"Die alte Datei wurde gesichert unter:\n{sicherung}\n\n" if sicherung else ""
        except OSError:
            ort = ""
        QMessageBox.warning(None, APP_NAME,
                            f"Die gespeicherten Einstellungen konnten nicht gelesen werden:\n\n{fehler}\n\n"
                            f"{ort}Die App startet mit leeren Einstellungen.")
        return leere_konfiguration()


def main() -> int:
    QApplication.setApplicationName(APP_NAME)
    QApplication.setOrganizationName(APP_NAME)
    QApplication.setApplicationVersion(APP_VERSION)
    QGuiApplication.setDesktopFileName("netzwerk-monitor")
    app = QApplication(sys.argv)
    app.setWindowIcon(app_icon())

    speicher = EinstellungsSpeicher()
    try:
        speicher.ordner.mkdir(parents=True, exist_ok=True)
    except OSError as fehler:
        QMessageBox.critical(None, APP_NAME, f"Der Ordner für die Einstellungen kann nicht angelegt werden:\n\n{fehler}")
        return 1

    # Nur eine Instanz gleichzeitig – sonst würden sich zwei Fenster gegenseitig die
    # Einstellungen überschreiben. (Eine verwaiste Sperre nach einem Absturz erkennt
    # Qt an der nicht mehr laufenden Prozess-ID.)
    sperre = QLockFile(str(speicher.ordner / "app.lock"))
    sperre.setStaleLockTime(0)
    if not sperre.tryLock(200):
        QMessageBox.information(None, APP_NAME, "Der Netzwerk-Monitor läuft bereits.")
        return 0

    logging_einrichten(speicher.ordner)
    log.info("%s %s gestartet, Einstellungen: %s", APP_NAME, APP_VERSION, speicher.pfad)
    konfig = einstellungen_laden(speicher)

    if shutil.which("ping") is None:
        QMessageBox.warning(None, APP_NAME, "Das Programm „ping“ wurde nicht gefunden. Geräte, die per Ping "
                                            "geprüft werden, erscheinen deshalb als nicht erreichbar.")

    fenster = Hauptfenster(speicher, konfig)
    fenster.show()
    code = app.exec()
    sperre.unlock()
    return code
