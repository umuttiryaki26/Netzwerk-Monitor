"""Tests für die Desktop-App. Laufen ohne Bildschirm (Qt "offscreen").
Werden übersprungen, wenn PySide6 nicht installiert ist."""

import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import netzwerk_monitor as nm  # noqa: E402

try:
    from PySide6.QtCore import QCoreApplication, QSettings, Qt
    from PySide6.QtWidgets import QApplication
except ImportError:  # pragma: no cover
    QApplication = None

if QApplication is not None:
    from monitor_app.einstellungen import EinstellungsSpeicher, geraete_zusammenfuehren, leere_konfiguration
    from monitor_app.geraet_dialog import GeraetDialog, ports_auswerten
    from monitor_app.hauptfenster import Hauptfenster, _namen
    from monitor_app.modell import SPALTE_STATUS, dauer_kurz

APP = None


def setUpModule():
    global APP
    if QApplication is None:
        raise unittest.SkipTest("PySide6 ist nicht installiert")
    QCoreApplication.setOrganizationName("Netzwerk-Monitor-Test")
    QCoreApplication.setApplicationName("Netzwerk-Monitor-Test")
    QSettings.setDefaultFormat(QSettings.Format.IniFormat)
    QSettings.setPath(QSettings.Format.IniFormat, QSettings.Scope.UserScope, tempfile.mkdtemp())
    APP = QApplication.instance() or QApplication([])


def warten_bis(bedingung, sekunden=5.0):
    ende = time.monotonic() + sekunden
    while time.monotonic() < ende:
        QApplication.processEvents()
        if bedingung():
            return True
        time.sleep(0.02)
    return bedingung()


def geraet(name, host="10.0.0.1", ports=(), ping=True):
    return nm.Geraet(name=name, host=host, ports=list(ports), ping=ping)


class EinstellungenTest(unittest.TestCase):
    def setUp(self):
        self.ordner = Path(tempfile.mkdtemp())
        self.speicher = EinstellungsSpeicher(self.ordner)

    def test_ohne_datei_leer(self):
        self.assertEqual(self.speicher.laden().geraete, [])

    def test_speichern_und_laden(self):
        konfig = nm.konfiguration_auswerten({"geraet": [
            {"name": "NAS", "host": "192.168.1.2", "ports": [22]},
            {"name": "PC", "host": "pc.local", "ping": False, "ports": [3389]},
        ], "allgemein": {"intervall_sekunden": 30}})
        self.speicher.speichern(konfig)
        geladen = self.speicher.laden()
        self.assertEqual(geladen.geraete, konfig.geraete)
        self.assertEqual(geladen.intervall_sekunden, 30)
        self.assertEqual(json.loads(self.speicher.pfad.read_text("utf-8"))["version"], 1)
        self.assertEqual([p.name for p in self.ordner.iterdir()], ["einstellungen.json"])  # keine Reste

    def test_beschaedigte_datei(self):
        self.speicher.pfad.write_text("{kaputt", encoding="utf-8")
        with self.assertRaisesRegex(nm.KonfigFehler, "beschädigt"):
            self.speicher.laden()
        sicherung = self.speicher.beschaedigte_datei_sichern()
        self.assertTrue(sicherung.exists())
        self.assertEqual(self.speicher.laden().geraete, [])

    def test_ungueltige_werte_werden_nicht_gespeichert(self):
        konfig = leere_konfiguration()
        konfig.geraete.append(geraet("X", host="-c 5"))
        with self.assertRaises(nm.KonfigFehler):
            self.speicher.speichern(konfig)
        self.assertFalse(self.speicher.pfad.exists())

    def test_zusammenfuehren(self):
        liste, uebersprungen = geraete_zusammenfuehren([geraet("NAS")], [geraet("nas"), geraet("PC")])
        self.assertEqual([g.name for g in liste], ["NAS", "PC"])
        self.assertEqual([g.name for g in uebersprungen], ["nas"])


class HilfsfunktionenTest(unittest.TestCase):
    def test_ports(self):
        self.assertEqual(ports_auswerten("22, 443 22;8080"), [22, 443, 8080])
        self.assertEqual(ports_auswerten("  "), [])
        for falsch in ("abc", "0", "70000", "-1", "22²", "①"):
            with self.subTest(falsch), self.assertRaises(ValueError):
                ports_auswerten(falsch)

    def test_namen(self):
        self.assertEqual(_namen(["A"]), "A")
        self.assertEqual(_namen(["A", "B", "C"]), "A, B und C")
        self.assertEqual(_namen(["A", "B", "C", "D", "E"]), "A, B, C und 2 weitere")

    def test_dauer_kurz(self):
        from datetime import timedelta
        self.assertEqual(dauer_kurz(timedelta(days=3, hours=2, minutes=5)), "3 Tg. 2 Std.")
        self.assertEqual(dauer_kurz(timedelta(seconds=40)), "40 Sek.")


