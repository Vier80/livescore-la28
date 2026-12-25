#!/usr/bin/env python3
"""Agente Trampoline – risultati del trampolino elastico (World Gymnastics/FIG -> Notion) (scheda 81)

Versione 0.2 (16/12/2026) · decisioni di Gualtiero: campionati sudamericani inclusi, AIN -> RUS/BLR
---------------------------------------------------------------------------
Legge dal sito ufficiale della federazione (www.gymnastics.sport, pagina «Results») le classifiche
delle gare principali e le scrive nel database Notion «🤸‍♀️ Agente Trampoline»:
UNA RIGA PER GINNASTA E PER GARA, con posizione e punteggio di ogni fase.

Solo le 2 prove olimpiche: individuale maschile e individuale femminile, categoria Senior.
Fuori: synchro, squadre, tumbling, doppio minitrampolino, Junior e fasce d'età.

Gare lette («level» del sito)                              -> «Livello» in Notion
    Olympic Games                                          -> Giochi Olimpici
    World Championships                                    -> Campionati del Mondo
    World Cup (tutte le varianti, anche di qualificazione) -> Coppa del Mondo
    Continental Championships                              -> Campionati continentali
    Continental Games, altri Giochi multisport             -> Giochi multisport
    Other Regional Championships (Sudamericani)            -> Campionati regionali

Due fonti, in quest'ordine:
  1. le chiamate JSON usate dalla pagina «Results» del sito (nessuna password);
  2. integrazioni_trampoline.csv: righe trascritte dai «Results book» ufficiali in PDF, per le gare
     in cui il sito è incompleto o sbagliato (scheda 81 §4). Dove c'è, il libro VINCE sul sito.

Regole:
- scrive SOLO righe nuove: non modifica e non cancella mai (regola 10 del README);
- poiché una riga scritta non si corregge più, una gara a cui manca la finale o la qualificazione
  (o con una classifica sospetta: pochi ginnasti o posti mancanti) NON viene scritta: il rapporto la
  segnala come «DA INTEGRARE» e si aggiunge al file delle integrazioni;
- russi e bielorussi hanno sempre NOC RUS / BLR, anche dove il sito scrive AIN (atleti neutrali);
- «ID univoco» = FIG|<id gara>|<Gender>|<ID FIG>  (senza codice: …|COGNOME NOME|NOC);
- secondo controllo contro i doppioni: stessa gara, stesso genere, stesso nome = riga non scritta.

Variabili (Secrets del repository): NOTION_TOKEN, NOTION_DATABASE_ID.
    In prova (DRY_RUN = true) possono mancare: l'agente legge il sito e prepara solo il rapporto.
Variabili del workflow: DRY_RUN, DATA_INIZIO (AAAA-MM-GG), SOLO_GARA (testo o numero).
Risultati del lancio: rapporto_trampoline.txt e prova_trampoline.csv (punto e virgola, per Excel).
"""

import csv
import os
import re
import sys
import time
import unicodedata
from collections import Counter
from datetime import date, datetime, timezone
from pathlib import Path

import requests

# ====================================================================== IMPOSTAZIONI
VERSIONE = "0.2"
CARTELLA = Path(".")
SITO = "https://www.gymnastics.sport"
API = SITO + "/api"
FILE_INTEGRAZIONI = CARTELLA / "integrazioni_trampoline.csv"
PAUSA = 1.0                 # secondi tra una richiesta e l'altra al sito (cortesia)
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

# Codici del sito (verificati il 16/12/2026)
GRUPPO_TRAMPOLINO = 5       # «Trampoline & Tumbling» nel filtro della pagina Results
DISCIPLINA_TRA = 6          # «TRA» = trampolino (7 = tumbling, 8 = doppio minitrampolino)
SENIOR = "Trampoline Senior"
PROVE = {"Men Individual": "Men", "Women Individual": "Women"}

# Giorno vero della finale: nei Giochi multisport il sito dà solo la fine di TUTTI i Giochi
DATE_VERE = {
    18608: "2026-09-27",    # Giochi Asiatici Aichi-Nagoya
    18666: "2026-07-28",    # Centroamericani e Caraibici, Santo Domingo
}

