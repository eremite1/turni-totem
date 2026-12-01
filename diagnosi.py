"""Diagnosi una tantum (repository pubblico): stampa solo sigle brevi e durate delle soste, mai turni completi."""
import json, re, sys
from collections import Counter
from datetime import date, datetime, timedelta
import turni
from calcola_mesi import t, festivo

def main():
    tot = turni.Totem()
    if not tot.accedi():
        sys.exit("Accesso non riuscito")
    a, b = date(2026, 8, 25), date.today()
    di, df = a.strftime("%Y-%m-%d 00:00:00"), b.strftime("%Y-%m-%d 23:59:59")
    for matr in turni.matricole_possibili():
        if turni.scarica(tot, "bdrop.aspx?sStatus=0", {"strMatricola": matr, "dataInizio": di, "dataFine": df}):
            tot.matricola = matr; break
    righe = turni.scarica(tot, "bdrop.aspx?sStatus=6", {"strMatricola": tot.matricola, "dataInizio": di, "dataFine": df}) or []
    out = []
    for campo in ("TIPOQUADRODERIVATO", "TIPOTG", "LUOGOINIZIO", "LUOGOFINE"):
        out.append(f"{campo}: " + ", ".join(f"{k}x{n}" for k, n in Counter(str(r.get(campo)) for r in righe).most_common(15)))
    cod = Counter(str(r.get("ATTIVITA_EFFETTIVA")) for r in righe if not re.match(r"^[A-Za-z]\d\d-", str(r.get("ATTIVITA_EFFETTIVA"))) and not re.match(r"^[A-Za-z]\d\d\d--", str(r.get("ATTIVITA_EFFETTIVA"))))
    out.append("codici non-turno: " + ", ".join(f"{k}x{n}" for k, n in cod.most_common(20)))
    cerca = re.compile(r"str|ptur|rlin|rvet", re.I)
    trov = Counter()
    for r in righe:
        for k, v in r.items():
            if cerca.search(str(v)) and k not in ("ID",):
                trov[(k, str(v)[:20])] += 1
    out.append("campi con str/ptur/rlin/rvet: " + "; ".join(f"{k}={v} x{n}" for (k, v), n in trov.most_common(30)))
    # per giorno: numero frazioni, soste in minuti (settembre), senza date
    giorni = {}
    for r in righe:
        if r.get("ORAINIZIO") and r.get("ORAFINE"):
            giorni.setdefault(str(r["DATAATTIVITA"])[:10], []).append((t(r["ORAINIZIO"]), t(r["ORAFINE"]), str(r.get("TIPOTG")), str(r.get("TIPOQUADRODERIVATO"))))
    for mese in ("2026-09", "2026-10", "2026-11"):
        s = []
        for g, fr in sorted(giorni.items()):
            if g[:7] != mese: continue
            fr.sort()
            gaps = [int((x[0] - y[1]).total_seconds() / 60) for y, x in zip(fr, fr[1:])]
            s.append(f"{len(fr)}fr{'F' if festivo(date.fromisoformat(g)) else ''}:{','.join(map(str, gaps))}")
        out.append(f"{mese} giorni(frazioni:soste): " + " | ".join(s))
    open("diagnosi.txt", "w").write("\n".join(out) + "\n")

main()
