"""Calcola dai turni del totem, mese per mese: nastri 30 / 32 / 45 e minuti di notturno.
Regole date dall'utente:
- nastro 30 = sosta tra due frazioni da 60 a 119 minuti; nastro 32 = sosta da 120 minuti in su;
- nastro 45 = nastro fatto in una domenica o in un festivo;
- notturno = minuti lavorati tra le 22:00 e le 04:00.
Gira dentro il programma dei turni sul mini PC (stesso accesso al totem, una volta al giorno).
Il repository e' pubblico: nel riepilogo finiscono SOLO i totali del mese (numeri), nessun turno."""
import json, os, sys
from datetime import date, datetime, timedelta
import turni

# sigle che il totem usa per segnare i minuti di straordinario (oltre alle righe di tipo STR)
SIGLE_STR = {"PTUR", "RLIN", "RVET", "ATUR"}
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


def pagati(minuti):
    """Straordinario pagato: 11-30 min -> 30, 31-60 -> 60, 61-99 -> 90, da 100 in su -> 180."""
    if minuti < 11:
        return 0
    if minuti <= 30:
        return 30
    if minuti <= 60:
        return 60
    if minuti <= 99:
        return 90
    return 180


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


def calcola(tot, oggi=None):
    """tot = accesso al totem GIA' aperto. Restituisce il riepilogo dei mesi."""
    oggi = oggi or date.today()
    righe = []
    d = DA
    fine = oggi + timedelta(days=21)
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
    # ORD = turno normale, STR = straordinario (righe a parte: non fanno parte delle frazioni dei nastri)
    ordinari, straord = {}, {}
    for r in righe:
        if not r.get("ORAINIZIO") or not r.get("ORAFINE"):
            continue
        g = str(r["DATAATTIVITA"])[:10]
        voce = (str(r["ORAINIZIO"])[:19], str(r["ORAFINE"])[:19])
        extra = str(r.get("TIPOQUADRODERIVATO")).upper() == "STR" or str(r.get("ATTIVITA_EFFETTIVA")).strip().upper() in SIGLE_STR
        (straord if extra else ordinari).setdefault(g, set()).add(voce)
    mesi = {}

    def mese(g):
        return mesi.setdefault(g[:7], {"nastri30": 0, "nastri32": 0, "nastri45": 0, "notturno_min": 0,
                                       "giorni_lavorati": 0, "str_feriale_h": 0.0, "str_festivo_h": 0.0,
                                       "ore_effettive_min": 0, "ore_impegno_min": 0,
                                       # giorni di nastro per ore di impegno: meno di 7 h, 7-8, 8-9, 9 o piu'
                                       "nastri_per_impegno": [0, 0, 0, 0], "giorni_nastro_per_impegno": [0, 0, 0, 0],
                                       # giorni senza nastro (normali e frazionati brevi): meno di 5 h, 5-6, 6 o piu'
                                       "giorni_normali_per_impegno": [0, 0, 0]})

    for g in sorted(set(ordinari) | set(straord)):
        giorno = date.fromisoformat(g)
        if giorno >= oggi:
            continue   # conto solo i giorni gia' lavorati (da ieri indietro), non quelli programmati
        m = mese(g)
        tutte = sorted((t(a), t(b)) for a, b in (ordinari.get(g, set()) | straord.get(g, set())))
        # unisco le frazioni che si toccano o si sovrappongono: i minuti si contano una volta sola
        uniti = []
        for ini, fin in tutte:
            if uniti and ini <= uniti[-1][1]:
                uniti[-1] = (uniti[-1][0], max(uniti[-1][1], fin))
            else:
                uniti.append((ini, fin))
        for ini, fin in uniti:
            m["notturno_min"] += minuti_notturni(ini, fin)
        if g in ordinari:
            m["giorni_lavorati"] += 1
            # ore effettive = minuti realmente al lavoro (frazioni + straordinario);
            # ore di impegno = dall'inizio della prima frazione alla fine dell'ultima (pause comprese)
            m["ore_effettive_min"] += round(sum((b - a).total_seconds() for a, b in uniti) / 60)
            m["ore_impegno_min"] += round((uniti[-1][1] - uniti[0][0]).total_seconds() / 60)
            fr = sorted((t(a), t(b)) for a, b in ordinari[g])
            n_nastri_g = 0
            for (a1, b1), (a2, b2) in zip(fr, fr[1:]):
                sosta = (a2 - b1).total_seconds() / 60
                if sosta >= 60:
                    n_nastri_g += 1
                    if festivo(giorno):
                        m["nastri45"] += 1
                    elif sosta >= 120:
                        m["nastri32"] += 1
                    else:
                        m["nastri30"] += 1
            ore_imp = (uniti[-1][1] - uniti[0][0]).total_seconds() / 3600
            if n_nastri_g:
                f = 0 if ore_imp < 7 else 1 if ore_imp < 8 else 2 if ore_imp < 9 else 3
                m["nastri_per_impegno"][f] += n_nastri_g
                m["giorni_nastro_per_impegno"][f] += 1
            else:
                m["giorni_normali_per_impegno"][0 if ore_imp < 5 else 1 if ore_imp < 6 else 2] += 1
        if g in straord:
            chiave = "str_festivo_h" if festivo(giorno) else "str_feriale_h"
            # righe di straordinario attaccate l'una all'altra = un solo blocco, pagato una volta
            blocchi = []
            ord_g = [t(a) for a, _ in ordinari.get(g, set())]
            for ini, fin in sorted((t(a), t(b)) for a, b in straord[g]):
                # attaccate = nessun turno ordinario in mezzo
                if blocchi and not any(blocchi[-1][1] <= o < ini for o in ord_g):
                    blocchi[-1][1] = max(blocchi[-1][1], fin)
                else:
                    blocchi.append([ini, fin])
            m[chiave] += sum(pagati((f - i).total_seconds() / 60) for i, f in blocchi) / 60
    return {"aggiornato": datetime.now().isoformat(timespec="minutes"), "mesi": mesi}
