"""Ore settimana per settimana (lunedi-domenica) dal totem, solo numeri aggregati:
- ore lavorate = somma delle frazioni regolari del giorno (prima + seconda + eventuale terza);
- ore di impegno = dall'inizio della prima frazione alla fine dell'ultima (sosta compresa).
Si contano solo i giorni gia' lavorati (da ieri indietro). Il repository e' pubblico: nel risultato finiscono SOLO
numeri aggregati per mese, nessun turno, linea o orario."""
import json, os, sys
from datetime import date, datetime, timedelta
import turni

SIGLE_STR = {"PTUR", "RLIN", "RVET", "ATUR"}
DA = date.fromisoformat(os.environ.get("DA", "2024-07-22"))


def t(s):
    return datetime.fromisoformat(str(s)[:19])


def main():
    tot = turni.Totem()
    if not tot.accedi():
        sys.exit("Accesso al totem non riuscito")
    righe = []
    d = DA
    fine = date.today()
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
    ordinari, straord = {}, {}
    for r in righe:
        if not r.get("ORAINIZIO") or not r.get("ORAFINE"):
            continue
        g = str(r["DATAATTIVITA"])[:10]
        voce = (str(r["ORAINIZIO"])[:19], str(r["ORAFINE"])[:19])
        extra = str(r.get("TIPOQUADRODERIVATO")).upper() == "STR" or str(r.get("ATTIVITA_EFFETTIVA")).strip().upper() in SIGLE_STR
        (straord if extra else ordinari).setdefault(g, set()).add(voce)
    sett = {}
    for g in sorted(set(ordinari) | set(straord)):
        giorno = date.fromisoformat(g)
        if giorno >= date.today():
            continue
        fr = sorted((t(a), t(b)) for a, b in ordinari.get(g, set()))
        ore_ord = sum((b - a).total_seconds() for a, b in fr) / 3600
        tutte = sorted(fr + [(t(a), t(b)) for a, b in straord.get(g, set())])
        uniti = []
        for ini, fin in tutte:
            if uniti and ini <= uniti[-1][1]:
                uniti[-1] = (uniti[-1][0], max(uniti[-1][1], fin))
            else:
                uniti.append((ini, fin))
        ore_tot = sum((b - a).total_seconds() for a, b in uniti) / 3600
        lun = (giorno - timedelta(days=giorno.weekday())).isoformat()
        w = sett.setdefault(lun, {"giorni": 0, "ore_ordinarie": 0.0, "ore_con_straord": 0.0})
        w["giorni"] += 1
        w["ore_ordinarie"] += ore_ord
        w["ore_con_straord"] += ore_tot
    for w in sett.values():
        w["ore_ordinarie"] = round(w["ore_ordinarie"], 2)
        w["ore_con_straord"] = round(w["ore_con_straord"], 2)
    json.dump({"aggiornato": datetime.now().isoformat(timespec="minutes"), "settimane": sett},
              open("ore_settimane.json", "w"), indent=1)
    print("Fatto: settimane", len(sett))


if __name__ == "__main__":
    main()
