"""Diagnosi una tantum (repository pubblico): solo totali per mese, confrontati con le buste vere."""
import sys
from datetime import date, timedelta
import turni
from calcola_mesi import t, festivo, SIGLE_STR

BUSTA = {"2026-01": (5, 3, 0), "2026-02": (4, 4, 0), "2026-03": (7, 10, 0), "2026-04": (11, 6, 2), "2026-05": (11, 2, 4),
         "2026-06": (10, 6, 0), "2026-07": (4, 5, 1), "2026-08": (9, 2, 1), "2026-09": (4, 11, 0), "2026-10": (8, 3, 1)}


def main():
    tot = turni.Totem()
    if not tot.accedi():
        sys.exit("Accesso non riuscito")
    righe = []
    d = date(2026, 1, 1)
    fine = date(2026, 11, 1)
    while d <= fine:
        f = min(fine, d + timedelta(days=30))
        di, df = d.strftime("%Y-%m-%d 00:00:00"), f.strftime("%Y-%m-%d 23:59:59")
        for matr in ([tot.matricola] if tot.matricola else turni.matricole_possibili()):
            if turni.scarica(tot, "bdrop.aspx?sStatus=0", {"strMatricola": matr, "dataInizio": di, "dataFine": df}):
                tot.matricola = matr; break
        righe += turni.scarica(tot, "bdrop.aspx?sStatus=6", {"strMatricola": tot.matricola, "dataInizio": di, "dataFine": df}) or []
        d = f + timedelta(days=1)
    giorni = {}
    for r in righe:
        if r.get("ORAINIZIO") and r.get("ORAFINE"):
            giorni.setdefault(str(r["DATAATTIVITA"])[:10], []).append(r)
    soste = []  # (mese, minuti, giorno_attivita, fine_prima, inizio_seconda)
    for g, rr in sorted(giorni.items()):
        reg = sorted(set((t(r["ORAINIZIO"]), t(r["ORAFINE"])) for r in rr
                     if str(r.get("TIPOQUADRODERIVATO")).upper() != "STR" and str(r.get("ATTIVITA_EFFETTIVA")).strip().upper() not in SIGLE_STR))
        for (a1, b1), (a2, b2) in zip(reg, reg[1:]):
            soste.append((g[:7], (a2 - b1).total_seconds() / 60, date.fromisoformat(g), b1, a2))

    def fest(rule, g, b1, a2):
        if rule == "giorno": return festivo(g)
        if rule == "fine1": return festivo(b1.date())
        if rule == "inizio2": return festivo(a2.date())
        if rule == "una": return festivo(b1.date()) or festivo(a2.date()) or festivo(g)
        if rule == "tutte": return festivo(b1.date()) and festivo(a2.date())

    out = []
    for rule in ("giorno", "fine1", "inizio2", "una", "tutte"):
        for soglia in (120, 121, 122, 123, 125):
            err = 0
            dett = []
            for m, bus in BUSTA.items():
                n30 = n32 = n45 = 0
                for mm, s, g, b1, a2 in soste:
                    if mm != m or s < 60: continue
                    if fest(rule, g, b1, a2): n45 += 1
                    elif s >= soglia: n32 += 1
                    else: n30 += 1
                e = abs(n30 - bus[0]) + abs(n32 - bus[1]) + abs(n45 - bus[2])
                err += e
                dett.append(f"{m[5:]}:{n30}/{n32}/{n45}")
            out.append(f"regola festivo={rule} soglia>={soglia}: errore totale {err}  " + " ".join(dett))
    open("diagnosi.txt", "w").write("\n".join(out) + "\n")

main()
