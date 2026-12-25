"""Lettore dei tornei PSA (squash): legge il sito psasquashtour.com."""
import base64
import html
import json
import os
import re
import sys
import time
from collections import Counter
from datetime import date, datetime, timedelta

import requests

VERSIONE = "2.0"

# ------------------------------------------------------------------ impostazioni
SITO = "https://www.psasquashtour.com"
API = SITO + "/wp-json/wp/v2"          # servizio dati del sito (WordPress), pubblico, senza login
CAMPI = "id,slug,link,title,tournament-level,meta"   # solo i campi che servono (la risposta è più leggera)

# Livello del torneo sul sito PSA (numero della categoria «tournament-level») -> nome nella pagina.
# Verificati dal browser il 20/11/2026.
LIVELLI = {1714: "Mondiali", 1715: "Tour Finals", 1716: "Diamond", 1717: "Platinum", 1718: "Gold",
           1719: "Silver", 1720: "Bronze", 1721: "Copper", 1723: "Challenger"}
LIVELLI_AUTOMATICI = [1714, 1715, 1716, 1717, 1718]   # tornei letti senza scriverli in tornei.txt
GIORNI_ANTICIPO = 21          # un torneo futuro entra nella pagina 3 settimane prima dell'inizio
PAUSA_SITO = 1.5              # secondi di pausa tra una richiesta e l'altra al sito PSA
PAUSA_NOTION = 0.4            # secondi di pausa tra una scrittura e l'altra su Notion

WEB_HEADERS = {
    "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
                   "Chrome/131.0.0.0 Safari/537.36"),
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "it-IT,it;q=0.9,en;q=0.8",
    "Referer": SITO + "/",
}

# Variabili d'ambiente
NOTION_TOKEN = os.getenv("NOTION_TOKEN", "").strip()
_grezzo = os.getenv("NOTION_DATABASE_ID", "").strip().replace("-", "")
_trovato = re.search(r"[0-9a-fA-F]{32}", _grezzo)
DATABASE_ID = _trovato.group(0) if _trovato else _grezzo
DRY_RUN = os.getenv("DRY_RUN", "").strip().lower() == "true"
DATA_INIZIO = (os.getenv("DATA_INIZIO", "") or "2026-01-01").strip()
PSA_LOCALE = os.getenv("PSA_LOCALE", "").strip()

FILE_WEB = "squash-risultati.json"

NOTION_HEADERS = {"Authorization": f"Bearer {NOTION_TOKEN}", "Notion-Version": "2022-06-28",
                  "Content-Type": "application/json"}

# Colonne del database (come nella versione 1; maiuscole/minuscole non contano).
# La colonna titolo («Incontro») viene riconosciuta da sola.
COLONNE = {
    "p1": ["Player 1"], "noc1": ["NOC 1"], "p2": ["Player 2"], "noc2": ["NOC 2"],
    "gender": ["Gender"], "score": ["Score"], "round": ["Turno"], "tournament": ["Torneo"],
    "date": ["Data"], "source": ["Fonte", "Fonte (link)", "Link"], "id": ["ID Univoco", "ID"],
}

# Formato di una casella del tabellone in squash-risultati.json (identico a tennistavolo.json):
#   [colonna, posizione, giocatore_a, testa_a, giocatore_b, testa_b, vincitore, stato, esito, game, data]
#   - colonna: 0 = primo turno; posizione: 0 = in alto (ordine ufficiale del sito);
#   - giocatore_a / _b: numero nell'elenco «squadre» del torneo, -1 = vuoto (bye o da definire);
#   - testa: testa di serie («1»), «WC» wild card, «LL» lucky loser, «Q» dalle qualificazioni, «»;
#   - vincitore: 1 = giocatore_a, 2 = giocatore_b, 0 = da giocare; stato: «F» finito, «N» da giocare;
#   - esito: «» normale, «walkover», «ritiro»;
#   - game: i game dal punto di vista di giocatore_a, es. «11-7 9-11 11-5»; data: AAAA-MM-GG o «».
CAMPI_CASELLA = ["colonna", "posizione", "squadra_a", "testa_a", "squadra_b", "testa_b",
                 "vincitore", "stato", "esito", "set", "data"]

