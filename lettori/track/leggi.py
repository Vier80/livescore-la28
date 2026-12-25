#!/usr/bin/env python3
"""Agente Cycling Track – risultati del ciclismo su pista (UCI Competitions -> Notion) (scheda 80)

Versione 0.1 (15/12/2026)
---------------------------------------------------------------------------
Legge dal sito ufficiale «UCI Competitions» (uci-competition.tech.uci.ch) la CLASSIFICA FINALE
delle gare principali e la scrive nel database Notion «🚴 Agente Cycling Track»:
    - prove individuali (Sprint, Keirin, Omnium):           UNA RIGA PER CORRIDORE E PER PROVA
    - prove a squadre (Team Sprint, Team Pursuit, Madison):  UNA RIGA PER SQUADRA E PER PROVA,
      con i corridori nella colonna «Componenti».

Gare lette (classe UCI della gara):
    CDM  Coppa del Mondo (dal 2026)                 -> Livello «Coppa del Mondo»
    CDN  Nations Cup (2025: si chiamava così)       -> «Coppa del Mondo»
    CM   Campionati del Mondo                       -> «Campionati del Mondo»
    CC   Campionati continentali                    -> «Campionati continentali»
    JR   Giochi multisport                          -> «Giochi multisport»
    JO   Giochi Olimpici                            -> «Giochi Olimpici»
Categorie: solo Men Elite e Women Elite. Le prove NON olimpiche (eliminazione, inseguimento
individuale, corsa a punti, scratch, chilometro) non vengono lette.

Regole:
- scrive SOLO righe nuove: non modifica e non cancella mai (regola 10 del README);
- «ID univoco» = UCI|<codice gara D2CP…>|<SP KE OM TS TP MA>|<Gender>|<codice UCI>;
  per le squadre il codice è il PIÙ BASSO tra quelli dei componenti;
- doppio controllo contro i doppioni: se in Notion un corridore (anche come componente di una
  squadra) ha già quella specialità in quella data, la riga non viene scritta;
- legge le righe già in Notion a blocchi (Livello × Gender) per il limite delle 10.000 righe.

Variabili (Secrets del repository): NOTION_TOKEN, NOTION_DATABASE_ID.
    In prova (DRY_RUN = true) possono mancare: l'agente legge il sito e prepara solo il rapporto.
Variabili del workflow:
    DRY_RUN     "true" = prova, non scrive
    DATA_INIZIO AAAA-MM-GG
    SOLO_GARA   facoltativo: testo del nome o della località, oppure il codice (es. D2CP73898)
Risultati del lancio: rapporto_track.txt e prova_track.csv (punto e virgola, si apre con Excel).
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
VERSIONE = "0.1"
CARTELLA = Path(".")
BASE = "https://uci-competition.tech.uci.ch"
API = BASE + "/api"
PAUSA = 1.0                 # secondi tra una richiesta e l'altra al sito UCI (cortesia)
PAUSA_NOTION = 0.35         # secondi tra una scrittura e l'altra su Notion
TEMPO_MAX_MINUTI = float(os.getenv("TEMPO_MAX_MINUTI", "").strip() or 330)


def valore_campo(nome, predefinito=""):
    """Legge un campo del workflow. Nel campo va scritto solo il valore; tolgo comunque
    «solo_gara =» e le virgolette (errore già capitato con altri agenti, README §5)."""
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

# Classi UCI tenute e il «Livello» scritto in Notion
LIVELLI = {
    "JO": "Giochi Olimpici",
    "CM": "Campionati del Mondo",
    "CDM": "Coppa del Mondo",
    "CDN": "Coppa del Mondo",            # Nations Cup 2025: dal 2026 si chiama World Cup
    "CC": "Campionati continentali",
    "JR": "Giochi multisport",
}
# Categorie del sito tenute -> valore di «Gender» in Notion
CATEGORIE = {"ME": "Men", "WE": "Women"}
# Le 6 prove olimpiche: codice del sito -> valore di «Specialità». I nomi sono quelli di Athletes
# («Men's Team Sprint» = Gender + 's + Specialità): servirà per collegare l'ELO.
SPECIALITA = {"SP": "Sprint", "KE": "Keirin", "OM": "Omnium",
              "TS": "Team Sprint", "TP": "Team Pursuit", "MA": "Madison"}
# Prove a squadre -> quanti corridori ha una squadra
SQUADRA = {"TS": 3, "TP": 4, "MA": 2}
# Stati già visti sul sito (campo «mark»). Uno stato nuovo viene scritto e segnalato.
# DNF ritirato · DNS non partito · DSQ squalificato · REL retrocesso · OVL raggiunto · ABD abbandono
STATI_NOTI = {"DNF", "DNS", "DSQ", "REL", "OVL", "ABD"}

# Nomi ESATTI delle colonne del database (scheda 80 §7.1)
COLONNE = {
    "titolo": "Riga", "corridore": "Corridore", "noc": "NOC", "iduci": "ID UCI",
    "componenti": "Componenti", "codici": "ID UCI componenti",
    "gender": "Gender", "specialita": "Specialità", "posizione": "Posizione", "stato": "Stato",
    "risultato": "Risultato sito", "punti": "Punti UCI", "partenti": "Partenti",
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
    "User-Agent": f"agente-cycling-track-LA28/{VERSIONE} (+https://github.com/vier80/agente-cycling-track)",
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
    """Toglie tabulazioni e spazi doppi."""
    return re.sub(r"\s+", " ", str(testo) if testo is not None else "").strip()


def nome_corridore(x):
    return pulisci(f"{x.get('lastName') or ''} {x.get('firstName') or ''}")


def codice_uci(x):
    return str(x.get("riderRef") or "").strip()


def noc(x):
    """NOC a 3 lettere. Due casi particolari del sito (scheda 80 §4):
    - russi neutrali: «nationality» = '***', ma «nationalityCode» = 'RUS';
    - Singapore: «nationalityCode» vuoto, il codice sta in «nationality»."""
    for campo in ("nationalityCode", "nationality"):
        v = pulisci(x.get(campo))
        if v and "*" not in v:
            return v
    return ""


def nome_nazione(x):
    """'GREAT BRITAIN' -> 'Great Britain'. Se il sito non dà il nome uso il NOC."""
    v = pulisci(x.get("nationalityName"))
    v = re.sub(r"\s*CYCLING FEDERATION$", "", v)       # «RUSSIAN CYCLING FEDERATION» -> «RUSSIAN»
    return v.title() if v else (noc(x) or "?")


def nome_torneo(g):
    """Nome per il select «Torneo», senza virgole, sempre con anno e paese. Le tappe di Coppa hanno
    tutte lo stesso nome sul sito: aggiungo il giorno."""
    anno, paese = g["endDate"][:4], g.get("countryCode") or "?"
    n = pulisci((g.get("name") or "").replace(",", " "))
    if not re.search(r"\b20\d{2}\b", n):
        n = f"{n} {anno}"
    coda = f" ({paese})"
    if g["classCode"] in ("CDM", "CDN"):
        coda += f" {g['endDate'][8:10]}-{g['endDate'][5:7]}"
    return n[:100 - len(coda)].rstrip() + coda         # un'opzione di Notion ha al massimo 100 caratteri


def dividi_squadre(risultati, quanti):
    """Il sito dà una riga per CORRIDORE anche nelle prove a squadre, senza un codice di squadra.
    Ricostruisco le squadre dalla posizione e dall'ordine delle righe (i compagni sono sempre vicini):
    - stessa posizione e al massimo «quanti» righe       -> una squadra;
    - stessa posizione e un multiplo di «quanti»         -> più squadre alla pari, tagliate in ordine;
    - altrimenti divido per nazione: di solito è UNA squadra con una riserva (4 nella velocità,
      5 nell'inseguimento).
    Chi non ha posizione (DNF, DSQ…) forma un gruppo a parte, con le stesse regole."""
    gruppi = {}
    for x in risultati:
        gruppi.setdefault(x.get("rank") or "-", []).append(x)
    squadre = []
    for righe in gruppi.values():
        if len(righe) <= quanti:
            squadre.append(righe)
            continue
        if len(righe) % quanti == 0:
            blocchi = [righe]
        else:
            blocchi = []
            for x in righe:
                if blocchi and noc(blocchi[-1][0]) == noc(x):
                    blocchi[-1].append(x)
                else:
                    blocchi.append([x])
        for b in blocchi:
            if len(b) % quanti == 0:
                squadre.extend(b[i:i + quanti] for i in range(0, len(b), quanti))
            else:
                squadre.append(b)
    return squadre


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
    """Gare principali già concluse dal DATA_INIZIO, con categorie Elite e prove olimpiche."""
    oggi, gare = date.today().isoformat(), []
    for classe in LIVELLI:
        salto, lette, tenute = 0, 0, 0
        while True:
            dati = chiama("/competitions", {
                "disciplineCode": "CTR", "classCode": classe, "dateFrom": DATA_INIZIO, "dateTo": oggi,
                "sortBy": "startDate", "sortOrder": "asc", "limit": 50, "offset": salto})
            if dati is None:
                sys.exit(f"ERRORE: il sito UCI non dà l'elenco delle gare ({errori_sito[-1]}).")
            blocco = dati.get("items") or []
            lette += len(blocco)
            for g in blocco:
                if not any(t.get("code") in SPECIALITA for t in g.get("raceTypes") or []):
                    continue                                   # Masters, Stayer e Derny: nessuna prova olimpica
                categorie = g.get("categoryCodes") or []
                if categorie and not any(c in CATEGORIE for c in categorie):
                    continue                                   # gare solo Junior
                if not g.get("endDate") or g["endDate"] < DATA_INIZIO or g["endDate"] >= oggi:
                    continue                                   # in corso: si legge quando è finita
                if SOLO_GARA:
                    dove = f"{g.get('name')} {g.get('venue')} {nome_torneo(g)}".lower()
                    if SOLO_GARA.lower() not in dove and SOLO_GARA not in (g.get("code"), g.get("v1Code")):
                        continue
                gare.append(g)
                tenute += 1
            salto += 50
            if not blocco or salto >= (dati.get("count") or 0):
                break
        log(f"  {classe}: {lette} gare su pista nell'elenco del sito, {tenute} da leggere")
    gare.sort(key=lambda g: (g["endDate"], g["code"]))
    return gare


def leggi_gara(g):
    """Tutte le righe (Men Elite e Women Elite) delle 6 prove olimpiche di una gara."""
    righe, note = [], []
    dettaglio = chiama(f"/competitions/{g['id']}")
    if not dettaglio:
        return righe, ["dettaglio della gara non letto"]
    torneo, livello = nome_torneo(g), LIVELLI[g["classCode"]]
    codice = g.get("v1Code") or g["code"]          # v1Code (D2CP…) resta uguale anche nelle gare 2027
    for p in dettaglio.get("races") or []:
        gender, tipo = CATEGORIE.get(p.get("categoryCode")), p.get("raceTypeCode")
        if not gender or tipo not in SPECIALITA:
            continue
        eventi = p.get("events") or []
        if not eventi:
            note.append(f"{p.get('name')}: prova senza classifica (saltata)")
            continue
        # Ai Mondiali 2026 ci sono DUE classifiche: GE = completa, OL = solo chi conta per il ranking
        # olimpico (ad esempio senza i campioni uscenti iscritti in più). Leggo sempre la GE.
        evento = next((e for e in eventi if e.get("classificationCode") == "GE"), None)
        if evento is None:
            evento = eventi[0]
            note.append(f"{p.get('name')}: manca la classifica generale, letta «{evento.get('name')}»")
        dati = chiama(f"/competitions/{g['id']}/events/{evento['id']}/results")
        risultati = (dati or {}).get("results") or []
        if not risultati:
            note.append(f"{p.get('name')}: classifica vuota o non ancora pubblicata")
            continue
        fonte = f"{BASE}/competitions/{g['id']}/races/{p['id']}/events/{evento['id']}/results"
        a_squadre = tipo in SQUADRA
        # nelle prove individuali ogni corridore è una «squadra» da uno: così il resto è uguale
        unita = dividi_squadre(risultati, SQUADRA[tipo]) if a_squadre else [[x] for x in risultati]
        per_nazione = Counter()                    # per numerare la 2ª, 3ª squadra della stessa nazione
        for u in unita:
            codici = sorted(c for c in map(codice_uci, u) if c)
            nomi = [nome_corridore(x) for x in u]
            if not codici or not all(nomi):
                note.append(f"{p.get('name')}: riga senza nome o senza codice UCI, saltata ({', '.join(nomi)})")
                continue
            nazioni = list(dict.fromkeys(noc(x) for x in u))       # senza ripetizioni, in ordine
            if a_squadre:
                nome = " / ".join(dict.fromkeys(nome_nazione(x) for x in u))
                per_nazione[nome] += 1
                if per_nazione[nome] > 1:                          # «Australia (2)» = seconda squadra
                    nome += f" ({per_nazione[nome]})"
                if len(nazioni) > 1:
                    note.append(f"{p.get('name')}: squadra mista {' / '.join(nomi)} ({'/'.join(nazioni)})")
                if len(codici) < len(u):
                    note.append(f"{p.get('name')}: {nome}, un componente è senza codice UCI ({' / '.join(nomi)})")
                if len(u) < SQUADRA[tipo] or len(u) > SQUADRA[tipo] + 2:
                    note.append(f"{p.get('name')}: ⚠ {nome} ha {len(u)} componenti, da controllare")
            else:
                nome = nomi[0]
            # lo stato può essere scritto su un solo componente (Giappone, Asiatici 2026)
            stato = next((pulisci(x.get("mark")).upper() for x in u if x.get("mark")), "")
            rank = u[0].get("rank")
            # sulla pista il sito dà la posizione anche a molti DNF, REL, OVL: la scrivo se c'è
            posizione = rank if isinstance(rank, int) and rank > 0 else None
            if posizione is None and not stato:
                note.append(f"{p.get('name')}: {nome} è senza posizione e senza stato (come sul sito)")
            # la riserva che non ha corso ha 0 punti: prendo il valore più alto della squadra
            valori = [x["points"] for x in u if isinstance(x.get("points"), (int, float))]
            punti = float(max(valori)) if valori else None
            righe.append({
                "Riga": f"{nome} · {SPECIALITA[tipo]} · {torneo}",
                "Corridore": nome, "NOC": "/".join(n for n in nazioni if n),
                "ID UCI": "" if a_squadre else codici[0],
                "Componenti": " / ".join(nomi) if a_squadre else "",
                "ID UCI componenti": ",".join(codici) if a_squadre else "",
                "Gender": gender, "Specialità": SPECIALITA[tipo],
                "Posizione": posizione, "Stato": stato,
                "Risultato sito": next((pulisci(x.get("result")) for x in u if pulisci(x.get("result"))), ""),
                "Punti UCI": punti,
                "Partenti": len(unita),            # corridori oppure squadre
                "Torneo": torneo, "Livello": livello, "Data": g["endDate"], "Fonte": fonte,
                # ID univoco: NON va mai cambiato (creerebbe doppioni)
                "ID univoco": f"UCI|{codice}|{tipo}|{gender}|{codici[0]}",
                "_codici": codici,                 # solo per il doppio controllo, non va in Notion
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
    """Si ferma se nel database manca una colonna con il nome esatto della scheda 80."""
    props = notion("GET", f"/databases/{DATABASE_ID}")["properties"]
    mancanti = [c for c in COLONNE.values() if c not in props]
    if mancanti:
        sys.exit("ERRORE: nel database non trovo le colonne: " + ", ".join(mancanti)
                 + ". Colonne presenti: " + ", ".join(props))


LIMITE_NOTION = 10000   # una ricerca dell'API restituisce al massimo 10.000 righe (regola 11 del README)


def gia_in_notion():
    """Legge le righe già scritte. Restituisce due insiemi: gli «ID univoco» e le terne
    (codice UCI, Specialità, Data), che riconoscono la riga anche se cambia il codice gara
    o se il sito corregge la formazione di una squadra."""
    ids, terne = set(), set()

    def leggi_testo(props, chiave):
        parti = (props.get(COLONNE[chiave]) or {}).get("rich_text") or []
        return "".join(x.get("plain_text", "") for x in parti)

    filtri = [{"and": [{"property": COLONNE["livello"], "select": {"equals": livello}},
                       {"property": COLONNE["gender"], "select": {"equals": gender}}]}
              for livello in dict.fromkeys(LIVELLI.values()) for gender in CATEGORIE.values()]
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
                giorno = ((props.get(COLONNE["data"]) or {}).get("date") or {}).get("start", "")
                spec = ((props.get(COLONNE["specialita"]) or {}).get("select") or {}).get("name", "")
                for c in (leggi_testo(props, "iduci") + "," + leggi_testo(props, "codici")).split(","):
                    if c.strip():
                        terne.add((c.strip(), spec, giorno))
            if not dati.get("has_more"):
                break
            cursore = dati["next_cursor"]
        if n >= LIMITE_NOTION:
            sys.exit(f"ERRORE: una lettura ha {n} righe, il limite di Notion. Va divisa ancora.")
    return ids, terne


def testo(v):
    return {"rich_text": [{"text": {"content": str(v)[:2000]}}] if v else []}


def scelta(v):
    return {"select": {"name": str(v).replace(",", " ")[:100]} if v else None}


def numero(v):
    return {"number": v}


def crea_riga(r):
    """Scrive una riga nuova (non modifica e non cancella mai righe esistenti)."""
    props = {COLONNE["titolo"]: {"title": [{"text": {"content": r["Riga"][:2000]}}]},
             COLONNE["data"]: {"date": {"start": r["Data"]}}, COLONNE["fonte"]: {"url": r["Fonte"]}}
    for chiave in ("corridore", "noc", "iduci", "componenti", "codici", "risultato", "uid"):
        props[COLONNE[chiave]] = testo(r[COLONNE[chiave]])
    for chiave in ("gender", "specialita", "stato", "torneo", "livello"):
        props[COLONNE[chiave]] = scelta(r[COLONNE[chiave]])
    for chiave in ("posizione", "punti", "partenti"):
        props[COLONNE[chiave]] = numero(r[COLONNE[chiave]])
    notion("POST", "/pages", json={"parent": {"database_id": DATABASE_ID}, "properties": props})


# ====================================================================== GIRO COMPLETO
COLONNE_CSV = ["ID univoco", "Torneo", "Livello", "Data", "Gender", "Specialità", "Posizione", "Stato",
               "Corridore", "NOC", "ID UCI", "Componenti", "ID UCI componenti", "Risultato sito",
               "Punti UCI", "Partenti", "Fonte", "Esito"]


def main():
    log(f"Agente Cycling Track {VERSIONE} · {datetime.now(timezone.utc):%d/%m/%Y %H:%M} UTC · "
        f"{'PROVA (non scrive su Notion)' if DRY_RUN else 'LANCIO VERO'} · dal {DATA_INIZIO}"
        + (f" · solo gara «{SOLO_GARA}»" if SOLO_GARA else ""))
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", DATA_INIZIO):
        sys.exit(f"ERRORE: DATA_INIZIO deve essere AAAA-MM-GG (ho ricevuto «{DATA_INIZIO}»).")

    # 1. Notion: controllo delle colonne e lettura delle righe già scritte
    ids, terne = set(), set()
    if NOTION_TOKEN and DATABASE_ID:
        controlla_colonne()
        ids, terne = gia_in_notion()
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
            elif any((c, r["Specialità"], r["Data"]) in terne for c in r["_codici"]):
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
        log(f"· {g['endDate']} {nome_torneo(g)} [{g['classCode']}, {g.get('v1Code') or g['code']}] · righe "
            f"{len(righe)}, nuove {sum(r['Esito'] in ('nuova', 'scritta') for r in righe)}")
        for gender in CATEGORIE.values():
            for spec in SPECIALITA.values():
                blocco = [r for r in righe if r["Gender"] == gender and r["Specialità"] == spec]
                if blocco:
                    podio = sorted((r for r in blocco if r["Posizione"] and r["Posizione"] <= 3),
                                   key=lambda r: r["Posizione"])
                    log(f"    {gender} {spec}: {len(blocco)} · " + ", ".join(r["Corridore"] for r in podio))
        for n in note:
            log(f"    nota: {n}")

    # 4. Rapporto
    with open(CARTELLA / "prova_track.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=COLONNE_CSV, delimiter=";", extrasaction="ignore")
        w.writeheader()
        w.writerows(tutte)

    def conta(chiave):
        return " · ".join(f"{k} {v:,}" for k, v in Counter(r[chiave] for r in tutte if r[chiave]).most_common())

    stati_nuovi = sorted({r["Stato"] for r in tutte if r["Stato"]} - STATI_NOTI)
    log("\n" + "=" * 70)
    log(f"Gare lette: {len(gare)} · righe: {len(tutte):,} · corridori diversi: "
        f"{len({c for r in tutte for c in r['_codici']}):,}"
        f" · nuove: {sum(r['Esito'] in ('nuova', 'scritta') for r in tutte):,} · scritte: {scritte:,}"
        f" · errori Notion: {errori_notion}")
    log(f"Per livello: {conta('Livello')}")
    log(f"Per genere: {conta('Gender')}")
    log(f"Per specialità: {conta('Specialità')}")
    log(f"Classifiche: {len({(r['Torneo'], r['Gender'], r['Specialità']) for r in tutte})}"
        f" · righe con Posizione 1: {sum(r['Posizione'] == 1 for r in tutte)} (i due numeri devono essere uguali)")
    log(f"Stati: {conta('Stato') or 'nessuno'}")
    if stati_nuovi:
        log(f"  ⚠ stati mai visti prima: {', '.join(stati_nuovi)} (Notion crea l'opzione da solo)")
    log(f"Righe senza NOC: {sum(not r['NOC'] for r in tutte)} · senza posizione: {sum(not r['Posizione'] for r in tutte)}")
    log(f"ID univoci ripetuti nel lancio: {sum(v > 1 for v in visti.values())} (deve essere 0) · "
        f"possibili doppioni non scritti: {sum(r['Esito'].startswith('possibile') for r in tutte)}")
    italiani = [r for r in tutte if "ITA" in r["NOC"].split("/")]
    log(f"Italia: {len(italiani)} righe, {len({c for r in italiani for c in r['_codici']})} corridori · "
        "migliori piazzamenti:")
    for r in sorted(italiani, key=lambda x: (x["Posizione"] or 999, x["Data"]))[:20]:
        chi = f"{r['Corridore']} ({r['Componenti']})" if r["Componenti"] else r["Corridore"]
        log(f"  {r['Posizione'] or r['Stato']} · {chi} · {r['Gender']} {r['Specialità']} · {r['Torneo']}")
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
        (CARTELLA / "rapporto_track.txt").write_text("\n".join(righe_rapporto) + "\n", encoding="utf-8")
    # lancio «rosso» su GitHub se c'è qualcosa da guardare nel rapporto
    if errori_sito or any("Errore Notion" in r for r in righe_rapporto):
        sys.exit(1)
