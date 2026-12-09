# Tufin-Import

Im Skriptordner mit Python 3 ausführen. Für eigene Stationslisten `stationen.csv` durch den eigenen CSV-Dateinamen ersetzen.

```bash
python tufin_import.py stationen.csv -o tufin_import.tsv
```

Den Inhalt der Standard-TSV `tufin_import.tsv` kopieren und in einer leeren Tufin-Zugriffsanforderung unter **Advanced Options → Paste from Excel** einfügen.

Der CSV-Import legt neben der TSV einen eigenen Laufordner unter `archiv/` an. Er enthält die Originalanfrage, die Tufin-Dateien, die vorbereiteten Rückmeldungen und ein ZIP mit diesen Dateien. Bei einem reinen Standard-FCR gilt der bisherige Ablauf.

- Nach Antragstellung `axon_ivy/01_beantragt.csv` in Axon Ivy einspielen. `FCR beantragt` ist auf `1` gesetzt.
- Nach Genehmigung `axon_ivy/02_erledigt.csv` einspielen. Beide Statusfelder sind auf `1` gesetzt.

Nur die Leitstellen-FWA-Regeln enthalten ASDU-Kommentare.

Beim CSV-Import mit `--anwendungszweck` fragt das Skript nach dem Archivnamen-Zusatz. Bei Eingabe von `smartM2M` heißen Laufordner und ZIP beispielsweise `20261130T102554_smartM2M` und `20261130T102554_smartM2M.zip`. Ohne Option oder bei leerer Eingabe gilt der bisherige Standard. Der Zeitstempel verwendet UTC.

## Standardchanges und Ausnahmen

CSV-Import und interaktiver Modus lesen `standardchanges.csv` neben dem Skript. Pro Zeile stehen Quellnetz, Zielnetz und ein Dienst. Die mitgelieferten Freigaben gelten von den sechs Leitstellennetzen `192.0.2.0/24` bis `192.0.7.0/24` nach `198.18.0.0/16` für TCP 2404 und Ping sowie von dort zu den vier Zeitservern `203.0.113.81/32` bis `203.0.113.84/32` für UDP 123.

```csv
Quelle;Ziel;Dienst
192.0.2.0/24;198.18.0.0/16;TCP 2404
192.0.2.0/24;198.18.0.0/16;PING
198.18.0.0/16;203.0.113.81/32;UDP 123
```

Eine eigene Tabelle lässt sich mit `--standardchanges pfad/freigaben.csv` auswählen. Alle drei Werte müssen in derselben Zeile passen. `PING` und `echo-request` bezeichnen denselben Dienst. Für einen abweichenden Dienstnamen aus `--ping-service` muss der entsprechende Name freigegeben sein.

- Die normale Ausgabe enthält die Standardverbindungen. Bei Ausnahmen nennt die Warnung den Pfad zur `tufin_nonstandard.tsv` im aktuellen Laufordner. Diese Datei als separaten FCR für ISMS/SGOC einreichen. Bei ausschließlich Non-Standard-Verbindungen bleibt die Standard-TSV leer.
- Der Abgleich umfasst auch die beantragte gemeinsame NTP-Regel von allen FWG zu allen aufgeführten Zeitservern. Nur zusammen freigegebene Quellen, Ziele und Dienste werden wieder in einer Tufin-Zeile gebündelt.
- Enthält der Lauf Ausnahmen, liegen die Axon-Ivy-Dateien in `axon_ivy/standard/`, `axon_ivy/nonstandard/` oder `axon_ivy/beide/`. Eine Station steht in genau einer Gruppe. Maßgeblich ist die abstrakte Stationsnummer, bei fehlender Nummer die FWA-IP.

Die Rückmeldungen werden vorbereitet und manuell eingespielt. Pro Gruppe gilt:

| Gruppe | `01_beantragt.csv` einspielen | `02_erledigt.csv` einspielen |
| --- | --- | --- |
| `standard` oder `nonstandard` | Nach Antragstellung des jeweiligen FCR | Nach Genehmigung dieses FCR |
| `beide` | Nach Antragstellung beider FCRs | Erst nach Genehmigung beider FCRs |

Bereits als erledigt markierte Eingabezeilen der Gruppe `beide` werden bei der Beantragtmeldung ausgelassen. Ihre Erledigtmeldung steht in der Datei für beide Genehmigungen.

## Manuelle Eingabe ohne Stations-CSV

```bash
python tufin_import.py --interaktiv -o tufin_import.tsv
```

1. Optional einen Anwendungszweck für Laufordner und ZIP eingeben, z. B. `smartM2M`. Enter übernimmt den Standardnamen.
2. Leitstellen-IPs und die zugehörigen FWG-IPs eingeben. Mehrere IPs pro Feld durch Leerzeichen, Komma oder Semikolon trennen. Alle Leitstellen dieser Zeile sprechen mit allen FWG dieser Zeile.
3. Bei den Applikationen übernimmt Enter `TCP 2404` und Ping. Eigene Dienste mit Semikolon trennen, z. B. `TCP 443;PING`. `PING` verwendet den mit `--ping-service` festgelegten Dienst (Standard `echo-request`).
4. Optional die ASDUs der Zuordnung mit Komma trennen. Aus `102,100,101,107` wird der Kommentar `TCG: 100:102, 107`. Enter lässt den Kommentar leer.
5. Für eine weitere Zuordnung die nächsten Leitstellen-IPs eingeben. Mit Enter zur Eingabe der Zeitserver wechseln.

Die NTP-Regel von allen erfassten FWG zu den Zeitservern über `UDP 123` wird ebenfalls auf Standard und Non-Standard aufgeteilt. Der manuelle Lauf archiviert die Eingaben als `anfrage/manuell.json` und den Tufin-Import. Axon-Ivy-Rückmeldungen gehören zum CSV-Modus.

## Tests

GitHub Actions prüft Pull Requests und Pushes auf `main` unter Linux und Windows mit Python 3.12. Die Tests erzeugen CSV- und interaktive Exporte in temporären Ordnern und prüfen die Tufin-Regeln, Rückmeldungen und Archive.

Die gesamte Testsuite lässt sich im Repository lokal ausführen:

```bash
python -m unittest discover -s tests -v
```