# Atleti neutrali: il sito scrive «AIN» fino alla primavera 2026, poi RUS o BLR. Uso sempre il paese
# (decisione di Gualtiero, scheda 81 D4), riconoscendo il ginnasta dal codice FIG.
# Un neutrale che non è in questo elenco non viene scritto: il rapporto chiede di aggiungerlo.
NEUTRALI = {
    **dict.fromkeys(("77920", "60210", "84346", "74462", "54572", "23992", "54813", "54765", "68945",
                     "71105", "73779", "107392", "107400", "86361"), "RUS"),
    # ALIAEVA, BLADTSEVA, DIDENKO, KALASHNIKOVA, KASIMOV, KORNETSKAIA, KOZLOV, MIKHAILOVA, NARTOV,
    # NEUDACHIN, PANTELEEV, SOROKIN, STRELNIKOVA, ALYSHEVA
    **dict.fromkeys(("86142", "66887", "56235", "46867", "39939", "67041", "66933", "56238", "86135",
                     "46823", "46825", "67044", "86140"), "BLR"),
    # ALIYEVA, BARDZILOUSKAYA, BUILOU, DUDARAU, LEBEDEVA, LITVINOVICH, MELNIKAU, MINIAKHMETAVA, SILIN,
    # STANKEVICH, YARSHOVA, YASKEVICH, ZHEVLAKOV
}

# Con così pochi ginnasti la classifica del sito può essere tagliata: se c'è il libro ufficiale,
# la prova non si scrive finché non viene confrontata (scheda 81 §4)
POCHI = 12

LIVELLI = ["Giochi Olimpici", "Campionati del Mondo", "Coppa del Mondo",
           "Campionati continentali", "Giochi multisport", "Campionati regionali"]

# Nomi ESATTI delle colonne del database (scheda 81 §7.1)
COLONNE = {
    "titolo": "Riga", "ginnasta": "Ginnasta", "noc": "NOC", "idfig": "ID FIG", "gender": "Gender",
    "posizione": "Posizione", "fase": "Fase raggiunta",
    "fin_pos": "Finale pos", "fin_punti": "Finale punti",
    "semi_pos": "Semifinale pos", "semi_punti": "Semifinale punti",
    "qual_pos": "Qualificazione pos", "qual_punti": "Qualificazione punti",
    "partenti": "Partenti", "torneo": "Torneo", "livello": "Livello", "data": "Data",
    "fonte": "Fonte", "uid": "ID univoco",
}
NUMERI = ("posizione", "fin_pos", "fin_punti", "semi_pos", "semi_punti", "qual_pos", "qual_punti", "partenti")
TESTI = ("ginnasta", "noc", "idfig", "uid")
SCELTE = ("gender", "fase", "torneo", "livello")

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
    "User-Agent": f"agente-trampoline-LA28/{VERSIONE} (+https://github.com/vier80/agente-trampoline)",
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


def chiave_nome(nome):
    """«LOFTY-EATON Noa» -> «EATON LOFTY NOA»: senza accenti, trattini e ordine delle parole."""
    s = unicodedata.normalize("NFKD", nome)
    s = "".join(c for c in s if not unicodedata.combining(c)).upper()
    return " ".join(sorted(re.findall(r"[A-Z0-9']+", s)))


def intero(v):
    return int(v) if str(v).strip() not in ("", "None") else None


def decimale(v):
    return round(float(v), 3) if str(v).strip() not in ("", "None") else None


def livello_di(nome_livello, titolo):
    """«level» del sito -> Livello di Notion; None = gara da non leggere."""
    n = pulisci(nome_livello).lower()
    if "junior" in n or "youth" in n or "age group" in n or n.startswith("test event"):
        return None
    if n == "olympic games":
        return "Giochi Olimpici"
    if n == "world championships":
        return "Campionati del Mondo"
    if n.startswith("world") and " cup" in n:          # World Cup, World Challenge Cup, World Cup qualifying for OG
        return "Coppa del Mondo"
    if n == "continental championships":
        return "Campionati continentali"
    # The World Games restano fuori: nel trampolino hanno solo il synchro, non olimpico
    if n in ("continental games", "commonwealth games", "mediterranean games",
             "fisu world universisty games", "fisu world university games",
             "other multisport events / games", "multisport events / games"):
        return "Giochi multisport"
    if n == "other regional championships / games":
        # la stessa etichetta copre i Giochi (Sudamericani, Centroamericani) e i campionati di area
        if re.search(r"\b(games|juegos|jeux|giochi)\b", titolo, re.I):
            return "Giochi multisport"
        return None if re.search(r"\bclub", titolo, re.I) else "Campionati regionali"
    return None


