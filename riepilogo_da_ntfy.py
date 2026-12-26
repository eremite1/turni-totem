"""
Pubblica il riepilogo mensile (nastri, notturno, straordinari) nel ramo "riepilogo".
NON accede al totem: il calcolo lo fa il programma unico sul mini PC (AppDaemon), con lo stesso accesso
che usa per il calendario, e manda il risultato (solo numeri, compresso) a un canale privato.
Qui lo si legge e lo si salva in riepilogo.json. Il repository e' pubblico: solo totali, nessun turno.
"""
import base64
import hashlib
import json
import os
import sys
import zlib

import requests

CANALE = os.environ.get("NTFY_TOPIC_CASA", "").strip()


def main():
    if not CANALE:
        sys.exit("Secret NTFY_TOPIC_CASA non impostato")
    topic = "riep-" + hashlib.sha256(CANALE.encode()).hexdigest()[:40]
    r = requests.get(f"https://ntfy.sh/{topic}/json?poll=1&since=30h", timeout=30)
    r.raise_for_status()
    ultimo = ""
    for riga in r.text.splitlines():
        try:
            m = json.loads(riga)
        except ValueError:
            continue
        if m.get("event") == "message" and m.get("message"):
            ultimo = m["message"]
    if not ultimo:
        sys.exit("Nessun riepilogo nelle ultime 30 ore")
    dati = json.loads(zlib.decompress(base64.b64decode(ultimo)))
    with open("riepilogo.json", "w") as f:
        json.dump(dati, f, indent=1)
    print("Riepilogo pubblicato: mesi", len(dati.get("mesi", {})))


if __name__ == "__main__":
    main()