INIZIO = time.time()
AVVISI = []


def avviso(testo):
    print("  Avviso: " + testo)
    AVVISI.append(testo)


def muori(testo):
    print("ERRORE: " + testo)
    sys.exit(1)


# ------------------------------------------------------------------ sito PSA
class SitoRifiuta(Exception):
    """Il sito PSA ha risposto, ma non con i dati (403, 5xx, pagina non JSON, rete)."""


def chiedi(percorso, nome_locale):
    """Una richiesta al servizio dati del sito PSA (3 tentativi). Restituisce i dati JSON.
    Con PSA_LOCALE (collaudi) legge invece il file nome_locale da quella cartella."""
    if PSA_LOCALE:
        f = os.path.join(PSA_LOCALE, nome_locale)
        if not os.path.exists(f):
            raise SitoRifiuta(f"file di collaudo {nome_locale} mancante")
        with open(f, encoding="utf-8") as x:
            return json.load(x)
    ultimo = ""
    for tentativo in range(3):
        try:
            r = requests.get(API + percorso, headers=WEB_HEADERS, timeout=60)
            time.sleep(PAUSA_SITO)
            if r.status_code == 200:
                return r.json()
            ultimo = f"risposta {r.status_code} «{r.text[:80]}»"
            if r.status_code < 500 and r.status_code != 429:
                break                            # 403, 404...: inutile riprovare
        except (requests.RequestException, ValueError) as e:
            ultimo = f"{type(e).__name__}: {e}"
        time.sleep(5 * (tentativo + 1))
    raise SitoRifiuta(ultimo)


def slug_da_url(url):
    """«https://www.psasquashtour.com/tournament/u-s-open-2026/» -> «u-s-open-2026»."""
    m = re.search(r"/tournament/([^/?#]+)", url or "")
    return m.group(1).strip() if m else ""


def leggi_tornei_txt():
    """Indirizzi scritti a mano in tornei.txt (una riga per torneo, # = commento)."""
    if not os.path.exists("tornei.txt"):
        return []
    slugs = []
    with open("tornei.txt", encoding="utf-8") as f:
        for riga in f:
            riga = riga.strip()
            if not riga or riga.startswith("#"):
                continue
            s = slug_da_url(riga)
            if s:
                slugs.append(s)
            else:
                avviso(f"tornei.txt: riga non riconosciuta «{riga}» (serve l'indirizzo .../tournament/nome/)")
    return slugs


def tornei_automatici(oggi):
    """Tornei dei livelli principali dal DATA_INIZIO fino a 3 settimane da oggi: elenco di slug."""
    livelli = ",".join(str(x) for x in LIVELLI_AUTOMATICI)
    inizio = DATA_INIZIO.replace("-", "")
    limite = (oggi + timedelta(days=GIORNI_ANTICIPO)).strftime("%Y%m%d")
    trovati = []
    for pagina in range(1, 6):      # 100 tornei per pagina, dal più recente: 5 pagine bastano e avanzano
        dati = chiedi(f"/tournament?tournament-level={livelli}&per_page=100&page={pagina}&orderby=date"
                      f"&order=desc&_fields=slug,meta.start_date", f"elenco_{pagina}.json")
        for t in dati or []:
            sd = str((t.get("meta") or {}).get("start_date") or "")
            if inizio <= sd <= limite:
                trovati.append((sd, t["slug"]))
        if not dati or len(dati) < 100:
            break
    return [s for _, s in sorted(trovati)]


def data_iso(testo):
    """«20261101» -> «2026-11-01» (le date del torneo); lascia com'è «2026-11-01»."""
    testo = str(testo or "")
    if re.match(r"^\d{8}$", testo):
        return f"{testo[:4]}-{testo[4:6]}-{testo[6:]}"
    return testo[:10]


