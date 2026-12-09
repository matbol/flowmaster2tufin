import csv
import subprocess
import sys
import unittest
from collections import Counter
from ipaddress import IPv4Address, IPv4Network
from itertools import product
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from standardchanges import lade_freigaben, teile_verbindungen
from test_csv_export import KOPF, SKRIPT, lies_tabelle


def verbindungen(datei):
    ergebnis = Counter()
    for quellen, ziele, dienste, aktion, kommentar in lies_tabelle(datei, "\t", "utf-8"):
        ergebnis.update(product(quellen.split(";"), ziele.split(";"), dienste.split(";")))
    return ergebnis


class StandardchangeTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.ordner = Path(tmp.name)
        self.ziel = self.ordner / "export.tsv"
        self.tabelle = self.ordner / "freigaben.csv"
        self.tabelle.write_text(
            "Quelle;Ziel;Dienst\n"
            "192.0.2.0/24;198.18.0.0/16;TCP 2404\n"
            "192.0.2.0/24;198.18.0.0/16;PING\n"
            "192.0.3.0/24;198.18.0.0/16;TCP 2404\n"
            "192.0.3.0/24;198.18.0.0/16;PING\n"
            "198.18.0.0/16;203.0.113.81/32;UDP 123\n"
        )

    def export(self, *args, antwort=""):
        return subprocess.run(
            [sys.executable, str(SKRIPT), *args, "--standardchanges", str(self.tabelle), "-o", str(self.ziel)],
            cwd=self.ordner, input=antwort, text=True, capture_output=True, timeout=15,
        )

    def test_gerichtete_freigaben_kehren_sich_nicht_um(self):
        freigaben = lade_freigaben(self.tabelle)
        for quelle, ziel in [("198.18.0.5", "192.0.2.1"), ("192.0.2.1", "198.19.0.1")]:
            with self.subTest(quelle=quelle, ziel=ziel):
                teile = list(teile_verbindungen([IPv4Address(quelle)], [IPv4Address(ziel)], ["TCP 2404"], freigaben))
                self.assertEqual([art for art, *_ in teile], ["nonstandard"])

    def test_nur_eine_von_sechs_verbindungen_ist_eine_ausnahme(self):
        quellen = list(map(IPv4Address, ["192.0.2.1", "192.0.2.2"]))
        ziele = list(map(IPv4Address, ["198.18.0.1", "198.18.0.2", "198.18.0.3"]))
        freigaben = [(IPv4Network("192.0.2.1/32"), IPv4Network("198.18.0.0/24"), "tcp 2404"),
                     (IPv4Network("192.0.2.0/24"), IPv4Network("198.18.0.2/31"), "tcp 2404")]
        teile = {"standard": Counter(), "nonstandard": Counter()}
        for art, src, dst, dienste in teile_verbindungen(quellen, ziele, ["TCP 2404"], freigaben):
            teile[art].update(product(src, dst, dienste))
        alle = Counter(product(quellen, ziele, ["TCP 2404"]))
        ausnahme = Counter([(quellen[1], ziele[0], "TCP 2404")])
        self.assertEqual(teile["nonstandard"], ausnahme)
        self.assertEqual(teile["standard"], alle - ausnahme)

    def test_manuell_dienst_und_ntp_ziel_getrennt(self):
        antwort = "\n192.0.2.5\n198.18.5.1\nTCP 2404;PING;TCP 443\n23\n\n203.0.113.81,203.0.113.85\n"
        result = self.export("--interaktiv", antwort=antwort)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Warnung", result.stderr)
        (lauf,) = (self.ordner / "archiv").iterdir()
        self.assertEqual(verbindungen(self.ziel), Counter([
            ("192.0.2.5", "198.18.5.1", "TCP 2404"), ("192.0.2.5", "198.18.5.1", "echo-request"),
            ("198.18.5.1", "203.0.113.81", "UDP 123"),
        ]))
        ausnahme = lauf / "tufin_nonstandard.tsv"
        self.assertEqual(verbindungen(ausnahme), Counter([
            ("192.0.2.5", "198.18.5.1", "TCP 443"), ("198.18.5.1", "203.0.113.85", "UDP 123"),
        ]))
        for pfad in (self.ziel, ausnahme):
            regeln = lies_tabelle(pfad, "\t", "utf-8")
            self.assertEqual([r[-1] for r in regeln], ["TCG: 23", ""])
        with ZipFile(lauf / "archiv.zip") as paket:
            self.assertEqual(paket.read(ausnahme.name), ausnahme.read_bytes())
            self.assertEqual(paket.read("tufin_import.tsv"), self.ziel.read_bytes())

    def test_csv_station_erst_nach_allen_beteiligten_fcr_erledigt(self):
        csv_pfad = self.ordner / "stationen.csv"
        with csv_pfad.open("w", newline="") as datei:
            writer = csv.writer(datei, delimiter=";")
            writer.writerow(KOPF)
            for station, asdu, fwa, zweite_leitstelle in [
                ("A", 10, "198.18.0.10", "192.0.3.1"),
                ("B", 11, "198.18.0.20", "192.0.8.1"),
                ("C", 12, "198.19.0.10", "192.0.3.1"),
                ("B", 13, "198.18.0.30", "192.0.3.1"),
            ]:
                writer.writerow([station, "FWG", asdu, fwa, "192.0.2.1", zweite_leitstelle,
                                 "203.0.113.81", "", "", ""])
        result = self.export(str(csv_pfad))
        self.assertEqual(result.returncode, 0, result.stderr)
        (lauf,) = (self.ordner / "archiv").iterdir()
        ivy = lauf / "axon_ivy"
        self.assertFalse((ivy / "02_erledigt.csv").exists())
        for gruppe, stationen in [("standard", ["A"]), ("nonstandard", ["C"]), ("beide", ["B", "B"])]:
            for name, status in [("01_beantragt.csv", ""), ("02_erledigt.csv", "1")]:
                zeilen = lies_tabelle(ivy / gruppe / name, ";", "utf-8")[1:]
                self.assertEqual([(z[0], z[-2:]) for z in zeilen], [(s, ["1", status]) for s in stationen])
        regeln = lies_tabelle(self.ziel, "\t", "utf-8")
        self.assertIn("TCG: 10, 13", [r[-1] for r in regeln])
        ausnahmen = lies_tabelle(lauf / "tufin_nonstandard.tsv", "\t", "utf-8")
        self.assertIn("TCG: 12", [r[-1] for r in ausnahmen])
        self.assertIn("TCG: 11", [r[-1] for r in ausnahmen])

    def test_ausnahme_nur_beim_zeitserver_zaehlt_fuer_axon_ivy(self):
        # .85 ist nur für FWG A freigegeben. B benötigt beide Genehmigungen.
        with self.tabelle.open("a") as datei:
            datei.write("198.18.0.10/32;203.0.113.85/32;UDP 123\n")
        csv_pfad = self.ordner / "stationen.csv"
        with csv_pfad.open("w", newline="") as datei:
            writer = csv.writer(datei, delimiter=";")
            writer.writerow(KOPF)
            for station, ip in [("A", "198.18.0.10"), ("B", "198.18.0.11")]:
                writer.writerow([station, "FWG", "10", ip, "192.0.2.1", "192.0.3.1",
                                 "203.0.113.81", "203.0.113.85", "", ""])
        result = self.export(str(csv_pfad))
        self.assertEqual(result.returncode, 0, result.stderr)
        (lauf,) = (self.ordner / "archiv").iterdir()
        self.assertEqual(verbindungen(lauf / "tufin_nonstandard.tsv"),
                         Counter([("198.18.0.11", "203.0.113.85", "UDP 123")]))
        for gruppe, station in [("standard", "A"), ("beide", "B")]:
            daten = lies_tabelle(lauf / "axon_ivy" / gruppe / "02_erledigt.csv", ";", "utf-8")
            self.assertEqual([(z[0], z[-1]) for z in daten[1:]], [(station, "1")])

    def test_ungueltige_datei_stoppt_export_leere_liste_gibt_nichts_frei(self):
        pfad = self.tabelle
        antwort = "\n192.0.2.5\n198.18.0.5\n\n\n\n203.0.113.81\n"
        self.ziel.write_bytes(b"vorher")
        pfad.write_text("Quelle;Ziel;Dienst\n192.0.2.999;198.18.0.0/16;PING\n")
        result = self.export("--interaktiv", antwort=antwort)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.ziel.read_bytes(), b"vorher")
        pfad.write_text("Quelle;Ziel;Dienst\n")
        result = self.export("--interaktiv", antwort=antwort)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Kein Standard-FCR", result.stderr)
        self.assertEqual(self.ziel.read_bytes(), b"")
        (ausnahme,) = (self.ordner / "archiv").glob("*/tufin_nonstandard.tsv")
        self.assertEqual(sum(verbindungen(ausnahme).values()), 3)
