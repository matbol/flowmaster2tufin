import csv
import json
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile


FREIGABEN = Path(__file__).with_name("freigaben_test.csv")
SKRIPT = Path(__file__).resolve().parents[1] / "tufin_import.py"


class InteraktiverExportTest(unittest.TestCase):
    def test_mehrere_zuordnungen_und_gemeinsamer_zeitserverexport(self):
        antworten = [
            "smartM2M",
            "192.0.2.999", "192.0.2.2, 192.0.2.1", "198.51.100.1,198.51.100.2", "",
            "102,ungültig", "102, 100,101,100,107",
            "192.0.2.3,192.0.2.4", "198.51.100.2 198.51.100.3", "TCP 443;PING", "",
            "", "203.0.113.2,203.0.113.1",
        ]
        with TemporaryDirectory() as tmp:
            ziel = Path(tmp) / "tufin_import.tsv"
            subprocess.run(
                [sys.executable, str(SKRIPT), "--standardchanges", str(FREIGABEN), "--interaktiv", "--ping-service", "Echo"],
                cwd=tmp, input="\n".join(antworten) + "\n", text=True,
                capture_output=True, check=True,
            )
            with ziel.open(newline="") as datei:
                regeln = list(csv.reader(datei, delimiter="\t"))
            self.assertEqual(regeln, [
                ["192.0.2.1;192.0.2.2", "198.51.100.1;198.51.100.2", "TCP 2404;Echo", "accept", "TCG: 100:102, 107"],
                ["192.0.2.3;192.0.2.4", "198.51.100.2;198.51.100.3", "TCP 443;Echo", "accept", ""],
                ["198.51.100.1;198.51.100.2;198.51.100.3", "203.0.113.1;203.0.113.2", "UDP 123", "accept", ""],
            ])
            (archiv,) = (Path(tmp) / "archiv").glob("*/*.zip")
            self.assertRegex(archiv.stem, r"^\d{8}T\d{6}_smartM2M$")
            self.assertEqual(archiv.stem, archiv.parent.name)
            with ZipFile(archiv) as paket:
                self.assertEqual(set(paket.namelist()), {"tufin_import.tsv", "anfrage/manuell.json"})
                self.assertEqual(paket.read("tufin_import.tsv"), ziel.read_bytes())
                eingabe = json.loads(paket.read("anfrage/manuell.json"))
                self.assertEqual(eingabe["zeitserver"], ["203.0.113.1", "203.0.113.2"])
                self.assertEqual([a["asdus"] for a in eingabe["anfragen"]], [[102, 100, 101, 100, 107], []])

    def test_leerer_zweck_verwendet_standardarchiv(self):
        with TemporaryDirectory() as tmp:
            subprocess.run(
                [sys.executable, str(SKRIPT), "--standardchanges", str(FREIGABEN), "--interaktiv", "--anwendungszweck"], cwd=tmp,
                input="\n192.0.2.1\n198.51.100.1\n\n\n\n203.0.113.1\n",
                text=True, capture_output=True, check=True,
            )
            (archiv,) = (Path(tmp) / "archiv").glob("*/archiv.zip")
            self.assertRegex(archiv.parent.name, r"^\d{8}T\d{6}Z_[0-9a-f]{12}$")

    def test_unvollstaendige_eingabe_schreibt_keinen_export(self):
        with TemporaryDirectory() as tmp:
            ergebnis = subprocess.run(
                [sys.executable, str(SKRIPT), "--standardchanges", str(FREIGABEN), "--interaktiv"], cwd=tmp,
                input="\n192.0.2.1\n", text=True, capture_output=True,
            )
            self.assertNotEqual(ergebnis.returncode, 0)
            self.assertEqual(list(Path(tmp).iterdir()), [])
