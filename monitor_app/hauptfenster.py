"""Hauptfenster: Statusübersicht, Gerätetabelle und Geräteverwaltung."""

from __future__ import annotations

import os
import threading
from collections import Counter
from dataclasses import replace
from datetime import datetime
from typing import Callable

from PySide6.QtCore import QEvent, QModelIndex, QSettings, QSortFilterProxyModel, Qt, QTimer, QUrl
from PySide6.QtGui import QAction, QDesktopServices, QFont, QGuiApplication, QKeySequence, QPalette, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView, QDialog, QFileDialog, QFrame, QHBoxLayout, QLabel, QLineEdit,
    QMainWindow, QMenu, QMessageBox, QPushButton, QSizePolicy, QStackedWidget, QTableView,
    QToolBar, QVBoxLayout, QWidget,
)

import netzwerk_monitor as nm

from . import APP_NAME, APP_VERSION
from .einstellungen import EinstellungsSpeicher, geraete_zusammenfuehren
from .geraet_dialog import GeraetDialog
from .hintergrund import im_hintergrund
from .modell import (
    NAME_ROLLE, SORTIER_ROLLE, SPALTE_ADRESSE, SPALTE_HINWEIS, SPALTE_NAME, SPALTE_PRUEFUNG,
    SPALTE_SEIT, SPALTE_STATUS, GeraeteModell, dauer_kurz,
)
from .symbole import app_icon, dezent, linien_icon, punkt_pixmap, statusfarbe

REPO_URL = "https://github.com/umuttiryaki26/Netzwerk-Monitor"


def _namen(geraete: list[str], hoechstens: int = 3) -> str:
    """['A', 'B', 'C', 'D'] → 'A, B, C und 1 weiteres'"""
    if len(geraete) <= hoechstens:
        return " und ".join([", ".join(geraete[:-1]), geraete[-1]]) if len(geraete) > 1 else geraete[0]
    rest = len(geraete) - hoechstens
    return f"{', '.join(geraete[:hoechstens])} und {rest} {'weiteres' if rest == 1 else 'weitere'}"


def _geraete(anzahl: int) -> str:
    return f"{anzahl} {'Gerät' if anzahl == 1 else 'Geräte'}"


class SortierProxy(QSortFilterProxyModel):
    """Sortiert mit den Python-Werten aus SORTIER_ROLLE (z. B. Tupel), sucht in allen Spalten."""

    def lessThan(self, links: QModelIndex, rechts: QModelIndex) -> bool:
        return links.data(SORTIER_ROLLE) < rechts.data(SORTIER_ROLLE)


