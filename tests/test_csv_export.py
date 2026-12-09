import csv
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile


FREIGABEN = Path(__file__).with_name("freigaben_test.csv")
SKRIPT = Path(__file__).resolve().parents[1] / "tufin_import.py"
KOPF = [
    "Abstrakte Stationsnummer", "Stationstyp", "ASDU", "IP-Adresse der FWA in der Station",
    "IPAdresseKonzentrator1", "IPAdresseKonzentrator2", "IP-Adresse NTP-Server 1",
    "IP-Adresse NTP-Server 2", "FCR beantragt", "FCR erledigt",
]
STATIONEN = [
    ["A", "Prüfstation; Nord", "12", "198.51.100.10", "192.0.2.2", "192.0.2.1", "203.0.113.1", "203.0.113.2", "", ""],
    ["B", "Gateway", "8", "198.51.100.2", "192.0.2.1", "192.0.2.2", "203.0.113.1", "203.0.113.2", "1", "1"],
    ["C", "Gateway", "9", "198.51.100.2", "192.0.2.1", "192.0.2.2", "203.0.113.1", "203.0.113.2", "", ""],
    ["D", "Gateway", "10", "198.51.100.20", "192.0.2.3", "192.0.2.4", "203.0.113.9", "", "", ""],
]


def lies_tabelle(pfad, trennzeichen, kodierung):
    with pfad.open(encoding=kodierung, newline="") as datei:
        return list(csv.reader(datei, delimiter=trennzeichen))


class CsvExportTest(unittest.TestCase):
    def setUp(self):
        ordner = TemporaryDirectory()
        self.addCleanup(ordner.cleanup)
        self.ordner = Path(ordner.name)
        self.eingabe = self.ordner / "stationen.csv"
        self.ziel = self.ordner / "stationen_tufin.tsv"
        self.schreibe_csv()

    def schreibe_csv(self, stationen=STATIONEN, kopf=KOPF, kodierung="utf-8"):
        with self.eingabe.open("w", encoding=kodierung, newline="") as datei:
            writer = csv.writer(datei, delimiter=";")
            writer.writerow(kopf)
            writer.writerows(stationen)

    def exportiere(self, *optionen, antwort=""):
        return subprocess.run(
            [sys.executable, str(SKRIPT), "--standardchanges", str(FREIGABEN), str(self.eingabe), *optionen],
            cwd=self.ordner, input=antwort, text=True, capture_output=True, timeout=15,
        )

    def test_tufin_gruppierung_kommentare_und_ntp_schlussregel(self):
        lauf = self.exportiere()
        self.assertEqual(lauf.returncode, 0, lauf.stderr)
        self.assertEqual(lies_tabelle(self.ziel, "\t", "utf-8"), [
            ["192.0.2.1;192.0.2.2", "198.51.100.2;198.51.100.10", "TCP 2404;echo-request", "accept", "TCG: 8:9, 12"],
            ["192.0.2.3;192.0.2.4", "198.51.100.20", "TCP 2404;echo-request", "accept", "TCG: 10"],
            ["198.51.100.2;198.51.100.10;198.51.100.20", "203.0.113.1;203.0.113.2;203.0.113.9", "UDP 123", "accept", ""],
        ])

    def test_ivy_status_und_zip_in_beiden_excel_kodierungen(self):
        for kodierung in ("cp1252", "utf-8-sig"):
            with self.subTest(kodierung=kodierung):
                self.schreibe_csv(kodierung=kodierung)
                lauf = self.exportiere("--anwendungszweck", antwort=kodierung + "\n")
                self.assertEqual(lauf.returncode, 0, lauf.stderr)
                (ordner,) = (self.ordner / "archiv").glob("*_" + kodierung)
                original = "anfrage/stationen.csv"
                beantragt = "axon_ivy/01_beantragt.csv"
                erledigt = "axon_ivy/02_erledigt.csv"
                self.assertEqual((ordner / original).read_bytes(), self.eingabe.read_bytes())
                self.assertEqual((ordner / "tufin_import.tsv").read_bytes(), self.ziel.read_bytes())
                self.assertEqual(lies_tabelle(ordner / beantragt, ";", kodierung), [
                    KOPF, *(row[:-2] + ["1", row[-1]] for row in STATIONEN),
                ])
                self.assertEqual(lies_tabelle(ordner / erledigt, ";", kodierung), [
                    KOPF, *(row[:-2] + ["1", "1"] for row in STATIONEN),
                ])
                with ZipFile(ordner / (ordner.name + ".zip")) as paket:
                    self.assertCountEqual(paket.namelist(), [original, "tufin_import.tsv", beantragt, erledigt])
                    for name in paket.namelist():
                        self.assertEqual(paket.read(name), (ordner / name).read_bytes())

    def test_laufhistorie_behaelt_das_erste_archiv(self):
        erster = self.exportiere()
        self.assertEqual(erster.returncode, 0, erster.stderr)
        archiv = self.ordner / "archiv"
        (erstes_zip,) = archiv.glob("*/archiv.zip")
        erster_inhalt = erstes_zip.read_bytes()
        self.schreibe_csv(stationen=STATIONEN[:1])
        zweiter = self.exportiere("-o", "zweiter.tsv", "--ping-service", "PING")
        self.assertEqual(zweiter.returncode, 0, zweiter.stderr)
        self.assertEqual(len(list(archiv.glob("*/archiv.zip"))), 2)
        self.assertEqual(erstes_zip.read_bytes(), erster_inhalt)
        self.assertEqual(lies_tabelle(self.ordner / "zweiter.tsv", "\t", "utf-8")[0][2], "TCP 2404;PING")

    def test_ungueltige_eingabe_bewahrt_vorhandenen_export(self):
        self.ziel.write_bytes(b"Vorheriger Export")
        for spalte, wert in [
            ("ASDU", "12x"), ("IP-Adresse der FWA in der Station", "198.51.100.999"),
            ("IPAdresseKonzentrator2", "192.0.2.2"), ("IP-Adresse NTP-Server 1", ""),
        ]:
            with self.subTest(spalte=spalte):
                zeile = STATIONEN[0].copy()
                zeile[KOPF.index("IP-Adresse NTP-Server 2")] = ""
                zeile[KOPF.index(spalte)] = wert
                self.schreibe_csv(stationen=[STATIONEN[1], zeile])
                lauf = self.exportiere()
                self.assertNotEqual(lauf.returncode, 0)
                self.assertIn("Zeile 3", lauf.stderr)
                self.assertEqual(self.ziel.read_bytes(), b"Vorheriger Export")
                self.assertFalse(list((self.ordner / "archiv").glob("*")))
