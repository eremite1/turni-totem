"""Una tantum / su richiesta: legge il totem (un solo accesso), calcola il riepilogo mensile (compreso il conteggio per
fasce di ore di impegno) e lo CIFRA con una chiave pubblica: solo la sessione di Claude puo' leggerlo.
Il repository e' pubblico: nei registri non esce nulla."""
import json, os, subprocess, sys
from datetime import datetime
from zoneinfo import ZoneInfo

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "appdaemon", "turni_calendario"))
import turni, calcola_mesi


def main():
    t = turni.Totem()
    if not t.accedi():
        sys.exit("Accesso non riuscito")
    rie = calcola_mesi.calcola(t, datetime.now(ZoneInfo("Europe/Rome")).date())
    open("fasce.json", "w").write(json.dumps(rie))
    subprocess.run("openssl rand -hex 32 > k.txt && "
                   "openssl enc -aes-256-cbc -pbkdf2 -salt -in fasce.json -out fasce.bin -pass file:k.txt && "
                   "openssl pkeyutl -encrypt -pubin -inkey chiave_claude.pem -in k.txt -out fasce.key && "
                   "rm -f k.txt fasce.json", shell=True, check=True)
    print("Fatto: mesi", len(rie["mesi"]))


main()