def libro_di(g):
    """Indirizzo del «Results book» ufficiale della gara, se il sito ce l'ha."""
    n = g.get("resultbook")
    return f"{SITO}/asset.php?id=fidb_{n}" if n else "non presente sul sito"


def nome_torneo(g):
    """Nome per il select «Torneo»: senza virgole, con anno, città e paese. Le tappe di Coppa hanno
    tutte lo stesso titolo («FIG World Cup 2026»): la città le distingue."""
    titolo = pulisci((g.get("title") or "").replace(",", " "))
    anno = g["endevent"][:4]
    if anno not in titolo:
        titolo = f"{titolo} {anno}"
    citta = g.get("city") or {}
    coda = f" - {pulisci(citta.get('name')).title()} ({(citta.get('country') or {}).get('code') or '?'})"
    return titolo[:100 - len(coda)].rstrip(" -") + coda    # un'opzione di Notion ha al massimo 100 caratteri


# ====================================================================== SITO FIG
def chiama(percorso, parametri=None):
    """Una chiamata al sito con 3 tentativi. Restituisce il contenuto di «data» (oppure None)."""
    global richieste_fatte
    errore = ""
    for tentativo in range(1, 4):
        try:
            r = sessione.get(API + percorso, params=parametri, timeout=60)
            richieste_fatte += 1
            time.sleep(PAUSA)
            if r.status_code == 200:
                try:
                    return r.json()["data"]
                except (ValueError, KeyError, TypeError):
                    errore = "risposta non JSON o senza «data»"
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
    """Gare principali già concluse dal DATA_INIZIO con il trampolino Senior."""
    oggi = date.today().isoformat()
    tutte = chiama("/sporteventswithresult/", {
        "from": DATA_INIZIO, "to": oggi, "level": "", "discipline": GRUPPO_TRAMPOLINO,
        "ageGroupType": "", "country": "", "title": "", "id": ""})
    if tutte is None:
        sys.exit(f"ERRORE: il sito non dà l'elenco delle gare ({errori_sito[-1]}).")
    gare, scartate = [], Counter()
    for g in tutte:
        if not any(d.get("id") == DISCIPLINA_TRA for d in g.get("disciplines") or []):
            continue
        if not g.get("endevent") or g["endevent"] < DATA_INIZIO or g["endevent"] >= oggi:
            continue                                       # in corso: si legge quando è finita
        if SOLO_GARA and SOLO_GARA != str(g["id"]) and SOLO_GARA.lower() not in nome_torneo(g).lower():
            continue
        dettaglio = chiama(f"/sportevents/{g['id']}/")     # il livello c'è solo nella scheda della gara
        if dettaglio is None:
            continue
        etichetta = (dettaglio.get("level") or {}).get("name") or ""
        g["_livello"] = livello_di(etichetta, g.get("title") or "")
        if g["_livello"] is None:
            scartate[etichetta or "senza livello"] += 1
            continue
        eta = chiama(f"/sportevents/{g['id']}/agecategories/") or []
        g["_senior"] = next((a["id"] for a in eta if a.get("name") == SENIOR), None)
        if g["_senior"] is None:
            scartate[f"{etichetta} senza Senior"] += 1
            continue
        g["_data"] = DATE_VERE.get(g["id"], g["endevent"])
        gare.append(g)
    log(f"  elenco del sito: {len(tutte)} gare di trampolino e tumbling, {len(gare)} da leggere")
    for k, v in scartate.most_common():
        log(f"    non lette: {v} · {k}")
    gare.sort(key=lambda g: (g["_data"], g["id"]))
    return gare


def leggi_integrazioni():
    """Righe dei libri ufficiali: {(id gara, Gender): [righe]}."""
    gruppi = {}
    if not FILE_INTEGRAZIONI.exists():
        if not DRY_RUN:
            sys.exit("ERRORE: manca integrazioni_trampoline.csv nel repository: senza quel file il lancio "
                     "vero scriverebbe classifiche incomplete.")
        log("⚠ manca integrazioni_trampoline.csv: uso solo il sito.")
        return gruppi
    with open(FILE_INTEGRAZIONI, encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f, delimiter=";"):
            gruppi.setdefault((int(r["id_gara"]), r["Gender"]), []).append({
                "id": pulisci(r["id_fig"]), "nome": pulisci(f"{r['cognome']} {r['nome']}"), "noc": r["noc"],
                **{f"{f}_pos": intero(r[f"{f}_pos"]) for f in ("qual", "semi", "fin")},
                **{f"{f}_punti": decimale(r[f"{f}_punti"]) for f in ("qual", "semi", "fin")},
                "libro": r["libro"]})
    return gruppi


