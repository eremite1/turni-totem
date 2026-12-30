"""
Turni dal totem ATAC -> Google Calendar "orari lavoro" (AppDaemon, mini PC).
NON entra nel totem: legge il pacchetto lasciato dal lettore unico su GitHub (lettore.py).

- Un evento per OGNI frazione del turno (spezzato o nastro): mai una sola.
- Legge da 14 giorni fa a 21 giorni avanti: corregge anche i turni passati.
- Se un turno cambia, aggiorna l'evento e avvisa.
- Controlla che tra la fine di un turno e l'inizio del successivo passino almeno 9 ore.
- Ogni evento ha una "chiave" (totem:AAAA-MM-GG:N): cosi' non si creano doppioni.

Segreti (utente/password del totem, indirizzo del ponte Google) arrivano da secrets.yaml.
"""
import base64
import hashlib
import json
import os
import re
import sys
import threading
import zlib
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import appdaemon.plugins.hass.hassapi as hass
import requests

ROMA = ZoneInfo("Europe/Rome")
ORE_RIPOSO_MINIME = 9
GIORNI_INDIETRO = 14
GIORNI_AVANTI = 21
CALENDARIO = "orari lavoro"
GIORNI_CONFRONTO_FORZATI = 5   # un turno forzato a mano si confronta col totem solo dopo 5 giorni


def _istante(v):
    """Porta un orario (testo ISO con o senza fuso, 'Z', oppure millisecondi) a 'AAAA-MM-GGTHH:MM' ora di Roma."""
    if v in (None, ""):
        return ""
    try:
        if isinstance(v, (int, float)) or (isinstance(v, str) and v.isdigit()):
            n = float(v)
            dt = datetime.fromtimestamp(n / 1000 if n > 1e11 else n, tz=ROMA)
        else:
            dt = datetime.fromisoformat(str(v).replace("Z", "+00:00").replace(" ", "T", 1))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=ROMA)
            dt = dt.astimezone(ROMA)
        return dt.strftime("%Y-%m-%dT%H:%M")
    except Exception:  # noqa: BLE001
        return str(v)[:16]


def _firma(e):
    """Impronta di un evento: titolo, tutto-il-giorno, inizio e fine (al minuto, ora di Roma)."""
    tg = bool(e.get("tuttoGiorno"))
    return [e.get("titolo", ""), tg, "" if tg else _istante(e.get("inizio")), "" if tg else _istante(e.get("fine"))]


LUOGHI = {"CLO": "Clodio", "RGR": "Grottarossa", "VOL": "Volpi", "CAV": "Cavour", "PLG": "Pelagosa"}   # sigle dei capolinea del totem


def _luogo(v):
    v = (v or "").strip()
    return LUOGHI.get(v.upper(), v)


def _min(hhmm):
    h, m = hhmm.split(":")
    return int(h) * 60 + int(m)


def _iso(giorno, hhmm, giorni_dopo=0):
    h, m = hhmm.split(":")
    dt = datetime(giorno.year, giorno.month, giorno.day, int(h), int(m), tzinfo=ROMA)
    return (dt + timedelta(days=giorni_dopo)).isoformat()


