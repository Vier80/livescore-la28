#!/usr/bin/env python3
"""Agente Triathlon – risultati (World Triathlon -> Notion) · progetto LA28 · scheda 79

Versione 0.2 (15/12/2026): aggiunta la Coppa del Mondo (decisione D6 di Gualtiero).
-----------------------------------------------------------------------------------
Legge da triathlon.org i risultati ELITE delle gare principali e li scrive in Notion:
UNA RIGA PER ATLETA E PER GARA (nella staffetta mista: una riga per squadra).

Da non confondere con «agente-triathlon-la28» (scheda 59), che SIMULA i qualificati:
questo agente raccoglie i RISULTATI.

Come trova i dati (pagine e chiamate pubbliche del sito, nessuna chiave):
    1. /events/__sitemap__/en.xml              elenco di tutti gli eventi del sito
    2. /events/api/event/<slug>                date, stato e categorie ufficiali dell'evento
    3. /events/api/programs/<id evento>        gare dell'evento («Elite Men», «Mixed Relay»…)
    4. /events/api/results/<id evento>/<gara>  classifica con tempi e frazioni

Eventi tenuti (categoria ufficiale di World Triathlon -> «Livello» in Notion):
    Olympic Games (dal nome)                    -> Giochi Olimpici
    World Championship Finals                   -> Finale WTCS
    World Championship Series                   -> WTCS
    World Cup                                   -> Coppa del Mondo
    World Championships                         -> Campionati del Mondo (staffetta mista)
    Major Games, Recognised Games               -> Giochi multisport
    Continental Championships                   -> Campionati continentali

Gare tenute: solo «Elite Men», «Elite Women», «Mixed Relay».
NON si leggono «U23 …» e «Rankings Only …»: sono estratti della stessa gara Elite
(le stesse persone, con la posizione ricalcolata) e creerebbero doppioni.

Regole:
- scrive SOLO righe nuove: non modifica e non cancella mai (regola 10 del README).
  Se il sito corregge un risultato già scritto, il rapporto lo SEGNALA e basta;
- aspetta GIORNI_ATTESA giorni dalla fine dell'evento, così la classifica è definitiva;
- legge Notion a blocchi (Livello × Gender) per il limite delle 10.000 righe (regola 11).

Variabili (Secrets del repository): NOTION_TOKEN, NOTION_DATABASE_ID.
Variabili del workflow: DRY_RUN ("true" = prova, non scrive), DATA_INIZIO (AAAA-MM-GG),
SOLO_GARA (facoltativo: testo contenuto nel nome dell'evento, oppure il suo numero).
Risultati del lancio: rapporto_triathlon.txt e prova_triathlon.csv (si apre con Excel).
"""

import csv
import os
import re
import sys
import time
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import requests

# ====================================================================== IMPOSTAZIONI
VERSIONE = "0.2"
CARTELLA = Path(".")
SITO = "https://triathlon.org"
PAUSA = 0.8                 # secondi tra una richiesta e l'altra al sito (cortesia)
PAUSA_NOTION = 0.35         # secondi tra una scrittura e l'altra su Notion
GIORNI_ATTESA = 2           # giorni dopo la fine dell'evento prima di leggerlo
TEMPO_MAX_MINUTI = float(os.getenv("TEMPO_MAX_MINUTI", "").strip() or 330)

NOTION_TOKEN = os.getenv("NOTION_TOKEN", "").strip()
_grezzo = os.getenv("NOTION_DATABASE_ID", "").strip().replace("-", "")
_trovato = re.search(r"[0-9a-fA-F]{32}", _grezzo)      # accetta anche il link completo del database
DATABASE_ID = _trovato.group(0) if _trovato else _grezzo
DRY_RUN = os.getenv("DRY_RUN", "true").strip().lower() != "false"
DATA_INIZIO = (os.getenv("DATA_INIZIO", "") or "2025-01-01").strip()
# Nel campo va scritto solo il valore; tolgo comunque «solo_gara =» e le virgolette (README §5)
SOLO_GARA = re.sub(r"^\s*solo_gara\s*[:=]\s*", "", os.getenv("SOLO_GARA", ""), flags=re.I).strip().strip("'\"").strip()

