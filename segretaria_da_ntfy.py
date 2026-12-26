"""
Copia CIFRATA dei turni per la Segretaria (estensione sul PC di casa).

NON accede al totem: prende l'ultimo pacchetto di turni che il programma unico sul mini PC
(AppDaemon) ha gia' mandato al canale privato della casa, lo cifra e lo rimanda al canale della Segretaria.
Cosi' il totem viene letto da UN solo sistema.
"""
import json
import os
import sys

import requests

from turni_casa import manda_segretaria

TOPIC = os.environ.get("NTFY_TOPIC_CASA", "").strip()


def main():
    if not TOPIC:
        print("Secret NTFY_TOPIC_CASA non impostato: niente da fare")
        return
    r = requests.get(f"https://ntfy.sh/{TOPIC}/json?poll=1&since=12h", timeout=30)
    r.raise_for_status()
    ultimo = ""
    for riga in r.text.splitlines():
        try:
            m = json.loads(riga)
        except ValueError:
            continue
        if m.get("event") == "message" and m.get("message", "").startswith('{"v":1'):
            ultimo = m["message"]
    if not ultimo:
        print("Nessun pacchetto di turni trovato nelle ultime 12 ore")
        sys.exit(1)
    manda_segretaria(ultimo)


if __name__ == "__main__":
    main()