def dal_sito(risultati, note):
    """Righe dell'API -> stessa forma delle integrazioni. Chi non ha nessun risultato (iscritto che
    non ha gareggiato) viene contato nelle note e tolto."""
    righe, assenti = [], []
    for x in risultati or []:
        if len(x.get("gymnasts") or []) != 1:
            note.append(f"⚠ riga con {len(x.get('gymnasts') or [])} ginnasti, saltata")
            continue
        p = x["gymnasts"][0]
        r = {"id": str(p.get("id") or ""), "nome": pulisci(f"{p.get('lastname')} {p.get('firstname')}"),
             "noc": pulisci(x.get("country")),
             "qual_pos": intero(x.get("rankqualif")), "qual_punti": decimale(x.get("scorequalif")),
             "semi_pos": intero(x.get("ranksemifinal")), "semi_punti": decimale(x.get("scoresemifinal")),
             "fin_pos": intero(x.get("rankfinal")), "fin_punti": decimale(x.get("scorefinal"))}
        if r["qual_pos"] is r["semi_pos"] is r["fin_pos"] is None:
            assenti.append(r["nome"])
        else:
            righe.append(r)
    if assenti:
        note.append(f"iscritti senza risultato (non scritti): {', '.join(assenti)}")
    return righe


def confronta(sito, libro, note):
    """Il libro vince: qui scrivo solo nel rapporto dove il sito dice altro."""
    per_id = {r["id"]: r for r in libro if r["id"]}
    for s in sito:
        b = per_id.get(s["id"])
        if b is None:
            note.append(f"⚠ {s['nome']} è sul sito ma non nel libro")
            continue
        for f, nome in (("fin", "finale"), ("semi", "semifinale"), ("qual", "qualificazione")):
            if s[f"{f}_pos"] is None:
                continue
            if s[f"{f}_pos"] != b[f"{f}_pos"] or abs((s[f"{f}_punti"] or 0) - (b[f"{f}_punti"] or 0)) > 0.006:
                note.append(f"sito ≠ libro, {nome} di {b['nome']}: sito {s[f + '_pos']}° {s[f + '_punti']}, "
                            f"libro {b[f + '_pos']}° {b[f + '_punti']} (uso il libro)")


def classifica(righe):
    """Calcola «Posizione» (il sito dà solo le classifiche delle singole fasi): prima i finalisti, poi
    chi si è fermato in semifinale, poi chi si è fermato in qualificazione, nell'ordine della fase.
    Alla pari nella fase = stessa posizione. Scrive anche «Fase raggiunta»."""
    base = 0
    restanti = list(righe)
    for f, nome in (("fin", "Finale"), ("semi", "Semifinale"), ("qual", "Qualificazione")):
        gruppo = [r for r in restanti if r[f"{f}_pos"] is not None]
        for r in gruppo:
            r["posizione"] = base + 1 + sum(x[f"{f}_pos"] < r[f"{f}_pos"] for x in gruppo)
            r["fase"] = nome
        base += len(gruppo)
        restanti = [r for r in restanti if r[f"{f}_pos"] is None]
    return sorted(righe, key=lambda r: r["posizione"])


