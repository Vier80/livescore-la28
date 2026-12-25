#!/usr/bin/env python3
"""Agente MTB – risultati Mountain Bike cross-country (UCI Competitions -> Notion) (scheda 78)

Versione 0.2 (15/12/2026) · solo XCO (decisioni di Gualtiero, scheda 78 §7)
---------------------------------------------------------------------------
Legge dal sito ufficiale «UCI Competitions» (uci-competition.tech.uci.ch) la CLASSIFICA FINALE
delle gare principali e la scrive nel database Notion «🚵 Agente MTB»:
UNA RIGA PER CORRIDORE E PER GARA.

Gare lette (classe UCI della gara):
    CDM  Coppa del Mondo / World Series  -> Livello «Coppa del Mondo»
    CM   Campionati del Mondo            -> «Campionati del Mondo»
    CC   Campionati continentali         -> «Campionati continentali» (Europei e altri)
    JR   Giochi multisport               -> «Giochi multisport»
    JO   Giochi Olimpici                 -> «Giochi Olimpici»
Specialità: solo XCO (cross-country olimpico), l'unica prova MTB dei Giochi.
Categorie: solo Men Elite e Women Elite. Short track (XCC), discesa, enduro, marathon,
eliminator, e-bike e staffetta NON vengono letti.

Regole:
- scrive SOLO righe nuove: non modifica e non cancella mai (regola 10 del README);
- «ID univoco» = UCI|<codice gara D2CP…>|XCO|<Gender>|<codice UCI del corridore>;
- doppio controllo contro i doppioni: se in Notion c'è già lo stesso corridore nella stessa
  data, la riga non viene scritta anche se il codice gara è cambiato;
- legge le righe già in Notion a blocchi (Livello × Gender) per il limite delle 10.000 righe.

Variabili (Secrets del repository): NOTION_TOKEN, NOTION_DATABASE_ID.
    In prova (DRY_RUN = true) possono mancare: l'agente legge il sito e prepara solo il rapporto.
Variabili del workflow:
    DRY_RUN     "true" = prova, non scrive
    DATA_INIZIO AAAA-MM-GG
    SOLO_GARA   facoltativo: testo del nome o della località, oppure il codice (es. D2CP77089)
Risultati del lancio: rapporto_mtb.txt e prova_mtb.csv (punto e virgola, si apre con Excel).
"""

import csv
import os
import re
import sys
import time
from collections import Counter
from datetime import date, datetime, timezone
from pathlib import Path

import requests

# ====================================================================== IMPOSTAZIONI
VERSIONE = "0.2"
CARTELLA = Path(".")
BASE = "https://uci-competition.tech.uci.ch"
API = BASE + "/api"
PAUSA = 1.0                 # secondi tra una richiesta e l'altra al sito UCI (cortesia)
PAUSA_NOTION = 0.35         # secondi tra una scrittura e l'altra su Notion
TEMPO_MAX_MINUTI = float(os.getenv("TEMPO_MAX_MINUTI", "").strip() or 330)


def valore_campo(nome, predefinito=""):
    """Legge un campo del workflow. Nel campo va scritto solo il valore; tolgo comunque
    «solo_gara =» e le virgolette (errore già capitato con taekwondo e shooting, README §5)."""
    v = os.getenv(nome, "") or ""
    v = re.sub(rf"^\s*{nome}\s*[:=]\s*", "", v, flags=re.I).strip().strip("'\"").strip()
    return v or predefinito


NOTION_TOKEN = os.getenv("NOTION_TOKEN", "").strip()
_grezzo = os.getenv("NOTION_DATABASE_ID", "").strip().replace("-", "")
_trovato = re.search(r"[0-9a-fA-F]{32}", _grezzo)      # accetta anche il link completo
DATABASE_ID = _trovato.group(0) if _trovato else _grezzo
DRY_RUN = valore_campo("DRY_RUN", "true").lower() != "false"
DATA_INIZIO = valore_campo("DATA_INIZIO", "2025-01-01")
SOLO_GARA = valore_campo("SOLO_GARA")
SPECIALITA = "XCO"          # codice UCI del cross-country olimpico

