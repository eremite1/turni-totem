"""Una sola volta: guarda QUALI campi mette a disposizione il totem per i turni e i dettagli.
Il repository e' pubblico: scrive SOLO i nomi dei campi e la "forma" dei valori
(lettere -> A, cifre -> 9), mai i valori veri, ne' nomi o matricole."""
import re, sys
from datetime import date, timedelta
import turni


def forma(v):
    s = str(v)
    s = re.sub(r"[A-Za-zÀ-ÿ]", "A", s)
    s = re.sub(r"\d", "9", s)
    return s[:40]


def main():
    t = turni.Totem()
    if not t.accedi():
        sys.exit("Accesso al totem non riuscito")
    a = date.today() - timedelta(days=45)
    b = date.today()
    di, df = a.strftime("%Y-%m-%d 00:00:00"), b.strftime("%Y-%m-%d 23:59:59")
    out = []
    for matr in turni.matricole_possibili():
        tu = turni.scarica(t, "bdrop.aspx?sStatus=0", {"strMatricola": matr, "dataInizio": di, "dataFine": df})
        if tu:
            t.matricola = matr
            break
    for nome, url in (("turno", "bdrop.aspx?sStatus=0"), ("dettaglio", "bdrop.aspx?sStatus=6")):
        righe = turni.scarica(t, url, {"strMatricola": t.matricola, "dataInizio": di, "dataFine": df}) or []
        out.append(f"== {nome}: {len(righe)} righe ==")
        chiavi = {}
        for r in righe:
            for k, v in r.items():
                if any(x in k.upper() for x in ("NOME", "COGNOME", "MATRICOLA", "NOMINATIVO")):
                    continue
                chiavi.setdefault(k, {}).setdefault(forma(v), 0)
                chiavi[k][forma(v)] += 1
        for k, forme in chiavi.items():
            top = sorted(forme.items(), key=lambda x: -x[1])[:4]
            out.append(f"{k}: " + " | ".join(f"{f} (x{n})" for f, n in top))
    open("campi.txt", "w").write("\n".join(out) + "\n")
    print("Fatto:", len(out), "righe di report")


if __name__ == "__main__":
    main()
