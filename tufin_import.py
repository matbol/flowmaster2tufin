#!/usr/bin/env python3
"""Erzeugt aus Stationsdaten einen TSV-Import für Tufin SecureChange."""

import argparse
import csv
import io
import json
import re
import sys
from collections import defaultdict
from datetime import datetime, timezone
from uuid import uuid4
from zipfile import ZipFile, ZIP_DEFLATED
from shutil import copyfile
from ipaddress import IPv4Address
from pathlib import Path
from tempfile import TemporaryDirectory

from standardchanges import lade_freigaben, teile_verbindungen


FWA = "IP-Adresse der FWA in der Station"
KONZENTRATOREN = ("IPAdresseKonzentrator1", "IPAdresseKonzentrator2")
NTP = ("IP-Adresse NTP-Server 1", "IP-Adresse NTP-Server 2")
STANDARDCHANGES = Path(__file__).with_name("standardchanges.csv")


def asdu_kommentar(adressen):
    bereiche = []
    for nummer in sorted(set(adressen)):
        if bereiche and nummer == bereiche[-1][1] + 1:
            bereiche[-1][1] = nummer
        else:
            bereiche.append([nummer, nummer])
    return "TCG: " + ", ".join(
        str(anfang) if anfang == ende else f"{anfang}:{ende}" for anfang, ende in bereiche
    )


def ip_liste(adressen):
    return ";".join(str(ip) for ip in sorted(set(adressen)))


def host_ip(wert, spalte, zeile):
    try:
        return IPv4Address(wert)
    except ValueError as exc:
        raise ValueError(
            f"Zeile {zeile}, Spalte „{spalte}“ enthält keine gültige IPv4-Adresse ({wert!r})."
        ) from exc


def stationskennung(werte):
    nummer = werte.get("Abstrakte Stationsnummer", "").strip()
    return ("Station", nummer) if nummer else ("FWA", werte[FWA].strip())


class FcrExport:
    def __init__(self, freigaben):
        self.freigaben = lade_freigaben(STANDARDCHANGES) if freigaben is None else freigaben
        self.zeilen = {"standard": [], "nonstandard": []}
        self.abhaengigkeiten = defaultdict(set)

    def verteile(self, quellen, ziele, dienste, *, stationen=None, asdus=(), ntp=False):
        for art, src, dst, teil in teile_verbindungen(quellen, ziele, dienste, self.freigaben):
            nummern = asdus
            if stationen is not None:
                # Beim NTP-Verkehr ist das FWG die Quelle, sonst das Ziel.
                nummern = set()
                for fwa in (src if ntp else dst):
                    for kennung, asdu in stationen[fwa]:
                        self.abhaengigkeiten[kennung].add(art)
                        nummern.add(asdu)
            kommentar = asdu_kommentar(nummern) if nummern and not ntp else ""
            self.zeilen[art].append((ip_liste(src), ip_liste(dst), ";".join(teil), "accept", kommentar))


def frage_ips(prompt, optional=False):
    while True:
        antwort = input(prompt).strip()
        if optional and not antwort:
            return []
        try:
            adressen = [IPv4Address(wert) for wert in re.split(r"[\s,;]+", antwort)]
            return sorted(set(adressen))
        except ValueError:
            print("Bitte gültige IPv4-Adressen eingeben, getrennt durch Komma oder Leerzeichen.")


def frage_dienste(ping):
    standard = f"TCP 2404;{ping}"
    while True:
        wert = input(f"Applikationen, getrennt durch Semikolon [{standard}]: ").strip()
        if not wert:
            return standard
        dienste = [dienst.strip() for dienst in wert.split(";")]
        if all(dienste) and not any(c in wert for c in '\t\r\n"'):
            namen = {"ping": ping, "ntp": "UDP 123"}
            return ";".join(namen.get(dienst.lower(), dienst) for dienst in dienste)
        print("Bitte einen Dienstnamen je Eintrag eingeben, z. B. TCP 2404;PING.")