# --- Scelte di Gualtiero del 15/12/2026 (scheda 79 §6) ---
# Eventi esclusi dal nome: staffetta per club (non nazionali) e Giochi giovanili o Masters.
# «Youth» da solo NON basta: i Campionati asiatici super sprint 2026 hanno anche le gare Elite.
ESCLUDI_NOMI = re.compile(r"\bclub\b|\b(junior|youth|masters)\b.*\bgames\b", re.I)

# Gare tenute: nome ESATTO sul sito -> (Gender, Disciplina) in Notion
GARE = {
    "Elite Men": ("Men", "Individuale"),
    "Elite Women": ("Women", "Individuale"),
    "Mixed Relay": ("Mixed", "Staffetta mista"),
}
LIVELLI = ["Giochi Olimpici", "Finale WTCS", "WTCS", "Campionati del Mondo", "Coppa del Mondo",
           "Campionati continentali", "Giochi multisport"]
STATI_NOTI = {"DNF", "DNS", "DSQ", "LAP", "NC"}

# Primo filtro sugli indirizzi, per non aprire 6.700 eventi: parole che servono e che escludono.
# La scelta vera si fa dopo, sulle categorie ufficiali (funzione livello_evento).
SLUG_SI = re.compile(r"champ|wtcs|wtcf|games|olympic|series|relay|world-triathlon-(?:womens-|women-s-)?cup")
SLUG_NO = re.compile(r"national|age-group|para-champ|paratriathlon|paralympic|para-series|duathlon|"
                     r"aquathlon|aquabike|winter|long-distance|middle-distance|t100|t50-|cross-champ|"
                     r"cross-triathlon|masters|-history|test-event")
# Pagine di presentazione del sito, non eventi: rispondono 404 all'API
PAGINE_SITO = {"olympics", "wtcs", "youth-olympic-games"}
ALTRE_DISCIPLINE = {"Duathlon", "Aquathlon", "Cross Triathlon", "Cross Duathlon", "Aquabike",
                    "Winter Triathlon", "Winter Duathlon", "Long Distance Triathlon"}