def leggi_gara(g, categorie, integrazioni):
    """Righe pronte per Notion di una gara, note per il rapporto, prove «da integrare»."""
    righe, note, da_integrare = [], [], []
    torneo = nome_torneo(g)
    for prova, gender in PROVE.items():
        mie = []
        sito = dal_sito(chiama(f"/sportevents/{g['id']}/results/",
                               {"ageCategory": g["_senior"], "category": categorie[prova], "country": ""}), mie)
        libro = integrazioni.get((g["id"], gender))
        if libro:
            mie = [n for n in mie if not n.startswith("iscritti")]      # il libro dice chi ha gareggiato
            confronta(sito, libro, mie)
            blocco = classifica([dict(r) for r in libro])
            fonte = f"{SITO}/asset.php?id=fidb_{libro[0]['libro']}"
            mie.append(f"{len(libro)} righe dal libro ufficiale (sul sito: {len(sito)})")
        else:
            fonte = f"{SITO}/site/events/results.php?idEvent={g['id']}"
            mancanti = [n for f, n in (("qual", "la qualificazione"), ("fin", "la finale"))
                        if not any(r[f"{f}_pos"] is not None for r in sito)]
            if not sito or mancanti:
                da_integrare.append(f"{torneo} · {gender}: " + (
                    "nessun risultato sul sito" if not sito else "sul sito manca " + " e ".join(mancanti))
                    + f" · libro: {libro_di(g)}")
                note.extend(f"{gender}: {n}" for n in mie)
                continue
            posti = sorted(r["qual_pos"] for r in sito if r["qual_pos"] is not None)
            buchi = sum(1 for i, p in enumerate(posti) if p > i + 1 and (i == 0 or p != posti[i - 1]))
            if buchi or len(sito) <= POCHI:
                # ai Panamericani 2025 e 2026 il sito riporta solo i primi 8-10 ginnasti su 30
                avviso = f"solo {len(sito)} ginnasti" + (" e posti mancanti" if buchi else "")
                if g.get("resultbook"):
                    da_integrare.append(f"{torneo} · {gender}: {avviso}, da confrontare · libro: {libro_di(g)}")
                    note.extend(f"{gender}: {n}" for n in mie)
                    continue
                mie.append(f"⚠ {avviso}, e nessun libro ufficiale con cui confrontare: scritti come sul sito")
            blocco = classifica(sito)
        for r in blocco:
            for f in ("qual", "semi", "fin"):
                if (r[f"{f}_punti"] or 0) > 80:            # il record del mondo è sotto 70 punti
                    mie.append(f"⚠ punteggio impossibile di {r['nome']}: {r[f + '_punti']}")
            paese = NEUTRALI.get(r["id"], r["noc"]) if r["noc"].startswith("AIN") else r["noc"]
            if paese.startswith("AIN"):
                da_integrare.append(f"{torneo} · {gender}: {r['nome']} (ID FIG {r['id'] or '?'}) è AIN: "
                                    "aggiungere il paese all'elenco NEUTRALI (riga non scritta)")
                continue
            righe.append({
                COLONNE["titolo"]: f"{r['nome']} · {torneo}", COLONNE["ginnasta"]: r["nome"],
                COLONNE["noc"]: paese, COLONNE["idfig"]: r["id"], COLONNE["gender"]: gender,
                COLONNE["posizione"]: r["posizione"], COLONNE["fase"]: r["fase"],
                **{COLONNE[k]: r[k] for k in ("fin_pos", "fin_punti", "semi_pos", "semi_punti",
                                              "qual_pos", "qual_punti")},
                COLONNE["partenti"]: len(blocco), COLONNE["torneo"]: torneo, COLONNE["livello"]: g["_livello"],
                COLONNE["data"]: g["_data"], COLONNE["fonte"]: fonte,
                # ID univoco: NON va mai cambiato (creerebbe doppioni)
                COLONNE["uid"]: f"FIG|{g['id']}|{gender}|" + (r["id"] or f"{chiave_nome(r['nome'])}|{paese}"),
                "_nome": (str(g["id"]), gender, chiave_nome(r["nome"])),     # per il secondo controllo
            })
        note.extend(f"{gender}: {n}" for n in mie)
    return righe, note, da_integrare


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
    """Si ferma se nel database manca una colonna con il nome esatto della scheda 81."""
    props = notion("GET", f"/databases/{DATABASE_ID}")["properties"]
    mancanti = [c for c in COLONNE.values() if c not in props]
    if mancanti:
        sys.exit("ERRORE: nel database non trovo le colonne: " + ", ".join(mancanti)
                 + ". Colonne presenti: " + ", ".join(props))


LIMITE_NOTION = 10000   # una ricerca dell'API restituisce al massimo 10.000 righe (regola 11 del README)