def frage_asdus():
    while True:
        antwort = input("ASDU-Adressen dieser Zuordnung (kommagetrennt, Enter für keine): ").strip()
        if not antwort:
            return []
        werte = [wert.strip() for wert in antwort.split(",")]
        if all(wert.isascii() and wert.isdecimal() for wert in werte):
            return [int(wert) for wert in werte]
        print("Bitte einzelne ASDU-Nummern eingeben, z. B. 100,101,102.")


def manueller_export(ziel, ping, zweck, freigaben=None):
    anfragen = []
    export = FcrExport(freigaben)
    alle_fwg = set()
    quellen = frage_ips("Source (Leitstellen-IPs, mehrere mit Komma): ")
    while quellen:
        ziele = frage_ips("Destination (FWG-IPs, mehrere mit Komma): ")
        dienst = frage_dienste(ping)
        asdus = frage_asdus()
        export.verteile(quellen, ziele, dienst.split(";"), asdus=asdus)
        anfragen.append({
            "leitstellen": list(map(str, quellen)),
            "fwg": list(map(str, ziele)),
            "dienst": dienst,
            "asdus": asdus,
        })
        alle_fwg.update(ziele)
        quellen = frage_ips("Weitere Leitstellen-IPs (mehrere mit Komma, Enter für Zeitserver): ", optional=True)
    server = frage_ips("Zeitserver-IPs: ")
    export.verteile(alle_fwg, server, ["UDP 123"], ntp=True)
    anfrage = {"anfragen": anfragen, "zeitserver": list(map(str, server))}
    original = (json.dumps(anfrage, indent=2) + "\n").encode("utf-8")
    return schreibe_export(ziel, zweck, export, "manuell.json", original)


def importzeilen(inhalt, ping_dienst, freigaben):
    reader = csv.DictReader(
        io.StringIO(inhalt, newline=""), delimiter=";", restval="", strict=True
    )
    reader.fieldnames = [name.strip() for name in (reader.fieldnames or [])]
    for name in ("ASDU", FWA, *KONZENTRATOREN, *NTP):
        if reader.fieldnames.count(name) != 1:
            raise ValueError(f"Die CSV-Kopfzeile muss die Spalte „{name}“ genau einmal enthalten.")

    if reader.fieldnames.count("Abstrakte Stationsnummer") > 1:
        raise ValueError("Die Spalte „Abstrakte Stationsnummer“ kommt mehrfach vor.")

    gruppen = defaultdict(lambda: defaultdict(set))
    alle_stationen = defaultdict(set)
    ntp_ziele = set()
    for datensatz in reader:
        zeile = reader.line_num
        if any(wert.strip() for wert in datensatz.pop(None, [])):
            raise ValueError(f"Zeile {zeile} enthält zusätzliche Werte hinter der letzten Spalte.")
        werte = {name: wert.strip() for name, wert in datensatz.items()}
        if not any(werte.values()):
            continue
        if not werte["ASDU"].isascii() or not werte["ASDU"].isdecimal():
            raise ValueError(f"Zeile {zeile} enthält eine ungültige ASDU ({werte['ASDU']!r}).")
        fwa = host_ip(werte[FWA], FWA, zeile)
        paar = tuple(sorted(host_ip(werte[k], k, zeile) for k in KONZENTRATOREN))
        if paar[0] == paar[1]:
            raise ValueError(f"Zeile {zeile} benötigt zwei verschiedene Konzentrator-IP-Adressen.")
        server = [host_ip(werte[k], k, zeile) for k in NTP if werte[k]]
        if not server:
            raise ValueError(f"Zeile {zeile} enthält keinen NTP-Server.")
        station = (stationskennung(werte), int(werte["ASDU"]))
        gruppen[paar][fwa].add(station)
        alle_stationen[fwa].add(station)
        ntp_ziele.update(server)

    if not gruppen:
        raise ValueError("Die CSV enthält keine Stationsdaten.")
    export = FcrExport(freigaben)
    for paar, stationen in sorted(gruppen.items()):
        export.verteile(paar, stationen, ["TCP 2404", ping_dienst], stationen=stationen)
    export.verteile(alle_stationen, ntp_ziele, ["UDP 123"], stationen=alle_stationen, ntp=True)
    return export


