"""Gerichtete Freigaben aus der Standardchange-Tabelle."""

import csv
from collections import defaultdict
from ipaddress import IPv4Network


def dienstname(dienst):
    name = " ".join(dienst.casefold().split())
    return "echo-request" if name == "ping" else name


def lade_freigaben(pfad):
    freigaben = []
    with pfad.open(encoding="utf-8-sig", newline="") as datei:
        reader = csv.reader(datei, delimiter=";", strict=True)
        if next(reader, None) != ["Quelle", "Ziel", "Dienst"]:
            raise ValueError(f"{pfad}: Kopfzeile Quelle;Ziel;Dienst erwartet.")
        for row in reader:
            if not row:
                continue
            try:
                quelle, ziel, dienst = (wert.strip() for wert in row)
                if not dienst:
                    raise ValueError("Dienst fehlt")
                freigaben.append((IPv4Network(quelle), IPv4Network(ziel), dienstname(dienst)))
            except ValueError as exc:
                raise ValueError(f"{pfad}, Zeile {reader.line_num}: {exc}") from exc
    return freigaben


def teile_verbindungen(quellen, ziele, dienste, freigaben):
    """Ziele nur bei identischen Teilmengen von Quellen UND Diensten bündeln."""
    gruppen = defaultdict(list)
    quellen = sorted(set(quellen))
    for ziel in sorted(set(ziele)):
        passende_netze = [(netz, dienst) for netz, zielnetz, dienst in freigaben if ziel in zielnetz]
        nach_diensten = defaultdict(list)
        for quelle in quellen:
            erlaubt = {dienst for netz, dienst in passende_netze if quelle in netz}
            for kategorie, standard in (("standard", True), ("nonstandard", False)):
                teil = tuple(d for d in dienste if (dienstname(d) in erlaubt) == standard)
                if teil:
                    nach_diensten[kategorie, teil].append(quelle)
        for (kategorie, teil), teilquellen in nach_diensten.items():
            gruppen[kategorie, tuple(teilquellen), teil].append(ziel)
    for (kategorie, teilquellen, teil), teilziele in gruppen.items():
        yield kategorie, teilquellen, teilziele, teil