def gia_in_notion():
    """Legge le righe già scritte, a blocchi (Livello × Gender). Restituisce gli «ID univoco» e le
    terne (gara, Gender, nome), che riconoscono un ginnasta anche se il codice FIG arriva dopo."""
    ids, nomi = set(), set()

    def leggi_testo(props, chiave):
        parti = (props.get(COLONNE[chiave]) or {}).get("rich_text") or []
        return "".join(x.get("plain_text", "") for x in parti)

    filtri = [{"and": [{"property": COLONNE["livello"], "select": {"equals": livello}},
                       {"property": COLONNE["gender"], "select": {"equals": gender}}]}
              for livello in LIVELLI for gender in PROVE.values()]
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
                uid = leggi_testo(pagina["properties"], "uid")
                if uid:
                    ids.add(uid)
                    pezzi = uid.split("|")
                    if len(pezzi) >= 4:
                        nomi.add((pezzi[1], pezzi[2], chiave_nome(leggi_testo(pagina["properties"], "ginnasta"))))
            if not dati.get("has_more"):
                break
            cursore = dati["next_cursor"]
        if n >= LIMITE_NOTION:
            sys.exit(f"ERRORE: una lettura ha {n} righe, il limite di Notion. Va divisa ancora.")
    return ids, nomi


def crea_riga(r):
    """Scrive una riga nuova (non modifica e non cancella mai righe esistenti)."""
    props = {COLONNE["titolo"]: {"title": [{"text": {"content": r[COLONNE["titolo"]][:2000]}}]},
             COLONNE["data"]: {"date": {"start": r[COLONNE["data"]]}},
             COLONNE["fonte"]: {"url": r[COLONNE["fonte"]]}}
    for k in TESTI:
        v = r[COLONNE[k]]
        props[COLONNE[k]] = {"rich_text": [{"text": {"content": str(v)[:2000]}}] if v else []}
    for k in SCELTE:
        v = r[COLONNE[k]]
        props[COLONNE[k]] = {"select": {"name": str(v).replace(",", " ")[:100]} if v else None}
    for k in NUMERI:
        props[COLONNE[k]] = {"number": r[COLONNE[k]]}
    notion("POST", "/pages", json={"parent": {"database_id": DATABASE_ID}, "properties": props})


# ====================================================================== GIRO COMPLETO
COLONNE_CSV = ["ID univoco", "Torneo", "Livello", "Data", "Gender", "Posizione", "Ginnasta", "NOC", "ID FIG",
               "Fase raggiunta", "Finale pos", "Finale punti", "Semifinale pos", "Semifinale punti",
               "Qualificazione pos", "Qualificazione punti", "Partenti", "Fonte", "Esito"]


