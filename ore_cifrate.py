"""Una tantum: legge dal totem TUTTO il necessario per capire la colonna "Durata" e "Durata sett." (da luglio 2024)
e lo salva CIFRATO con una chiave pubblica: solo chi ha la chiave privata puo' leggerlo. Nei registri non esce nulla."""
import json, re, subprocess, sys
from datetime import date, timedelta
import turni

tot = turni.Totem()
if not tot.accedi():
    sys.exit("Accesso non riuscito")
out = {"righe": {}, "pagine": {}}
if not tot.matricola:   # trova la matricola provando quelle possibili, come fa ore_medie.py
    _d1 = (date.today() - timedelta(days=20)).strftime("%Y-%m-%d 00:00:00")
    _d2 = date.today().strftime("%Y-%m-%d 23:59:59")
    for _m in turni.matricole_possibili():
        if turni.scarica(tot, "bdrop.aspx?sStatus=0", {"strMatricola": _m, "dataInizio": _d1, "dataFine": _d2}):
            tot.matricola = _m
            break
print("matricola trovata:", bool(tot.matricola))
d, oggi = date(2024, 7, 22), date.today()
while d <= oggi:
    f = min(oggi, d + timedelta(days=30))
    di, df = d.strftime("%Y-%m-%d 00:00:00"), f.strftime("%Y-%m-%d 23:59:59")
    for st in (0, 6):
        try:
            r = turni.scarica(tot, f"bdrop.aspx?sStatus={st}", {"strMatricola": tot.matricola, "dataInizio": di, "dataFine": df})
        except Exception as e:  # noqa: BLE001
            r = None
        out["righe"].setdefault(str(st), []).extend(r or [])
    d = f + timedelta(days=1)
# altre pagine possibili (solo lettura), per scoprire dove il totem prende "Durata"
di, df = (oggi - timedelta(days=40)).strftime("%Y-%m-%d 00:00:00"), oggi.strftime("%Y-%m-%d 23:59:59")
for st in (1, 5, 7, 8, 9, 10):
    try:
        r = turni.scarica(tot, f"bdrop.aspx?sStatus={st}", {"strMatricola": tot.matricola, "dataInizio": di, "dataFine": df})
        out["pagine"][f"bdrop{st}"] = r
    except Exception as e:  # noqa: BLE001
        out["pagine"][f"bdrop{st}"] = f"errore {type(e).__name__}"
try:
    html = tot.s.get(turni.URL_TOTEM, timeout=30).text
    out["pagine"]["totem_html"] = html
    for js in sorted(set(re.findall(r'src="([^"]+\.js[^"]*)"', html)))[:8]:
        try:
            out["pagine"]["js:" + js] = tot.s.get(turni.urljoin(turni.URL_TOTEM, js) if hasattr(turni, "urljoin") else js, timeout=30).text[:200000]
        except Exception:  # noqa: BLE001
            pass
except Exception as e:  # noqa: BLE001
    out["pagine"]["totem_html"] = f"errore {type(e).__name__}"
open("ore.json", "w").write(json.dumps(out, default=str))
subprocess.run("openssl rand -hex 32 > k.txt && "
               "openssl enc -aes-256-cbc -pbkdf2 -salt -in ore.json -out ore.bin -pass file:k.txt && "
               "openssl pkeyutl -encrypt -pubin -inkey chiave_ore.pem -in k.txt -out ore.key && "
               "rm -f k.txt ore.json", shell=True, check=True)
print("Fatto: righe", {k: len(v) for k, v in out["righe"].items()})
