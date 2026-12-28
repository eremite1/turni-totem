"""
LETTORE UNICO DEL TOTEM (gira su GitHub, a intervalli irregolari).

E' l'UNICO sistema che entra nel totem per copiare i turni (tranne la notifica del mattino e lo
"sbiancamento", che restano nel lavoro "Controllo turni totem"). Ogni volta che legge, distribuisce
le stesse informazioni a tutti gli altri, che quindi NON entrano mai nel totem:
  - Home Assistant: pacchetto dei turni sul canale privato della casa;
  - Segretaria (estensione sul PC): copia cifrata;
  - calendario Google: pacchetto compresso sul canale privato "cal-..." (lo legge il programma sul mini PC,
    che ha le chiavi del ponte Google e scrive "orari lavoro");
  - riepilogo mensile (nastri, notturno, straordinari): una volta al giorno dopo le 10.

Per non farsi bloccare: un solo accesso alla volta, a distanza casuale (di giorno 40-110 minuti, di notte
piu' lunga), con pochi secondi di pausa casuale prima di entrare. Ogni lavoro GitHub parte da un indirizzo
diverso. Se il totem rifiuta l'accesso, aspetta sempre di piu' e ti avvisa sul telefono.
"""
import base64
import hashlib
import json
import os
import random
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
DURATA_MAX_S = int(os.environ.get("DURATA_MAX_MIN", "335")) * 60    # il lavoro GitHub dura al massimo 6 ore
GIORNI_INDIETRO, GIORNI_AVANTI = 14, 21
LIMITE_BYTE = 3800
STORICO = os.environ.get("STORICO", "") == "si"       # una volta sola: tutti i mesi passati da luglio 2024
UNA_VOLTA = os.environ.get("UNA_VOLTA", "") == "si"   # prova a mano: una sola lettura e basta


def _sigla(prefisso):
    return prefisso + hashlib.sha256(CANALE.encode()).hexdigest()[:40]


TOPIC_CAL, TOPIC_RIEP = _sigla("cal-"), _sigla("riep-")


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


def intervallo_min():
    """Distanza casuale (minuti) fino alla prossima lettura: mai a ritmo fisso."""
    ora = datetime.now(ROMA).hour
    return random.uniform(100, 200) if (ora >= 23 or ora < 5) else random.uniform(40, 110)


def impacchetta(dati):
    return base64.b64encode(zlib.compress(json.dumps(dati, ensure_ascii=False, separators=(",", ":")).encode("utf-8"), 9)).decode()


def pacchetto_calendario(letti, totem, oggi, turni, casa):
    """Per ogni giorno: testo, orari/luoghi gia' calcolati, e (se c'e' un cambio concordato) il turno del collega."""
    mia = str(totem.matricola)
    giorni = {}
    for iso in sorted(letti):
        v = letti[iso]
        d = v.get("dati", {})
        voce = {"x": v.get("testo", ""), "t": casa.orari_e_luoghi(d)}
        conc = None
        for i in range(6):
            st = d.get(f"colore.status#{i}", "").lower()
            if d.get(f"colore.seq#{i}") == "7" and any(s in st for s in ("concordat", "inv bdrop", "accettat")):
                conc = i
                break
        if conc is not None:
            voce["c"] = 1
            if iso >= oggi.isoformat():
                altri = [str(d.get(f"colore.{k}#{conc}", "")) for k in ("matricola", "matricola2")]
                altri = [m for m in altri if m and m != mia]
                if altri:
                    totem.matricola = altri[0]
                    try:
                        r = turni.leggi_giorni(totem, [datetime.fromisoformat(iso).date()])
                    except Exception as e:  # noqa: BLE001
                        r = None
                        print("collega non leggibile:", e)
                    finally:
                        totem.matricola = mia
                    pv = (r or {}).get(iso)
                    if pv and (pv.get("testo") or "").strip():
                        voce["cc"] = {"m": altri[0], "x": pv["testo"], "t": casa.orari_e_luoghi(pv.get("dati", {}))}
        giorni[iso] = voce
    testo = impacchetta({"v": 2, "g": giorni})
    for iso in sorted(giorni, reverse=True):          # se troppo lungo tolgo i giorni piu' lontani
        if len(testo) <= LIMITE_BYTE or len(giorni) <= 7:
            break
        giorni.pop(iso)
        testo = impacchetta({"v": 2, "g": giorni})
    return testo, len(giorni)


def giro(totem=None):
    """Una lettura completa (con una sessione gia' aperta, se data). True se riuscita."""
    import turni  # noqa: E402
    import turni_casa  # noqa: E402
    oggi = datetime.now(ROMA).date()
    giorni = [oggi + timedelta(days=d) for d in range(-GIORNI_INDIETRO, GIORNI_AVANTI + 1)]
    if totem is None:
        totem = turni.Totem()
        if not totem.accedi():
            print("Accesso al totem non riuscito")
            return False
    letti = turni.leggi_giorni(totem, giorni)
    if not letti:
        print("Il totem non ha restituito turni")
        return False
    # 1) calendario
    cal, n_cal = pacchetto_calendario(letti, totem, oggi, turni, turni_casa)
    r = requests.post(f"https://ntfy.sh/{TOPIC_CAL}", data=cal.encode(),
                      headers={"Title": "casa-calendario", "Priority": "min"}, timeout=30)
    print(f"Calendario: {n_cal} giorni, {len(cal)} byte, risposta {r.status_code}")
    # 2) Home Assistant + Segretaria
    parte = {k: v for k, v in letti.items()
             if oggi - timedelta(days=1) <= datetime.fromisoformat(k).date() <= oggi + timedelta(days=turni_casa.GIORNI_AVANTI)}
    testo, n = turni_casa.costruisci(parte, oggi)
    r = requests.post(f"https://ntfy.sh/{CANALE}", data=testo.encode("utf-8"),
                      headers={"Title": "casa-turni", "Tags": "house", "Priority": "min"}, timeout=30)
    print(f"Home Assistant: {n} giorni, risposta {r.status_code}")
    try:
        turni_casa.manda_segretaria(testo)
    except Exception as e:  # noqa: BLE001
        print("Segretaria non riuscita:", e)
    # 3) riepilogo mensile, una volta al giorno dopo le 10
    try:
        if datetime.now(ROMA).hour >= 10 and not any(time.time() - m["time"] < 11 * 3600 for m in messaggi(TOPIC_RIEP, "12h")):
            import calcola_mesi  # noqa: E402
            rie = calcola_mesi.calcola(totem, oggi)
            r = requests.post(f"https://ntfy.sh/{TOPIC_RIEP}", data=impacchetta(rie).encode(),
                              headers={"Title": "casa-riepilogo", "Priority": "min"}, timeout=30)
            print(f"Riepilogo mensile: {len(rie['mesi'])} mesi, risposta {r.status_code}")
    except Exception as e:  # noqa: BLE001
        print("Riepilogo non riuscito:", e)
    return True