def nome_breve(titolo):
    """«US Open Squash Championships 2026 powered by Comcast Business» -> «US Open Squash Championships 2026»."""
    nome = re.split(r"\s+(?:presented|powered|sponsored)\s+by\s+", titolo, flags=re.I)[0]
    return re.sub(r"\s+", " ", nome.replace(",", " ")).strip()


def codice_noc(bandiera):
    """Il NOC sta nel nome del file della bandiera: «…/flags/80x40/EGY.png» -> «EGY» (codici PSA: ENG resta ENG)."""
    m = re.search(r"/([A-Z]{3})\.(?:png|svg|jpg)", bandiera or "")
    return m.group(1) if m else ""


# ------------------------------------------------------------------ lettura di un incontro
def game_validi(m, ids):
    """Game di un incontro dal punto di vista di ids[0], tolti i game non iniziati (0-0)."""
    lista = []
    for g in m.get("games") or []:
        punti = {p.get("player_id"): p.get("score") for p in g.get("players") or []}
        a, b = punti.get(ids[0]), punti.get(ids[1]) if len(ids) > 1 else None
        if isinstance(a, int) and isinstance(b, int) and (a, b) != (0, 0):
            lista.append((a, b))
    return lista


def esito_incontro(m, giochi, lato_vincitore):
    """«» = normale, «walkover» = non giocato, «ritiro» = finito prima del tempo.

    - walkover: nessun game, oppure solo game 11-0 per il vincitore (il sito li usa come riempitivo:
      Tour Finals 2026, Asal–Elias in semifinale = 0-11 0-11 0-11);
    - ritiro: il vincitore ha finito meno game di quelli che servono (3 su 5, o 2 su 3).
      Un game è finito quando qualcuno arriva a 11 (con il vantaggio di 2, oppure 11-10 nelle Tour Finals).
    """
    if not giochi:
        return "walkover"
    v = 0 if lato_vincitore == 1 else 1
    if all(g[v] == 11 and g[1 - v] == 0 for g in giochi) and len(giochi) >= 2:
        return "walkover"
    servono = int(m.get("best") or 5) // 2 + 1
    vinti = sum(1 for g in giochi if max(g) >= 11 and g[v] > g[1 - v])
    return "ritiro" if vinti < servono else ""


class Squadre:
    """Elenco dei giocatori del torneo (ognuno una volta): [nome, NOC, codice PSA].
    Nelle caselle del tabellone si scrive solo il numero del giocatore in questo elenco."""

    def __init__(self):
        self.lista, self.indice = [], {}

    def aggiungi(self, nome, noc, codice):
        chiave = str(codice or nome)
        if not nome and not codice:
            return -1
        if chiave not in self.indice:
            self.indice[chiave] = len(self.lista)
            self.lista.append([nome or "?", noc or "", str(codice or "")])
        return self.indice[chiave]


def nome_turno(i, n_turni, n_incontri):
    """Nome del turno come sul sito PSA (e come nella colonna «Turno» di Notion).
    i = 0 per il primo turno; gli ultimi tre sono Quarter Final, Semi Final, Final."""
    if n_incontri == 1 and i == n_turni - 1:
        return "Final"
    if n_incontri == 2 and i == n_turni - 2:
        return "Semi Final"
    if n_incontri == 4 and i == n_turni - 3:
        return "Quarter Final"
    return f"Round {i + 1}"


def sigla_turno(n_incontri):
    """Sigla della colonna nella pagina: 1 incontro = Final, 2 = SF, 4 = QF, 8 = R16, 16 = R32..."""
    return {1: "Final", 2: "SF", 4: "QF"}.get(n_incontri, f"R{2 * n_incontri}")


