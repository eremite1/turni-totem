"""
Riassunti di Gabriele (AppDaemon, mini PC). Nessun costo Claude.

- MATTINA: 10 minuti dopo che suona la sveglia del telefono arriva la notifica con
  tutti gli impegni di oggi (tutti i calendari, tutte le frazioni del turno),
  un'anteprima di domani e le cose "da decidere". Se in giornata non suona nessuna
  sveglia, la notifica parte comunque alle 9:30.
- SERA (21:00): turno e impegni di domani + cosa e' cambiato nel calendario dalla mattina.

Legge i calendari tramite il ponte Google (come l'app dei turni).
"""
import json
import os
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import appdaemon.plugins.hass.hassapi as hass
import requests

ROMA = ZoneInfo("Europe/Rome")
SALTA_CALENDARI = ("festivit", "compleanni", "tasks")
GIORNI = ["lunedì", "martedì", "mercoledì", "giovedì", "venerdì", "sabato", "domenica"]


def _dt(iso):
    return datetime.fromisoformat(iso.replace("Z", "+00:00")).astimezone(ROMA)


class Riassunti(hass.Hass):
    def initialize(self):
        self.bridge_url = str(self.args["bridge_url"])
        self.bridge_segreto = str(self.args["bridge_segreto"])
        self.sensore = str(self.args.get("sensore_sveglia", "sensor.motorola_edge_60_next_alarm"))
        self.notifica = str(self.args.get("notifica", "notify/mobile_app_motorola_edge_60"))
        self.minuti_dopo = int(self.args.get("minuti_dopo_sveglia", 10))
        self.ora_limite = str(self.args.get("ora_limite", "09:30"))
        self.ora_sera = str(self.args.get("ora_sera", "21:00"))
        self.file_stato = os.path.join(os.path.dirname(os.path.abspath(__file__)), "riassunti_stato.json")
        self.stato = self._leggi_stato()
        self.prossima = self._sveglia(self.get_state(self.sensore))   # prossima sveglia nota
        self.suonata = None                                            # sveglia appena suonata
        self.listen_state(self.cambio_sveglia, self.sensore)
        self.run_every(self.controllo, "now+60", 60)
        self.run_daily(self.sera, self.ora_sera + ":00")
        self.log(f"Riassunti pronti. Prossima sveglia: {self.prossima}")

    # ------------------------------------------------------------ utilita'
    def _leggi_stato(self):
        try:
            with open(self.file_stato) as f:
                return json.load(f)
        except Exception:
            return {}

    def _salva_stato(self):
        try:
            with open(self.file_stato, "w") as f:
                json.dump(self.stato, f)
        except Exception as e:
            self.log(f"Non riesco a salvare lo stato: {e}", level="WARNING")

    @staticmethod
    def _sveglia(valore):
        if not valore or valore in ("unknown", "unavailable", "none", "None"):
            return None
        try:
            return _dt(valore)
        except Exception:
            return None

    def ponte(self, **dati):
        dati["segreto"] = self.bridge_segreto
        r = requests.post(self.bridge_url, json=dati, timeout=120)
        r.raise_for_status()
        j = r.json()
        if not j.get("ok"):
            raise RuntimeError(f"ponte: {j.get('errore')}")
        return j.get("dati")

    def eventi(self, da, a):
        """Tutti gli eventi di tutti i calendari tra da e a (datetime con fuso), ordinati."""
        out = []
        for cal in self.ponte(azione="calendari"):
            nome = cal["nome"]
            if any(s in nome.lower() for s in SALTA_CALENDARI):
                continue
            try:
                for e in self.ponte(azione="elenco", calendario=cal["id"], da=da.isoformat(), a=a.isoformat()):
                    e["_cal"] = nome
                    e["_ini"] = _dt(e["inizio"])
                    e["_fin"] = _dt(e["fine"])
                    out.append(e)
            except Exception as ex:
                self.log(f"Calendario {nome} non letto: {ex}", level="WARNING")
        out.sort(key=lambda e: (not e["tuttoGiorno"], e["_ini"]))
        return out

    @staticmethod
    def _giorno(giorno):
        ini = datetime(giorno.year, giorno.month, giorno.day, tzinfo=ROMA)
        return ini, ini + timedelta(days=1)

    @staticmethod
    def _del_giorno(evs, giorno):
        ini = datetime(giorno.year, giorno.month, giorno.day, tzinfo=ROMA)
        fin = ini + timedelta(days=1)
        return [e for e in evs if e["_ini"] < fin and e["_fin"] > ini]

    @staticmethod
    def _riga(e):
        if e["tuttoGiorno"]:
            r = e["titolo"]
        else:
            r = f'{e["_ini"]:%H:%M}–{e["_fin"]:%H:%M} {e["titolo"]}'
        if e.get("luogo"):
            r += f' ({e["luogo"]})'
        avviso = "⚠️" in (e.get("descrizione") or "")
        return r + (" ⚠️ riposo sotto le 9 ore" if avviso else "")

    def elenco_giorno(self, evs, giorno):
        righe = [self._riga(e) for e in self._del_giorno(evs, giorno)]
        return righe or ["nessun impegno"]

    def da_decidere(self, evs):
        return [f'{e["_ini"]:%d/%m} {e["titolo"]}' for e in evs if "da decidere" in e["titolo"].lower()]

    def manda(self, titolo, messaggio, tag):
        try:
            self.call_service(self.notifica, title=titolo, message=messaggio, data={"tag": tag})
            self.log(f"Notifica inviata: {titolo}")
        except Exception as e:
            self.log(f"Notifica non inviata: {e}", level="ERROR")
            self.call_service("persistent_notification/create", title=titolo, message=messaggio)

    def _istantanea(self, evs):
        return {e["id"]: [e["titolo"], e["_ini"].isoformat(), e["_cal"]] for e in evs}

    # ------------------------------------------------------------ sveglia
    def cambio_sveglia(self, entity, attribute, old, new, kwargs):
        vecchia = self._sveglia(old)
        adesso = datetime.now(ROMA)
        # la sveglia "vecchia" e' appena passata: significa che e' suonata
        if vecchia and vecchia.date() == adesso.date() and vecchia <= adesso + timedelta(minutes=2):
            self.suonata = vecchia
            self.log(f"Sveglia suonata alle {vecchia:%H:%M}: riassunto tra {self.minuti_dopo} minuti")
        self.prossima = self._sveglia(new)

    def controllo(self, kwargs):
        adesso = datetime.now(ROMA)
        oggi = adesso.date().isoformat()
        if self.stato.get("mattina") == oggi:
            return
        if self.suonata and self.suonata.date() == adesso.date():
            if adesso >= self.suonata + timedelta(minutes=self.minuti_dopo):
                self.mattina()
            return
        # nessuna sveglia suonata: se oggi non ne e' prevista una piu' tardi, parte all'ora limite
        h, m = self.ora_limite.split(":")
        limite = adesso.replace(hour=int(h), minute=int(m), second=0, microsecond=0)
        sveglia_oggi_ancora = self.prossima and self.prossima.date() == adesso.date() and self.prossima > adesso
        if adesso >= limite and not sveglia_oggi_ancora:
            self.mattina()

    # ------------------------------------------------------------ mattina
    def mattina(self, kwargs=None):
        adesso = datetime.now(ROMA)
        self.stato["mattina"] = adesso.date().isoformat()   # subito, cosi' non parte due volte
        self._salva_stato()
        try:
            oggi = adesso.date()
            ini, _ = self._giorno(oggi)
            evs = self.eventi(ini, ini + timedelta(days=8))
            righe = ["Oggi:"] + ["• " + r for r in self.elenco_giorno(evs, oggi)]
            domani = oggi + timedelta(days=1)
            righe += ["", f"Domani ({GIORNI[domani.weekday()]}):"] + ["• " + r for r in self.elenco_giorno(evs, domani)]
            dd = self.da_decidere(evs)
            if dd:
                righe += ["", "Da decidere:"] + ["• " + r for r in dd]
            self.stato["istantanea"] = self._istantanea(evs)
            self._salva_stato()
            self.manda(f"Buongiorno! {GIORNI[oggi.weekday()]} {oggi:%d/%m}", "\n".join(righe), "riassunto_mattina")
        except Exception as e:
            self.stato["mattina"] = ""   # riprova al prossimo minuto
            self.log(f"Riassunto mattina fallito: {e}", level="ERROR")

    # ------------------------------------------------------------ sera
    def sera(self, kwargs):
        adesso = datetime.now(ROMA)
        try:
            domani = adesso.date() + timedelta(days=1)
            ini, _ = self._giorno(adesso.date())
            evs = self.eventi(ini, ini + timedelta(days=8))
            righe = [f"Domani ({GIORNI[domani.weekday()]}):"] + ["• " + r for r in self.elenco_giorno(evs, domani)]
            prima = self.stato.get("istantanea") or {}
            ora = self._istantanea(evs)
            cambi = []
            for i, v in ora.items():
                if i not in prima:
                    cambi.append(f"nuovo: {_dt(v[1]):%d/%m %H:%M} {v[0]}")
                elif prima[i][0] != v[0] or prima[i][1] != v[1]:
                    cambi.append(f"cambiato: {_dt(v[1]):%d/%m %H:%M} {v[0]}")
            for i, v in prima.items():
                if i not in ora and _dt(v[1]) > adesso:
                    cambi.append(f"tolto: {_dt(v[1]):%d/%m %H:%M} {v[0]}")
            if cambi:
                righe += ["", "Cambiato oggi:"] + ["• " + c for c in cambi[:12]]
            dd = self.da_decidere(evs)
            if dd:
                righe += ["", "Ancora da decidere:"] + ["• " + r for r in dd]
            self.stato["istantanea"] = ora
            self._salva_stato()
            self.manda("Revisione serale", "\n".join(righe), "riassunto_sera")
        except Exception as e:
            self.log(f"Riassunto sera fallito: {e}", level="ERROR")