def storico():
    """Una volta sola: legge dal totem i mesi da luglio 2024 a 15 giorni fa e li lascia, un messaggio per mese,
    sul canale "sto-...". Il programma sul mini PC li scrive nel calendario (capolinea compresi)."""
    import turni  # noqa: E402
    import turni_casa  # noqa: E402
    from datetime import date
    topic = _sigla("sto-")
    oggi = datetime.now(ROMA).date()
    fine_tot = oggi - timedelta(days=GIORNI_INDIETRO + 1)
    totem = turni.Totem()
    if not totem.accedi():
        sys.exit("Accesso al totem non riuscito")
    g, mesi = date(2024, 7, 1), 0
    while g <= fine_tot:
        fine = min(date(g.year + (g.month == 12), g.month % 12 + 1, 1) - timedelta(days=1), fine_tot)
        giorni = [g + timedelta(days=i) for i in range((fine - g).days + 1)]
        letti = turni.leggi_giorni(totem, giorni)
        if letti is None:   # sessione scaduta: rientro
            totem = turni.Totem()
            totem.accedi()
            letti = turni.leggi_giorni(totem, giorni)
        letti = letti or {}
        ym = g.strftime("%Y-%m")
        pack = {"v": 2, "m": ym, "g": {iso: {"x": v.get("testo", ""), "t": turni_casa.orari_e_luoghi(v.get("dati", {}))}
                                       for iso, v in letti.items() if (v.get("testo") or "").strip()}}
        r = requests.post(f"https://ntfy.sh/{topic}", data=impacchetta(pack).encode(),
                          headers={"Title": f"casa-storico-{ym}", "Priority": "min"}, timeout=30)
        print(f"Storico {ym}: {len(pack['g'])} giorni con turno, risposta {r.status_code}")
        mesi += 1
        g = fine + timedelta(days=1)
        time.sleep(random.uniform(20, 70))
    print(f"Storico finito: {mesi} mesi")


def main():
    if STORICO:
        return storico()
    if not CANALE:
        sys.exit("Secret NTFY_TOPIC_CASA non impostato")
    inizio = time.time()
    # al cambio di lavoro: aspetto che sia passata la distanza casuale dall'ultima lettura
    try:
        ultimi = messaggi(TOPIC_CAL, "12h")
        eta = (time.time() - ultimi[-1]["time"]) / 60 if ultimi else 9999
    except Exception as e:  # noqa: BLE001
        print("canale non leggibile:", e)
        eta = 9999
    pausa = 3.0 if UNA_VOLTA else max(0.0, intervallo_min() - eta) * 60 + random.uniform(5, 150)
    attese_fallite, avvisato, riuscite = 0, False, 0
    while True:
        if time.time() - inizio + pausa > DURATA_MAX_S:
            break
        print(f"Pausa {pausa / 60:.0f} minuti")
        time.sleep(pausa)
        try:
            ultimi = messaggi(TOPIC_CAL, "12h")
            if not UNA_VOLTA and ultimi and (time.time() - ultimi[-1]["time"]) / 60 < 30:
                print("Calendario appena aggiornato dal controllo ogni minuto: salto questa lettura")
                pausa = random.uniform(10, 25) * 60
                continue
        except Exception as e:  # noqa: BLE001
            print("canale non leggibile:", e)
        try:
            ok = giro()
        except Exception as e:  # noqa: BLE001
            print(f"Errore: {type(e).__name__}: {e}")
            ok = False
        if UNA_VOLTA:
            sys.exit(0 if ok else 1)
        if ok:
            riuscite += 1
            if avvisato:
                avvisa("✅ Totem di nuovo raggiungibile", "Il lettore dei turni e' tornato a funzionare.")
            attese_fallite, avvisato = 0, False
            pausa = intervallo_min() * 60 + random.uniform(5, 150)
        else:
            attese_fallite += 1
            if attese_fallite >= 3 and not avvisato:
                avvisa("⚠️ Totem non raggiungibile",
                       "Il lettore dei turni non riesce a entrare nel totem da 3 tentativi di fila (blocco o guasto). "
                       "Aspetta di piu' tra un tentativo e l'altro.")
                avvisato = True
            pausa = min(240.0, 45.0 * 2 ** (attese_fallite - 1)) * 60 + random.uniform(5, 300)
    if riuscite == 0:
        sys.exit("Nessuna lettura riuscita in questo giro")


if __name__ == "__main__":
    main()
