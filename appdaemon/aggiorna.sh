#!/bin/sh
# Aggiorna sul mini PC i programmi dei turni scaricandoli da GitHub (si lancia dal terminale di Home Assistant).
cd /app_configs/a0d7b954_appdaemon/apps/turni_calendario || { echo "cartella non trovata"; exit 1; }
B=https://raw.githubusercontent.com/eremite1/turni-totem/main/appdaemon/turni_calendario
for f in turni_calendario.py turni_casa.py turni.py chiave_segretaria.pem; do
  curl -fsSL "$B/$f" -o "$f.tmp" || { echo "ERRORE scaricando $f"; rm -f "$f.tmp"; exit 1; }
  n=$(wc -c < "$f.tmp")
  if [ "$n" -lt 500 ]; then echo "ERRORE $f troppo corto ($n)"; rm -f "$f.tmp"; exit 1; fi
done
for f in turni_calendario.py turni_casa.py turni.py chiave_segretaria.pem; do mv "$f.tmp" "$f"; done
echo "AGGIORNATO: $(grep -c LUOGHI turni_calendario.py) capolinea, $(date +%H:%M)"
