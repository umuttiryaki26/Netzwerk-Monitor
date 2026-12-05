"""Tabellenmodell: stellt Geräte und ihren Live-Status für die Tabelle bereit."""

from __future__ import annotations

from datetime import datetime, timedelta

from PySide6.QtCore import QAbstractTableModel, QModelIndex, QPersistentModelIndex, Qt
from PySide6.QtGui import QFont

import netzwerk_monitor as nm

from .symbole import STATUS_RANG, STATUSTEXT, punkt_icon, statusfarbe

SPALTE_STATUS, SPALTE_NAME, SPALTE_ADRESSE, SPALTE_PRUEFUNG, SPALTE_SEIT, SPALTE_HINWEIS = range(6)
SPALTEN = ["Status", "Name", "Adresse", "Prüfung", "Seit", "Hinweis"]

SORTIER_ROLLE = Qt.ItemDataRole.UserRole + 1
NAME_ROLLE = Qt.ItemDataRole.UserRole + 2

Index = QModelIndex | QPersistentModelIndex


def pruefung_text(geraet: nm.Geraet) -> str:
    teile = ["Ping"] if geraet.ping else []
    if geraet.ports:
        art = "Port" if len(geraet.ports) == 1 else "Ports"
        teile.append(f"{art} {', '.join(map(str, geraet.ports))}")
    return " · ".join(teile)


def dauer_kurz(dauer: timedelta) -> str:
    """Höchstens zwei Einheiten: '3 Tg. 2 Std.', '1 Std. 12 Min.', '40 Sek.'"""
    return " ".join(nm.dauer_text(dauer).split(" ")[:4])


def _seit(status: nm.GeraetStatus) -> datetime | None:
    if status.zustand == nm.UNBEKANNT:
        return None
    return status.online_seit if status.zustand == nm.ONLINE else status.ausfall_seit


def seit_text(status: nm.GeraetStatus, jetzt: datetime) -> str:
    seit = _seit(status)
    return dauer_kurz(jetzt - seit) if seit else "–"


class GeraeteModell(QAbstractTableModel):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._zeilen: list[tuple[nm.Geraet, nm.GeraetStatus]] = []
        self._schwelle = 3
        self._jetzt = datetime.now()
        self._icons = {zustand: punkt_icon(statusfarbe(zustand)) for zustand in STATUSTEXT}
        self._fett = QFont()
        self._fett.setBold(True)

    # --- Daten setzen -------------------------------------------------------

    def aktualisieren(self, zeilen: list[tuple[nm.Geraet, nm.GeraetStatus]], schwelle: int) -> None:
        """Übernimmt einen neuen Schnappschuss. Bleibt die Geräteliste gleich, wird
        nur neu gezeichnet – Auswahl und Scrollposition bleiben erhalten."""
        self._jetzt = datetime.now()
        self._schwelle = schwelle
        if [g for g, _ in zeilen] == [g for g, _ in self._zeilen]:
            self._zeilen = zeilen
            if zeilen:
                self.dataChanged.emit(self.index(0, 0), self.index(len(zeilen) - 1, len(SPALTEN) - 1))
        else:
            self.beginResetModel()
            self._zeilen = zeilen
            self.endResetModel()

    def geraet(self, zeile: int) -> nm.Geraet:
        return self._zeilen[zeile][0]

    def status(self, zeile: int) -> nm.GeraetStatus:
        return self._zeilen[zeile][1]

    # --- Qt-Schnittstelle ---------------------------------------------------

    def rowCount(self, parent: Index = QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self._zeilen)

    def columnCount(self, parent: Index = QModelIndex()) -> int:
        return 0 if parent.isValid() else len(SPALTEN)

    def headerData(self, abschnitt: int, ausrichtung: Qt.Orientation, rolle: int = Qt.ItemDataRole.DisplayRole):
        if ausrichtung == Qt.Orientation.Horizontal and rolle == Qt.ItemDataRole.DisplayRole:
            return SPALTEN[abschnitt]
        return None

    def data(self, index: Index, rolle: int = Qt.ItemDataRole.DisplayRole):
        if not index.isValid():
            return None
        geraet, status = self._zeilen[index.row()]
        spalte = index.column()

        if rolle == Qt.ItemDataRole.DisplayRole:
            return self._anzeige(geraet, status, spalte)
        if rolle == Qt.ItemDataRole.DecorationRole and spalte == SPALTE_STATUS:
            return self._icons[status.zustand]
        if rolle == Qt.ItemDataRole.FontRole and spalte == SPALTE_NAME and status.zustand == nm.OFFLINE:
            return self._fett
        if rolle == Qt.ItemDataRole.ToolTipRole:
            return self._tooltip(geraet, status)
        if rolle == SORTIER_ROLLE:
            return self._sortierwert(geraet, status, spalte)
        if rolle == NAME_ROLLE:
            return geraet.name
        return None

    def _anzeige(self, geraet: nm.Geraet, status: nm.GeraetStatus, spalte: int) -> str:
        if spalte == SPALTE_STATUS:
            if status.zustand == nm.GESTOERT and status.fehler_in_folge:
                return f"{STATUSTEXT[nm.GESTOERT]} ({status.fehler_in_folge}/{self._schwelle})"
            return STATUSTEXT[status.zustand]
        if spalte == SPALTE_NAME:
            return geraet.name
        if spalte == SPALTE_ADRESSE:
            return geraet.host
        if spalte == SPALTE_PRUEFUNG:
            return pruefung_text(geraet)
        if spalte == SPALTE_SEIT:
            return seit_text(status, self._jetzt)
        return status.grund

    def _tooltip(self, geraet: nm.Geraet, status: nm.GeraetStatus) -> str:
        zeilen = [f"<b>{_html(geraet.name)}</b> – {_html(geraet.host)}", f"Prüfung: {pruefung_text(geraet)}"]
        seit = _seit(status)
        if seit:
            art = "Erreichbar" if status.zustand == nm.ONLINE else "Probleme"
            zeilen.append(f"{art} seit: {seit:%d.%m.%Y %H:%M} ({nm.dauer_text(self._jetzt - seit)})")
        if status.letzte_pruefung:
            zeilen.append(f"Zuletzt geprüft: {status.letzte_pruefung:%H:%M:%S}")
        if status.grund:
            zeilen.append(f"Problem: {_html(status.grund)}")
        return "<br>".join(zeilen)

    def _sortierwert(self, geraet: nm.Geraet, status: nm.GeraetStatus, spalte: int):
        if spalte == SPALTE_STATUS:
            return (STATUS_RANG[status.zustand], geraet.name.casefold())
        if spalte == SPALTE_ADRESSE:
            return _adresse_sortierbar(geraet.host)
        if spalte == SPALTE_SEIT:
            seit = _seit(status)
            return seit.timestamp() if seit else float("inf")
        return self._anzeige(geraet, status, spalte).casefold()


def _html(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _adresse_sortierbar(host: str) -> tuple:
    """Sortiert IPv4-Adressen numerisch (192.168.1.2 vor 192.168.1.10)."""
    teile = host.split(".")
    if len(teile) == 4 and all(t.isdigit() for t in teile):
        return (0, tuple(int(t) for t in teile), "")
    return (1, (), host.casefold())
