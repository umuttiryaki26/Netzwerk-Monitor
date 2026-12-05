"""Dialog zum Hinzufügen und Bearbeiten eines Geräts."""

from __future__ import annotations

import re

from PySide6.QtCore import Qt
from PySide6.QtGui import QAction
from PySide6.QtWidgets import (
    QCheckBox, QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout, QLabel, QLineEdit,
    QMenu, QPushButton, QVBoxLayout, QWidget,
)

import netzwerk_monitor as nm

from .hintergrund import im_hintergrund
from .symbole import STATUSFARBEN, dezent

HAEUFIGE_PORTS = [
    ("SSH", 22), ("DNS", 53), ("HTTP (Weboberfläche)", 80), ("HTTPS (Weboberfläche)", 443),
    ("SMB (Windows-Freigabe)", 445), ("IPP (Drucker)", 631), ("Remote Desktop", 3389),
    ("Drucker (RAW)", 9100),
]


class EingabeFehler(Exception):
    def __init__(self, text: str, feld: QWidget):
        super().__init__(text)
        self.feld = feld


def ports_auswerten(text: str) -> list[int]:
    """'22, 443 8080' → [22, 443, 8080]. Wirft ValueError bei ungültigen Angaben."""
    ports: list[int] = []
    for teil in re.split(r"[,;\s]+", text.strip()):
        if not teil:
            continue
        if not re.fullmatch(r"[0-9]{1,5}", teil) or not 1 <= int(teil) <= 65535:
            raise ValueError(f"„{teil}“ ist keine gültige Portnummer (1–65535).")
        ports.append(int(teil))
    return list(dict.fromkeys(ports))


