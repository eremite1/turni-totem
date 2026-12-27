"""
SENTINELLA + RISERVA dei turni (gira su GitHub ogni mezz'ora, ai minuti 20 e 50).

Il lettore normale e' il programma sul mini PC (AppDaemon): ogni mezz'ora legge il totem e manda
un pacchetto di turni al canale privato della casa.
Questo lavoro NON entra nel totem finche' il mini PC e' vivo:
  - mini PC vivo (ultimo pacchetto recente): rimanda cifrata la copia per la Segretaria e basta;
  - mini PC muto (nessun pacchetto da piu' di 75 minuti: spento o senza rete): fa lui il lavoro,
    cioe' legge il totem, manda il pacchetto a Home Assistant e la copia alla Segretaria,
    e (dopo le 10) calcola nastri/notturno/straordinari. Ti avvisa UNA volta sul telefono;
    avvisa anche quando il mini PC torna.
I pacchetti della riserva portano il titolo "casa-turni-riserva", cosi' non si confondono con quelli del mini PC.
(Il calendario Google lo scrive solo il mini PC.)
"""
import base64
import hashlib
import json
import os
import sys
import time
import zlib
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import requests

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "appdaemon", "turni_calendario"))

CANALE = os.environ.get("NTFY_TOPIC_CASA", "").strip()
AVVISI = os.environ.get("NTFY_TOPIC", "").strip()
ROMA = ZoneInfo("Europe/Rome")
SOGLIA_MIN = 75          # il mini PC scrive ogni 30 minuti: oltre 75 e' muto
TITOLO_RISERVA = "casa-turni-riserva"
PROVA = os.environ.get("FORZA_RISERVA", "") == "si"   # prova a mano: finge il mini PC muto, senza avvisi


def messaggi(topic, durata):
    r = requests.get(f"https://ntfy.sh/{topic}/json?poll=1&since={durata}", timeout=30)
    r.raise_for_status()
    out = []
    for riga in r.text.splitlines():
        try:
            m = json.loads(riga)
        except ValueError:
            continue
        if m.get("event") == "message":
            out.append(m)
    return out


def avvisa(titolo, testo):
    if not AVVISI:
        return
    try:
        requests.post(f"https://ntfy.sh/{AVVISI}", data=testo.encode("utf-8"),
                      headers={"Title": titolo.encode("utf-8"), "Tags": "warning"}, timeout=30)
    except Exception as e:  # noqa: BLE001
        print("avviso non riuscito:", e)


def main():
    if not CANALE:
        sys.exit("Secret NTFY_TOPIC_CASA non impostato")
    adesso = time.time()
    tutti = [m for m in messaggi(CANALE, "12h") if m.get("message", "").startswith('{"v":1')]
    del_minipc = [m for m in tutti if not str(m.get("title", "")).startswith(TITOLO_RISERVA)]
    della_riserva = [m for m in tutti if m.get("title") == TITOLO_RISERVA]
    eta_min = (adesso - del_minipc[-1]["time"]) / 60 if del_minipc else 9999
    from turni_casa import manda_segretaria  # noqa: E402

    if eta_min <= SOGLIA_MIN and not PROVA:
        print(f"Mini PC vivo (ultimo pacchetto {eta_min:.0f} minuti fa): copia per la Segretaria e basta")
        manda_segretaria(del_minipc[-1]["message"])
        if della_riserva and (adesso - della_riserva[-1]["time"]) / 60 < 50:
            avvisa("✅ Mini PC di nuovo attivo", "I turni tornano a essere letti dal mini PC. La riserva su GitHub si e' fermata.")
        return

    print(f"Mini PC MUTO (ultimo pacchetto {eta_min:.0f} minuti fa): lavora la riserva")
    if not PROVA and not (della_riserva and (adesso - della_riserva[-1]["time"]) / 60 < 100):
        avvisa("⚠️ Mini PC non risponde",
               "Da piu' di un'ora non arrivano turni dal mini PC (spento, senza rete, oppure il totem non lo fa piu' entrare). "
               "Per ora li legge GitHub (Home Assistant e Segretaria). Il calendario Google resta fermo.")
    import turni  # noqa: E402
    import turni_casa  # noqa: E402
    oggi = datetime.now(ROMA).date()
    giorni = [oggi + timedelta(days=d) for d in range(-14, 22)]
    totem = turni.Totem()
    if not totem.accedi():
        sys.exit("Accesso al totem non riuscito")
    letti = turni.leggi_giorni(totem, giorni)
    if not letti:
        sys.exit("Il totem non ha restituito turni")
    parte = {k: v for k, v in letti.items()
             if oggi - timedelta(days=1) <= datetime.fromisoformat(k).date() <= oggi + timedelta(days=turni_casa.GIORNI_AVANTI)}
    testo, n = turni_casa.costruisci(parte, oggi)
    r = requests.post(f"https://ntfy.sh/{CANALE}", data=testo.encode("utf-8"),
                      headers={"Title": TITOLO_RISERVA + ("-prova" if PROVA else ""), "Tags": "house", "Priority": "min"}, timeout=30)
    print(f"Pacchetto mandato a Home Assistant: {n} giorni, risposta {r.status_code}")
    manda_segretaria(testo)

    # riepilogo mensile: una volta al giorno, dopo le 10, solo se il mini PC non l'ha fatto
    if datetime.now(ROMA).hour >= 10:
        topic = "riep-" + hashlib.sha256(CANALE.encode()).hexdigest()[:40]
        if not any(adesso - m["time"] < 20 * 3600 for m in messaggi(topic, "24h")):
            import calcola_mesi  # noqa: E402
            rie = calcola_mesi.calcola(totem, oggi)
            z = base64.b64encode(zlib.compress(json.dumps(rie, separators=(",", ":")).encode())).decode()
            r = requests.post(f"https://ntfy.sh/{topic}", data=z.encode(),
                              headers={"Title": "casa-riepilogo", "Priority": "min"}, timeout=30)
            print(f"Riepilogo mensile: {len(rie['mesi'])} mesi, risposta {r.status_code}")


if __name__ == "__main__":
    main()