# Classi UCI tenute e il «Livello» scritto in Notion
LIVELLI = {
    "JO": "Giochi Olimpici",
    "CM": "Campionati del Mondo",
    "CDM": "Coppa del Mondo",
    "CC": "Campionati continentali",
    "JR": "Giochi multisport",
}
# Categorie del sito tenute -> valore di «Gender» in Notion
CATEGORIE = {"ME": "Men", "WE": "Women"}
# Stati del sito (campo «mark»). ATTENZIONE: LAP = doppiato, ma CLASSIFICATO (ha la posizione)
STATI_SENZA_POSIZIONE = {"DNF", "DNS", "DSQ", "REL", "OTL"}
STATI_NOTI = {"DNF", "DNS", "DSQ", "LAP"}

# Nomi ESATTI delle colonne del database (scheda 78 §7)
COLONNE = {
    "titolo": "Riga", "corridore": "Corridore", "noc": "NOC", "iduci": "ID UCI",
    "gender": "Gender", "posizione": "Posizione", "stato": "Stato",
    "tempo": "Tempo", "risultato": "Risultato sito", "punti": "Punti UCI", "partenti": "Partenti",
    "torneo": "Torneo", "livello": "Livello", "data": "Data", "fonte": "Fonte", "uid": "ID univoco",
}

NOTION_HEADERS = {
    "Authorization": f"Bearer {NOTION_TOKEN}",
    "Notion-Version": "2022-06-28",          # stessa versione degli altri agenti dei risultati
    "Content-Type": "application/json",
}

INIZIO_LANCIO = time.time()
righe_rapporto = []
sessione = requests.Session()
sessione.headers.update({
    # ci presentiamo per quello che siamo: un programma, con il link al progetto
    "User-Agent": "agente-mtb-LA28/0.2 (+https://github.com/vier80/agente-mtb)",
    "Accept": "application/json",
})
richieste_fatte = 0
errori_sito = []


# ====================================================================== PICCOLI AIUTI
def log(testo=""):
    """Stampa nel log di GitHub e conserva la riga per il rapporto."""
    print(testo, flush=True)
    righe_rapporto.append(str(testo))


def minuti():
    return (time.time() - INIZIO_LANCIO) / 60


def pulisci(testo):
    """Toglie tabulazioni e spazi doppi (es. la località «\\tValais» dei Mondiali 2025)."""
    return re.sub(r"\s+", " ", testo or "").strip()


def in_secondi(valore):
    """Trasforma in secondi i tempi del sito, scritti in molti modi (scheda 78, anomalia M3):
    '1:24:36' · '0:21:04' · '00:18:18' · '25:30' (minuti:secondi) · '1:21:08.14' ·
    '1.11:35' · '01:30: 47' · '1:28:48:75' (centesimi) · '1.33E-2' (frazione di giorno di Excel).
    Restituisce None se non è un tempo (vuoto, '-1', '- 2 Laps', '8'…)."""
    v = (valore or "").replace(" ", "")
    if re.fullmatch(r"0?\.\d+|\d\.\d+E-\d+", v, flags=re.I):     # frazione di giorno (Excel)
        return int(float(v) * 86400)
    v = re.sub(r"^(\d)\.(\d{2}):(\d{2})$", r"\1:\2:\3", v)       # 1.11:35 -> 1:11:35
    m = re.fullmatch(r"(?:(\d{1,2}):)?(\d{1,2}):(\d{2})(?:[.:]\d{1,3})?", v)
    if not m:
        return None
    ore, minuti_, secondi = (int(x or 0) for x in m.groups())
    return ore * 3600 + minuti_ * 60 + secondi