class GeraetDialogTest(unittest.TestCase):
    def dialog(self, **kwargs):
        dlg = GeraetDialog(None, {"Router"}, **kwargs)
        self.addCleanup(dlg.deleteLater)
        return dlg

    def test_neues_geraet(self):
        dlg = self.dialog()
        self.assertFalse(dlg._speichern_knopf.isEnabled())
        dlg.name.setText("  NAS ")
        dlg.host.setText("192.168.1.20")
        dlg.ports.setText("22, 445")
        dlg.accept()
        self.assertEqual(dlg.ergebnis, geraet("NAS", "192.168.1.20", [22, 445]))

    def test_fehler_werden_angezeigt(self):
        faelle = [("router", "10.0.0.1", "", True, "schon ein Gerät"),
                  ("NAS", "nas..local", "", True, "gültige IP-Adresse"),
                  ("NAS", "10.0.0.1", "99999", True, "Portnummer"),
                  ("NAS", "10.0.0.1", "", False, "Ohne Ping")]
        for name, host, ports, ping, erwartet in faelle:
            with self.subTest(erwartet):
                dlg = self.dialog()
                dlg.name.setText(name)
                dlg.host.setText(host)
                dlg.ports.setText(ports)
                dlg.ping.setChecked(ping)
                dlg.accept()
                self.assertIsNone(dlg.ergebnis)
                self.assertIn(erwartet, dlg.fehler.text())

    def test_bearbeiten_vorbelegt(self):
        dlg = self.dialog(geraet=geraet("PC", "pc.local", [3389], ping=False))
        self.assertEqual((dlg.name.text(), dlg.host.text(), dlg.ports.text(), dlg.ping.isChecked()),
                         ("PC", "pc.local", "3389", False))

    def test_haeufige_ports_ergaenzen(self):
        dlg = self.dialog()
        dlg.ports.setText("22")
        dlg._port_hinzufuegen(443)
        dlg._port_hinzufuegen(22)
        self.assertEqual(dlg.ports.text(), "22, 443")

    def test_verbindung_testen(self):
        dlg = self.dialog()
        dlg.host.setText("10.0.0.1")
        with mock.patch.object(nm, "geraet_pruefen", return_value=(False, "keine Antwort auf Ping")):
            dlg._testen()
            self.assertTrue(warten_bis(lambda: "Nicht erreichbar" in dlg.test_ergebnis.text()))