class GeraetDialog(QDialog):
    def __init__(self, parent: QWidget | None, vergebene_namen: set[str],
                 geraet: nm.Geraet | None = None, ping_timeout: float = 2, port_timeout: float = 2):
        super().__init__(parent)
        self.setWindowTitle("Gerät bearbeiten" if geraet else "Gerät hinzufügen")
        self.setMinimumWidth(460)
        self._vergebene_namen = {n.casefold() for n in vergebene_namen}
        self._timeouts = (ping_timeout, port_timeout)
        self._test_nummer = 0
        self.ergebnis: nm.Geraet | None = None

        self.name = QLineEdit(placeholderText="z. B. NAS im Keller")
        self.host = QLineEdit(placeholderText="z. B. 192.168.178.20 oder nas.local")
        self.ping = QCheckBox("Mit Ping prüfen")
        self.ping.setChecked(True)
        self.ports = QLineEdit(placeholderText="optional, z. B. 22, 443")

        port_knopf = QPushButton("Häufige Ports")
        port_knopf.setAutoDefault(False)
        port_menue = QMenu(port_knopf)
        for beschreibung, port in HAEUFIGE_PORTS:
            aktion = QAction(f"{port} – {beschreibung}", port_menue)
            aktion.triggered.connect(lambda _=False, p=port: self._port_hinzufuegen(p))
            port_menue.addAction(aktion)
        port_knopf.setMenu(port_menue)
        port_zeile = QHBoxLayout()
        port_zeile.addWidget(self.ports, 1)
        port_zeile.addWidget(port_knopf)

        hinweis = QLabel(
            "Ports, die zusätzlich erreichbar sein müssen. Für Geräte, die keine Pings "
            "beantworten (z. B. Windows-PCs), Ping ausschalten und einen Port angeben."
        )
        hinweis.setWordWrap(True)
        dezent(hinweis)

        formular = QFormLayout()
        formular.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        formular.addRow("Name:", self.name)
        formular.addRow("Adresse:", self.host)
        formular.addRow("", self.ping)
        formular.addRow("Ports:", port_zeile)
        formular.addRow("", hinweis)

        self.fehler = QLabel()
        self.fehler.setWordWrap(True)
        self.fehler.setStyleSheet(f"color: {STATUSFARBEN[nm.OFFLINE]};")
        self.fehler.hide()

        self.test_knopf = QPushButton("Verbindung testen")
        self.test_knopf.setAutoDefault(False)
        self.test_knopf.clicked.connect(self._testen)
        self.test_ergebnis = QLabel()
        self.test_ergebnis.setWordWrap(True)
        test_zeile = QHBoxLayout()
        test_zeile.addWidget(self.test_knopf)
        test_zeile.addWidget(self.test_ergebnis, 1)

        knoepfe = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        knoepfe.button(QDialogButtonBox.StandardButton.Save).setText("Speichern")
        knoepfe.button(QDialogButtonBox.StandardButton.Cancel).setText("Abbrechen")
        knoepfe.accepted.connect(self.accept)
        knoepfe.rejected.connect(self.reject)
        self._speichern_knopf = knoepfe.button(QDialogButtonBox.StandardButton.Save)

        layout = QVBoxLayout(self)
        layout.addLayout(formular)
        layout.addWidget(self.fehler)
        layout.addSpacing(4)
        layout.addLayout(test_zeile)
        layout.addSpacing(8)
        layout.addWidget(knoepfe)

        if geraet:
            self.name.setText(geraet.name)
            self.host.setText(geraet.host)
            self.ping.setChecked(geraet.ping)
            self.ports.setText(", ".join(map(str, geraet.ports)))

        for feld in (self.name, self.host, self.ports):
            feld.textChanged.connect(self._eingabe_geaendert)
        self.ping.toggled.connect(self._eingabe_geaendert)
        self._eingabe_geaendert()
        (self.host if geraet else self.name).setFocus()

    # --- Eingaben -----------------------------------------------------------

    def _port_hinzufuegen(self, port: int) -> None:
        try:
            vorhanden = ports_auswerten(self.ports.text())
        except ValueError:
            vorhanden = []
        if port not in vorhanden:
            self.ports.setText(", ".join(map(str, vorhanden + [port])))

    def _eingabe_geaendert(self) -> None:
        self.fehler.hide()
        self.test_ergebnis.clear()
        self._test_nummer += 1  # ein laufender Test passt nicht mehr zu den Eingaben
        vollstaendig = bool(self.name.text().strip() and self.host.text().strip())
        self._speichern_knopf.setEnabled(vollstaendig)
        self.test_knopf.setEnabled(bool(self.host.text().strip()))

    def _geraet_aus_eingaben(self, name_pruefen: bool = True) -> nm.Geraet:
        name = self.name.text().strip()
        host = self.host.text().strip()
        if name_pruefen and not name:
            raise EingabeFehler("Bitte einen Namen eingeben.", self.name)
        if name_pruefen and name.casefold() in self._vergebene_namen:
            raise EingabeFehler(f"Es gibt schon ein Gerät mit dem Namen „{name}“.", self.name)
        if not nm.host_gueltig(host):
            raise EingabeFehler("Bitte eine gültige IP-Adresse oder einen Hostnamen eingeben "
                                "(z. B. 192.168.178.20 oder nas.local).", self.host)
        try:
            ports = ports_auswerten(self.ports.text())
        except ValueError as fehler:
            raise EingabeFehler(str(fehler), self.ports) from None
        if not self.ping.isChecked() and not ports:
            raise EingabeFehler("Ohne Ping muss mindestens ein Port angegeben werden.", self.ports)
        return nm.Geraet(name=name or host, host=host, ports=ports, ping=self.ping.isChecked())

    def _fehler_zeigen(self, fehler: EingabeFehler) -> None:
        self.fehler.setText(str(fehler))
        self.fehler.show()
        fehler.feld.setFocus()

    # --- Verbindung testen --------------------------------------------------

    def _testen(self) -> None:
        try:
            geraet = self._geraet_aus_eingaben(name_pruefen=False)
        except EingabeFehler as fehler:
            self._fehler_zeigen(fehler)
            return
        self._test_nummer += 1
        nummer, timeouts = self._test_nummer, self._timeouts
        self.test_knopf.setEnabled(False)
        self.test_ergebnis.setStyleSheet("")
        self.test_ergebnis.setText("Prüfe …")
        im_hintergrund(lambda: nm.geraet_pruefen(geraet, *timeouts),
                       lambda ergebnis: self._test_fertig(nummer, ergebnis), self)

    def _test_fertig(self, nummer: int, ergebnis) -> None:
        self.test_knopf.setEnabled(bool(self.host.text().strip()))
        if nummer != self._test_nummer:
            return  # Eingaben wurden inzwischen geändert
        if isinstance(ergebnis, Exception):
            ok, grund = False, f"Test fehlgeschlagen: {ergebnis}"
        else:
            ok, grund = ergebnis
        farbe = STATUSFARBEN[nm.ONLINE if ok else nm.OFFLINE]
        self.test_ergebnis.setStyleSheet(f"color: {farbe};")
        self.test_ergebnis.setText("✓ Erreichbar" if ok else f"✗ Nicht erreichbar: {grund}")

    # --- Abschluss ----------------------------------------------------------

    def accept(self) -> None:
        try:
            self.ergebnis = self._geraet_aus_eingaben()
        except EingabeFehler as fehler:
            self._fehler_zeigen(fehler)
            return
        super().accept()

    def keyPressEvent(self, event) -> None:  # Enter im Portfeld soll speichern, nicht das Menü öffnen
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and self._speichern_knopf.isEnabled():
            self.accept()
            return
        super().keyPressEvent(event)