class StatusBanner(QFrame):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("banner")
        self._zustand = nm.UNBEKANNT
        self.punkt = QLabel()
        self.titel = QLabel()
        schrift = self.titel.font()
        schrift.setPointSizeF(schrift.pointSizeF() * 1.3)
        schrift.setWeight(QFont.Weight.DemiBold)
        self.titel.setFont(schrift)
        self.text = QLabel()
        self.text.setWordWrap(True)
        dezent(self.text)

        texte = QVBoxLayout()
        texte.setSpacing(2)
        texte.addWidget(self.titel)
        texte.addWidget(self.text)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(16, 12, 16, 12)
        layout.setSpacing(12)
        layout.addWidget(self.punkt, 0, Qt.AlignmentFlag.AlignTop)
        layout.addLayout(texte, 1)

    def setzen(self, zustand: str, titel: str, text: str) -> None:
        self.titel.setText(titel)
        self.text.setText(text)
        if zustand != self._zustand or self.punkt.pixmap().isNull():
            self._zustand = zustand
            farbe = statusfarbe(zustand)
            hoehe = self.titel.fontMetrics().height()
            self.punkt.setPixmap(punkt_pixmap(farbe, 14, self.devicePixelRatioF()))
            self.punkt.setContentsMargins(0, max(0, (hoehe - 14) // 2), 0, 0)
            r, g, b = farbe.red(), farbe.green(), farbe.blue()
            self.setStyleSheet(
                f"#banner {{ background-color: rgba({r}, {g}, {b}, 0.10);"
                f" border: 1px solid rgba({r}, {g}, {b}, 0.45); border-radius: 10px; }}"
            )


class LeerAnsicht(QWidget):
    """Wird angezeigt, solange noch keine Geräte eingetragen sind."""

    def __init__(self, hinzufuegen: QAction, importieren: QAction, parent=None):
        super().__init__(parent)
        symbol = QLabel()
        symbol.setPixmap(app_icon().pixmap(72, 72))
        titel = QLabel("Noch keine Geräte")
        schrift = titel.font()
        schrift.setPointSizeF(schrift.pointSizeF() * 1.5)
        schrift.setWeight(QFont.Weight.DemiBold)
        titel.setFont(schrift)
        text = QLabel("Füge die Geräte hinzu, die überwacht werden sollen –\n"
                      "zum Beispiel Router, NAS, Drucker oder Server.")
        text.setAlignment(Qt.AlignmentFlag.AlignCenter)
        dezent(text)

        knopf_neu = QPushButton("Gerät hinzufügen")
        knopf_neu.setDefault(True)
        knopf_neu.clicked.connect(hinzufuegen.trigger)
        knopf_import = QPushButton("Aus config.toml importieren …")
        knopf_import.clicked.connect(importieren.trigger)
        knoepfe = QHBoxLayout()
        knoepfe.addStretch()
        knoepfe.addWidget(knopf_neu)
        knoepfe.addWidget(knopf_import)
        knoepfe.addStretch()

        layout = QVBoxLayout(self)
        layout.addStretch()
        for widget in (symbol, titel, text):
            layout.addWidget(widget, 0, Qt.AlignmentFlag.AlignHCenter)
        layout.addSpacing(12)
        layout.addLayout(knoepfe)
        layout.addStretch()
        layout.setSpacing(8)


class Hauptfenster(QMainWindow):
    def __init__(self, speicher: EinstellungsSpeicher, konfig: nm.Konfiguration,
                 pruefer: Callable[[nm.Geraet, float, float], tuple[bool, str]] = nm.geraet_pruefen):
        super().__init__()
        self.speicher = speicher
        self.monitor = nm.Monitor(konfig, pruefer=pruefer)
        self._angeforderte_runde: int | None = None
        self._geschlossen = False

        self.setWindowTitle(APP_NAME)
        self.setWindowIcon(app_icon())
        self.resize(1040, 620)

        self.modell = GeraeteModell(self)
        self.proxy = SortierProxy(self)
        self.proxy.setSourceModel(self.modell)
        self.proxy.setFilterCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        self.proxy.setFilterKeyColumn(-1)

        self._aktionen_erstellen()
        self._menue_erstellen()
        self._werkzeugleiste_erstellen()
        self._inhalt_erstellen()
        self._statusleiste_erstellen()
        self._icons_aktualisieren()
        self._fensterzustand_laden()

        self._monitor_thread = threading.Thread(target=self.monitor.laufen, name="monitor", daemon=True)
        self._monitor_thread.start()
        self._timer = QTimer(self)
        self._timer.timeout.connect(self.aktualisieren)
        self._timer.start(1000)
        self.aktualisieren()

    # =========================================================================
    # Aufbau
    # =========================================================================

    def _aktion(self, text: str, ausloeser: Callable[[], None], kuerzel=None, tipp: str = "") -> QAction:
        aktion = QAction(text, self)
        aktion.triggered.connect(ausloeser)
        if kuerzel is not None:
            aktion.setShortcut(kuerzel)
        if tipp:
            kuerzel_text = aktion.shortcut().toString(QKeySequence.SequenceFormat.NativeText)
            aktion.setToolTip(f"{tipp} ({kuerzel_text})" if kuerzel_text else tipp)
        return aktion

    def _aktionen_erstellen(self) -> None:
        self.aktion_hinzufuegen = self._aktion("Gerät hinzufügen", self.geraet_hinzufuegen,
                                               QKeySequence.StandardKey.New, "Neues Gerät überwachen")
        self.aktion_bearbeiten = self._aktion("Bearbeiten", self.geraet_bearbeiten,
                                              QKeySequence("F2"), "Ausgewähltes Gerät bearbeiten")
        self.aktion_entfernen = self._aktion("Entfernen", self.geraete_entfernen,
                                             QKeySequence.StandardKey.Delete, "Ausgewählte Geräte entfernen")
        # Entf soll nur in der Tabelle wirken, nicht z. B. im Suchfeld
        self.aktion_entfernen.setShortcutContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        self.aktion_pruefen = self._aktion("Jetzt prüfen", self.jetzt_pruefen,
                                           QKeySequence.StandardKey.Refresh, "Alle Geräte sofort prüfen")
        self.aktion_einzeln = self._aktion("Dieses Gerät jetzt testen", self.geraet_einzeln_testen)
        self.aktion_kopieren = self._aktion("Adresse kopieren", self.adresse_kopieren)
        self.aktion_importieren = self._aktion("Aus config.toml importieren …", self.importieren)
        self.aktion_ordner = self._aktion("Einstellungsordner öffnen", self.ordner_oeffnen)
        self.aktion_beenden = self._aktion("Beenden", self.close, QKeySequence.StandardKey.Quit)
        self.aktion_beenden.setMenuRole(QAction.MenuRole.QuitRole)
        self.aktion_ueber = self._aktion(f"Über {APP_NAME}", self.ueber_anzeigen)
        self.aktion_ueber.setMenuRole(QAction.MenuRole.AboutRole)

    def _menue_erstellen(self) -> None:
        datei = self.menuBar().addMenu("&Datei")
        datei.addAction(self.aktion_hinzufuegen)
        datei.addAction(self.aktion_importieren)
        datei.addSeparator()
        datei.addAction(self.aktion_ordner)
        datei.addSeparator()
        datei.addAction(self.aktion_beenden)
        geraete = self.menuBar().addMenu("&Geräte")
        for aktion in (self.aktion_bearbeiten, self.aktion_entfernen, None, self.aktion_pruefen):
            geraete.addSeparator() if aktion is None else geraete.addAction(aktion)
        hilfe = self.menuBar().addMenu("&Hilfe")
        hilfe.addAction(self.aktion_ueber)

    def _werkzeugleiste_erstellen(self) -> None:
        leiste = QToolBar("Werkzeugleiste", self)
        leiste.setObjectName("werkzeugleiste")
        leiste.setMovable(False)
        leiste.setFloatable(False)
        leiste.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        leiste.toggleViewAction().setEnabled(False)
        for aktion in (self.aktion_hinzufuegen, self.aktion_bearbeiten, self.aktion_entfernen):
            leiste.addAction(aktion)
        leiste.addSeparator()
        leiste.addAction(self.aktion_pruefen)

        platzhalter = QWidget()
        platzhalter.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        leiste.addWidget(platzhalter)

        self.suche = QLineEdit(placeholderText="Suchen …", clearButtonEnabled=True)
        self.suche.setFixedWidth(240)
        self.suche.textChanged.connect(self.proxy.setFilterFixedString)
        self._suche_symbol = self.suche.addAction(linien_icon("suchen", QPalette().color(QPalette.ColorRole.Text)),
                                                  QLineEdit.ActionPosition.LeadingPosition)
        leiste.addWidget(self.suche)
        QShortcut(QKeySequence.StandardKey.Find, self, activated=self._suche_fokussieren)
        self.addToolBar(leiste)

    def _inhalt_erstellen(self) -> None:
        self.banner = StatusBanner()
        self.leer = LeerAnsicht(self.aktion_hinzufuegen, self.aktion_importieren)

        self.tabelle = QTableView()
        self.tabelle.setModel(self.proxy)
        self.tabelle.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.tabelle.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.tabelle.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.tabelle.setAlternatingRowColors(True)
        self.tabelle.setShowGrid(False)
        self.tabelle.setWordWrap(False)
        self.tabelle.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.tabelle.verticalHeader().hide()
        self.tabelle.verticalHeader().setDefaultSectionSize(self.fontMetrics().height() + 14)
        kopf = self.tabelle.horizontalHeader()
        kopf.setHighlightSections(False)
        kopf.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        kopf.setStretchLastSection(True)
        for spalte, breite in ((SPALTE_STATUS, 130), (SPALTE_NAME, 190), (SPALTE_ADRESSE, 150),
                               (SPALTE_PRUEFUNG, 170), (SPALTE_SEIT, 130), (SPALTE_HINWEIS, 200)):
            self.tabelle.setColumnWidth(spalte, breite)
        self.tabelle.setSortingEnabled(True)
        kopf.setSortIndicator(-1, Qt.SortOrder.AscendingOrder)  # zunächst eigene Reihenfolge
        self.proxy.sort(-1)

        self.tabelle.doubleClicked.connect(lambda _: self.geraet_bearbeiten())
        self.tabelle.selectionModel().selectionChanged.connect(lambda *_: self._aktionen_aktualisieren())
        self.tabelle.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tabelle.customContextMenuRequested.connect(self._kontextmenue)
        self.tabelle.addAction(self.aktion_entfernen)
        for taste in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            QShortcut(QKeySequence(taste), self.tabelle, activated=self.geraet_bearbeiten,
                      context=Qt.ShortcutContext.WidgetShortcut)

        self.stapel = QStackedWidget()
        self.stapel.addWidget(self.leer)
        self.stapel.addWidget(self.tabelle)

        inhalt = QWidget()
        layout = QVBoxLayout(inhalt)
        layout.setContentsMargins(12, 12, 12, 6)
        layout.setSpacing(10)
        layout.addWidget(self.banner)
        layout.addWidget(self.stapel, 1)
        self.setCentralWidget(inhalt)

    def _statusleiste_erstellen(self) -> None:
        self.status_links = QLabel()
        self.status_rechts = QLabel()
        dezent(self.status_rechts)
        self.status_links.setContentsMargins(6, 0, 0, 0)
        self.status_rechts.setContentsMargins(0, 0, 8, 0)
        self.statusBar().addWidget(self.status_links, 1)
        self.statusBar().addPermanentWidget(self.status_rechts)
        self.statusBar().setSizeGripEnabled(False)

    def _icons_aktualisieren(self) -> None:
        """Symbole in der Textfarbe des aktuellen Farbschemas (hell/dunkel) zeichnen."""
        farbe = self.palette().color(QPalette.ColorRole.WindowText)
        grau = self.palette().color(QPalette.ColorGroup.Disabled, QPalette.ColorRole.WindowText)
        for aktion, name in ((self.aktion_hinzufuegen, "hinzufuegen"), (self.aktion_bearbeiten, "bearbeiten"),
                             (self.aktion_entfernen, "entfernen"), (self.aktion_pruefen, "pruefen"),
                             (self.aktion_importieren, "importieren"), (self.aktion_ordner, "ordner"),
                             (self.aktion_kopieren, "kopieren")):
            aktion.setIcon(linien_icon(name, farbe, grau))
        self._suche_symbol.setIcon(linien_icon("suchen", self.palette().color(QPalette.ColorRole.PlaceholderText)))

    def changeEvent(self, event: QEvent) -> None:
        if event.type() in (QEvent.Type.PaletteChange, QEvent.Type.ApplicationPaletteChange) \
                and hasattr(self, "_suche_symbol"):
            self._icons_aktualisieren()
        super().changeEvent(event)

    # =========================================================================
    # Anzeige aktualisieren (jede Sekunde)
    # =========================================================================

    def aktualisieren(self) -> None:
        zeilen = self.monitor.status_kopie()
        konfig = self.monitor.konfig
        self.modell.aktualisieren(zeilen, konfig.fehlversuche_bis_alarm)
        self.stapel.setCurrentWidget(self.tabelle if zeilen else self.leer)
        self.banner.setVisible(bool(zeilen))
        self.suche.setEnabled(bool(zeilen))
        if zeilen:
            self._banner_aktualisieren(zeilen, konfig.fehlversuche_bis_alarm)
        self._statusleiste_aktualisieren(konfig, bool(zeilen))
        self._aktionen_aktualisieren()

    def _banner_aktualisieren(self, zeilen: list[tuple[nm.Geraet, nm.GeraetStatus]], schwelle: int) -> None:
        anzahl = Counter(status.zustand for _, status in zeilen)
        offline = [g.name for g, s in zeilen if s.zustand == nm.OFFLINE]
        gestoert = [g.name for g, s in zeilen if s.zustand == nm.GESTOERT]
        gesamt = len(zeilen)

        if offline:
            if len(offline) == 1:
                status = next(s for _, s in zeilen if s.zustand == nm.OFFLINE)
                titel = f"{offline[0]} ist nicht erreichbar"
                seit = status.ausfall_seit or datetime.now()
                text = (f"{status.grund[:1].upper()}{status.grund[1:]} – seit {nm.zeit_text(seit)} "
                        f"({dauer_kurz(datetime.now() - seit)})")
            else:
                titel = f"{len(offline)} Geräte sind nicht erreichbar"
                text = "Betroffen: " + _namen(offline)
            if gestoert:
                text += f" · Außerdem gestört: {_namen(gestoert)}"
            self.banner.setzen(nm.OFFLINE, titel, text)
        elif gestoert:
            verb = "antwortet" if len(gestoert) == 1 else "antworten"
            self.banner.setzen(nm.GESTOERT, "Störung wird beobachtet",
                               f"{_namen(gestoert)} {verb} gerade nicht. Ein Alarm folgt erst, wenn "
                               f"{schwelle} reguläre Prüfungen in Folge fehlschlagen.")
        elif anzahl[nm.UNBEKANNT] == gesamt:
            self.banner.setzen(nm.UNBEKANNT, "Erste Prüfung läuft …", f"{_geraete(gesamt)} werden geprüft.")
        else:
            text = f"{anzahl[nm.ONLINE]} von {_geraete(gesamt)} erreichbar"
            if anzahl[nm.UNBEKANNT]:
                text += f" · {anzahl[nm.UNBEKANNT]} noch nicht geprüft"
            self.banner.setzen(nm.ONLINE, "Alles in Ordnung", text)

    def _statusleiste_aktualisieren(self, konfig: nm.Konfiguration, hat_geraete: bool) -> None:
        intervall = f"{konfig.intervall_sekunden:g}"
        self.status_rechts.setText(f"Prüfintervall {intervall} s · Alarm nach {konfig.fehlversuche_bis_alarm} "
                                   f"Fehlversuch{'en' if konfig.fehlversuche_bis_alarm != 1 else ''}")
        if not hat_geraete:
            self.status_links.setText("Keine Geräte eingetragen")
            return
        letzte, naechste = self.monitor.letzte_runde, self.monitor.naechste_runde
        if self._angeforderte_runde is not None and self.monitor.runden_beendet < self._angeforderte_runde:
            self.status_links.setText("Prüfe alle Geräte …")
            return
        self._angeforderte_runde = None
        if letzte is None:
            self.status_links.setText("Erste Prüfung läuft …")
            return
        rest = (naechste - datetime.now()).total_seconds() if naechste else 0
        naechste_text = f"nächste in {int(rest) + 1} s" if rest > 0 else "nächste läuft …"
        self.status_links.setText(f"Letzte Prüfung {letzte:%H:%M:%S} · {naechste_text}")

    def _aktionen_aktualisieren(self) -> None:
        anzahl = len(self.ausgewaehlte_geraete())
        self.aktion_bearbeiten.setEnabled(anzahl == 1)
        self.aktion_einzeln.setEnabled(anzahl == 1)
        self.aktion_kopieren.setEnabled(anzahl == 1)
        self.aktion_entfernen.setEnabled(anzahl >= 1)
        self.aktion_pruefen.setEnabled(bool(self.monitor.konfig.geraete))

    # =========================================================================
    # Geräte verwalten
    # =========================================================================

    def ausgewaehlte_geraete(self) -> list[nm.Geraet]:
        zeilen = sorted(self.proxy.mapToSource(i).row() for i in self.tabelle.selectionModel().selectedRows())
        return [self.modell.geraet(z) for z in zeilen]

    def geraet_hinzufuegen(self) -> None:
        konfig = self.monitor.konfig
        dialog = GeraetDialog(self, {g.name for g in konfig.geraete},
                              ping_timeout=konfig.ping_timeout_sekunden, port_timeout=konfig.port_timeout_sekunden)
        if dialog.exec() == QDialog.DialogCode.Accepted and dialog.ergebnis:
            neu = dialog.ergebnis
            if self._geraete_uebernehmen(konfig.geraete + [neu], f"„{neu.name}“ hinzugefügt"):
                self._auswaehlen(neu.name)

    def geraet_bearbeiten(self) -> None:
        auswahl = self.ausgewaehlte_geraete()
        if len(auswahl) != 1:
            return
        alt = auswahl[0]
        konfig = self.monitor.konfig
        dialog = GeraetDialog(self, {g.name for g in konfig.geraete if g.name != alt.name}, alt,
                              ping_timeout=konfig.ping_timeout_sekunden, port_timeout=konfig.port_timeout_sekunden)
        if dialog.exec() == QDialog.DialogCode.Accepted and dialog.ergebnis and dialog.ergebnis != alt:
            neu = dialog.ergebnis
            liste = [neu if g.name == alt.name else g for g in konfig.geraete]
            if self._geraete_uebernehmen(liste, f"„{neu.name}“ gespeichert"):
                self._auswaehlen(neu.name)

    def geraete_entfernen(self) -> None:
        auswahl = self.ausgewaehlte_geraete()
        if not auswahl:
            return
        frage = (f"Soll „{auswahl[0].name}“ nicht mehr überwacht werden?" if len(auswahl) == 1
                 else f"Sollen diese {len(auswahl)} Geräte nicht mehr überwacht werden?\n\n"
                      + "\n".join(f"• {g.name}" for g in auswahl[:10])
                      + ("\n• …" if len(auswahl) > 10 else ""))
        titel = "Geräte entfernen" if len(auswahl) > 1 else "Gerät entfernen"
        if not self._bestaetigen(titel, frage, "Entfernen"):
            return
        namen = {g.name for g in auswahl}
        rest = [g for g in self.monitor.konfig.geraete if g.name not in namen]
        meldung = f"„{auswahl[0].name}“ entfernt" if len(auswahl) == 1 else f"{len(auswahl)} Geräte entfernt"
        self._geraete_uebernehmen(rest, meldung)

    def _bestaetigen(self, titel: str, frage: str, knopf: str) -> bool:
        box = QMessageBox(QMessageBox.Icon.Question, titel, frage, parent=self)
        ja = box.addButton(knopf, QMessageBox.ButtonRole.DestructiveRole)
        nein = box.addButton("Abbrechen", QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(ja)
        box.setEscapeButton(nein)
        box.exec()
        return box.clickedButton() is ja

    def _geraete_uebernehmen(self, geraete: list[nm.Geraet], meldung: str) -> bool:
        """Speichert die neue Geräteliste und übergibt sie dem laufenden Monitor."""
        konfig = replace(self.monitor.konfig, geraete=geraete)
        try:
            self.speicher.speichern(konfig)
        except (nm.KonfigFehler, OSError) as fehler:
            QMessageBox.critical(self, "Speichern fehlgeschlagen",
                                 f"Die Änderung konnte nicht gespeichert werden:\n\n{fehler}")
            return False
        self.monitor.konfiguration_aktualisieren(konfig)
        if geraete:
            self.monitor.aufwecken()  # neue/geänderte Geräte gleich prüfen
        self.aktualisieren()
        self.statusBar().showMessage(meldung, 5000)
        return True

    def _auswaehlen(self, name: str) -> None:
        for zeile in range(self.proxy.rowCount()):
            index = self.proxy.index(zeile, SPALTE_NAME)
            if index.data(NAME_ROLLE) == name:
                self.tabelle.selectRow(zeile)
                self.tabelle.scrollTo(index)
                return

    # =========================================================================
    # Weitere Aktionen
    # =========================================================================

    def jetzt_pruefen(self) -> None:
        if not self.monitor.konfig.geraete:
            return
        self._angeforderte_runde = self.monitor.aufwecken()
        self.aktualisieren()

    def geraet_einzeln_testen(self) -> None:
        auswahl = self.ausgewaehlte_geraete()
        if len(auswahl) != 1:
            return
        geraet = auswahl[0]
        self.statusBar().showMessage(f"Teste „{geraet.name}“ …")
        im_hintergrund(lambda: self.monitor.geraet_testen(geraet),
                       lambda ergebnis: self._einzeltest_fertig(geraet, ergebnis), self)

    def _einzeltest_fertig(self, geraet: nm.Geraet, ergebnis) -> None:
        ok, grund = ergebnis if isinstance(ergebnis, tuple) else (False, str(ergebnis))
        text = (f"✓ „{geraet.name}“ ist erreichbar" if ok
                else f"✗ „{geraet.name}“ ist nicht erreichbar: {grund}")
        self.statusBar().showMessage(text, 10000)

    def adresse_kopieren(self) -> None:
        auswahl = self.ausgewaehlte_geraete()
        if len(auswahl) == 1:
            QGuiApplication.clipboard().setText(auswahl[0].host)
            self.statusBar().showMessage(f"Adresse {auswahl[0].host} kopiert", 3000)

    def _kontextmenue(self, position) -> None:
        index = self.tabelle.indexAt(position)
        if not index.isValid():
            return
        if not self.tabelle.selectionModel().isRowSelected(index.row(), QModelIndex()):
            self.tabelle.selectRow(index.row())
        menue = QMenu(self)
        for aktion in (self.aktion_bearbeiten, self.aktion_einzeln, self.aktion_kopieren, None,
                       self.aktion_entfernen):
            menue.addSeparator() if aktion is None else menue.addAction(aktion)
        menue.exec(self.tabelle.viewport().mapToGlobal(position))

    def _suche_fokussieren(self) -> None:
        if self.suche.isEnabled():
            self.suche.setFocus()
            self.suche.selectAll()

    def importieren(self) -> None:
        vorschlag = os.path.join(nm.SKRIPT_ORDNER, "config.toml")
        start = vorschlag if os.path.isfile(vorschlag) else os.path.expanduser("~")
        pfad, _ = QFileDialog.getOpenFileName(self, "Konfiguration importieren", start,
                                              "Netzwerk-Monitor-Konfiguration (*.toml);;Alle Dateien (*)")
        if not pfad:
            return
        try:
            importiert = nm.konfiguration_laden(pfad)
        except nm.KonfigFehler as fehler:
            QMessageBox.warning(self, "Import nicht möglich", f"Die Datei konnte nicht importiert werden:\n\n{fehler}")
            return
        liste, uebersprungen = geraete_zusammenfuehren(self.monitor.konfig.geraete, importiert.geraete)
        anzahl = len(importiert.geraete) - len(uebersprungen)
        hinweis = (f"\n\nÜbersprungen, weil es den Namen schon gibt: {_namen([g.name for g in uebersprungen], 5)}"
                   if uebersprungen else "")
        if anzahl == 0:
            QMessageBox.information(self, "Keine neuen Geräte", f"Alle Geräte aus der Datei sind schon vorhanden.{hinweis}")
            return
        if self._geraete_uebernehmen(liste, f"{_geraete(anzahl)} importiert"):
            QMessageBox.information(self, "Import abgeschlossen", f"{_geraete(anzahl)} importiert.{hinweis}")

    def ordner_oeffnen(self) -> None:
        self.speicher.ordner.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.speicher.ordner)))

    def ueber_anzeigen(self) -> None:
        QMessageBox.about(
            self, f"Über {APP_NAME}",
            f"<h3>{APP_NAME} {APP_VERSION}</h3>"
            "<p>Überwacht die Geräte in deinem Netzwerk per Ping und Port-Prüfung "
            "und meldet Ausfälle.</p>"
            f"<p><a href='{REPO_URL}'>{REPO_URL}</a></p>"
            f"<p>Einstellungen: <code>{self.speicher.pfad}</code></p>",
        )

    # =========================================================================
    # Fensterzustand und Beenden
    # =========================================================================

    def _fensterzustand_laden(self) -> None:
        einstellungen = QSettings()
        geometrie = einstellungen.value("fenster/geometrie")
        if geometrie is not None:
            self.restoreGeometry(geometrie)
        kopf = einstellungen.value("fenster/tabellenkopf")
        if kopf is not None:
            self.tabelle.horizontalHeader().restoreState(kopf)

    def _fensterzustand_speichern(self) -> None:
        einstellungen = QSettings()
        einstellungen.setValue("fenster/geometrie", self.saveGeometry())
        einstellungen.setValue("fenster/tabellenkopf", self.tabelle.horizontalHeader().saveState())

    def closeEvent(self, event) -> None:
        if not self._geschlossen:
            self._geschlossen = True
            self._fensterzustand_speichern()
            self._timer.stop()
            self.monitor.stoppen()
            self._monitor_thread.join(timeout=1.0)
        super().closeEvent(event)
