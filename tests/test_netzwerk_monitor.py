"""Tests für den Netzwerk-Monitor.  Ausführen:  python3 -m unittest discover -s tests"""

import os
import sys
import tempfile
import threading
import time
import unittest
from datetime import datetime, timedelta
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import netzwerk_monitor as nm  # noqa: E402

BEISPIEL_CONFIG = os.path.join(nm.SKRIPT_ORDNER, "config.beispiel.toml")


def konfig_mit(*geraete, **einstellungen):
    daten = {"geraet": list(geraete) or [{"name": "Router", "host": "192.168.1.1"}]}
    if einstellungen:
        daten["allgemein"] = einstellungen
    return nm.konfiguration_auswerten(daten)


class KonfigurationTest(unittest.TestCase):
    def test_beispielkonfiguration_ist_gueltig(self):
        konfig = nm.konfiguration_laden(BEISPIEL_CONFIG)
        self.assertGreaterEqual(len(konfig.geraete), 1)
        self.assertEqual(konfig.fehlversuche_bis_alarm, 3)

    def test_standardwerte(self):
        konfig = konfig_mit()
        self.assertEqual(konfig.intervall_sekunden, 60)
        self.assertTrue(konfig.telegram_aktiv)
        self.assertEqual(konfig.geraete[0].ports, [])
        self.assertTrue(konfig.geraete[0].ping)

    def test_fehlende_datei(self):
        with self.assertRaisesRegex(nm.KonfigFehler, "config.beispiel.toml"):
            nm.konfiguration_laden("/gibt/es/nicht.toml")

    def test_syntaxfehler(self):
        with tempfile.NamedTemporaryFile("w", suffix=".toml", delete=False) as datei:
            datei.write("[allgemein\n")
        self.addCleanup(os.unlink, datei.name)
        with self.assertRaisesRegex(nm.KonfigFehler, "Syntaxfehler"):
            nm.konfiguration_laden(datei.name)

    def test_ungueltige_eintraege(self):
        faelle = {
            "unbekannte": {"geraet": [{"name": "A", "host": "1.2.3.4", "prots": [22]}]},
            "keine Geräte": {"allgemein": {}},
            "doppelten Klammern": {"geraet": {"name": "A", "host": "1.2.3.4"}},
            "doppelt vergeben": {"geraet": [{"name": "A", "host": "1.2.3.4"}, {"name": "a", "host": "1.2.3.5"}]},
            "'host'": {"geraet": [{"name": "A", "host": "-c 99 evil"}]},
            "'ports'": {"geraet": [{"name": "A", "host": "1.2.3.4", "ports": [70000]}]},
            "ping = false": {"geraet": [{"name": "A", "host": "1.2.3.4", "ping": False}]},
            "mindestens 5": {"geraet": [{"name": "A", "host": "h"}], "allgemein": {"intervall_sekunden": 1}},
            "ganze Zahl": {"geraet": [{"name": "A", "host": "h"}], "allgemein": {"fehlversuche_bis_alarm": 1.5}},
            "true oder false": {"geraet": [{"name": "A", "host": "h"}], "telegram": {"aktiv": "ja"}},
        }
        for erwartet, daten in faelle.items():
            with self.subTest(erwartet), self.assertRaisesRegex(nm.KonfigFehler, erwartet):
                nm.konfiguration_auswerten(daten)

    def test_gueltige_hosts(self):
        for host in ("192.168.1.1", "nas.fritz.box", "nas.local.", "fe80::1%eth0", "2001:db8::1",
                     "::1", "::ffff:192.168.1.1", "drucker", "my_host-1"):
            with self.subTest(host):
                self.assertEqual(konfig_mit({"name": "X", "host": host}).geraete[0].host, host)

    def test_ungueltige_hosts(self):
        for host in ("", "-c", "nas..local", "a" * 64 + ".de", "host -c 5", "192.168.1.1%eth0",
                     "fe80::1%-x", "a;b", "http://nas"):
            with self.subTest(host), self.assertRaisesRegex(nm.KonfigFehler, "'host'"):
                konfig_mit({"name": "X", "host": host})


