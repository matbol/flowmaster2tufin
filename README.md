# Tufin-Import

Im Skriptordner mit Python 3 ausführen. Für eigene Stationslisten `stationen.csv` durch den eigenen CSV-Dateinamen ersetzen.

```bash
python tufin_import.py stationen.csv -o tufin_import.tsv
```

Den Inhalt von `tufin_import.tsv` kopieren und in einer leeren Tufin-Zugriffsanforderung unter **Advanced Options → Paste from Excel** einfügen.

Jeder Aufruf legt neben der TSV einen eigenen Ordner unter `archiv/` an. Er enthält die Originalanfrage, den Tufin-Import, beide vorbereiteten Rückmeldungen und ein ZIP mit diesen vier Dateien.

- Nach Antragstellung `axon_ivy/01_beantragt.csv` in Axon Ivy einspielen. `FCR beantragt` ist auf `1` gesetzt.
- Nach Genehmigung `axon_ivy/02_erledigt.csv` einspielen. Beide Statusfelder sind auf `1` gesetzt.

Nur die Leitstellen-FWA-Regeln enthalten ASDU-Kommentare.

Mit `--anwendungszweck` fragt das Skript nach dem Archivnamen-Zusatz. Bei Eingabe von `smartM2M` heißen Laufordner und ZIP beispielsweise `20261130T102554_smartM2M` und `20261130T102554_smartM2M.zip`. Ohne Option oder bei leerer Eingabe gilt der bisherige Standard. Der Zeitstempel verwendet UTC.