def scrivi_tempo(secondi):
    """5076 -> '1:24:36' · 1264 -> '21:04'"""
    if secondi is None:
        return ""
    ore, resto = divmod(secondi, 3600)
    return f"{ore}:{resto // 60:02d}:{resto % 60:02d}" if ore else f"{resto // 60}:{resto % 60:02d}"


def tempo_finale(valore, secondi_vincitore):
    """Tempo del corridore. Ai Mondiali il sito dà il distacco ('+0:48'): lo sommo al vincitore."""
    v = pulisci(valore)
    if v.startswith("+"):
        distacco = in_secondi(v[1:])
        if distacco is None or secondi_vincitore is None:
            return ""
        return scrivi_tempo(secondi_vincitore + distacco)
    return scrivi_tempo(in_secondi(v))


def nome_torneo(g):
    """Nome per il select «Torneo», senza virgole. Sul sito TUTTE le tappe di Coppa hanno lo stesso
    nome: aggiungo località, paese e giorno (nel 2025 Araxa ha ospitato due tappe)."""
    anno, paese = g["endDate"][:4], g.get("countryCode") or ""
    luogo = pulisci(g.get("venue")).split(",")[0].strip()
    if g["classCode"] == "CDM":
        giorno_mese = f"{g['endDate'][8:10]}-{g['endDate'][5:7]}"
        n = f"UCI MTB World Cup {anno} - {luogo} ({paese}) {giorno_mese}"
    elif g["classCode"] == "CM":
        n = f"UCI MTB World Championships {anno} - {luogo} ({paese})"
    else:
        n = pulisci((g.get("name") or "").replace(",", " "))
        n = re.sub(r"\s*[-–]\s*(XC|DH|ED|E-).*$", "", n)          # toglie « - XCO/XCC/XCR»
        n = (n if re.search(r"\b20\d{2}\b", n) else f"{n} {anno}") + f" ({paese})"
    return n.replace(",", " ")[:100]


# ====================================================================== SITO UCI
def chiama(percorso, parametri=None):
    """Una chiamata al sito UCI con 3 tentativi. Restituisce il JSON (oppure None)."""
    global richieste_fatte
    errore = ""
    for tentativo in range(1, 4):
        try:
            r = sessione.get(API + percorso, params=parametri, timeout=60)
            richieste_fatte += 1
            time.sleep(PAUSA)
            if r.status_code == 200:
                try:
                    return r.json()
                except ValueError:
                    errore = "risposta non JSON"
            else:
                errore = f"HTTP {r.status_code}"
                if r.status_code in (401, 403, 404):      # inutile insistere
                    break
        except requests.RequestException as e:
            errore = f"{type(e).__name__}: {e}"
        time.sleep(3 * tentativo)
    errori_sito.append(f"{percorso} {parametri or ''}: {errore}")
    return None


def elenco_gare():
    """Gare principali già concluse dal DATA_INIZIO, con una prova di XCO."""
    oggi, gare = date.today().isoformat(), []
    for classe in LIVELLI:
        salto, lette = 0, 0
        while True:
            dati = chiama("/competitions", {
                "disciplineCode": "MTB", "classCode": classe, "dateFrom": DATA_INIZIO, "dateTo": oggi,
                "sortBy": "startDate", "sortOrder": "asc", "limit": 50, "offset": salto})
            if dati is None:
                sys.exit(f"ERRORE: il sito UCI non dà l'elenco delle gare ({errori_sito[-1]}).")
            blocco = dati.get("items") or []
            lette += len(blocco)
            for g in blocco:
                if not any(t.get("code") == SPECIALITA for t in g.get("raceTypes") or []):
                    continue                                   # gare senza XCO: discesa, enduro, marathon…
                if not g.get("endDate") or g["endDate"] < DATA_INIZIO or g["endDate"] >= oggi:
                    continue                                   # in corso: si legge quando è finita
                if SOLO_GARA:
                    dove = f"{g.get('name')} {g.get('venue')} {nome_torneo(g)}".lower()
                    if SOLO_GARA.lower() not in dove and SOLO_GARA not in (g.get("code"), g.get("v1Code")):
                        continue
                gare.append(g)
            salto += 50
            if not blocco or salto >= (dati.get("count") or 0):
                break
        log(f"  {classe}: {lette} gare MTB nell'elenco del sito")
    gare.sort(key=lambda g: (g["endDate"], g["code"]))
    return gare