def main():
    log(f"Agente Trampoline {VERSIONE} · {datetime.now(timezone.utc):%d/%m/%Y %H:%M} UTC · "
        f"{'PROVA (non scrive su Notion)' if DRY_RUN else 'LANCIO VERO'} · dal {DATA_INIZIO}"
        + (f" · solo gara «{SOLO_GARA}»" if SOLO_GARA else ""))
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", DATA_INIZIO):
        sys.exit(f"ERRORE: DATA_INIZIO deve essere AAAA-MM-GG (ho ricevuto «{DATA_INIZIO}»).")

    # 1. Notion: controllo delle colonne e lettura delle righe già scritte
    ids, nomi = set(), set()
    if NOTION_TOKEN and DATABASE_ID:
        controlla_colonne()
        ids, nomi = gia_in_notion()
        log(f"Righe già in Notion: {len(ids):,}")
    elif not DRY_RUN:
        sys.exit("ERRORE: mancano NOTION_TOKEN o NOTION_DATABASE_ID (Secrets del repository).")
    else:
        log("Notion non letto (prova senza Secrets): tutte le righe risultano nuove.")

    # 2. Libri ufficiali ed elenco delle gare
    integrazioni = leggi_integrazioni()
    log(f"Righe dai libri ufficiali: {sum(map(len, integrazioni.values()))} "
        f"({len({k[0] for k in integrazioni})} gare)")
    gare = elenco_gare()
    log(f"Gare principali da leggere: {len(gare)}\n")
    if not gare:
        log("Nessuna gara scelta: controlla DATA_INIZIO e SOLO_GARA.")
    categorie = {}
    if gare:                                   # numeri di «Men Individual» e «Women Individual»
        elenco = chiama(f"/sportevents/{gare[0]['id']}/categories/", {"idDiscipline": DISCIPLINA_TRA}) or []
        categorie = {c["name"]: c["id"] for c in elenco if c.get("name") in PROVE}
        if len(categorie) != len(PROVE):
            sys.exit(f"ERRORE: il sito ha cambiato i nomi delle prove: {[c.get('name') for c in elenco]}")

    # 3. Lettura delle classifiche e scrittura delle righe nuove
    tutte, visti, scritte, errori_notion, fermato, aperte = [], Counter(), 0, 0, False, []
    for g in gare:
        if minuti() > TEMPO_MAX_MINUTI:
            log(f"\n⏱ Limite di {TEMPO_MAX_MINUTI:.0f} minuti: mi fermo, il prossimo lancio riprende da qui.")
            fermato = True
            break
        righe, note, da_integrare = leggi_gara(g, categorie, integrazioni)
        aperte.extend(da_integrare)
        for r in righe:
            uid = r["ID univoco"]
            visti[uid] += 1
            if visti[uid] > 1:
                r["Esito"] = "ripetuta nel lancio (non scritta)"
            elif uid in ids:
                r["Esito"] = "già in Notion"
            elif r["_nome"] in nomi:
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
        log(f"· {g['_data']} {nome_torneo(g)} [{g['_livello']}, {g['id']}] · righe {len(righe)}, "
            f"nuove {sum(r['Esito'] in ('nuova', 'scritta') for r in righe)}")
        for gender in PROVE.values():
            blocco = [r for r in righe if r["Gender"] == gender]
            if blocco:
                log(f"    {gender}: {len(blocco)} · " + ", ".join(
                    f"{r['Ginnasta']} {r['Finale punti']}" for r in blocco if r["Posizione"] <= 3))
        for n in note:
            log(f"    nota: {n}")

    # 4. Rapporto
    with open(CARTELLA / "prova_trampoline.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=COLONNE_CSV, delimiter=";", extrasaction="ignore")
        w.writeheader()
        w.writerows(tutte)

    def conta(chiave):
        return " · ".join(f"{k} {v:,}" for k, v in Counter(r[chiave] for r in tutte if r[chiave]).most_common())

    log("\n" + "=" * 70)
    log(f"Gare lette: {len(gare)} · righe: {len(tutte):,} · ginnasti diversi: "
        f"{len({r['ID FIG'] or r['_nome'][2] for r in tutte}):,}"
        f" · nuove: {sum(r['Esito'] in ('nuova', 'scritta') for r in tutte):,} · scritte: {scritte:,}"
        f" · errori Notion: {errori_notion}")
    log(f"Per livello: {conta('Livello')}")
    log(f"Per genere: {conta('Gender')}")
    log(f"Per fase raggiunta: {conta('Fase raggiunta')}")
    log(f"Classifiche: {len({(r['Torneo'], r['Gender']) for r in tutte})} · righe con Posizione 1: "
        f"{sum(r['Posizione'] == 1 for r in tutte)} (i due numeri devono essere uguali)")
    log(f"Righe senza ID FIG: {sum(not r['ID FIG'] for r in tutte)} · senza NOC: {sum(not r['NOC'] for r in tutte)}")
    log(f"ID univoci ripetuti nel lancio: {sum(v > 1 for v in visti.values())} (deve essere 0) · "
        f"possibili doppioni non scritti: {sum(r['Esito'].startswith('possibile') for r in tutte)}")
    log(f"DA INTEGRARE (prove o ginnasti non scritti): {len(aperte)}")
    for a in aperte:
        log(f"  ⚠ {a}")
    italiani = [r for r in tutte if r["NOC"] == "ITA"]
    log(f"Italia: {len(italiani)} righe, {len({r['ID FIG'] for r in italiani})} ginnasti · migliori piazzamenti:")
    for r in sorted(italiani, key=lambda x: (x["Posizione"], x["Data"]))[:15]:
        log(f"  {r['Posizione']}° su {r['Partenti']} · {r['Ginnasta']} · {r['Torneo']}")
    log(f"Richieste al sito: {richieste_fatte} · errori del sito: {len(errori_sito)}")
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
        (CARTELLA / "rapporto_trampoline.txt").write_text("\n".join(righe_rapporto) + "\n", encoding="utf-8")
    # lancio «rosso» su GitHub se c'è qualcosa da guardare nel rapporto
    if errori_sito or any("Errore Notion" in r for r in righe_rapporto):
        sys.exit(1)
