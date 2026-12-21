"""Calcola dai turni del totem, mese per mese, le ore medie di lavoro al giorno:
- ore lavorate = somma delle frazioni regolari del giorno (prima + seconda + eventuale terza);
- ore di impegno = dall'inizio della prima frazione alla fine dell'ultima (sosta compresa).
Si contano solo i giorni gia' lavorati (da ieri indietro). Il repository e' pubblico: nel risultato finiscono SOLO
numeri aggregati per mese, nessun turno, linea o orario."""
import json, os, sys
from datetime import date, datetime, timedelta
import turni

SIGLE_STR = {"PTUR", "RLIN", "RVET", "ATUR"}
DA = date.fromisoformat(os.environ.get("DA", "2026-06-21"))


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
    mesi = {}
    for g in sorted(ordinari):
        giorno = date.fromisoformat(g)
        if giorno >= date.today():
            continue
        fr = sorted((t(a), t(b)) for a, b in ordinari[g])
        lavorate = sum((b - a).total_seconds() for a, b in fr) / 3600
        impegno = (fr[-1][1] - fr[0][0]).total_seconds() / 3600
        # con gli straordinari: unisco tutto e conto una volta sola
        tutte = sorted(fr + [(t(a), t(b)) for a, b in straord.get(g, set())])
        uniti = []
        for ini, fin in tutte:
            if uniti and ini <= uniti[-1][1]:
                uniti[-1] = (uniti[-1][0], max(uniti[-1][1], fin))
            else:
                uniti.append((ini, fin))
        lav_str = sum((b - a).total_seconds() for a, b in uniti) / 3600
        imp_str = (uniti[-1][1] - uniti[0][0]).total_seconds() / 3600
        m = mesi.setdefault(g[:7], {"giorni": 0, "giorni_2_frazioni_o_piu": 0, "ore_lavorate": 0.0, "ore_impegno": 0.0,
                                    "ore_lavorate_con_straord": 0.0, "ore_impegno_con_straord": 0.0})
        m["giorni"] += 1
        m["giorni_2_frazioni_o_piu"] += 1 if len(fr) > 1 else 0
        m["ore_lavorate"] += lavorate
        m["ore_impegno"] += impegno
        m["ore_lavorate_con_straord"] += lav_str
        m["ore_impegno_con_straord"] += imp_str
    totale = {k: sum(m[k] for m in mesi.values()) for k in
              ("giorni", "giorni_2_frazioni_o_piu", "ore_lavorate", "ore_impegno", "ore_lavorate_con_straord", "ore_impegno_con_straord")}
    n = totale["giorni"] or 1
    medie = {k.replace("ore_", "media_"): round(totale[k] / n, 2) for k in totale if k.startswith("ore_")}
    for m in mesi.values():
        for k in list(m):
            if k.startswith("ore_"):
                m[k] = round(m[k], 2)
    json.dump({"aggiornato": datetime.now().isoformat(timespec="minutes"), "da": DA.isoformat(),
               "mesi": mesi, "totale_giorni": totale["giorni"], "medie_giornaliere": medie},
              open("ore_medie.json", "w"), indent=1)
    print("Fatto: giorni", totale["giorni"])


if __name__ == "__main__":
    main()
