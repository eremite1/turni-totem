"""Una tantum / su richiesta: legge dal totem i turni (da ieri a 3 settimane avanti) e li CIFRA con una chiave
pubblica: solo chi ha la chiave privata (la sessione di Claude) puo' leggerli. Il repository e' pubblico:
nei registri non esce nulla di personale."""
import subprocess, sys
from datetime import datetime, timedelta
import turni, turni_casa

def main():
    oggi = datetime.now(turni.ROMA).date()
    date = [oggi + timedelta(days=d) for d in range(-4, 23)]
    t = turni.Totem()
    if not t.accedi():
        sys.exit("Accesso non riuscito")
    letti = turni.leggi_giorni(t, date)
    if not letti:
        sys.exit("Nessun turno")
    testo, n = turni_casa.costruisci(letti, oggi)
    open("turni.json", "w").write(testo)
    subprocess.run("openssl rand -hex 32 > k.txt && "
                   "openssl enc -aes-256-cbc -pbkdf2 -salt -in turni.json -out turni.bin -pass file:k.txt && "
                   "openssl pkeyutl -encrypt -pubin -inkey chiave_claude.pem -in k.txt -out turni.key && "
                   "rm -f k.txt turni.json", shell=True, check=True)
    print("Fatto: giorni", n)

main()