def leggi_gara(g):
    """Tutte le righe (Men Elite e Women Elite) delle classifiche finali di XCO di una gara."""
    righe, note = [], []
    dettaglio = chiama(f"/competitions/{g['id']}")
    if not dettaglio:
        return righe, ["dettaglio della gara non letto"]
    torneo, livello = nome_torneo(g), LIVELLI[g["classCode"]]
    # v1Code (D2CP…) c'è sia nelle gare vecchie sia in quelle 2027, dove «code» ha un'altra forma
    codice = g.get("v1Code") or g["code"]
    for p in dettaglio.get("races") or []:
        gender = CATEGORIE.get(p.get("categoryCode"))
        if not gender or p.get("raceTypeCode") != SPECIALITA:
            continue
        eventi = p.get("events") or []
        if not eventi:
            note.append(f"{p.get('name')}: prova senza classifica (saltata)")
            continue
        # di norma c'è una sola classifica («General Classification», codice GE)
        evento = next((e for e in eventi if e.get("classificationCode") == "GE"), eventi[0])
        if len(eventi) > 1:
            note.append(f"{p.get('name')}: {len(eventi)} classifiche, letta «{evento.get('name')}»")
        dati = chiama(f"/competitions/{g['id']}/events/{evento['id']}/results")
        risultati = (dati or {}).get("results") or []
        if not risultati:
            note.append(f"{p.get('name')}: classifica vuota o non ancora pubblicata")
            continue
        vincitore = next((x for x in risultati if x.get("rank") == 1), {})
        sec_vincitore = in_secondi(pulisci(vincitore.get("result")))
        fonte = f"{BASE}/competitions/{g['id']}/races/{p['id']}/events/{evento['id']}/results"
        for x in risultati:
            nome = pulisci(f"{x.get('lastName') or ''} {x.get('firstName') or ''}")
            id_uci = str(x.get("riderRef") or "").strip()
            if not nome or not id_uci:
                note.append(f"{p.get('name')}: riga senza nome o senza codice UCI, saltata ({nome or '?'})")
                continue
            stato = (x.get("mark") or "").strip().upper()
            rank = x.get("rank")
            posizione = rank if isinstance(rank, int) and rank > 0 and stato not in STATI_SENZA_POSIZIONE else None
            valore, punti = pulisci(x.get("result")), x.get("points")
            righe.append({
                "Riga": f"{nome} · {torneo}",
                "Corridore": nome,
                # per i rifugiati (REF) il codice sta solo in «nationality»
                "NOC": (x.get("nationalityCode") or x.get("nationality") or "").strip(),
                "ID UCI": id_uci, "Gender": gender,
                "Posizione": posizione, "Stato": stato,
                "Tempo": tempo_finale(valore, sec_vincitore) if posizione else "",
                "Risultato sito": valore,
                "Punti UCI": float(punti) if isinstance(punti, (int, float)) else None,
                "Partenti": len(risultati),
                "Torneo": torneo, "Livello": livello, "Data": g["endDate"], "Fonte": fonte,
                # ID univoco: NON va mai cambiato (creerebbe doppioni)
                "ID univoco": f"UCI|{codice}|{SPECIALITA}|{gender}|{id_uci}",
            })
    return righe, note


