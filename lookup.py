"""
Ricerca del turno di un collega (una matricola, un giorno) e invio su ntfy.
Manda codice turno + orari e capolinea. Riusa login e funzioni di turni.py.
Nei log restano solo i NOMI dei campi (schema), mai i dati del collega.
"""

import os
import time

import turni

MAT = os.environ.get("LOOKUP_MATRICOLA", "").strip()
DATA = os.environ.get("LOOKUP_DATA", "").strip()  # formato AAAA-MM-GG
NTFY = os.environ.get("NTFY_TOPIC", "")


def hhmm(v):
    """Minuti dalla mezzanotte -> HH:MM. Se e' gia' una stringa ora, la lascia."""
    try:
        m = int(float(v))
        return f"{m // 60:02d}:{m % 60:02d}"
    except (TypeError, ValueError):
        return str(v or "").strip()


def campo(r, *nomi):
    for n in nomi:
        for k in r:
            if k.upper() == n:
                return r[k]
    return None


def main():
    if not (MAT and DATA):
        print("manca matricola o data")
        return
    t = turni.Totem()
    if not t.accedi():
        turni.ntfy("❌ Totem: accesso non riuscito per la ricerca.", NTFY)
        return
    di = DATA + " 00:00:00"
    df = DATA + " 23:59:59"
    nc = str(int(time.time() * 1000))

    righe0 = turni.scarica(t, "bdrop.aspx?sStatus=0",
                           {"strMatricola": MAT, "dataInizio": di, "dataFine": df, "_nc": nc})
    att = [str(x.get("ATTIVITA_EFFETTIVA") or "").strip() for x in (righe0 or [])
           if str(x.get("DATAATTIVITA") or "")[:10] == DATA]
    cod = " ".join(a for a in att if a)

    righe6 = turni.scarica(t, "bdrop.aspx?sStatus=6",
                           {"strMatricola": MAT, "dataInizio": di, "dataFine": df}) or []
    gg_rows = [r for r in righe6 if str(r.get("DATAATTIVITA") or "")[:10] == DATA]
    if gg_rows:
        print("campi dettaglio:", ",".join(sorted(gg_rows[0].keys())))  # solo schema

    pezzi = []
    for r in gg_rows:
        oi = campo(r, "ORAINIZIO", "ORAINI", "ORA_INIZIO", "ORAINIZIOEFF")
        of = campo(r, "ORAFINE", "ORAFIN", "ORA_FINE", "ORAFINEEFF")
        li = campo(r, "LUOGOINIZIO", "LUOGOINI", "LUOGO_INIZIO")
        lf = campo(r, "LUOGOFINE", "LUOGOFIN", "LUOGO_FINE")
        if oi is not None or of is not None:
            riga = f"{(str(li or '')).strip()} {hhmm(oi)} → {hhmm(of)} {(str(lf or '')).strip()}"
            pezzi.append(" ".join(riga.split()))

    gg = DATA[8:10] + "/" + DATA[5:7]
    testo = f"👤 Matricola {MAT} – {gg}:\n{cod or 'nessun turno pubblicato'}"
    if pezzi:
        testo += "\n" + "\n".join(pezzi)
    turni.ntfy(testo, NTFY)
    print("ok inviato")


if __name__ == "__main__":
    main()