def leggi_torneo(slug, oggi):
    """Legge un torneo dal sito PSA. Restituisce un dizionario con:
    info (per la pagina), righe (per Notion), incontri (per l'elenco della pagina), tab (tabellone)."""
    dati = chiedi(f"/tournament?slug={slug}&_fields={CAMPI}", f"{slug}.json")
    if not dati:
        raise ValueError("torneo non trovato sul sito PSA (controlla l'indirizzo)")
    t = dati[0]
    meta = t.get("meta") or {}
    titolo = html.unescape((t.get("title") or {}).get("rendered") or slug).strip()
    livelli = t.get("tournament-level") or []
    categoria = next((LIVELLI[x] for x in livelli if x in LIVELLI), "Altro")
    try:
        competizioni = json.loads(meta.get("competitions") or "[]")
        iscritti = json.loads(meta.get("players") or "[]")
    except ValueError:
        raise ValueError("dati del torneo in un formato inatteso")
    # nomi e NOC dall'elenco degli iscritti: servono quando l'incontro non li riporta (Tour Finals 2026)
    anagrafe = {}
    for p in iscritti:
        anagrafe[p.get("player_id")] = (p.get("name") or "", p.get("country_iso3") or "")

    inizio, fine = data_iso(meta.get("start_date")), data_iso(meta.get("end_date"))
    nome = nome_breve(titolo)
    url = t.get("link") or f"{SITO}/tournament/{slug}/"
    squadre = Squadre()
    righe, incontri, spec, attesi, finiti = [], [], {}, 0, 0

    for comp in competizioni:
        genere = "Women" if str(comp.get("name") or "").lower().startswith("w") else "Men"
        disc = "WS" if genere == "Women" else "MS"
        tabelloni = [d for d in comp.get("draws") or [] if d.get("rounds")]
        principale = next((d for d in tabelloni if d.get("draw_type_id") == 1), None)
        qualif = next((d for d in tabelloni if d is not principale and d.get("draw_type_id") != 1), None)
        if not principale:
            continue
        # teste di serie, wild card e lucky loser del tabellone principale
        segni = {}
        for p in principale.get("players") or []:
            if p.get("seeding"):
                segni[p.get("player_id")] = str(p["seeding"])
            elif p.get("wildcard"):
                segni[p.get("player_id")] = "WC"
            elif p.get("luckyloser"):
                segni[p.get("player_id")] = "LL"
        qualificati = set()        # vincitori dell'ultimo turno delle qualificazioni = «Q» nel principale

        def giocatore(p):
            pid = p.get("player_id")
            nome_g, noc_g = anagrafe.get(pid, ("", ""))
            nome_g = (p.get("name") or "").strip() or nome_g
            noc_g = codice_noc(p.get("flag")) or noc_g
            return pid, nome_g, noc_g

        def tabellone(draw, e_principale):
            """Caselle di un tabellone (principale o qualificazioni) + righe per Notion e per l'elenco."""
            nonlocal attesi, finiti
            turni = sorted(draw.get("rounds") or [], key=lambda r: r.get("num") or 0)
            caselle, sigle = [], []
            for i, turno in enumerate(turni):
                partite = turno.get("matches") or []
                n = len(partite)
                if e_principale:
                    sigle.append(sigla_turno(n))
                    nome_t = nome_turno(i, len(turni), n)
                else:
                    sigle.append(f"Q{i + 1}")
                    nome_t = f"Qualifying Round {i + 1}"
                for m in partite:
                    lati = {p.get("num"): p for p in m.get("players") or []}
                    info = [giocatore(lati[k]) if k in lati else (None, "", "") for k in (1, 2)]
                    idx = [squadre.aggiungi(x[1], x[2], x[0]) if x[0] else -1 for x in info]
                    vincitore = m.get("winner") or 0
                    if m.get("bye"):
                        # passaggio diretto: passa il giocatore presente (a volte il sito non lo segna)
                        vincitore = 1 if idx[0] >= 0 else 2 if idx[1] >= 0 else 0
                        giochi, esito = [], ""
                    else:
                        attesi += 1
                        ids = [info[0][0], info[1][0]]
                        giochi = game_validi(m, ids) if vincitore else []
                        esito = esito_incontro(m, giochi, vincitore) if vincitore else ""
                        if esito == "walkover":
                            giochi = []
                    teste = []
                    for k in (0, 1):
                        pid = info[k][0]
                        teste.append("" if not pid else segni.get(pid, "") if e_principale else "")
                        if e_principale and pid and not teste[k] and (pid in qualificati or lati.get(k + 1, {}).get("qualifier")):
                            teste[k] = "Q"
                    pos = max(0, int(m.get("num") or 1) - 1)
                    caselle.append([i, pos, idx[0], teste[0], idx[1], teste[1], vincitore,
                                    "F" if vincitore else "N", esito,
                                    " ".join(f"{a}-{b}" for a, b in giochi), m.get("date") or ""])
                    if m.get("bye") or not vincitore or idx[0] < 0 or idx[1] < 0:
                        continue
                    finiti += 1
                    if not e_principale and i == len(turni) - 1:
                        qualificati.add(info[vincitore - 1][0])
                    # --- riga dell'elenco della pagina: vincitore per primo, punteggio dal suo punto di vista
                    v, s = (0, 1) if vincitore == 1 else (1, 0)
                    g_v = [(g[v], g[s]) for g in giochi]
                    dett = ", ".join(f"{a}-{b}" for a, b in g_v)
                    vinti_v = int((lati[v + 1].get("games")) or 0)
                    vinti_s = int((lati[s + 1].get("games")) or 0)
                    if esito == "walkover":
                        testo_web = "walkover"
                    elif esito == "ritiro":
                        testo_web = f"ritiro ({dett})" if dett else "ritiro"
                    else:
                        testo_web = f"{vinti_v}-{vinti_s} ({dett})"
                    incontri.append([nome, disc, nome_t, info[v][1], info[v][2], info[s][1], info[s][2],
                                     testo_web, m.get("date") or ""])
                    if not e_principale:
                        continue                  # le qualificazioni non vanno in Notion
                    # --- riga per Notion: come nella versione 1 (Player 1 = primo giocatore della casella,
                    #     punteggio dal SUO punto di vista: Player 1 non è sempre il vincitore)
                    g1, g2 = int(lati[1].get("games") or 0), int(lati[2].get("games") or 0)
                    if esito == "walkover":
                        score = "walkover"
                    else:
                        score = f"{g1}-{g2} (" + ", ".join(f"{a}-{b}" for a, b in giochi) + ")"
                        if esito == "ritiro":
                            score += " ritiro"
                    p1, p2 = info[0][1], info[1][1]
                    righe.append({
                        "id": f"{slug}|{genere}|{nome_t}|{p1}|{p2}",
                        "p1": p1, "noc1": info[0][2], "p2": p2, "noc2": info[1][2],
                        "gender": genere, "score": score, "round": nome_t, "tournament": titolo,
                        "date": m.get("date") or "", "source": url,
                        "_ordine": (m.get("date") or "9", i, pos),
                    })
            caselle.sort(key=lambda c: (c[0], c[1]))
            return {"misura": int(draw.get("size") or 2 * len(turni[0].get("matches") or []) if turni else 0),
                    "turni": sigle, "c": caselle}

        voce_q = tabellone(qualif, False) if qualif else None   # prima le qualificazioni (servono le «Q»)
        voce = {"tipo": "E", **tabellone(principale, True)}
        if voce_q and voce_q["c"]:
            voce["q"] = voce_q
        spec[disc] = voce

    # stato del torneo
    if inizio and inizio > oggi.isoformat():
        stato = "da giocare"
    elif fine and fine >= oggi.isoformat():
        stato = "in corso"
    elif spec and any(c[7] != "F" for v in spec.values() for c in v["c"]) \
            and fine >= (oggi - timedelta(days=3)).isoformat():
        stato = "in corso"           # finito da poco sul calendario, ma qualche risultato non è ancora arrivato
    else:
        stato = "concluso"
    info = {"nome": nome, "id": t.get("id"), "slug": slug, "categoria": categoria, "inizio": inizio,
            "fine": fine, "luogo": meta.get("location") or "", "url": url, "stato": stato,
            "incontri": finiti, "attesi": attesi}
    tab = {"id": t.get("id"), "squadre": squadre.lista, "spec": {d: spec[d] for d in ("MS", "WS") if d in spec}}
    return {"info": info, "righe": righe, "incontri": incontri, "tab": tab if spec else None, "titolo": titolo}