def schreibe_rueckmeldungen(ordner, inhalt, kodierung, export):
    reader = csv.reader(io.StringIO(inhalt, newline=""), delimiter=";", strict=True)
    kopf = next(reader)
    namen = [name.strip() for name in kopf]
    status = ("FCR beantragt", "FCR erledigt")
    for name in status:
        if namen.count(name) > 1:
            raise ValueError(f"Die Spalte „{name}“ kommt mehrfach vor.")
    datenfelder = [i for i, name in enumerate(namen) if name not in status]
    vorhandene = {name: namen.index(name) for name in status if name in namen}
    header = [kopf[i] for i in datenfelder] + list(status)
    gruppen = defaultdict(list)
    for row in reader:
        if not any(wert.strip() for wert in row):
            continue
        row.extend([""] * (len(kopf) - len(row)))
        arten = export.abhaengigkeiten[stationskennung(dict(zip(namen, row)))]
        gruppe = "beide" if len(arten) == 2 else next(iter(arten))
        bisher = row[vorhandene[status[1]]] if status[1] in vorhandene else ""
        gruppen[gruppe].append(([row[i] for i in datenfelder], bisher))

    for gruppe, stationen in gruppen.items():
        ziel = ordner / gruppe if export.zeilen["nonstandard"] else ordner
        ziel.mkdir(parents=True)
        with (ziel / "01_beantragt.csv").open("w", encoding=kodierung, newline="") as eins, (
            ziel / "02_erledigt.csv"
        ).open("w", encoding=kodierung, newline="") as zwei:
            beantragt = csv.writer(eins, delimiter=";")
            erledigt = csv.writer(zwei, delimiter=";")
            beantragt.writerow(header)
            erledigt.writerow(header)
            for daten, bisher in stationen:
                # Bereits erledigte Zeilen im Mischfall weder vorzeitig senden noch zurücksetzen.
                if gruppe != "beide" or bisher.strip() != "1":
                    beantragt.writerow(daten + ["1", bisher])
                erledigt.writerow(daten + ["1", "1"])


def exportieren(eingabe, ziel, ping, zweck="", freigaben=None):
    original = eingabe.read_bytes()
    kodierung = "utf-8-sig" if original.startswith(b"\xef\xbb\xbf") else "utf-8"
    try:
        inhalt = original.decode(kodierung)
    except UnicodeDecodeError:
        kodierung = "cp1252"
        inhalt = original.decode(kodierung)
    export = importzeilen(inhalt, ping, freigaben)
    return schreibe_export(ziel, zweck, export, eingabe.name, original, (inhalt, kodierung))