# Nomi ESATTI delle colonne del database (scheda 79 e 01_schema_notion.md)
COLONNE = {
    "titolo": "Riga", "atleta": "Atleta", "noc": "NOC", "codice": "Codice WT",
    "nascita": "Anno di nascita", "componenti": "Componenti", "codici_comp": "Codici componenti",
    "gender": "Gender", "disciplina": "Disciplina", "distanza": "Distanza",
    "posizione": "Posizione", "stato": "Stato", "tempo": "Tempo",
    "nuoto": "Nuoto", "t1": "T1", "bici": "Bici", "t2": "T2", "corsa": "Corsa",
    "partenti": "Partenti", "torneo": "Torneo", "livello": "Livello", "data": "Data",
    "note": "Note", "fonte": "Fonte", "uid": "ID univoco",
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
    # User-Agent onesto: dice che è un programma e a cosa serve
    "User-Agent": f"agente-triathlon-risultati/{VERSIONE} (progetto personale LA28; github.com/Vier80)",
    "Accept-Language": "en-GB,en;q=0.9",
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
    return re.sub(r"\s+", " ", str(testo or "")).strip()


def nome_atleta(x):
    """'Alessio' + 'Crociani' -> 'CROCIANI Alessio' (come negli altri database dei risultati)."""
    return pulisci(f"{pulisci(x.get('athlete_last')).upper()} {pulisci(x.get('athlete_first'))}")


def nome_squadra(titolo):
    """'Team I France' -> 'France' · 'Team II Japan' -> 'Japan II' (seconda squadra della nazione)."""
    t = pulisci(titolo)
    m = re.match(r"^Team\s+([IVX]+)\s+(.+)$", t)
    if not m:
        return t
    return m.group(2) if m.group(1) == "I" else f"{m.group(2)} {m.group(1)}"


def secondi(tempo):
    """'01:42:42' -> 6162 · qualunque altra cosa (DNF, vuoto) -> None."""
    m = re.fullmatch(r"(\d{1,2}):(\d{2}):(\d{2})(?:\.\d+)?", pulisci(tempo))
    return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + int(m.group(3)) if m else None


def tempo_vero(tempo):
    """Il sito scrive '00:00:00' per le frazioni non corse: in Notion la casella resta vuota."""
    return pulisci(tempo) if secondi(tempo) else ""


def distanza_gara(gara, risultati):
    """Standard / Sprint / Super sprint. Il campo del sito a volte è vuoto (es. Finale 2026):
    allora guardo i metri di nuoto e, se mancano anche quelli, il tempo del vincitore."""
    if gara.get("team"):
        return ""                                       # nella staffetta non serve
    scritta = {"standard": "Standard", "sprint": "Sprint", "super_sprint": "Super sprint"}
    if gara.get("prog_distance_category") in scritta:
        return scritta[gara["prog_distance_category"]]
    for d in gara.get("prog_distances") or []:
        if pulisci(d.get("segment")).lower() == "swim" and d.get("distance"):
            m = d["distance"]
            return "Standard" if m >= 1200 else "Sprint" if m >= 600 else "Super sprint"
    primo = min((s for s in (secondi(x.get("total_time")) for x in risultati) if s), default=None)
    if not primo:
        return ""
    return "Standard" if primo >= 80 * 60 else "Sprint" if primo >= 35 * 60 else "Super sprint"


def data_gara(scritta, ev):
    """Giorno della gara. Se è lontano dalle date dell'evento è un refuso del sito
    (staffetta di Napier 2026 datata 2025): allora uso il primo giorno dell'evento."""
    inizio = date.fromisoformat(ev["start_date"])
    fine = date.fromisoformat(ev.get("finish_date") or ev["start_date"])
    try:
        giorno_ = date.fromisoformat((scritta or "")[:10])
    except ValueError:
        return inizio.isoformat(), bool(scritta)
    if inizio - timedelta(days=10) <= giorno_ <= fine + timedelta(days=10):
        return giorno_.isoformat(), False
    return inizio.isoformat(), True


# ====================================================================== TRIATHLON.ORG
def scarica(percorso, json_=True):
    """Una richiesta al sito con 3 tentativi. Restituisce il JSON (o il testo), oppure None."""
    global richieste_fatte
    errore = ""
    for tentativo in range(1, 4):
        try:
            r = sessione.get(SITO + percorso, timeout=60)
            richieste_fatte += 1
            time.sleep(PAUSA)
            if r.status_code == 200:
                if not json_:
                    return r.text
                try:
                    return r.json()
                except ValueError:
                    errore = "risposta non JSON"
            else:
                errore = f"HTTP {r.status_code}"
                if r.status_code in (401, 403, 404):
                    break                               # inutile insistere
        except requests.RequestException as e:
            errore = f"{type(e).__name__}: {e}"
        if tentativo < 3:
            time.sleep(3 * tentativo)
    errori_sito.append(f"{percorso}: {errore}")
    return None


def indirizzi_candidati(xml):
    """Gli eventi della sitemap che potrebbero interessare.
    ATTENZIONE: l'anno nell'indirizzo non è affidabile. Gli Europei 2025 di Istanbul stanno in
    «2024-europe-triathlon-championships-istanbul» e i Giochi asiatici 2026 in «20th-asian-games…»:
    tengo quindi un anno in più per parte e gli indirizzi senza anno. La data vera la dà l'API."""
    primo, ultimo = int(DATA_INIZIO[:4]) - 1, date.today().year + 1
    trovati = re.findall(r"<loc>\s*https://(?:www\.)?triathlon\.org/events/([^<\s/]+)\s*</loc>", xml)
    scelti = []
    for slug in dict.fromkeys(trovati):                 # toglie i ripetuti, tiene l'ordine
        m = re.match(r"^(\d{4})-", slug)
        if m and not primo <= int(m.group(1)) <= ultimo:
            continue
        if slug not in PAGINE_SITO and SLUG_SI.search(slug) and not SLUG_NO.search(slug):
            scelti.append(slug)
    return scelti, len(trovati)


def livello_evento(ev):
    """Il «Livello» dalle categorie ufficiali, oppure '' se l'evento non interessa."""
    nome = ev.get("name") or ""
    cat = {((c or {}).get("event_category_id") or {}).get("name") for c in ev.get("categories") or []}
    if ESCLUDI_NOMI.search(nome):
        return ""
    if "Triathlon" not in cat and cat & ALTRE_DISCIPLINE:
        return ""        # duathlon, aquathlon… (es. World Games, Giochi della solidarietà islamica)
    if re.search(r"\bOlympic Games\b", nome, re.I):
        return "Giochi Olimpici"
    if "World Championship Finals" in cat:
        return "Finale WTCS"
    if "World Championship Series" in cat:
        return "WTCS"
    if "World Cup" in cat:
        # il Supertri E 2025 ha anche la categoria «World Cup», ma è una gara «E» a eliminazione,
        # non una tappa di Coppa. La Coppa indoor ha una categoria sua («World Indoor Cup»): esclusa
        return "" if "Supertri E Finals" in cat else "Coppa del Mondo"
    # i Giochi prima dei continentali: i Giochi asiatici hanno tutte e due le categorie.
    # «Games» nel nome: i Centroamericani e dei Caraibi 2026 sul sito non hanno la categoria dei Giochi
    if cat & {"Major Games", "Recognised Games"} or \
            ("Triathlon" in cat and re.search(r"\bGames\b", nome) and "Continental Cup" not in cat
             and "Qualification Event" not in cat):
        return "Giochi multisport"
    if "World Championships" in cat:
        return "Campionati del Mondo"
    if "Continental Championships" in cat:
        return "Campionati continentali"
    return ""


def elenco_eventi():
    """Eventi principali finiti, dal DATA_INIZIO a oggi, ordinati per data."""
    xml = scarica("/events/__sitemap__/en.xml", json_=False)
    if not xml or "</urlset>" not in xml[-300:]:
        sys.exit("ERRORE: l'elenco degli eventi di triathlon.org non risponde o è incompleto. "
                 + " · ".join(errori_sito))
    candidati, totale = indirizzi_candidati(xml)
    log(f"Eventi sul sito: {totale:,} · da controllare: {len(candidati)}")
    limite = (date.today() - timedelta(days=GIORNI_ATTESA)).isoformat()
    eventi, visti = [], set()
    for slug in candidati:
        dati = scarica(f"/events/api/event/{slug}")
        ev = (dati or {}).get("event")
        if not ev or not ev.get("start_date") or ev["id"] in visti:
            continue
        visti.add(ev["id"])
        fine = ev.get("finish_date") or ev["start_date"]
        if ev["start_date"] < DATA_INIZIO or fine > limite or ev.get("status") == "cancelled":
            continue
        livello = livello_evento(ev)
        if not livello:
            continue
        if SOLO_GARA and SOLO_GARA.lower() not in f"{ev.get('name')} {slug}".lower() \
                and SOLO_GARA != str(ev["id"]):
            continue
        ev["_livello"], ev["_slug"] = livello, slug
        eventi.append(ev)
    eventi.sort(key=lambda e: (e["start_date"], e["id"]))
    return eventi


def nome_torneo(ev):
    """Nome per il select «Torneo»: senza virgole (non ammesse), con l'anno e il paese,
    es. «2026 World Triathlon Championship Series Hamburg (GER)»."""
    n = pulisci((ev.get("name") or "").replace(",", " "))
    if not re.search(r"\b20\d{2}\b", n):
        n = f"{ev['start_date'][:4]} {n}"
    paese = (ev.get("country_id") or {}).get("noc_a3")
    return (f"{n[:93]} ({paese})" if paese else n)[:100]


def righe_gara(ev, gara):
    """Trasforma la classifica di una gara nelle righe da scrivere in Notion."""
    gender, disciplina = GARE[pulisci(gara["prog_name"])]
    risultati = gara.get("results") or []
    torneo, note = nome_torneo(ev), []
    giorno_, corretta = data_gara(gara.get("prog_date"), ev)
    if corretta:
        note.append(f"data del sito errata ({gara.get('prog_date')}), uso {giorno_}")
    distanza = distanza_gara(gara, risultati)
    attesi = gara.get("results_count")
    if isinstance(attesi, int) and attesi != len(risultati):
        note.append(f"classifica incompleta: {len(risultati)} righe su {attesi}")

    # Gara trasformata (es. Kingscliff 2025: niente nuoto, si è corso un duathlon).
    # La prima frazione allora NON è nuoto: la lascio vuota e lo scrivo nelle Note.
    segmenti = [pulisci(d.get("segment")).lower() for d in gara.get("prog_distances") or []]
    senza_nuoto = bool(segmenti) and not segmenti[0].startswith("swim")
    if senza_nuoto:
        note.append("gara senza nuoto (trasformata in duathlon)")

    fonte = f"{SITO}/events/{ev['_slug']}/results?program={gara['prog_id']}"
    righe = []
    for x in risultati:
        squadra = disciplina == "Staffetta mista"
        nome = nome_squadra(x.get("team_title")) if squadra else nome_atleta(x)
        codice = x.get("team_id") if squadra else x.get("athlete_id")
        if not nome or not codice:
            note.append(f"riga senza nome o codice saltata: {nome or codice or '?'}")
            continue
        # «position» è un numero, oppure una sigla (DNF…), oppure vuota: allora la sigla è nel tempo
        pos = x.get("position")
        if isinstance(pos, str) and pos.isdigit():
            pos = int(pos)
        posizione = pos if isinstance(pos, int) and pos > 0 else None
        tempo = pulisci(x.get("total_time"))
        stato = ""
        if posizione is None:
            stato = pulisci(pos).upper() or (tempo.upper() if not secondi(tempo) else "") or "NC"
        frazioni = [tempo_vero(t) for t in x.get("splits") or []]
        frazioni += [""] * (5 - len(frazioni))
        componenti = codici = ""
        note_riga = []
        if squadra:
            membri = sorted(x.get("team_members") or [], key=lambda m: m.get("team_order") or 99)
            componenti = " / ".join(
                pulisci(f"{nome_atleta(m)} {tempo_vero(m.get('total_time'))}") for m in membri)
            codici = ",".join(str(m["athlete_id"]) for m in membri if m.get("athlete_id"))
            if len(membri) > 4:
                note_riga.append(f"{len(membri)} componenti sul sito")
                note.append(f"{nome}: {len(membri)} componenti invece di 4")
            frazioni = [""] * 5                         # nella staffetta i tempi sono dei componenti
        elif senza_nuoto:
            note_riga.append(f"Gara senza nuoto: prima frazione di corsa {frazioni[0]}".strip())
            frazioni[0] = ""
        righe.append({
            "Riga": f"{nome} · {disciplina + ' · ' if squadra else ''}{torneo}",
            "Atleta": nome, "NOC": pulisci(x.get("team_noc") if squadra else x.get("athlete_noc")),
            "Codice WT": str(codice), "Anno di nascita": x.get("athlete_yob") or None,
            "Componenti": componenti, "Codici componenti": codici,
            "Gender": gender, "Disciplina": disciplina, "Distanza": distanza,
            "Posizione": posizione, "Stato": stato, "Tempo": tempo_vero(tempo),
            "Nuoto": frazioni[0], "T1": frazioni[1], "Bici": frazioni[2],
            "T2": frazioni[3], "Corsa": frazioni[4],
            "Partenti": len(risultati), "Torneo": torneo, "Livello": ev["_livello"],
            "Data": giorno_, "Note": " · ".join(note_riga), "Fonte": fonte,
            # ID univoco: NON va mai cambiato (creerebbe doppioni)
            "ID univoco": f"WTRI|{ev['id']}|{gender}|{codice}",
        })
    return righe, note


def leggi_evento(ev):
    """Tutte le righe delle gare Elite e della staffetta di un evento."""
    programmi = (scarica(f"/events/api/programs/{ev['id']}") or {}).get("data") or []
    righe, note = [], []
    for p in programmi:
        nome = pulisci(p.get("prog_name"))
        if nome not in GARE:
            continue
        if not p.get("results"):
            note.append(f"{nome}: risultati non ancora pubblicati")
            continue
        gara = (scarica(f"/events/api/results/{ev['id']}/{p['prog_id']}") or {}).get("data")
        if not gara:
            note.append(f"{nome}: classifica non letta")
            continue
        r, n = righe_gara(ev, gara)
        righe += r
        note += [f"{nome}: {t}" for t in n]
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
    """Si ferma se nel database manca una colonna con il nome esatto della scheda 79."""
    props = notion("GET", f"/databases/{DATABASE_ID}")["properties"]
    mancanti = [c for c in COLONNE.values() if c not in props]
    if mancanti:
        sys.exit("ERRORE: nel database non trovo le colonne: " + ", ".join(mancanti)
                 + ". Colonne presenti: " + ", ".join(props))


LIMITE_NOTION = 10000   # una ricerca dell'API restituisce al massimo 10.000 righe (regola 11)


def gia_in_notion():
    """{ID univoco: (posizione, stato)} delle righe già scritte. Lettura divisa per
    Livello × Gender, più le righe senza Livello: nessuna si avvicina alle 10.000 righe."""
    gia, filtri = {}, []
    for livello in LIVELLI:
        for gender in ("Men", "Women", "Mixed"):
            filtri.append({"and": [{"property": COLONNE["livello"], "select": {"equals": livello}},
                                   {"property": COLONNE["gender"], "select": {"equals": gender}}]})
    filtri.append({"property": COLONNE["livello"], "select": {"is_empty": True}})
    for filtro in filtri:
        n, cursore = 0, None
        while True:
            corpo = {"page_size": 100, "filter": filtro}
            if cursore:
                corpo["start_cursor"] = cursore
            dati = notion("POST", f"/databases/{DATABASE_ID}/query", json=corpo)
            for pagina in dati["results"]:
                p = pagina["properties"]
                uid = "".join(t.get("plain_text", "") for t in
                              (p.get(COLONNE["uid"]) or {}).get("rich_text") or [])
                if uid:
                    gia[uid] = ((p.get(COLONNE["posizione"]) or {}).get("number"),
                                ((p.get(COLONNE["stato"]) or {}).get("select") or {}).get("name") or "")
                n += 1
            if not dati.get("has_more"):
                break
            cursore = dati["next_cursor"]
        if n >= LIMITE_NOTION:
            sys.exit(f"ERRORE: una lettura ha {n} righe, il limite di Notion. Va divisa ancora.")
    return gia


def testo(v):
    return {"rich_text": [{"text": {"content": str(v)[:2000]}}] if v else []}


def scelta(v):
    return {"select": {"name": str(v).replace(",", " ")[:100]} if v else None}


def crea_riga(r):
    """Scrive una riga nuova (non modifica e non cancella mai righe esistenti)."""
    props = {COLONNE["titolo"]: {"title": [{"text": {"content": r["Riga"][:2000]}}]}}
    for c in ("atleta", "noc", "codice", "componenti", "codici_comp", "tempo",
              "nuoto", "t1", "bici", "t2", "corsa", "note", "uid"):
        props[COLONNE[c]] = testo(r[COLONNE[c]])
    for c in ("gender", "disciplina", "distanza", "stato", "torneo", "livello"):
        props[COLONNE[c]] = scelta(r[COLONNE[c]])
    for c in ("nascita", "posizione", "partenti"):
        props[COLONNE[c]] = {"number": r[COLONNE[c]]}
    props[COLONNE["data"]] = {"date": {"start": r["Data"]}}
    props[COLONNE["fonte"]] = {"url": r["Fonte"]}
    notion("POST", "/pages", json={"parent": {"database_id": DATABASE_ID}, "properties": props})


# ====================================================================== GIRO COMPLETO
COLONNE_CSV = ["ID univoco"] + [c for c in COLONNE.values() if c not in ("Riga", "ID univoco")] + ["Esito"]


def main():
    log(f"Agente Triathlon {VERSIONE} · {datetime.now(timezone.utc):%d/%m/%Y %H:%M} UTC · "
        f"{'PROVA (non scrive su Notion)' if DRY_RUN else 'LANCIO VERO'} · dal {DATA_INIZIO}"
        + (f" · solo gara «{SOLO_GARA}»" if SOLO_GARA else ""))
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", DATA_INIZIO):
        sys.exit(f"ERRORE: DATA_INIZIO deve essere AAAA-MM-GG (ho ricevuto «{DATA_INIZIO}»).")

    # 1. Notion: controllo delle colonne e lettura degli ID già scritti
    gia = {}
    if not DRY_RUN and not (NOTION_TOKEN and DATABASE_ID):
        sys.exit("ERRORE: mancano NOTION_TOKEN o NOTION_DATABASE_ID (Secrets del repository).")
    if NOTION_TOKEN and DATABASE_ID:
        controlla_colonne()
        gia = gia_in_notion()
        log(f"Righe già in Notion: {len(gia):,}")
    else:
        log("Notion non letto (prova senza Secrets): tutte le righe risultano nuove.")

    # 2. triathlon.org: elenco degli eventi
    eventi = elenco_eventi()
    log(f"Eventi principali da leggere: {len(eventi)}\n")
    if not eventi:
        log("Nessun evento scelto: controlla DATA_INIZIO e SOLO_GARA.")

    # 3. Lettura delle classifiche e scrittura delle righe nuove
    tutte, visti, correzioni = [], Counter(), []
    scritte, errori_notion, fermato = 0, 0, False
    for ev in eventi:
        if minuti() > TEMPO_MAX_MINUTI:
            log(f"\n⏱ Limite di {TEMPO_MAX_MINUTI:.0f} minuti: mi fermo, il prossimo lancio riprende da qui.")
            fermato = True
            break
        righe, note = leggi_evento(ev)
        nuove = 0
        for r in righe:
            uid = r["ID univoco"]
            visti[uid] += 1
            if visti[uid] > 1:
                r["Esito"] = "ripetuta nel lancio (non scritta)"
            elif uid in gia:
                r["Esito"] = "già in Notion"
                if gia[uid] != (r["Posizione"], r["Stato"]):      # risultato cambiato sul sito
                    r["Esito"] = "già in Notion, ma DIVERSA sul sito"
                    correzioni.append(f"{r['Riga']}: in Notion {gia[uid][0] or gia[uid][1]}, "
                                      f"sul sito {r['Posizione'] or r['Stato']}")
            else:
                r["Esito"] = "nuova"
                nuove += 1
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
        parti = []
        for nome, (gender, _) in GARE.items():
            lista = [r for r in righe if r["Gender"] == gender]
            if lista:
                primo = next((r["Atleta"] for r in lista if r["Posizione"] == 1), "—")
                parti.append(f"{nome} {len(lista)} (1° {primo})")
        log(f"· {ev['start_date']} {nome_torneo(ev)} [{ev['_livello']}] · "
            + (" · ".join(parti) or "nessuna gara Elite") + f" · nuove {nuove}")
        for n in note:
            log(f"    nota: {n}")

    # 4. Rapporto
    with open(CARTELLA / "prova_triathlon.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=COLONNE_CSV, delimiter=";", extrasaction="ignore")
        w.writeheader()
        w.writerows(tutte)

    def conta(campo, filtro=lambda r: True):
        return " · ".join(f"{k} {v:,}" for k, v in
                          Counter(r[campo] for r in tutte if r[campo] and filtro(r)).most_common()) or "—"
    nuove_tot = sum(1 for r in tutte if r["Esito"] in ("nuova", "scritta"))
    log("\n" + "=" * 70)
    log(f"Eventi: {len(eventi)} · righe: {len(tutte):,} · nuove: {nuove_tot:,} · scritte: {scritte:,}"
        f" · errori Notion: {errori_notion}")
    log("Per livello: " + conta("Livello"))
    log("Per genere: " + conta("Gender"))
    log("Per distanza: " + conta("Distanza"))
    log("Non classificati: " + conta("Stato"))
    strani = {r["Stato"] for r in tutte if r["Stato"]} - STATI_NOTI
    if strani:
        log(f"  ⚠ stati mai visti prima: {', '.join(sorted(strani))} (Notion crea l'opzione da solo)")
    particolari = sorted({f"{r['Atleta']} {r['NOC']}" for r in tutte if r["NOC"] in ("AIN", "TRI", "")})
    log("Atleti senza una nazione (AIN, TRI o vuoto): " + (", ".join(particolari) or "nessuno"))
    log(f"Staffette senza i nomi dei componenti: "
        f"{sum(1 for r in tutte if r['Gender'] == 'Mixed' and not r['Componenti'])}")
    log(f"ID univoci ripetuti nel lancio: {sum(1 for v in visti.values() if v > 1)} (deve essere 0)")
    log(f"Risultati cambiati sul sito dopo la scrittura: {len(correzioni)} (da correggere a mano in Notion)")
    for c in correzioni[:30]:
        log(f"  ↻ {c}")
    italiani = [r for r in tutte if r["NOC"] == "ITA"]
    log(f"Italia: {len(italiani)} righe · migliori piazzamenti:")
    for r in sorted(italiani, key=lambda x: (x["Posizione"] or 999, x["Data"]))[:12]:
        log(f"  {r['Posizione'] or r['Stato']} · {r['Riga']}")
    log(f"Richieste al sito: {richieste_fatte} · errori del sito: {len(errori_sito)}")
    for e in errori_sito[:20]:
        log(f"  ✗ {e}")
    log(f"Durata: {minuti():.1f} minuti" + (" (fermato per il limite di tempo)" if fermato else ""))
    return 1 if errori_notion or (errori_sito and not tutte) else 0


if __name__ == "__main__":
    try:
        codice = main()
    finally:
        # il rapporto si salva sempre, anche se il lancio si ferma per un errore
        (CARTELLA / "rapporto_triathlon.txt").write_text("\n".join(righe_rapporto) + "\n", encoding="utf-8")
    sys.exit(codice)          # 1 = lancio «rosso» su GitHub: c'è qualcosa da guardare nel rapporto