# ====================================================================== NOTION
def notion(metodo, percorso, **kwargs):
    """Chiamata all'API di Notion; riprova se Notion è occupato (429) o in errore (5xx)."""
    r = None
    for tentativo in range(5):
        r = requests.request(metodo, "https://api.notion.com/v1" + percorso,
                             headers=NOTION_HEADERS, timeout=60, **kwargs)
        if r.status_code == 429 or r.status_code >= 500:
            time.sleep(float(r.headers.get("Retry-After", 2)) + tentativo)
            continue
        break
    if r.status_code == 404:
        raise RuntimeError("Notion non trova il database: aprilo, ••• → Connessioni, "
                           "aggiungi la connessione «Agente Squash».")
    if not r.ok:
        raise RuntimeError(f"Notion ha risposto {r.status_code}: {r.text[:400]}")
    return r.json()


def controlla_colonne():
    """Si ferma se nel database manca una colonna con il nome esatto della scheda 78."""
    props = notion("GET", f"/databases/{DATABASE_ID}")["properties"]
    mancanti = [c for c in COLONNE.values() if c not in props]
    if mancanti:
        sys.exit("ERRORE: nel database non trovo le colonne: " + ", ".join(mancanti)
                 + ". Colonne presenti: " + ", ".join(props))


LIMITE_NOTION = 10000   # una ricerca dell'API restituisce al massimo 10.000 righe (regola 11 del README)


def gia_in_notion():
    """Legge le righe già scritte. Restituisce due insiemi: gli «ID univoco» e le coppie
    (ID UCI, Data), che riconoscono la riga anche se il sito cambia il codice gara."""
    ids, coppie = set(), set()

    def leggi_testo(props, chiave):
        parti = (props.get(COLONNE[chiave]) or {}).get("rich_text") or []
        return "".join(x.get("plain_text", "") for x in parti)

    filtri = [{"and": [{"property": COLONNE["livello"], "select": {"equals": livello}},
                       {"property": COLONNE["gender"], "select": {"equals": gender}}]}
              for livello in LIVELLI.values() for gender in CATEGORIE.values()]
    filtri.append({"property": COLONNE["livello"], "select": {"is_empty": True}})
    for filtro in filtri:
        n, cursore = 0, None
        while True:
            corpo = {"page_size": 100, "filter": filtro}
            if cursore:
                corpo["start_cursor"] = cursore
            dati = notion("POST", f"/databases/{DATABASE_ID}/query", json=corpo)
            for pagina in dati["results"]:
                n += 1
                props = pagina["properties"]
                uid = leggi_testo(props, "uid")
                if uid:
                    ids.add(uid)
                giorno_ = ((props.get(COLONNE["data"]) or {}).get("date") or {}).get("start", "")
                coppie.add((leggi_testo(props, "iduci"), giorno_))
            if not dati.get("has_more"):
                break
            cursore = dati["next_cursor"]
        if n >= LIMITE_NOTION:
            sys.exit(f"ERRORE: una lettura ha {n} righe, il limite di Notion. Va divisa ancora.")
    return ids, coppie


def testo(v):
    return {"rich_text": [{"text": {"content": str(v)[:2000]}}] if v else []}


def scelta(v):
    return {"select": {"name": str(v).replace(",", " ")[:100]} if v else None}


def numero(v):
    return {"number": v}


def crea_riga(r):
    """Scrive una riga nuova (non modifica e non cancella mai righe esistenti)."""
    props = {
        COLONNE["titolo"]: {"title": [{"text": {"content": r["Riga"][:2000]}}]},
        COLONNE["corridore"]: testo(r["Corridore"]), COLONNE["noc"]: testo(r["NOC"]),
        COLONNE["iduci"]: testo(r["ID UCI"]), COLONNE["gender"]: scelta(r["Gender"]),
        COLONNE["posizione"]: numero(r["Posizione"]),
        COLONNE["stato"]: scelta(r["Stato"]), COLONNE["tempo"]: testo(r["Tempo"]),
        COLONNE["risultato"]: testo(r["Risultato sito"]), COLONNE["punti"]: numero(r["Punti UCI"]),
        COLONNE["partenti"]: numero(r["Partenti"]), COLONNE["torneo"]: scelta(r["Torneo"]),
        COLONNE["livello"]: scelta(r["Livello"]), COLONNE["data"]: {"date": {"start": r["Data"]}},
        COLONNE["fonte"]: {"url": r["Fonte"]}, COLONNE["uid"]: testo(r["ID univoco"]),
    }
    notion("POST", "/pages", json={"parent": {"database_id": DATABASE_ID}, "properties": props})


