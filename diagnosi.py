"""Diagnosi una tantum (repository pubblico): solo sigle e durate in minuti dei straordinari, mai turni."""
import re, sys
from datetime import date
import turni
from calcola_mesi import t, festivo, pagati

def main():
    tot = turni.Totem()
    if not tot.accedi():
        sys.exit("Accesso non riuscito")
    a, b = date(2026, 7, 25), date.today()
    di, df = a.strftime("%Y-%m-%d 00:00:00"), b.strftime("%Y-%m-%d 23:59:59")
    for matr in turni.matricole_possibili():
        if turni.scarica(tot, "bdrop.aspx?sStatus=0", {"strMatricola": matr, "dataInizio": di, "dataFine": df}):
            tot.matricola = matr; break
    righe = turni.scarica(tot, "bdrop.aspx?sStatus=6", {"strMatricola": tot.matricola, "dataInizio": di, "dataFine": df}) or []
    out = []
    giorni = {}
    for r in righe:
        g = str(r["DATAATTIVITA"])[:10]
        giorni.setdefault(g, []).append(r)
    for mese in ("2026-08", "2026-09", "2026-10", "2026-11"):
        out.append(f"== {mese} ==")
        for g in sorted(giorni):
            if g[:7] != mese: continue
            rr = giorni[g]
            if not any(str(r.get("TIPOQUADRODERIVATO")).upper() == "STR" or str(r.get("ATTIVITA_EFFETTIVA")).upper() in ("RLIN", "PTUR", "RVET", "ATUR") for r in rr):
                continue
            desc = []
            for r in sorted(rr, key=lambda r: str(r.get("ORAINIZIO"))):
                if r.get("ORAINIZIO") and r.get("ORAFINE"):
                    m = int(round((t(r["ORAFINE"]) - t(r["ORAINIZIO"])).total_seconds() / 60))
                else:
                    m = None
                cod = str(r.get("ATTIVITA_EFFETTIVA"))
                cod = cod if cod.upper() in ("RLIN", "PTUR", "RVET", "ATUR", "RS", "RP", "RR", "RA") else "turno"
                desc.append(f"{r.get('TIPOQUADRODERIVATO')}/{cod}/{m}")
            out.append(("F " if festivo(date.fromisoformat(g)) else "  ") + " ; ".join(desc))
    open("diagnosi.txt", "w").write("\n".join(out) + "\n")

main()
