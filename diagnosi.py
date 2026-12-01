"""Diagnosi una tantum (repository pubblico): solo durate delle soste vicine ai 120 minuti, senza date ne' turni."""
import sys
from datetime import date
import turni
from calcola_mesi import t, festivo, SIGLE_STR

def main():
    tot = turni.Totem()
    if not tot.accedi():
        sys.exit("Accesso non riuscito")
    a, b = date(2026, 4, 25), date.today()
    di, df = a.strftime("%Y-%m-%d 00:00:00"), b.strftime("%Y-%m-%d 23:59:59")
    for matr in turni.matricole_possibili():
        if turni.scarica(tot, "bdrop.aspx?sStatus=0", {"strMatricola": matr, "dataInizio": di, "dataFine": df}):
            tot.matricola = matr; break
    righe = turni.scarica(tot, "bdrop.aspx?sStatus=6", {"strMatricola": tot.matricola, "dataInizio": di, "dataFine": df}) or []
    giorni = {}
    for r in righe:
        if r.get("ORAINIZIO") and r.get("ORAFINE"):
            giorni.setdefault(str(r["DATAATTIVITA"])[:10], []).append(r)
    out = []
    mesi = {}
    for g, rr in sorted(giorni.items()):
        reg = sorted((t(r["ORAINIZIO"]), t(r["ORAFINE"])) for r in rr
                     if str(r.get("TIPOQUADRODERIVATO")).upper() != "STR" and str(r.get("ATTIVITA_EFFETTIVA")).strip().upper() not in SIGLE_STR)
        ext = sorted((t(r["ORAINIZIO"]), t(r["ORAFINE"])) for r in rr
                     if str(r.get("TIPOQUADRODERIVATO")).upper() == "STR" or str(r.get("ATTIVITA_EFFETTIVA")).strip().upper() in SIGLE_STR)
        for (a1, b1), (a2, b2) in zip(reg, reg[1:]):
            s = int((a2 - b1).total_seconds() / 60)
            if 60 <= s < 400:
                # straordinario infilato nella sosta o attaccato alla frazione precedente/successiva?
                prima = sum(int((f - i).total_seconds() / 60) for i, f in ext if i >= b1 and f <= a2)
                mesi.setdefault(g[:7], []).append(f"{s}" + (f"(str nella sosta {prima})" if prima else ""))
    for m, v in mesi.items():
        out.append(f"{m}: " + ", ".join(sorted(v, key=lambda x: int(x.split('(')[0]))))
    open("diagnosi.txt", "w").write("\n".join(out) + "\n")

main()
