"""
Ricerca del turno di uno o piu' colleghi (matricole, un giorno) e invio su ntfy.
Manda codice turno + orari e capolinea. Un solo accesso per tutte le matricole.
Nei log restano solo i NOMI dei campi (schema), mai i dati dei colleghi.
"""

import os
import re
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


def turno_di(t, matricola, di, df):
    """Ritorna il testo (codice + pezzi con orari) per una matricola/giorno."""
    righe0 = turni.scarica(t, "bdrop.aspx?sStatus=0",
                           {"strMatricola": matricola, "dataInizio": di, "dataFine": df,
                            "_nc": str(int(time.time() * 1000))})
    att = [str(x.get("ATTIVITA_EFFETTIVA") or "").strip() for x in (righe0 or [])
           if str(x.get("DATAATTIVITA") or "")[:10] == DATA]
    cod = " ".join(a for a in att if a)

    righe6 = turni.scarica(t, "bdrop.aspx?sStatus=6",
                           {"strMatricola": matricola, "dataInizio": di, "dataFine": df}) or []
    pezzi = []
    for r in righe6:
        if str(r.get("DATAATTIVITA") or "")[:10] != DATA:
            continue
        oi = campo(r, "ORAINIZIO", "ORAINI", "ORA_INIZIO")
        of = campo(r, "ORAFINE", "ORAFIN", "ORA_FINE")
        li = campo(r, "LUOGOINIZIO", "LUOGOINI")
        lf = campo(r, "LUOGOFINE", "LUOGOFIN")
        if oi is not None or of is not None:
            pezzi.append(" ".join(f"{str(li or '')} {hhmm(oi)} → {hhmm(of)} {str(lf or '')}".split()))

    riga = f"• {matricola}: {cod or 'nessun turno'}"
    if pezzi:
        riga += "\n   " + "\n   ".join(pezzi)
    return riga


def main():
    matricole = [m for m in re.split(r"[\s,;]+", MAT) if m][:15]
    if not (matricole and DATA):
        print("manca matricola o data")
        return
    t = turni.Totem()
    if not t.accedi():
        turni.ntfy("❌ Totem: accesso non riuscito per la ricerca.", NTFY)
        return
    di = DATA + " 00:00:00"
    df = DATA + " 23:59:59"
    blocchi = [turno_di(t, m, di, df) for m in matricole]
    gg = DATA[8:10] + "/" + DATA[5:7]
    turni.ntfy(f"👤 Turni del {gg}:\n" + "\n".join(blocchi), NTFY)
    print(f"ok inviato ({len(matricole)} matricole)")


if __name__ == "__main__":
    main()