class HauptfensterTest(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch.object(nm.Monitor, "MIN_ABSTAND_SEKUNDEN", 0)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.erreichbar = {}
        self.speicher = EinstellungsSpeicher(Path(tempfile.mkdtemp()))
        self.fenster = Hauptfenster(self.speicher, nm.konfiguration_auswerten(
            {"allgemein": {"fehlversuche_bis_alarm": 1}}, geraete_pflicht=False), pruefer=self.pruefer)
        self.addCleanup(self.fenster.close)

    def pruefer(self, g, *_):
        ok = self.erreichbar.get(g.name, True)
        return ok, "" if ok else "keine Antwort auf Ping"

    def zustaende(self):
        return {g.name: s.zustand for g, s in self.fenster.monitor.status_kopie()}

    def test_leerer_start(self):
        self.assertIs(self.fenster.stapel.currentWidget(), self.fenster.leer)
        self.assertFalse(self.fenster.banner.isVisibleTo(self.fenster))
        self.assertFalse(self.fenster.aktion_pruefen.isEnabled())

    def test_geraete_verwalten_und_status(self):
        f = self.fenster
        self.assertTrue(f._geraete_uebernehmen([geraet("NAS", "10.0.0.2"), geraet("Drucker", "10.0.0.3")], "ok"))
        self.assertIs(f.stapel.currentWidget(), f.tabelle)
        self.assertTrue(warten_bis(lambda: set(self.zustaende().values()) == {nm.ONLINE}))
        f.aktualisieren()
        self.assertEqual(f.banner.titel.text(), "Alles in Ordnung")
        self.assertEqual(f.modell.rowCount(), 2)

        # Gespeichert?
        self.assertEqual([g.name for g in self.speicher.laden().geraete], ["NAS", "Drucker"])

        # "Jetzt prüfen" zeigt die Störung sofort, löst aber keinen Alarm aus
        self.erreichbar["Drucker"] = False
        f.jetzt_pruefen()
        self.assertEqual(f.status_links.text(), "Prüfe alle Geräte …")
        self.assertTrue(warten_bis(lambda: self.zustaende()["Drucker"] == nm.GESTOERT))
        self.assertTrue(warten_bis(lambda: (f.aktualisieren(), f.status_links.text())[1].startswith("Letzte Prüfung")))
        self.assertEqual(f.banner.titel.text(), "Störung wird beobachtet")
        self.assertEqual(f.proxy.index(1, SPALTE_STATUS).data(), "Gestört")  # ohne (0/1)

        # Erst eine reguläre Runde löst den Alarm aus → Banner und Sortierung nach Status
        f.monitor.pruefrunde()
        self.assertEqual(self.zustaende()["Drucker"], nm.OFFLINE)
        f.aktualisieren()
        self.assertEqual(f.banner.titel.text(), "Drucker ist nicht erreichbar")
        self.assertIn("Keine Antwort auf Ping", f.banner.text.text())
        f.tabelle.sortByColumn(SPALTE_STATUS, Qt.SortOrder.AscendingOrder)
        self.assertEqual(f.proxy.index(0, 1).data(), "Drucker")

        # Suche
        f.suche.setText("nas")
        self.assertEqual(f.proxy.rowCount(), 1)
        f.suche.clear()

        # Entfernen: erst abbrechen, dann bestätigen
        f._auswaehlen("Drucker")
        self.assertEqual([g.name for g in f.ausgewaehlte_geraete()], ["Drucker"])
        with mock.patch.object(f, "_bestaetigen", return_value=False):
            f.geraete_entfernen()
        self.assertEqual(len(f.monitor.konfig.geraete), 2)
        with mock.patch.object(f, "_bestaetigen", return_value=True):
            f.geraete_entfernen()
        self.assertEqual(list(self.zustaende()), ["NAS"])
        self.assertEqual([g.name for g in self.speicher.laden().geraete], ["NAS"])
        self.assertEqual(self.zustaende()["NAS"], nm.ONLINE)  # Status bleibt beim Entfernen anderer erhalten

    def test_bearbeiten_behaelt_auswahl(self):
        f = self.fenster
        f._geraete_uebernehmen([geraet("A", "10.0.0.1"), geraet("B", "10.0.0.2")], "ok")
        f._auswaehlen("B")
        with mock.patch("monitor_app.hauptfenster.GeraetDialog") as dialog_klasse:
            dialog = dialog_klasse.return_value
            dialog.exec.return_value = 1
            dialog.ergebnis = geraet("B neu", "10.0.0.2")
            f.geraet_bearbeiten()
        self.assertEqual([g.name for g in f.monitor.konfig.geraete], ["A", "B neu"])
        self.assertEqual([g.name for g in f.ausgewaehlte_geraete()], ["B neu"])

    def test_speicherfehler_aendert_nichts(self):
        f = self.fenster
        with mock.patch.object(self.speicher, "speichern", side_effect=OSError("Datenträger voll")), \
                mock.patch("monitor_app.hauptfenster.QMessageBox.critical") as fehlermeldung:
            self.assertFalse(f._geraete_uebernehmen([geraet("A")], "ok"))
        fehlermeldung.assert_called_once()
        self.assertEqual(f.monitor.konfig.geraete, [])

    def test_importieren(self):
        f = self.fenster
        f._geraete_uebernehmen([geraet("Router", "10.0.0.1")], "ok")
        toml = Path(tempfile.mkdtemp()) / "config.toml"
        toml.write_text('[[geraet]]\nname = "router"\nhost = "10.0.0.9"\n\n'
                        '[[geraet]]\nname = "NAS"\nhost = "10.0.0.2"\nports = [22]\n', encoding="utf-8")
        with mock.patch("monitor_app.hauptfenster.QFileDialog.getOpenFileName", return_value=(str(toml), "")), \
                mock.patch("monitor_app.hauptfenster.QMessageBox.information") as info:
            f.importieren()
        self.assertEqual([g.name for g in f.monitor.konfig.geraete], ["Router", "NAS"])
        self.assertIn("übersprungen", info.call_args.args[2].lower())

    def test_monitor_stoppt_beim_schliessen(self):
        self.fenster.close()
        self.fenster._monitor_thread.join(timeout=2)
        self.assertFalse(self.fenster._monitor_thread.is_alive())


if __name__ == "__main__":
    unittest.main()
