# Tufin-Import

Im Skriptordner mit Python 3 ausführen. Für eigene Stationslisten `stationen.csv` durch den eigenen CSV-Dateinamen ersetzen.

```bash
python tufin_import.py stationen.csv -o tufin_import.tsv
```

Den Inhalt von `tufin_import.tsv` kopieren und in einer leeren Tufin-Zugriffsanforderung unter **Advanced Options → Paste from Excel** einfügen.

Der CSV-Import legt neben der TSV einen eigenen Ordner unter `archiv/` an. Er enthält die Originalanfrage, den Tufin-Import, beide vorbereiteten Rückmeldungen und ein ZIP mit diesen vier Dateien.

- Nach Antragstellung `axon_ivy/01_beantragt.csv` in Axon Ivy einspielen. `FCR beantragt` ist auf `1` gesetzt.
- Nach Genehmigung `axon_ivy/02_erledigt.csv` einspielen. Beide Statusfelder sind auf `1` gesetzt.

Nur die Leitstellen-FWA-Regeln enthalten ASDU-Kommentare.

Beim CSV-Import mit `--anwendungszweck` fragt das Skript nach dem Archivnamen-Zusatz. Bei Eingabe von `smartM2M` heißen Laufordner und ZIP beispielsweise `20261130T102554_smartM2M` und `20261130T102554_smartM2M.zip`. Ohne Option oder bei leerer Eingabe gilt der bisherige Standard. Der Zeitstempel verwendet UTC.

## Manuelle Eingabe ohne Stations-CSV

```bash
python tufin_import.py --interaktiv -o tufin_import.tsv
```

1. Optional einen Anwendungszweck für Laufordner und ZIP eingeben, z. B. `smartM2M`. Enter übernimmt den Standardnamen.
2. Leitstellen-IPs und die zugehörigen FWG-IPs eingeben. Mehrere IPs pro Feld durch Leerzeichen, Komma oder Semikolon trennen. Alle Leitstellen dieser Zeile sprechen mit allen FWG dieser Zeile.
3. Bei den Applikationen übernimmt Enter `TCP 2404` und Ping. Eigene Dienste mit Semikolon trennen, z. B. `TCP 443;PING`. `PING` verwendet den mit `--ping-service` festgelegten Dienst (Standard `echo-request`).
4. Optional die ASDUs der Zuordnung mit Komma trennen. Aus `102,100,101,107` wird der Kommentar `TCG: 100:102, 107`. Enter lässt den Kommentar leer.
5. Für eine weitere Zuordnung die nächsten Leitstellen-IPs eingeben. Mit Enter zur Eingabe der Zeitserver wechseln.

Die letzte Regel enthält alle erfassten FWG als Source und die Zeitserver als Destination für `UDP 123`. Der manuelle Lauf archiviert die Eingaben als `anfrage/manuell.json` und den Tufin-Import. Axon-Ivy-Rückmeldungen gehören zum CSV-Modus.

## Tests

GitHub Actions prüft Pull Requests und Pushes auf `main` unter Linux und Windows mit Python 3.12. Die Tests erzeugen CSV- und interaktive Exporte in temporären Ordnern und prüfen die Tufin-Regeln, Rückmeldungen und Archive.

Die gesamte Testsuite lässt sich im Repository lokal ausführen:

```bash
python -m unittest discover -s tests -v
```
