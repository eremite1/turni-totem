"""Calcola dai turni del totem, mese per mese: nastri 30 / 32 / 45 e minuti di notturno.
Regole date dall'utente:
- nastro 30 = sosta tra due frazioni da 60 a 119 minuti; nastro 32 = sosta da 120 minuti in su;
- nastro 45 = nastro fatto in una domenica o in un festivo;
- notturno = minuti lavorati tra le 22:00 e le 04:00.
Il repository e' pubblico: nel riepilogo finiscono SOLO i totali del mese (numeri), nessun turno."""
import json, os, sys
from datetime import date, datetime, timedelta
import turni

DA = date.fromisoformat(os.environ.get("DA", "2026-01-01"))


def pasqua(anno):
    a, b, c = anno % 19, anno // 100, anno % 100
    d, e = b // 4, b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    mese = (h + l - 7 * m + 114) // 31
    giorno = (h + l - 7 * m + 114) % 31 + 1
    return date(anno, mese, giorno)


def festivo(d):
    if d.weekday() == 6:
        return True
    fissi = {(1, 1), (1, 6), (4, 25), (5, 1), (6, 2), (6, 29), (8, 15), (11, 1), (12, 8), (12, 25), (12, 26)}
    return (d.month, d.day) in fissi or d == pasqua(d.year) + timedelta(days=1)


def t(s):
    return datetime.fromisoformat(str(s)[:19])


def minuti_notturni(ini, fin):
    tot = 0
    d = ini.date() - timedelta(days=1)
    while d <= fin.date():
        a = datetime.combine(d, datetime.min.time()).replace(hour=22)
        b = datetime.combine(d + timedelta(days=1), datetime.min.time()).replace(hour=4)
        lo, hi = max(a, ini), min(b, fin)
        if hi > lo:
            tot += (hi - lo).total_seconds() / 60
        d += timedelta(days=1)
    return round(tot)


def main():
    tot = turni.Totem()
    if not tot.accedi():
        sys.exit("Accesso al totem non riuscito")
    righe = []
    d = DA
    fine = date.today() + timedelta(days=21)
    while d <= fine:
        f = min(fine, d + timedelta(days=30))
        di, df = d.strftime("%Y-%m-%d 00:00:00"), f.strftime("%Y-%m-%d 23:59:59")
        for matr in ([tot.matricola] if tot.matricola else turni.matricole_possibili()):
            tu = turni.scarica(tot, "bdrop.aspx?sStatus=0", {"strMatricola": matr, "dataInizio": di, "dataFine": df})
            if tu:
                tot.matricola = matr
                break
        if tot.matricola:
            righe += turni.scarica(tot, "bdrop.aspx?sStatus=6", {"strMatricola": tot.matricola, "dataInizio": di, "dataFine": df}) or []
        d = f + timedelta(days=1)
    # frazioni uniche per giorno (tolgo eventuali righe doppie)
    giorni = {}
    for r in righe:
        if not r.get("ORAINIZIO") or not r.get("ORAFINE"):
            continue
        g = str(r["DATAATTIVITA"])[:10]
        giorni.setdefault(g, set()).add((str(r["ORAINIZIO"])[:19], str(r["ORAFINE"])[:19]))
    mesi = {}
    for g, frazioni in sorted(giorni.items()):
        giorno = date.fromisoformat(g)
        m = mesi.setdefault(g[:7], {"nastri30": 0, "nastri32": 0, "nastri45": 0, "notturno_min": 0, "giorni_lavorati": 0})
        fr = sorted((t(a), t(b)) for a, b in frazioni)
        m["giorni_lavorati"] += 1
        for ini, fin in fr:
            m["notturno_min"] += minuti_notturni(ini, fin)
        for (a1, b1), (a2, b2) in zip(fr, fr[1:]):
            sosta = (a2 - b1).total_seconds() / 60
            if sosta >= 60:
                if festivo(giorno):
                    m["nastri45"] += 1
                elif sosta >= 120:
                    m["nastri32"] += 1
                else:
                    m["nastri30"] += 1
    json.dump({"aggiornato": datetime.now().isoformat(timespec="minutes"), "mesi": mesi},
              open("riepilogo.json", "w"), indent=1)
    print("Fatto: mesi", len(mesi))


if __name__ == "__main__":
    main()