class ZugangsdatenTest(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch.dict(os.environ, {}, clear=True)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_env_datei(self):
        with tempfile.NamedTemporaryFile("w", suffix=".env", delete=False, encoding="utf-8-sig") as datei:
            datei.write("# Kommentar\nTELEGRAM_TOKEN='123:abc' # Bot\nexport TELEGRAM_CHAT_ID = \"42\"\n"
                        "LEER=\nMIT_KOMMENTAR=12345  # mein Handy\nRAUTE=abc#def\n")
        self.addCleanup(os.unlink, datei.name)
        os.environ["LEER"] = "schon gesetzt"
        nm.env_datei_laden(datei.name)
        self.assertEqual(os.environ["TELEGRAM_TOKEN"], "123:abc")
        self.assertEqual(os.environ["TELEGRAM_CHAT_ID"], "42")
        self.assertEqual(os.environ["MIT_KOMMENTAR"], "12345")
        self.assertEqual(os.environ["RAUTE"], "abc#def")
        self.assertEqual(os.environ["LEER"], "schon gesetzt")  # Umgebung hat Vorrang

    def test_mehrere_chat_ids(self):
        os.environ.update(TELEGRAM_TOKEN="123456:" + "A" * 35, TELEGRAM_CHAT_ID="111, -1002, 111")
        token, chat_ids = nm.telegram_zugangsdaten()
        self.assertTrue(token.startswith("123456:"))
        self.assertEqual(chat_ids, [111, -1002])

    def test_platzhalter_token_wird_abgelehnt(self):
        os.environ["TELEGRAM_TOKEN"] = "123456:ABC-DEF-dein-token"
        with self.assertRaisesRegex(nm.KonfigFehler, "TELEGRAM_TOKEN"):
            nm.telegram_zugangsdaten()

    def test_ungueltige_chat_id(self):
        os.environ["TELEGRAM_CHAT_ID"] = "meine-id"
        with self.assertRaisesRegex(nm.KonfigFehler, "TELEGRAM_CHAT_ID"):
            nm.telegram_zugangsdaten()


class StatusLogikTest(unittest.TestCase):
    def setUp(self):
        self.geraet = nm.Geraet("NAS", "10.0.0.2")
        self.status = nm.GeraetStatus()
        self.t0 = datetime(2026, 1, 1, 12, 0)

    def pruefen(self, ok, minuten):
        return nm.status_aktualisieren(self.geraet, self.status, ok, "" if ok else "keine Antwort auf Ping",
                                       self.t0 + timedelta(minutes=minuten), schwelle=3)

    def test_alarm_erst_nach_schwelle_und_nur_einmal(self):
        self.assertIsNone(self.pruefen(False, 0))
        self.assertEqual(self.status.zustand, nm.GESTOERT)
        self.assertIsNone(self.pruefen(False, 1))
        meldung = self.pruefen(False, 2)
        self.assertTrue(meldung.ist_ausfall)
        self.assertIn("seit 12:00", meldung.text)
        self.assertEqual(self.status.zustand, nm.OFFLINE)
        self.assertIsNone(self.pruefen(False, 3))  # kein zweiter Alarm

    def test_wiederherstellung_mit_dauer(self):
        for minute in range(3):
            self.pruefen(False, minute)
        meldung = self.pruefen(True, 90)
        self.assertFalse(meldung.ist_ausfall)
        self.assertIn("1 Std. 30 Min.", meldung.text)
        self.assertEqual(self.status.zustand, nm.ONLINE)
        self.assertIsNone(self.status.ausfall_seit)

    def test_kurze_stoerung_ohne_meldung(self):
        self.pruefen(False, 0)
        self.pruefen(False, 1)
        self.assertIsNone(self.pruefen(True, 2))
        self.assertEqual(self.status.fehler_in_folge, 0)

    def test_dauer_text(self):
        self.assertEqual(nm.dauer_text(timedelta(seconds=42)), "42 Sek.")
        self.assertEqual(nm.dauer_text(timedelta(days=2, minutes=5)), "2 Tg. 5 Min.")


class NachrichtAufteilenTest(unittest.TestCase):
    def test_kurz(self):
        self.assertEqual(nm.nachricht_aufteilen("a\nb"), ["a\nb"])

    def test_lang(self):
        text = "\n".join(["x" * 30] * 10)
        teile = nm.nachricht_aufteilen(text, max_laenge=100)
        self.assertTrue(all(len(t) <= 100 for t in teile))
        self.assertEqual("\n".join(teile), text)

    def test_ueberlange_zeile(self):
        teile = nm.nachricht_aufteilen("y" * 250, max_laenge=100)
        self.assertEqual([len(t) for t in teile], [100, 100, 50])


class FakeTelegram:
    def __init__(self, chat_ids=(42,)):
        self.chat_ids = list(chat_ids)
        self.gesendet = []

    def senden(self, chat_id, text):
        self.gesendet.append((chat_id, text))
        return True

    def an_alle(self, text):
        for chat_id in self.chat_ids:
            self.senden(chat_id, text)
        return True


class MonitorUndBotTest(unittest.TestCase):
    def setUp(self):
        self.erreichbar = {"Router": True, "NAS": True}
        konfig = konfig_mit({"name": "Router", "host": "10.0.0.1"},
                            {"name": "NAS", "host": "10.0.0.2", "ports": [22]},
                            fehlversuche_bis_alarm=2)
        self.telegram = FakeTelegram()
        self.monitor = nm.Monitor(konfig, self.telegram, pruefer=self.fake_pruefer)
        self.addCleanup(self.monitor.schliessen)
        self.bot = nm.TelegramBot(self.telegram, self.monitor)

    def fake_pruefer(self, geraet, _ping_timeout, _port_timeout):
        ok = self.erreichbar[geraet.name]
        return ok, "" if ok else "Port 22 nicht erreichbar"

    def nachricht(self, text, chat_id=42):
        self.bot.verarbeiten({"update_id": 1, "message": {"chat": {"id": chat_id}, "text": text}})
        return self.telegram.gesendet[-1][1] if self.telegram.gesendet else None

    def test_ausfall_und_wiederherstellung_per_telegram(self):
        self.monitor.pruefrunde()
        self.erreichbar["NAS"] = False
        self.monitor.pruefrunde()
        self.assertEqual(self.telegram.gesendet, [])  # erst 1/2 Fehlversuche
        self.monitor.pruefrunde()
        self.assertIn("🚨 NAS (10.0.0.2) ist nicht erreichbar", self.telegram.gesendet[-1][1])
        self.erreichbar["NAS"] = True
        self.monitor.pruefrunde()
        self.assertIn("✅ NAS (10.0.0.2) ist wieder erreichbar", self.telegram.gesendet[-1][1])

    def test_mehrere_ausfaelle_in_einer_nachricht(self):
        self.erreichbar.update(Router=False, NAS=False)
        self.monitor.pruefrunde()
        self.monitor.pruefrunde()
        self.assertEqual(len(self.telegram.gesendet), 1)
        self.assertIn("Router", self.telegram.gesendet[0][1])
        self.assertIn("NAS", self.telegram.gesendet[0][1])

    def test_stumm_haelt_alarme_zurueck_und_reicht_sie_nach(self):
        self.assertIn("pausiert", self.nachricht("/stumm 30"))
        self.telegram.gesendet.clear()
        self.erreichbar["Router"] = False
        self.monitor.pruefrunde()
        self.monitor.pruefrunde()
        self.assertEqual(self.telegram.gesendet, [])
        self.assertEqual(self.monitor.status["Router"].zustand, nm.OFFLINE)
        self.assertIn("wieder eingeschaltet", self.nachricht("/laut"))
        nachtrag = self.telegram.gesendet[0][1]
        self.assertIn("verpasste Meldungen", nachtrag)
        self.assertIn("🚨 Router (10.0.0.1) ist nicht erreichbar", nachtrag)
        self.assertIn("Alarme waren nicht", self.nachricht("/laut"))  # Nachtrag nur einmal
        self.assertEqual(sum("verpasste" in t for _, t in self.telegram.gesendet), 1)

    def test_abgelaufene_stummschaltung_reicht_nach(self):
        self.monitor.stumm_schalten(datetime.now() + timedelta(minutes=5))
        self.erreichbar["NAS"] = False
        self.monitor.pruefrunde()
        self.monitor.pruefrunde()
        self.assertEqual(self.telegram.gesendet, [])
        self.monitor.stumm_bis = datetime.now() - timedelta(seconds=1)  # Zeit "vorspulen"
        self.assertFalse(self.monitor.ist_stumm())
        self.assertIsNone(self.monitor.stumm_bis)
        self.assertIn("🚨 NAS", self.telegram.gesendet[0][1])

    def test_neue_stummschaltung_nach_ablauf_bleibt_erhalten(self):
        self.monitor.stumm_bis = datetime.now() - timedelta(seconds=1)
        self.monitor.ist_stumm()
        self.nachricht("/stumm 10")
        self.assertTrue(self.monitor.ist_stumm())

    def test_status_befehl(self):
        self.assertIn("noch nicht geprüft", self.nachricht("/status"))
        self.erreichbar["NAS"] = False
        self.monitor.pruefrunde()
        antwort = self.nachricht("/status@MeinBot")
        self.assertIn("1 online · 1 gestört", antwort)
        self.assertIn("⚠️ NAS (10.0.0.2) – gestört (1/2)", antwort)

    def test_pruefen_zaehlt_nicht_als_fehlversuch(self):
        self.erreichbar["NAS"] = False
        for _ in range(3):
            antwort = self.nachricht("/pruefen")
        self.assertIn("1 von 2 erreichbar", antwort)
        self.assertIn("❌ NAS (10.0.0.2): Port 22 nicht erreichbar", antwort)
        self.assertEqual(self.monitor.status["NAS"].fehler_in_folge, 0)
        self.assertFalse(any("🚨" in t for _, t in self.telegram.gesendet))

    def test_fehler_bei_einem_geraet_stoppt_die_runde_nicht(self):
        def kaputt(geraet, *_):
            if geraet.name == "NAS":
                raise UnicodeError("label too long")
            return True, ""
        self.monitor.pruefer = kaputt
        self.monitor.pruefrunde()
        self.assertEqual(self.monitor.status["Router"].zustand, nm.ONLINE)
        self.assertIn("UnicodeError", self.monitor.status["NAS"].grund)

    def test_ping_befehl(self):
        self.assertIn("✅ Router (10.0.0.1) ist erreichbar", self.nachricht("/ping router"))
        self.assertIn("✅ NAS", self.nachricht("/ping 10.0.0.2"))
        self.assertIn("Kein Gerät", self.nachricht("/ping drucker"))
        self.assertIn("Bitte ein Gerät angeben", self.nachricht("/ping"))

    def test_ping_aendert_status_nicht(self):
        self.erreichbar["NAS"] = False
        self.assertIn("❌ NAS", self.nachricht("/ping nas"))
        self.assertEqual(self.monitor.status["NAS"].zustand, nm.UNBEKANNT)

    def test_sonstige_befehle(self):
        self.assertIn("/status", self.nachricht("/hilfe"))
        self.assertIn("Port 22", self.nachricht("/geraete"))
        self.assertIn("Unbekannter Befehl", self.nachricht("/neustart"))
        self.assertIn("nur Befehle", self.nachricht("hallo"))
        self.assertIn("Minuten", self.nachricht("/stumm abc"))
        self.assertIn("zwischen", self.nachricht("/stumm 0"))

    def test_fremde_chats_werden_ignoriert(self):
        self.assertIsNone(self.nachricht("/status", chat_id=999))

    def test_einrichtungsmodus_nennt_chat_id(self):
        self.telegram.chat_ids = []
        self.assertIn("TELEGRAM_CHAT_ID=777", self.nachricht("/start", chat_id=777))
        self.monitor.benachrichtigen("Test")  # ohne Chat-ID wird nichts verschickt
        self.assertEqual(len(self.telegram.gesendet), 1)


class PingTest(unittest.TestCase):
    def lauf(self, returncode, stdout=b""):
        return mock.Mock(returncode=returncode, stdout=stdout)

    def test_befehle_je_betriebssystem(self):
        faelle = {"Linux": ["-c", "1", "-W", "2"], "Darwin": ["-c", "1", "-t", "2"],
                  "Windows": ["-n", "1", "-w", "2000"]}
        for system, optionen in faelle.items():
            with self.subTest(system), mock.patch("platform.system", return_value=system), \
                    mock.patch("subprocess.run", return_value=self.lauf(0, b"TTL=64")) as run:
                self.assertTrue(nm.ping("10.0.0.1", 1.5))
                self.assertEqual(run.call_args.args[0], ["ping", *optionen, "10.0.0.1"])

    def test_windows_zielhost_nicht_erreichbar(self):
        antwort = b"Antwort von 10.0.0.9: Zielhost nicht erreichbar."
        with mock.patch("platform.system", return_value="Windows"), \
                mock.patch("subprocess.run", return_value=self.lauf(0, antwort)):
            self.assertFalse(nm.ping("10.0.0.1", 2))

    def test_nicht_aufloesbarer_name(self):
        import socket
        with mock.patch.object(nm, "ping", return_value=False) as ping, \
                mock.patch("socket.getaddrinfo", side_effect=socket.gaierror("unbekannt")):
            ok, grund = nm.geraet_pruefen(nm.Geraet("X", "gibt-es-nicht.invalid"), 1, 1)
            self.assertFalse(ok)
            self.assertIn("nicht auflösbar", grund)
            ping.assert_not_called()  # unbekannter Name: gar nicht erst pingen
            # IP-Adressen werden nicht aufgelöst – der Grund bleibt der Ping
            self.assertEqual(nm.geraet_pruefen(nm.Geraet("Y", "10.0.0.1"), 1, 1), (False, "keine Antwort auf Ping"))
        self.assertTrue(nm.name_aufloesbar("localhost"))
        self.assertTrue(nm.name_aufloesbar("fe80::1%eth0"))

    def test_haengende_namensaufloesung_hat_zeitlimit(self):
        with mock.patch("socket.getaddrinfo", side_effect=lambda *a: time.sleep(3)):
            beginn = time.monotonic()
            self.assertIsNone(nm.name_aufloesbar("langsam.example", timeout=0.2))
            self.assertLess(time.monotonic() - beginn, 1)

    def test_port_offen_ungueltiger_host(self):
        self.assertFalse(nm.port_offen("nas..local", 22, 0.1))

    def test_fehlercode(self):
        with mock.patch("platform.system", return_value="Linux"), \
                mock.patch("subprocess.run", return_value=self.lauf(1)):
            self.assertFalse(nm.ping("10.0.0.1", 2))


class LaufzeitAenderungTest(unittest.TestCase):
    """Funktionen, die die Desktop-App braucht: Geräte im laufenden Betrieb ändern,
    sofort prüfen lassen, sauber stoppen."""

    def setUp(self):
        self.erreichbar = {}
        self.aufrufe = []
        self.konfig = konfig_mit({"name": "A", "host": "10.0.0.1"}, {"name": "B", "host": "10.0.0.2"})
        self.monitor = nm.Monitor(self.konfig, pruefer=self.pruefer)
        self.addCleanup(self.monitor.schliessen)

    def pruefer(self, geraet, *_):
        self.aufrufe.append(geraet.name)
        return self.erreichbar.get(geraet.name, True), "" if self.erreichbar.get(geraet.name, True) else "kaputt"

    def test_leere_konfiguration_fuer_die_app(self):
        konfig = nm.konfiguration_auswerten({}, geraete_pflicht=False)
        self.assertEqual(konfig.geraete, [])
        monitor = nm.Monitor(konfig)
        self.addCleanup(monitor.schliessen)
        monitor.pruefrunde()  # darf ohne Geräte nicht abstürzen
        self.assertEqual(monitor.status_kopie(), [])

    def test_status_bleibt_fuer_unveraenderte_und_umbenannte_geraete(self):
        self.monitor.pruefrunde()
        neu = nm.konfiguration_auswerten({"geraet": [
            {"name": "A neu", "host": "10.0.0.1"},           # nur umbenannt
            {"name": "B", "host": "10.0.0.99"},              # Adresse geändert
            {"name": "C", "host": "10.0.0.3"},               # neu
        ]})
        self.monitor.konfiguration_aktualisieren(neu)
        status = {g.name: s.zustand for g, s in self.monitor.status_kopie()}
        self.assertEqual(status, {"A neu": nm.ONLINE, "B": nm.UNBEKANNT, "C": nm.UNBEKANNT})

    def test_status_kopie_ist_unabhaengig(self):
        self.monitor.pruefrunde()
        kopie = self.monitor.status_kopie()
        kopie[0][1].zustand = nm.OFFLINE
        self.assertEqual(self.monitor.status["A"].zustand, nm.ONLINE)

    def test_online_seit_und_letzte_pruefung(self):
        self.monitor.pruefrunde()
        status = self.monitor.status["A"]
        erster_start = status.online_seit
        self.assertIsNotNone(erster_start)
        self.assertEqual(status.letzte_pruefung, self.monitor.letzte_runde)
        self.erreichbar["A"] = False
        self.monitor.pruefrunde()  # nur gestört: "online seit" bleibt
        self.assertEqual(status.online_seit, erster_start)
        for _ in range(3):
            self.monitor.pruefrunde()
        self.assertEqual(status.zustand, nm.OFFLINE)
        self.assertIsNone(status.online_seit)

    def test_aenderung_waehrend_der_pruefung_wird_nicht_vermischt(self):
        neu = nm.konfiguration_auswerten({"geraet": [{"name": "A", "host": "10.0.0.50"},
                                                       {"name": "B", "host": "10.0.0.2"}]})
        def pruefer(geraet, *_):
            if geraet.name == "A":
                self.monitor.konfiguration_aktualisieren(neu)  # Nutzer ändert A, während geprüft wird
            return True, ""
        self.monitor.pruefer = pruefer
        self.monitor.pruefrunde()
        status = {g.name: s.zustand for g, s in self.monitor.status_kopie()}
        self.assertEqual(status["A"], nm.UNBEKANNT)  # Ergebnis gehörte zur alten Adresse
        self.assertEqual(status["B"], nm.ONLINE)

    def test_aufwecken_und_stoppen(self):
        with mock.patch.object(nm.Monitor, "MIN_ABSTAND_SEKUNDEN", 0):
            self.monitor.konfig = replace_intervall(self.konfig, 3600)
            thread = threading.Thread(target=self.monitor.laufen, daemon=True)
            thread.start()
            self.assertTrue(warten_bis(lambda: self.aufrufe.count("A") == 1))
            self.monitor.aufwecken()
            self.assertTrue(warten_bis(lambda: self.aufrufe.count("A") == 2), "aufwecken() hat nicht geprüft")
            self.monitor.stoppen()
            thread.join(timeout=2)
            self.assertFalse(thread.is_alive(), "stoppen() hat die Schleife nicht beendet")

    def test_manuelle_runde_zaehlt_nicht_als_fehlversuch(self):
        self.monitor.pruefrunde()
        self.erreichbar["A"] = False
        for _ in range(5):
            self.monitor.pruefrunde(manuell=True)
        status = self.monitor.status["A"]
        self.assertEqual((status.zustand, status.fehler_in_folge), (nm.GESTOERT, 0))
        self.assertIn("gestört: kaputt", self.monitor.statusbericht())  # ohne "(0/3)"
        for _ in range(3):  # reguläre Runden lösen den Alarm wie gewohnt aus
            self.monitor.pruefrunde()
        self.assertEqual(status.zustand, nm.OFFLINE)
        self.erreichbar["A"] = True
        self.monitor.pruefrunde(manuell=True)  # Wiederherstellung zählt auch manuell
        self.assertEqual(status.zustand, nm.ONLINE)

    def test_rundenzaehler_und_keine_extra_runde(self):
        with mock.patch.object(nm.Monitor, "MIN_ABSTAND_SEKUNDEN", 0.3):
            self.monitor.konfig = replace_intervall(self.konfig, 3600)
            thread = threading.Thread(target=self.monitor.laufen, daemon=True)
            thread.start()
            self.assertTrue(warten_bis(lambda: self.monitor.runden_beendet == 1))
            ziel = self.monitor.aufwecken()
            self.assertEqual(ziel, 2)
            time.sleep(0.1)  # Anfrage während der Mindestpause
            self.assertEqual(self.monitor.aufwecken(), 2)  # wird von derselben Runde erledigt
            self.assertTrue(warten_bis(lambda: self.monitor.runden_beendet >= 2))
            time.sleep(0.6)
            self.assertEqual(self.monitor.runden_beendet, 2, "keine zusätzliche Runde")
            self.monitor.stoppen()
            thread.join(timeout=2)

    def test_mindestabstand_zwischen_runden(self):
        with mock.patch.object(nm.Monitor, "MIN_ABSTAND_SEKUNDEN", 0.5):
            self.monitor.konfig = replace_intervall(self.konfig, 3600)
            thread = threading.Thread(target=self.monitor.laufen, daemon=True)
            thread.start()
            self.assertTrue(warten_bis(lambda: self.aufrufe.count("A") == 1))
            beginn = time.monotonic()
            for _ in range(5):
                self.monitor.aufwecken()
            self.assertTrue(warten_bis(lambda: self.aufrufe.count("A") == 2))
            self.assertGreaterEqual(time.monotonic() - beginn, 0.3)
            time.sleep(0.2)
            self.assertEqual(self.aufrufe.count("A"), 2, "mehrfaches Aufwecken darf nur eine Runde auslösen")
            self.monitor.stoppen()
            thread.join(timeout=2)


def replace_intervall(konfig, sekunden):
    from dataclasses import replace
    return replace(konfig, intervall_sekunden=sekunden)


def warten_bis(bedingung, sekunden=3.0):
    ende = time.monotonic() + sekunden
    while time.monotonic() < ende:
        if bedingung():
            return True
        time.sleep(0.01)
    return bedingung()


if __name__ == "__main__":
    unittest.main()
