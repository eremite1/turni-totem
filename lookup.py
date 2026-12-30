"""
Ricerca del turno di un collega (una matricola, un giorno) e invio su ntfy.
Riusa il login e le funzioni di turni.py. Non scrive la matricola nei log.
"""

import os
import time

import turni

MAT = os.environ.get("LOOKUP_MATRICOLA", "").strip()
DATA = os.environ.get("LOOKUP_DATA", "").strip()  # formato AAAA-MM-GG
NTFY = os.environ.get("NTFY_TOPIC", "")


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
    righe = turni.scarica(t, "bdrop.aspx?sStatus=0",
                          {"strMatricola": MAT, "dataInizio": di, "dataFine": df,
                           "_nc": str(int(time.time() * 1000))})
    att = [str(x.get("ATTIVITA_EFFETTIVA") or "").strip() for x in (righe or [])
           if str(x.get("DATAATTIVITA") or "")[:10] == DATA]
    cod = " ".join(a for a in att if a)
    gg = DATA[8:10] + "/" + DATA[5:7]
    turni.ntfy(f"👤 Matricola {MAT} – {gg}:\n{cod or 'nessun turno pubblicato'}", NTFY)
    print("ok inviato")


if __name__ == "__main__":
    main()