# ====================================================================== GIRO COMPLETO
COLONNE_CSV = ["ID univoco", "Torneo", "Livello", "Data", "Gender", "Posizione", "Stato",
               "Corridore", "NOC", "ID UCI", "Tempo", "Risultato sito", "Punti UCI", "Partenti",
               "Fonte", "Esito"]


def main():
    log(f"Agente MTB {VERSIONE} · {datetime.now(timezone.utc):%d/%m/%Y %H:%M} UTC · "
        f"{'PROVA (non scrive su Notion)' if DRY_RUN else 'LANCIO VERO'} · dal {DATA_INIZIO} · "
        f"solo {SPECIALITA}"
        + (f" · solo gara «{SOLO_GARA}»" if SOLO_GARA else ""))
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", DATA_INIZIO):
        sys.exit(f"ERRORE: DATA_INIZIO deve essere AAAA-MM-GG (ho ricevuto «{DATA_INIZIO}»).")

    # 1. Notion: controllo delle colonne e lettura delle righe già scritte
    ids, coppie = set(), set()
    if NOTION_TOKEN and DATABASE_ID:
        controlla_colonne()
        ids, coppie = gia_in_notion()
        log(f"Righe già in Notion: {len(ids):,}")
    elif not DRY_RUN:
        sys.exit("ERRORE: mancano NOTION_TOKEN o NOTION_DATABASE_ID (Secrets del repository).")
    else:
        log("Notion non letto (prova senza Secrets): tutte le righe risultano nuove.")

    # 2. Sito UCI: elenco delle gare
    gare = elenco_gare()
    log(f"Gare principali da leggere: {len(gare)}\n")
    if not gare:
        log("Nessuna gara scelta: controlla DATA_INIZIO e SOLO_GARA.")

    # 3. Lettura delle classifiche e scrittura delle righe nuove
    tutte, visti, scritte, errori_notion, fermato = [], Counter(), 0, 0, False
    for g in gare:
        if minuti() > TEMPO_MAX_MINUTI:
            log(f"\n⏱ Limite di {TEMPO_MAX_MINUTI:.0f} minuti: mi fermo, il prossimo lancio riprende da qui.")
            fermato = True
            break
        righe, note = leggi_gara(g)
        for r in righe:
            uid = r["ID univoco"]
            visti[uid] += 1
            if visti[uid] > 1:
                r["Esito"] = "ripetuta nel lancio (non scritta)"
            elif uid in ids:
                r["Esito"] = "già in Notion"
            elif (r["ID UCI"], r["Data"]) in coppie:
                r["Esito"] = "possibile doppione (non scritta)"
            else:
                r["Esito"] = "nuova"
                if not DRY_RUN:
                    try:
                        crea_riga(r)
                        scritte += 1
                        r["Esito"] = "scritta"
                        time.sleep(PAUSA_NOTION)
                    except (RuntimeError, requests.RequestException) as e:
                        errori_notion += 1
                        r["Esito"] = f"ERRORE: {e}"[:200]
                        log(f"      Errore Notion: {e}")
        tutte.extend(righe)
        log(f"· {g['endDate']} {nome_torneo(g)} [{g['classCode']}, {g.get('v1Code') or g['code']}] · nuove "
            f"{sum(r['Esito'] in ('nuova', 'scritta') for r in righe)}")
        for gender in CATEGORIE.values():
            blocco = [r for r in righe if r["Gender"] == gender]
            if blocco:
                podio = sorted((r for r in blocco if r["Posizione"] and r["Posizione"] <= 3),
                               key=lambda r: r["Posizione"])
                log(f"    {gender}: {len(blocco)} corridori · "
                    + ", ".join(f"{r['Corridore']} {r['Tempo']}".strip() for r in podio))
        for n in note:
            log(f"    nota: {n}")

    # 4. Rapporto
    with open(CARTELLA / "prova_mtb.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=COLONNE_CSV, delimiter=";", extrasaction="ignore")
        w.writeheader()
        w.writerows(tutte)

    def conta(chiave):
        return " · ".join(f"{k} {v:,}" for k, v in Counter(r[chiave] for r in tutte if r[chiave]).most_common())

    stati_nuovi = sorted({r["Stato"] for r in tutte if r["Stato"]} - STATI_NOTI)
    strani = sorted({r["Risultato sito"] for r in tutte if r["Posizione"] and r["Risultato sito"]
                     and not r["Tempo"] and r["Stato"] != "LAP" and "lap" not in r["Risultato sito"].lower()
                     and not re.fullmatch(r"-?\s*\d+", r["Risultato sito"])})
    log("\n" + "=" * 70)
    log(f"Gare lette: {len(gare)} · righe: {len(tutte):,} · corridori diversi: {len({r['ID UCI'] for r in tutte}):,}"
        f" · nuove: {sum(r['Esito'] in ('nuova', 'scritta') for r in tutte):,} · scritte: {scritte:,}"
        f" · errori Notion: {errori_notion}")
    log(f"Per livello: {conta('Livello')}")
    log(f"Per genere: {conta('Gender')}")
    log(f"Stati: {conta('Stato') or 'nessuno'}  (LAP = doppiato ma classificato)")
    if stati_nuovi:
        log(f"  ⚠ stati mai visti prima: {', '.join(stati_nuovi)} (Notion crea l'opzione da solo)")
    log(f"Righe con un tempo: {sum(bool(r['Tempo']) for r in tutte):,} · senza NOC: {sum(not r['NOC'] for r in tutte)}")
    if strani:
        log(f"  ⚠ tempi scritti in un modo che non conosco: {', '.join(strani[:20])}")
    log(f"ID univoci ripetuti nel lancio: {sum(v > 1 for v in visti.values())} (deve essere 0) · "
        f"possibili doppioni non scritti: {sum(r['Esito'].startswith('possibile') for r in tutte)}")
    italiani = [r for r in tutte if r["NOC"] == "ITA"]
    log(f"Italiani: {len(italiani)} righe, {len({r['ID UCI'] for r in italiani})} corridori · migliori piazzamenti:")
    for r in sorted(italiani, key=lambda x: (x["Posizione"] or 999, x["Data"]))[:15]:
        log(f"  {r['Posizione'] or r['Stato']} · {r['Corridore']} · {r['Torneo']}")
    log(f"Richieste al sito UCI: {richieste_fatte} · errori del sito: {len(errori_sito)}")
    for e in errori_sito[:20]:
        log(f"  ✗ {e}")
    log(f"Durata: {minuti():.1f} minuti" + (" (fermato per il limite di tempo)" if fermato else ""))


if __name__ == "__main__":
    try:
        main()
    except SystemExit as e:
        if isinstance(e.code, str):      # errore spiegato a parole: lo metto anche nel rapporto
            log(e.code)
            e.code = 1
        raise
    finally:
        (CARTELLA / "rapporto_mtb.txt").write_text("\n".join(righe_rapporto) + "\n", encoding="utf-8")
    # lancio «rosso» su GitHub se c'è qualcosa da guardare nel rapporto
    if errori_sito or any("Errore Notion" in r for r in righe_rapporto):
        sys.exit(1)