class TurniCalendario(hass.Hass):
    def initialize(self):
        os.environ["TOTEM_UTENTE"] = str(self.args["totem_utente"])
        os.environ["TOTEM_PASSWORD"] = str(self.args["totem_password"])
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import turni  # noqa: E402  (legge utente/password dall'ambiente)
        import turni_casa  # noqa: E402
        self.turni = turni
        self.casa = turni_casa
        self.bridge_url = str(self.args["bridge_url"])
        self.bridge_segreto = str(self.args["bridge_segreto"])
        self.prova = bool(self.args.get("prova", True))
        self.file_originali = os.path.join(os.path.dirname(os.path.abspath(__file__)), "turni_originali.json")
        self.file_stato = os.path.join(os.path.dirname(os.path.abspath(__file__)), "turni_forzati.json")
        # Il programma NON entra piu' nel totem (il blocco dell'indirizzo del wifi di casa): i turni li legge
        # UN solo lettore su GitHub, a intervalli irregolari, e li lascia su un canale privato.
        # Qui ogni 10 minuti guardo se c'e' un pacchetto nuovo e, solo allora, aggiorno il calendario.
        self.file_pacchetto = os.path.join(os.path.dirname(os.path.abspath(__file__)), "pacchetto_id.txt")
        try:
            with open(self.file_pacchetto) as f:
                self.ultimo_id = f.read().strip()
        except OSError:
            self.ultimo_id = ""
        self.id_in_corso = ""
        self.storico_attivo = False
        self.file_storico2 = os.path.join(os.path.dirname(os.path.abspath(__file__)), "storico2_fatto.txt")
        self.run_every(self.sincronizza, "now+20", 600)
        # storico dei mesi passati: una volta sola (finche' non esiste storico_fatto.txt)
        self.file_riepilogo = os.path.join(os.path.dirname(os.path.abspath(__file__)), "riepilogo_fatto.txt")
        self.file_storico = os.path.join(os.path.dirname(os.path.abspath(__file__)), "storico_fatto.txt")
        # (sospeso: il programma non entra piu' nel totem; lo storico e' gia' stato caricato)
        self.log(f"Turni calendario pronto (modalita' prova: {self.prova})")

    # ------------------------------------------------------------ ponte Google
    def ponte(self, **dati):
        dati["segreto"] = self.bridge_segreto
        r = requests.post(self.bridge_url, json=dati, timeout=120)
        r.raise_for_status()
        j = r.json()
        if not j.get("ok"):
            raise RuntimeError(f"ponte: {j.get('errore')}")
        return j.get("dati")

    # ------------------------------------------------------------ calcolo frazioni
    def frazioni(self, giorno, voce):
        """Elenco di (inizio_iso, fine_iso, titolo) per il giorno, una per frazione."""
        t = voce.get("t") or self.casa.orari_e_luoghi(voce.get("dati", {}))
        linea = (t.get("al") or "").split("-")[0] or voce.get("testo", "")
        if "p" in t:
            pezzi = t["p"]
        elif t.get("oi") and t.get("of"):
            pezzi = [[t["oi"], t["of"]]]
        else:
            return []
        out = []
        n = len(pezzi)
        linee = t.get("pa") or []
        luoghi = t.get("pl") or []
        for i, (a, b) in enumerate(pezzi):
            fine_dopo = 1 if _min(b) <= _min(a) else 0
            alloc = ((linee[i] if i < len(linee) else "") or "").strip() or (t.get("al") or "").strip()
            lin = alloc.split("-")[0] or linea
            sigla = f" ({alloc})" if alloc and alloc != lin else ""
            titolo = f"🚌 Linea {lin}{sigla} · {a}–{b}" if lin else f"🚌 Turno · {a}–{b}"
            li, lf = (luoghi[i] if i < len(luoghi) else (t.get("li", ""), t.get("lf", ""))) if n > 1 else (t.get("li", ""), t.get("lf", ""))
            if _luogo(li) or _luogo(lf):
                # sempre "montata → smontata", anche se e' lo stesso posto: cosi' si distinguono
                titolo += f" · {_luogo(li) or '?'} → {_luogo(lf) or '?'}"
            if n > 1:
                titolo += f" ({i + 1}/{n})"
            out.append((_iso(giorno, a), _iso(giorno, b, fine_dopo), titolo))
        return out

    # ------------------------------------------------------------ storico (una volta sola)
    def _storico_pacchetti(self):
        """Mesi passati (da luglio 2024) lasciati dal lettore sul canale "sto-...": li scrivo nel calendario.
        Manca -> creo; c'e' gia' con gli stessi orari ma titolo vecchio (senza capolinea) -> aggiorno il titolo;
        orari diversi (probabile correzione a mano) -> non tocco."""
        if self.storico_attivo:
            return
        canale = str(self.get_state("input_text.turni_canale") or "").strip()
        if not canale or canale in ("unknown", "unavailable"):
            return
        topic = "sto-" + hashlib.sha256(canale.encode()).hexdigest()[:40]
        r = requests.get(f"https://ntfy.sh/{topic}/json?poll=1&since=12h", timeout=30)
        r.raise_for_status()
        try:
            with open(self.file_storico2) as f:
                fatti = set(f.read().split())
        except OSError:
            fatti = set()
        mesi = {}
        for riga in r.text.splitlines():
            try:
                m = json.loads(riga)
            except ValueError:
                continue
            if m.get("event") != "message" or not m.get("message"):
                continue
            dati = json.loads(zlib.decompress(base64.b64decode(m["message"])))
            if dati.get("m") and dati["m"] not in fatti:
                mesi[dati["m"]] = dati
        if mesi:
            self.storico_attivo = True
            threading.Thread(target=self._scrivi_storico, args=([mesi[k] for k in sorted(mesi)],), daemon=True).start()

    def _scrivi_storico(self, mesi):
        creati = aggiornati = 0
        try:
            for dati in mesi:
                ym = dati["m"]
                y, mo = (int(x) for x in ym.split("-"))
                primo = date(y, mo, 1)
                ultimo = date(y + (mo == 12), mo % 12 + 1, 1) - timedelta(days=1)
                presenti = self.ponte(azione="elenco", calendario=CALENDARIO,
                                      da=_iso(primo, "00:00"), a=_iso(ultimo, "23:59"))
                per_chiave = {e.get("chiave"): e for e in presenti if (e.get("chiave") or "").startswith("totem:")}
                nuovi = agg = 0
                for iso in sorted(dati["g"]):
                    v = dati["g"][iso]
                    d = date.fromisoformat(iso)
                    fr = self.frazioni(d, {"testo": v.get("x", ""), "t": v.get("t", {})})
                    if fr:
                        for i, (a, b, t) in enumerate(fr):
                            k = f"totem:{iso}:{i}"
                            es = per_chiave.get(k)
                            if es is None:
                                self.ponte(azione="crea", calendario=CALENDARIO, chiave=k, titolo=t,
                                           inizio=a, fine=b, tuttoGiorno=False)
                                nuovi += 1
                            elif (not es.get("tuttoGiorno") and es.get("titolo") != t
                                  and _istante(es.get("inizio")) == _istante(a) and _istante(es.get("fine")) == _istante(b)):
                                self.ponte(azione="aggiorna", calendario=CALENDARIO, id=es["id"], chiave=k, titolo=t,
                                           inizio=a, fine=b, tuttoGiorno=False)
                                agg += 1
                    else:
                        testo = (v.get("x") or "").strip()
                        if not testo:
                            continue
                        sg = testo.upper()
                        if sg in ("R", "RS", "RP", "RIPOSO") or sg.startswith("RIP"):
                            t = "😴 Riposo"
                        elif sg in ("FER", "FERIE"):
                            t = "🏖️ Ferie"
                        elif sg == "VP":
                            t = "🔄 Variazione pomeriggio (orari da definire)"
                        else:
                            t = f"📌 {testo}"
                        k = f"totem:{iso}:0"
                        if k not in per_chiave:
                            self.ponte(azione="crea", calendario=CALENDARIO, chiave=k, titolo=t,
                                       inizio=_iso(d, "00:00"), fine=_iso(d, "00:00", 1), tuttoGiorno=True)
                            nuovi += 1
                creati += nuovi
                aggiornati += agg
                with open(self.file_storico2, "a") as f:
                    f.write(ym + "\n")
                self.log(f"STORICO {ym}: creati {nuovi}, titoli aggiornati {agg}")
            self.avvisa("Turni: storico completato", f"Mesi passati nel calendario: creati {creati} eventi, aggiornati {aggiornati} titoli (capolinea).")
        except Exception as e:  # noqa: BLE001
            self.log(f"STORICO errore: {type(e).__name__}: {e}", level="ERROR")
        finally:
            self.storico_attivo = False

    # ------------------------------------------------------------ giro principale
    def sincronizza(self, kwargs=None):
        try:
            self._sincronizza()
        except Exception as e:  # noqa: BLE001
            self.log(f"Errore nella sincronizzazione: {e}", level="ERROR")
            self.avvisa("Turni: errore", f"Sincronizzazione non riuscita: {e}")
        try:
            self._storico_pacchetti()
        except Exception as e:  # noqa: BLE001
            self.log(f"Storico: errore {e}", level="WARNING")

    def _sincronizza(self):
        oggi = datetime.now(ROMA).date()
        giorni = [oggi + timedelta(days=d) for d in range(-GIORNI_INDIETRO, GIORNI_AVANTI + 1)]
        letti = self._leggi_pacchetto()
        if letti is None:
            return   # nessun pacchetto nuovo: non faccio nulla
        note_cambio = self._applica_cambi(letti, oggi)

        # eventi gia' presenti nel calendario nel periodo
        presenti = self.ponte(azione="elenco", calendario=CALENDARIO,
                              da=_iso(giorni[0], "00:00"), a=_iso(giorni[-1], "23:59"))
        per_chiave = {e["chiave"]: e for e in presenti if (e.get("chiave") or "").startswith("totem:")}
        vecchi = [e for e in presenti if not (e.get("chiave") or "").startswith("totem:")
                  and re.match(r"^(🚌|😴|🔄|📌|🏖)", e.get("titolo", ""))]

        crea_n = agg_n = del_n = 0
        cambi = []
        disallineati = []
        diag = nuovi_forzati = 0
        scritto, forzati = self._carica_stato()
        desiderate = {}
        lavorati = []  # (giorno, [(inizio_dt, fine_dt)]) per il controllo delle 9 ore

        for g in giorni:
            iso = g.isoformat()
            voce = letti.get(iso)
            if voce is None:
                continue
            fr = self.frazioni(g, voce)
            if fr:
                lavorati.append((g, [(datetime.fromisoformat(a), datetime.fromisoformat(b)) for a, b, _ in fr]))
                for i, (a, b, titolo) in enumerate(fr):
                    desiderate[f"totem:{iso}:{i}"] = dict(titolo=titolo, inizio=a, fine=b, tuttoGiorno=False, giorno=g)
            else:
                testo = (voce.get("testo") or "").strip()
                if not testo:
                    continue
                sigla = testo.upper()
                if sigla in ("R", "RS", "RP", "RIPOSO") or sigla.startswith("RIP"):
                    titolo = "😴 Riposo"
                elif sigla in ("FER", "FERIE"):
                    titolo = "🏖️ Ferie"
                elif sigla == "VP":
                    titolo = "🔄 Variazione pomeriggio (orari da definire)"
                else:
                    titolo = f"📌 {testo}"
                desiderate[f"totem:{iso}:0"] = dict(titolo=titolo, inizio=_iso(g, "00:00"),
                                                    fine=_iso(g, "00:00", 1), tuttoGiorno=True, giorno=g)

        # controllo riposo minimo tra un turno e il successivo
        avvisi_riposo = {}
        lavorati.sort(key=lambda x: x[0])
        for (g1, f1), (g2, f2) in zip(lavorati, lavorati[1:]):
            ore = (min(a for a, _ in f2) - max(b for _, b in f1)).total_seconds() / 3600
            if ore < ORE_RIPOSO_MINIME:
                avvisi_riposo[g2] = ore

        # confronto e scrittura
        for chiave, d in desiderate.items():
            g = d.pop("giorno")
            if g in avvisi_riposo and not d["tuttoGiorno"] and chiave.endswith(":0"):
                d["descrizione"] = f"⚠️ Riposo di sole {avvisi_riposo[g]:.1f} ore dal turno precedente (minimo {ORE_RIPOSO_MINIME})"
            if g.isoformat() in note_cambio and not d["tuttoGiorno"] and "descrizione" not in d:
                d["descrizione"] = note_cambio[g.isoformat()]
            esistente = per_chiave.pop(chiave, None)
            firma_t = _firma(d)
            if esistente is None:
                crea_n += 1
                forzati.pop(chiave, None)
                if not self.prova:
                    self.ponte(azione="crea", calendario=CALENDARIO, chiave=chiave, **d)
                    scritto[chiave] = firma_t
                else:
                    self.log(f"[prova] creerei: {d['titolo']} {d['inizio']}")
                continue
            firma_c = _firma(esistente)
            forz = forzati.get(chiave)
            # modifica fatta a mano (da Gabriele o da Claude): il calendario non e' piu' come l'ho scritto io
            # e non coincide nemmeno col totem -> turno "forzato", va tenuto cosi'
            if forz is None and chiave in scritto and firma_c != scritto[chiave] and firma_c != firma_t:
                nuovi_forzati += 1
                if nuovi_forzati > 10:
                    self.log("Troppe modifiche 'a mano' in un giro: non e' credibile, le ignoro", level="WARNING")
                else:
                    forz = forzati[chiave] = {"firma": firma_c, "dal": oggi.isoformat(), "avvisato": False}
                    self.log(f"FORZATO {g:%d/%m}: {esistente.get('titolo')} (il totem dice {d['titolo']})")
            if forz is not None:
                if firma_c != forz["firma"]:   # ritoccato di nuovo a mano: riparte il conto dei giorni
                    forz.update(firma=firma_c, dal=oggi.isoformat(), avvisato=False)
                if firma_c == firma_t:         # il totem si e' allineato: non serve piu' proteggerlo
                    forzati.pop(chiave, None)
                    scritto[chiave] = firma_t
                    self.log(f"FORZATO {g:%d/%m}: ora il totem coincide, protezione tolta")
                elif (oggi - date.fromisoformat(forz["dal"])).days >= GIORNI_CONFRONTO_FORZATI and not forz["avvisato"]:
                    forz["avvisato"] = True
                    disallineati.append(f"{g:%d/%m}: nel calendario {esistente.get('titolo')}, sul totem {d['titolo']}")
                continue   # un turno forzato non si sovrascrive mai
            uguale = firma_c == firma_t
            if not uguale and diag < 2:
                diag += 1
                self.log(f"DIFFERENZA {chiave}: calendario {firma_c} / totem {firma_t} / grezzo {esistente.get('inizio')!r}")
            if not uguale:
                agg_n += 1
                if g >= oggi:
                    cambi.append(f"{g:%d/%m}: {esistente.get('titolo')} → {d['titolo']}")
                if not self.prova:
                    self.ponte(azione="aggiorna", calendario=CALENDARIO, id=esistente["id"], chiave=chiave, **d)
                else:
                    self.log(f"[prova] aggiornerei: {esistente.get('titolo')} -> {d['titolo']}")
            if not self.prova:
                scritto[chiave] = firma_t

        # eventi del totem che non servono piu' (es. una frazione sparita) + vecchi eventi senza chiave
        # (un evento forzato a mano non si cancella)
        for e in [x for x in per_chiave.values() if x.get("chiave") not in forzati] + vecchi:
            if "forzato" in (e.get("descrizione") or e.get("description") or "").lower():
                continue   # frazione aggiunta a mano per un cambio forzato: non si cancella
            del_n += 1
            if not self.prova:
                self.ponte(azione="elimina", calendario=CALENDARIO, id=e["id"])
            else:
                self.log(f"[prova] eliminerei: {e.get('titolo')}")

        self.log(f"Turni: creati {crea_n}, aggiornati {agg_n}, eliminati {del_n}, forzati {len(forzati)}")
        self._salva_stato(scritto, forzati, oggi)
        self._pacchetto_fatto()
        if cambi:
            self.avvisa("Turno cambiato", "\n".join(cambi))
        if disallineati:
            self.avvisa("⚠️ Turno forzato diverso dal totem",
                        f"Sono passati {GIORNI_CONFRONTO_FORZATI} giorni e il totem non coincide ancora con quello che hai forzato "
                        "(il tuo resta nel calendario):\n" + "\n".join(disallineati))
        future = {g: o for g, o in avvisi_riposo.items() if g >= oggi}
        if future:
            self.avvisa("⚠️ Riposo sotto le 9 ore",
                        "\n".join(f"{g:%d/%m}: solo {o:.1f} ore dal turno precedente" for g, o in sorted(future.items())))
        if self.prova:
            self.avvisa("Turni: prova completata",
                        f"Da creare {crea_n}, da aggiornare {agg_n}, da eliminare {del_n}. Nessuna modifica fatta (modalita' prova).")

    def _leggi_pacchetto(self):
        """Prende l'ultimo pacchetto di turni lasciato dal lettore unico (canale privato "cal-...").
        None se non c'e' niente di nuovo dall'ultima volta."""
        canale = str(self.get_state("input_text.turni_canale") or "").strip()
        if not canale or canale in ("unknown", "unavailable"):
            self.log("Canale dei turni non impostato in Home Assistant", level="WARNING")
            return None
        topic = "cal-" + hashlib.sha256(canale.encode()).hexdigest()[:40]
        r = requests.get(f"https://ntfy.sh/{topic}/json?poll=1&since=12h", timeout=30)
        r.raise_for_status()
        ultimo = None
        for riga in r.text.splitlines():
            try:
                m = json.loads(riga)
            except ValueError:
                continue
            if m.get("event") == "message" and m.get("message"):
                ultimo = m
        if ultimo is None or ultimo.get("id") == self.ultimo_id:
            return None
        dati = json.loads(zlib.decompress(base64.b64decode(ultimo["message"])))
        self.id_in_corso = ultimo["id"]
        ore = (datetime.now().timestamp() - ultimo["time"]) / 3600
        self.log(f"Pacchetto turni nuovo ({ore:.1f} ore fa, {len(dati['g'])} giorni)")
        return {iso: {"testo": v.get("x", ""), "t": v.get("t", {}), "c": v.get("c"), "cc": v.get("cc")}
                for iso, v in dati["g"].items()}

    def _pacchetto_fatto(self):
        if not self.id_in_corso:
            return
        self.ultimo_id = self.id_in_corso
        try:
            with open(self.file_pacchetto, "w") as f:
                f.write(self.ultimo_id)
        except OSError as e:
            self.log(f"Impossibile ricordare il pacchetto: {e}", level="WARNING")

    def _carica_stato(self):
        """scritto: cosa ho scritto io per ogni chiave; forzati: turni modificati a mano, da non sovrascrivere."""
        try:
            with open(self.file_stato) as f:
                s = json.load(f)
            return s.get("scritto", {}), s.get("forzati", {})
        except Exception:  # noqa: BLE001
            return {}, {}

    def _salva_stato(self, scritto, forzati, oggi):
        limite = (oggi - timedelta(days=GIORNI_INDIETRO + 1)).isoformat()
        tieni = lambda k: k.split(":")[1] >= limite  # noqa: E731  (chiave = totem:AAAA-MM-GG:N)
        try:
            with open(self.file_stato, "w") as f:
                json.dump({"scritto": {k: v for k, v in scritto.items() if tieni(k)},
                           "forzati": {k: v for k, v in forzati.items() if tieni(k)}}, f, ensure_ascii=False)
        except Exception as e:  # noqa: BLE001
            self.log(f"Stato dei turni forzati non salvato: {e}", level="WARNING")

    def _applica_cambi(self, letti, oggi):
        """Cambio consensuale gia' CONCORDATO ma non ancora applicato dal totem (il totem aggiorna il
        turno solo il giorno prima): uso il turno del collega, che e' quello che avro' io.
        Il turno del collega lo ha gia' letto il lettore unico e sta nel pacchetto.
        Se il totem ha gia' applicato il cambio (il mio turno e' diverso da quello di prima) non tocco nulla."""
        note = {}
        try:
            try:
                with open(self.file_originali) as f:
                    orig = json.load(f)
            except Exception:  # noqa: BLE001
                orig = {}
            for iso in sorted(letti):
                if iso < oggi.isoformat():
                    continue
                v = letti[iso]
                if not v.get("c"):
                    orig[iso] = v.get("testo", "")
                    continue
                if iso not in orig:
                    orig[iso] = v.get("testo", "")
                if v.get("testo", "") != orig[iso]:
                    continue   # il totem ha gia' applicato il cambio
                cc = v.get("cc")
                if cc and (cc.get("x") or "").strip() and cc["x"] != v.get("testo"):
                    letti[iso] = dict(v, testo=cc["x"], t=cc["t"])
                    note[iso] = (f"🔁 Cambio consensuale concordato con la matricola {cc.get('m')}: "
                                 f"turno dal totem del collega (il tuo verra' aggiornato il giorno prima)")
                    self.log(f"CAMBIO {iso}: {v.get('testo')} -> {cc['x']} (collega {cc.get('m')})")
                else:
                    self.log(f"CAMBIO {iso}: turno del collega non disponibile nel pacchetto", level="WARNING")
            with open(self.file_originali, "w") as f:
                json.dump({k: x for k, x in orig.items() if k >= oggi.isoformat()}, f)
        except Exception as e:  # noqa: BLE001
            self.log(f"Cambi consensuali: errore {e}", level="WARNING")
        return note

    def avvisa(self, titolo, testo):
        try:
            self.call_service("persistent_notification/create", title=titolo, message=testo)
        except Exception as e:  # noqa: BLE001
            self.log(f"notifica non riuscita: {e}", level="WARNING")