def schreibe_export(ziel, zweck, export, dateiname, original, ivy_daten=None):
    archiv = ziel.parent / "archiv"
    archiv.mkdir(exist_ok=True)
    zeit = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    if zweck and (not all(c.isalnum() or c in " _-" for c in zweck) or len(zweck) > 80):
        raise ValueError("Für den Zweck maximal 80 Buchstaben, Zahlen, Leerzeichen, - oder _ verwenden.")
    name = f"{zeit[:-1]}_{zweck}" if zweck else f"{zeit}_{uuid4().hex[:12]}"
    lauf = archiv / name
    zipname = f"{name}.zip" if zweck else "archiv.zip"
    with TemporaryDirectory(dir=ziel.parent) as tmp:
        staging = Path(tmp) / "lauf"
        staging.mkdir()
        anfrage = staging / "anfrage" / dateiname
        anfrage.parent.mkdir()
        anfrage.write_bytes(original)
        tufin = staging / "tufin_import.tsv"
        ausnahme = staging / "tufin_nonstandard.tsv"
        for art, pfad in (("standard", tufin), ("nonstandard", ausnahme)):
            if art == "standard" or export.zeilen[art]:
                with pfad.open("w", encoding="utf-8", newline="") as datei:
                    csv.writer(datei, delimiter="\t", lineterminator="\r\n").writerows(export.zeilen[art])
        if ivy_daten is not None:
            schreibe_rueckmeldungen(staging / "axon_ivy", *ivy_daten, export)
        dateien = sorted(p for p in staging.rglob("*") if p.is_file())
        with ZipFile(staging / zipname, "w", ZIP_DEFLATED) as paket:
            for datei in dateien:
                paket.write(datei, datei.relative_to(staging))
        ausgabe = Path(tmp) / "aktuell.tsv"
        copyfile(tufin, ausgabe)
        staging.rename(lauf)
        ausgabe.replace(ziel)
    if export.zeilen["nonstandard"]:
        print(f"Warnung: Verbindungen außerhalb der Freigaben separat beantragen: "
              f"{lauf / 'tufin_nonstandard.tsv'} (ISMS/SGOC).", file=sys.stderr)
    if not export.zeilen["standard"]:
        print("Kein Standard-FCR erforderlich. Die Standard-TSV ist leer.", file=sys.stderr)
    return lauf


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modus = parser.add_mutually_exclusive_group(required=True)
    modus.add_argument("--interaktiv", action="store_true", help="Leitstellen, FWG, Dienste und Zeitserver manuell eingeben")
    modus.add_argument("eingabe", nargs="?", type=Path, help="Stations-CSV mit Semikolon als Trennzeichen")
    parser.add_argument("-o", "--ausgabe", type=Path, help="Zieldatei (CSV: <Eingabename>_tufin.tsv, interaktiv: tufin_import.tsv)")
    parser.add_argument("--ping-service", default="echo-request", help="Tufin-Dienst für Ping (Vorgabe: echo-request)")
    parser.add_argument("--anwendungszweck", action="store_true", help="Vor dem Export nach dem Anwendungszweck fragen")
    parser.add_argument("--standardchanges", type=Path, default=STANDARDCHANGES,
                        help="CSV mit gerichteten Freigaben (Standard: standardchanges.csv neben dem Skript)")
    args = parser.parse_args()
    ziel = args.ausgabe or Path("tufin_import.tsv")
    if args.eingabe and not args.ausgabe:
        ziel = args.eingabe.with_name(args.eingabe.stem + "_tufin.tsv")
    ping = args.ping_service.strip()
    if not ping or any(zeichen in ping for zeichen in ';"\t\r\n'):
        parser.error("--ping-service erwartet einen einzelnen Tufin-Dienstnamen.")
    try:
        if args.eingabe and ziel.resolve() == args.eingabe.resolve():
            raise ValueError("Eingabe und Ausgabe müssen verschiedene Dateien sein.")
        if ziel.resolve() == args.standardchanges.resolve():
            raise ValueError("Ausgabe und Freigabedatei müssen verschiedene Dateien sein.")
        freigaben = lade_freigaben(args.standardchanges)
        zweck = ""
        if args.interaktiv or args.anwendungszweck:
            zweck = input("Anwendungszweck (Enter für Standard): ").strip()
        if args.interaktiv:
            lauf = manueller_export(ziel, ping, zweck, freigaben)
        else:
            lauf = exportieren(args.eingabe, ziel, ping, zweck, freigaben)
    except (EOFError, OSError, ValueError, csv.Error) as exc:
        print(f"Import abgebrochen. {exc}", file=sys.stderr)
        return 1
    print(f"Tufin-Import in {ziel}, Archiv in {lauf}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
