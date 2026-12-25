#!/usr/bin/env python3
"""Raccoglie i risultati degli ultimi tornei di ogni sport leggendo SOLO siti pubblici in rete
(federazioni, cronometristi, circuiti) e scrive risultati.json. Ogni torneo porta il link alla sua fonte:
un torneo senza link non viene pubblicato. Non usa Notion, password o altri repository.

  python raccogli.py                tutti gli sport
  python raccogli.py judo mtb       solo alcuni
"""
import csv, importlib.util, json, os, re, shutil, subprocess, sys, tempfile, time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
import ponte

QUI, OGGI = Path(__file__).resolve().parent, date.today()
USCITA = QUI / "risultati.json"
TORNEI, GARE, POSTI = 4, 40, 8           # per sport: ultimi tornei; per torneo: gare; per gara: posti
GIORNI_PRIMA, GIORNI_POI = 210, 45       # quanto indietro si legge la prima volta e poi

# lettore: (disciplina, tipo, colonne della gara, atleta, risultato)   m = incontri, r = classifiche
SPORT = {
    "archery": ("Archery", "m", ["Categoria"], "Player", ""),
    "badminton": ("Badminton", "m", ["Categoria"], "Player", ""),
    "beachvolley": ("Beach Volleyball", "m", ["Gender"], "Coppia", ""),
    "judo": ("Judo", "m", ["Gender", "Categoria"], "Player", ""),
    "scherma": ("Fencing", "m", ["Categoria"], "Player", ""),
    "squash": ("Squash", "m", ["Gender"], "Player", ""),
    "taekwondo": ("Taekwondo", "m", ["Categoria"], "Player", ""),
    "tennistavolo": ("Table Tennis", "m", ["Categoria"], "Player", ""),
    "wrestling": ("Wrestling", "m", ["Categoria"], "Player", ""),
    "bmx": ("BMX Racing", "r", ["Gender"], "Corridore", "Tempo"),
    "canoe": ("Canoe Slalom", "r", ["Specialità", "Gender"], "Atleta", "Tempo"),
    "climbing": ("Sport Climbing", "r", ["Disciplina", "Gender"], "Player", "Score"),
    "diving": ("Diving", "r", ["Prova"], "Atleta", "Risultato"),
    "equestrian": ("Equestrian", "r", ["Disciplina", "Tipo", "Prova"], "Cavaliere", "Punteggio"),
    "gym": ("Artistic Gymnastics", "r", ["Specialità", "Gender"], "Ginnasta", "Finale punti"),
    "mtb": ("Mountain Bike", "r", ["Gender"], "Corridore", "Tempo"),
    "pentathlon": ("Modern Pentathlon", "r", ["Gender"], "Player", "Totale"),
    "road": ("Road Cycling", "r", ["Specialità", "Gender", "Tappa"], "Corridore", "Tempo"),
    "rowing": ("Rowing", "r", ["Specialità"], "Equipaggio", "Tempo"),
    "shooting": ("Shooting", "r", ["Disciplina", "Gender"], "Nome", "Punteggio"),
    "surfing": ("Surfing", "r", ["Gender"], "Surfista", "Punteggio"),
    "track": ("Track Cycling", "r", ["Specialità", "Gender"], "Corridore", "Risultato sito"),
    "trampoline": ("Trampoline", "r", ["Gender"], "Ginnasta", "Finale punti"),
    "triathlon": ("Triathlon", "r", ["Disciplina", "Gender"], "Atleta", "Tempo"),
    "vela": ("Sailing", "r", ["Classe"], "Timoniere", "Punti netti"),
    "ritmica": ("Rhythmic Gymnastics", "r", ["Specialità"], "Ginnasta", "Finale punti"),
    "nuoto": ("Swimming", "r", ["Prova"], "Atleta", "Risultato"),
    "fondo": ("Open Water Swimming", "r", ["Prova"], "Atleta", "Risultato"),
    "sincro": ("Artistic Swimming", "r", ["Prova"], "Atleta", "Risultato"),
    "pallanuoto": ("Water Polo", "m", ["Prova"], "Player", ""),
    "weightlifting": ("Weightlifting", "r", ["Categoria"], "Atleta", "Totale"),
}
# due lettori usano nomi di colonna minuscoli
ALTRI_NOMI = {"torneo": "Torneo", "livello": "Livello", "disciplina": "Disciplina", "genere": "Gender", "turno": "Turno", "data": "Data", "player": "Player",
              "noc": "NOC", "pos_turno": "Posizione turno", "punteggio": "Score", "piazzamento": "Piazzamento", "fonte": "Fonte", "categoria": "Categoria",
              "posizione": "Posizione", "atleta": "Atleta", "totale": "Totale", "fascia": "Fascia"}

FINALE = re.compile(r"^(finale?|gold|final 1-2|final a|1/1|big final|fnl)\b", re.I)
BRONZO = re.compile(r"bronz|3-5|3°|final b|small final|3rd|terzo", re.I)


def peso_turno(t):
    t = t or ""
    if BRONZO.search(t): return 1
    if re.search(r"semi|1/2|^sf$", t, re.I): return 2
    if FINALE.search(t) or t == "F": return 0
    return 3 if re.search(r"quart|1/4|^qf$", t, re.I) else 4


def vincitore(x, a, b):
    if x.get("Winner"): return 1 if x["Winner"] == a else 2 if x["Winner"] == b else 0
    m = re.match(r"\s*(\d+)\s*-\s*(\d+)", x.get("Score") or "")
    return (1 if int(m[1]) > int(m[2]) else 2) if m and m[1] != m[2] else 0 if m else 1


def intero(v):
    m = re.match(r"\s*(\d+)", str(v or "")); return int(m[1]) if m else None


def in_tornei(chiave, righe):
    """Righe lette -> ultimi tornei con le gare in forma compatta."""
    _, tipo, col_gara, chi, valore = SPORT[chiave]
    gruppi = defaultdict(list)
    for x in righe:
        x = {ALTRI_NOMI.get(k, k): v for k, v in x.items()}
        t, d = x.get("Torneo") or x.get("Evento"), str(x.get("Data") or x.get("Data fine") or "")[:10]
        if t and d and x.get("Fascia", "Senior") in ("Senior", "Senior/Junior", ""): gruppi[(t, d[:4])].append((d, x))
    fuori = []
    for (torneo, _), voci in sorted(gruppi.items(), key=lambda g: max(d for d, _ in g[1]), reverse=True)[:TORNEI]:
        fonte = next((x["Fonte"] for _, x in voci if str(x.get("Fonte")).startswith("http")), "")
        if not fonte: continue                                    # niente fonte in rete, niente pubblicazione
        gare = defaultdict(list)
        for d, x in voci:
            g = " · ".join(str(x[c]) for c in col_gara if x.get(c))
            if tipo == "m":
                a, b = x.get(f"{chi} 1"), x.get(f"{chi} 2")
                if a and b: gare[g].append((peso_turno(x.get("Turno")), d, [x.get("Turno") or "", a, x.get("NOC 1") or "", b, x.get("NOC 2") or "", " ".join(v for v in (x.get("Score"), x.get("Set")) if v), vincitore(x, a, b)]))
                continue
            fin = x.get("Piazzamento finale") or x.get("Piazzamento")
            if x.get("Turno") and not fin and peso_turno(x["Turno"]) != 0: continue
            if x.get("Fase") and peso_turno(x["Fase"]) != 0: continue
            p, n = intero(fin or x.get("Posizione") or x.get("Pos")), " / ".join(v for v in (x.get(chi), x.get("Prodiere")) if v)
            if p and n:
                v = str(x.get(valore) or x.get("Punteggio") or x.get("Risultato sito") or x.get("Qualificazione punti") or "")
                gare[g].append((p, (peso_turno(x.get("Turno")), -int(d.replace("-", ""))), [p, n, x.get("NOC") or "", "" if v == str(p) else v]))
        blocchi = []
        for g, v in gare.items():
            if tipo == "m":
                v.sort(key=lambda q: q[0]); blocchi.append([g, "m", [q[2] for q in v if q[0] <= 2] or [q[2] for q in v[:7]]])
            else:
                visti, podio = set(), []
                for _, _, riga in sorted(v, key=lambda q: (q[0], q[1])):
                    if riga[1] not in visti: visti.add(riga[1]); podio.append(riga)
                blocchi.append([g, "r", podio[:POSTI]])
        date_ = [d for d, _ in voci]
        if blocchi: fuori.append({"t": torneo, "da": min(date_), "a": max(date_), "l": voci[0][1].get("Livello") or "", "f": fonte, "g": sorted(blocchi)[:GARE]})
    return fuori


# ------------------------------------------------------------------ lettori con uscita CSV
def da_lettore(nome, dal):
    """Fa girare lettori/<nome>/leggi.py in modalità prova (non scrive da nessuna parte) e ne prende il CSV."""
    with tempfile.TemporaryDirectory() as t:
        c = Path(t) / nome; shutil.copytree(QUI / "lettori" / nome, c)
        if nome == "weightlifting":      # i risultati IWF in forma di tabella stanno nell'archivio pubblico OpenWeightlifting
            subprocess.run("git clone -q --depth 1 --filter=blob:none --sparse --branch development https://github.com/euanwm/OpenWeightlifting.git fonte && cd fonte && git sparse-checkout set event_data/IWF", shell=True, cwd=c, check=True, timeout=600)
        amb = {k: v for k, v in os.environ.items() if "TOKEN" not in k and "NOTION" not in k} | {"DRY_RUN": "true", "DATA_INIZIO": dal, "PYTHONUNBUFFERED": "1"}
        r = subprocess.run([sys.executable, "leggi.py"], cwd=c, env=amb, capture_output=True, text=True, timeout=240 if nome == "canoe" else 45 * 60)      # il server ICF spesso non risponde a GitHub
        file = [f for f in c.rglob("prova_*.csv")]
        if not file: raise RuntimeError(f"nessun CSV (codice {r.returncode}): {(r.stdout + r.stderr)[-400:]}")
        with open(file[0], encoding="utf-8-sig", newline="") as f: righe = list(csv.DictReader(f, delimiter=";"))
        if not righe: print(f"  {nome}: nessuna riga. {r.stdout[:700]} ... {r.stdout[-1500:]}")
        if nome == "weightlifting":
            for x in righe: x["fonte"] = f"https://iwf.sport/results/results-by-events/?event_id={x['event_id']}"
        return righe


def modulo(nome, **amb):
    os.environ.update(amb)
    s = importlib.util.spec_from_file_location("lettore_" + nome, QUI / "lettori" / nome / "leggi.py")
    m = importlib.util.module_from_spec(s); s.loader.exec_module(m); return m


def leggi_squash(dal):
    m, righe = modulo("squash", DRY_RUN="true", DATA_INIZIO=dal), []
    for slug in reversed(m.tornei_automatici(OGGI)):
        try: r = m.leggi_torneo(slug, OGGI)["righe"]
        except Exception as e: print(f"  squash {slug}: {e}"); continue
        righe += [{"Torneo": x["tournament"], "Data": x["date"], "Gender": x["gender"], "Turno": x["round"], "Player 1": x["p1"], "NOC 1": x["noc1"],
                   "Player 2": x["p2"], "NOC 2": x["noc2"], "Score": x["score"], "Fonte": x["source"]} for x in r]
        if len({x["Torneo"] for x in righe}) >= TORNEI: break
    return righe


def leggi_vela(dal):
    """Le regate e gli indirizzi delle classifiche ufficiali sono in lettori/vela/eventi_vela.csv."""
    with open(QUI / "lettori/vela/eventi_vela.csv", encoding="utf-8-sig") as f:
        eventi = list(csv.DictReader((x for x in f if not x.startswith("#")), delimiter=";"))
    fatti = sorted({(e["data_fine"], e["id_evento"]) for e in eventi if e["url"] and e["data_inizio"] <= OGGI.isoformat()}, reverse=True)[:TORNEI]
    m, righe = modulo("vela", DRY_RUN="false", EVENTI=",".join(i for _, i in fatti), MODALITA="leggi"), []
    m.NOTION_TOKEN = m.DATABASE_ID = "non usato"; m.PAUSA_NOTION = 0             # la «scrittura» finisce nella lista qui sotto
    m.leggi_schema, m.id_esistenti, m.crea_riga = (lambda: {"id": 1}), (lambda _: set()), (lambda _, r: righe.append(r))
    m.leggi()
    return [{"Torneo": r["evento"], "Data": r["fine"], "Livello": r["tipo"], "Classe": r["classe"], "Posizione": r["posizione"], "Timoniere": r["timoniere"], "Prodiere": r["prodiere"],
             "NOC": r.get("noc"), "Punti netti": r.get("punti") or r.get("netti") or r.get("punti_netti"), "Fonte": r["fonte"] if str(r["fonte"]).startswith("http") else next(e["url"] for e in eventi if e["nome"] == r["evento"])} for r in righe]


# ------------------------------------------------------------------ federazioni con dati aperti
def j(url, **p):
    r = ponte.scarica(url, params=p or None)
    if r is None: raise RuntimeError(f"404 {url[:90]}")
    try: return json.loads(r.content.decode("utf-8-sig"))
    except ValueError: raise RuntimeError(f"non JSON da {url[:70]}: {r.status_code} {r.headers.get('content-type')} {r.text[:150]!r}")


def leggi_judo(dal):
    A, righe = "https://data.ijf.org/api/get_json", []
    tutte = [c for a in {OGGI.year, int(dal[:4])} for c in j(A, **{"params[action]": "competition.get_list", "params[year]": a})]
    d = lambda s: str(s or "").replace("/", "-")[:10]
    buone = [c for c in tutte if "sen" in (c.get("ages") or []) and dal <= d(c["date_from"]) <= OGGI.isoformat() and re.search(r"grand|world|masters|championships|games|olympic", c["name"], re.I) and not re.search(r"kata|camp|itc\b|ne-waza|veteran|junior|cadet|teams?$", c["name"], re.I)]
    for c in sorted(buone, key=lambda c: d(c["date_to"]), reverse=True)[:TORNEI + 2]:
        for m in j(A, **{"params[action]": "contest.find", "params[id_competition]": c["id_competition"], "params[order_by]": "cnum", "params[limit]": 5000}).get("contests", []):
            if m.get("is_finished") != "1" or not m.get("person_white") or not m.get("person_blue"): continue
            punti = lambda z: "-".join(str(m.get(f"{k}_{z}") or 0) for k in ("ippon", "waza", "yuko"))
            righe.append({"Torneo": c["name"], "Data": d(c["date_to"]), "Livello": m.get("rank_name") or "", "Gender": "Women" if "_f_" in (m.get("contest_code_long") or "") else "Men", "Categoria": m["weight"] + " kg", "Turno": m["round_name"],
                          "Player 1": m["person_white"], "NOC 1": m["country_short_white"], "Player 2": m["person_blue"], "NOC 2": m["country_short_blue"], "Score": f"{punti('w')} / {punti('b')} (ippon-waza-yuko)",
                          "Winner": m["person_white"] if m["id_winner"] == m["id_person_white"] else m["person_blue"], "Fonte": f"https://www.ijf.org/competition/{c['id_competition']}/contests"})
    return righe


def leggi_badminton(dal):
    A, righe = "https://extranet-lv.bwfbadminton.com/api/", []
    t = [x for p in (1, 2, 3, 4) for x in (j(A + "vue-tournaments-search", startDate=dal, endDate=OGGI.isoformat(), page=p, perPage=100, drawCount=1, activeTab=1).get("results") or {}).get("data", [])]
    si, no = re.compile(r"world tour|grade 1 . (individual|team) tour|continental (individual|team) champ|multi", re.I), re.compile(r"junior|para|senior tournaments|\bu-?\d\d\b|youth|cancel|qualification", re.I)
    buoni = {x["code"]: x for x in t if x.get("code") and si.search(x.get("category") or "") and not no.search(f"{x['category']} {x['name']}")}
    for x in sorted(buoni.values(), key=lambda x: x["end_date"], reverse=True)[:TORNEI + 2]:
        fine = min(date.fromisoformat(x["end_date"][:10]), OGGI)
        for n in (0, 1, 2):
            g = (fine - timedelta(days=n)).isoformat()
            l = ponte.scarica(A + "tournaments/day-matches", params={"tournamentCode": x["code"], "date": g, "order": 2, "court": 0, "t": int(time.time())})
            for m in (l.json() if l is not None and l.text else []) or []:
                if m.get("matchStatus") != "F" or m.get("winner") not in (1, 2): continue
                nome = lambda s: s.get("teamName") if m.get("isTeamMatch") and s.get("teamName") else " / ".join(p["nameDisplay"] for p in s.get("players") or [])
                a, b, sets = nome(m["team1"]), nome(m["team2"]), [(s["home"], s["away"]) for s in m.get("score") or []]
                noc = lambda s: s.get("countryCode") or next((p.get("countryCode") for p in s.get("players") or []), "") or ""
                righe.append({"Torneo": x["name"].strip(), "Data": x["end_date"][:10], "Livello": x["category"], "Categoria": m.get("eventName") or "", "Turno": m.get("roundName") or "", "Player 1": a, "NOC 1": noc(m["team1"]), "Player 2": b, "NOC 2": noc(m["team2"]),
                              "Score": f"{sum(p > q for p, q in sets)}-{sum(q > p for p, q in sets)}" + (f" ({', '.join(f'{p}-{q}' for p, q in sets)})" if sets else ""), "Winner": a if m["winner"] == 1 else b, "Fonte": x.get("url") or "https://bwfbadminton.com"})
            time.sleep(1)
    return righe


def leggi_tennistavolo(dal):
    A, righe = "https://wtt-web-frontdoor-cthahjeqhbh6aqe3.a01.azurefd.net/", []
    turni = {"FNL-": "Finale", "SFNL": "Semifinale", "QFNL": "Quarti"}
    buoni = [e for e in j(A + "websitestaticapifiles/general/wtt_upcoming_only_events_list.json") if dal <= e["endDateTime"][:10] and e["startDateTime"][:10] <= OGGI.isoformat()
             and (e.get("tournamentCategoryId") in (64, 65, 35, 34, 75) or re.search(r"world|olympic|continental", e["eventName"], re.I)) and not re.search(r"youth|feeder|veteran|master|para|junior", e["eventName"], re.I)]
    for e in sorted(buoni, key=lambda e: e["endDateTime"], reverse=True)[:TORNEI + 2]:
        dati = []
        for u in (f"websitearchivedresults/{e['eventId']}/officialresult/officialresult.json", f"websitecacheddata/{e['eventId']}/officialresult/officialresult.json", f"websitecacheddata/{e['eventId']}/officialresult/officialresult_top10.json"):
            r = ponte.scarica(A + u)
            if r is None: continue
            try: dati = json.loads(r.content.decode("utf-8-sig")); break
            except ValueError: print(f"  tennistavolo {e['eventName'].strip()}: {u.split('/')[0]} non da' dati ({r.headers.get('content-type')}, {len(r.content)} byte)")
        for x in dati or []:
            c, doc = x.get("match_card") or {}, x.get("documentCode") or ""
            k = c.get("competitiors") or []
            if len(k) != 2 or "SINGLES" not in doc and "DOUBLES" not in doc and "TEAM" not in doc: continue
            turno = next((v for s, v in turni.items() if doc[22:26] == s), "Altro")
            punti = c.get("resultOverallScores") or c.get("overallScores") or ""
            righe.append({"Torneo": e["eventName"].strip(), "Data": e["endDateTime"][:10], "Livello": e.get("event_Tier_name") or "", "Categoria": c.get("subEventName") or "", "Turno": turno, "Player 1": k[0]["competitiorName"], "NOC 1": k[0]["competitiorOrg"], "Player 2": k[1]["competitiorName"], "NOC 2": k[1]["competitiorOrg"],
                          "Score": punti + (f" ({c['resultsGameScores'].replace(',', ', ')})" if c.get("resultsGameScores") else ""), "Fonte": f"https://www.worldtabletennis.com/eventInfo?eventId={e['eventId']}&selectedTab=Results"})
    return righe


def da_ponte(gare, fine):
    fuori = []
    for x in gare:
        if x["stato"] != "post": continue
        cat, _, turno = x["turno"].rpartition(" · ")
        fuori.append({"Torneo": x["comp"], "Data": x.get("g") or fine(x), "Categoria": cat, "Turno": turno, "Player 1": x["a"]["n"], "NOC 1": x["a"]["noc"], "Player 2": x["b"]["n"], "NOC 2": x["b"]["noc"],
                      "Score": f"{x['a']['s']}-{x['b']['s']}", "Winner": x["a"]["n"] if x["a"]["w"] else x["b"]["n"], "Fonte": x["url"]})
    return fuori


def leggi_scherma(dal):
    ev, oggi = [e for e in ponte.calendario_fie((OGGI - date.fromisoformat(dal)).days) if (e.get("endDate") or e["startDate"]) <= OGGI.isoformat()], {}
    for e in ev: oggi[ponte.nome_fie(e)] = max(oggi.get(ponte.nome_fie(e), ""), e.get("endDate") or e["startDate"])
    ultimi = sorted(oggi, key=oggi.get, reverse=True)[:TORNEI + 1]
    return da_ponte(ponte.leggi_scherma([e for e in ev if ponte.nome_fie(e) in ultimi]), lambda x: oggi[x["comp"]])


def leggi_taekwondo(dal):
    ev = sorted((e for e in ponte.calendario_wt() if dal <= e["a"] <= OGGI.isoformat()), key=lambda e: e["a"], reverse=True)[:TORNEI + 1]
    return da_ponte(ponte.leggi_taekwondo(ev), lambda x: next(e["a"] for e in ev if e["nome"] == x["comp"]))


def leggi_lotta(dal):
    ev, L, righe = sorted((e for e in ponte.calendario_uww() if dal <= e["a"] <= OGGI.isoformat()), key=lambda e: e["a"], reverse=True), ponte.Lotta(), []
    # prima i tornei che contano: Mondiali, continentali, Giochi, Ranking Series
    ev.sort(key=lambda e: not re.search(r"world|continental|european|asian|african|pan.?am|games|ranking|open|memorial", e["nome"], re.I))
    try:
        for e in ev[:9]:
            try: x = da_ponte(L.leggi([e]), lambda x: e["a"])
            except Exception as err: print(f"  lotta {e['nome']}: {err}"); continue
            for r in x: r["Data"] = e["a"]
            righe += x
            if len({r["Torneo"] for r in righe}) >= TORNEI: break
    finally:
        if L.browser: L.browser.close(); L.pw.stop()
    return righe


FIG = "https://www.gymnastics.sport"


def leggi_ritmica(dal):
    righe, visti = [], 0
    tutte = j(FIG + "/api/sporteventswithresult/", **{"from": dal, "to": OGGI.isoformat(), "level": "", "discipline": "", "ageGroupType": "", "country": "", "title": "", "id": ""})["data"]
    for g in sorted(tutte, key=lambda g: g["endevent"], reverse=True):
        if visti >= TORNEI or not {d.get("code") for d in g.get("disciplines") or []} & {"RGI", "RGG"} or not re.search(r"world|european|asian|pan am|african|olymp|games", g["title"], re.I) or re.search(r"junior|youth", g["title"], re.I): continue
        prima = len(righe)
        for disc, eta in ((11, 6), (12, 8)):                     # individuale e squadra, senior
            for c in j(f"{FIG}/api/sportevents/{g['id']}/categories/", idDiscipline=disc)["data"] or []:
                time.sleep(.5)
                for x in j(f"{FIG}/api/sportevents/{g['id']}/results/", **{"ageCategory": eta, "category": c["id"], "country": ""})["data"] or []:
                    if not x.get("rankfinal") or not x.get("gymnasts"): continue
                    n = f"{x['gymnasts'][0]['lastname']} {x['gymnasts'][0]['firstname']}" if len(x["gymnasts"]) == 1 else x.get("country")
                    righe.append({"Torneo": g["title"].strip(), "Data": g["endevent"], "Specialità": c["name"], "Posizione": x["rankfinal"], "Ginnasta": n, "NOC": x.get("country"), "Finale punti": x["scorefinal"], "Fonte": f"{FIG}/site/events/results.php?idEvent={g['id']}"})
        visti += len(righe) > prima
    return righe


def leggi_acqua(cod):
    def leggi(dal):
        import altre
        A, righe, visti = altre.Acqua.API, [], 0
        comp = [c for p in range(3) for c in j(A + "competitions", pageSize=100, page=p, group="FINA", sort="dateFrom,asc", venueDateFrom=f"{dal}T00:00:00+00:00", venueDateTo=f"{OGGI}T00:00:00+00:00").get("content", [])]
        for c in sorted({c["id"]: c for c in comp}.values(), key=lambda c: c["venueDateTo"], reverse=True):
            if visti >= TORNEI or cod not in c.get("disciplines", []) or altre.GIOVANI.search(c["name"]) or c["venueDateTo"][:10] > OGGI.isoformat(): continue
            prima, base = len(righe), {"Torneo": f"{c['name']} · {(c.get('location') or {}).get('city', '')}", "Data": c["venueDateTo"][:10], "Fonte": f"https://www.worldaquatics.com/competitions/{c['id']}"}
            for s in j(f"{A}competitions/{c['id']}/events").get("Sports") or []:
                for d in (s.get("DisciplineList") or []) if s.get("Code") == cod else []:
                    e = j(f"{A}events/{d['Id']}"); time.sleep(.3); prova = e.get("DisciplineName") or d["Name"]
                    for h in e.get("Heats") or []:
                        if cod == "WP":
                            m = (h.get("Results") or [{}])[0]
                            if m.get("FinalScoreHome") is None or not m.get("TeamHomeName"): continue
                            v = int(m["FinalScoreHome"]) >= int(m["FinalScoreAway"]); k = ("Home", "Away") if v else ("Away", "Home")
                            righe.append({**base, "Prova": prova.replace("'s", ""), "Turno": h["Name"], "Player 1": m[f"Team{k[0]}Name"], "NOC 1": m.get(f"Team{k[0]}Code"), "Player 2": m[f"Team{k[1]}Name"], "NOC 2": m.get(f"Team{k[1]}Code"), "Score": f"{m[f'FinalScore{k[0]}']}-{m[f'FinalScore{k[1]}']}"})
                        elif h.get("PhaseName") == "Finals":
                            for x in h.get("Results") or []:
                                if not x.get("Rank"): continue
                                gente = x.get("Competitors") or []; n = x.get("FullName") or (" / ".join(f"{q.get('LastName')} {q.get('FirstName')}" for q in gente) if 0 < len(gente) <= 2 else x.get("NAT") or x.get("Nationality"))
                                righe.append({**base, "Prova": prova, "Posizione": x["Rank"], "Atleta": n, "NOC": x.get("NAT") or x.get("Nationality"), "Risultato": x.get("Time") or x.get("TotalPoints")})
            visti += len(righe) > prima
        return righe
    return leggi


DIRETTI = {"diving": leggi_acqua("DV"), "ritmica": leggi_ritmica, "nuoto": leggi_acqua("SW"), "fondo": leggi_acqua("OW"), "sincro": leggi_acqua("SY"), "pallanuoto": leggi_acqua("WP"), "squash": leggi_squash, "vela": leggi_vela, "judo": leggi_judo, "badminton": leggi_badminton, "tennistavolo": leggi_tennistavolo, "scherma": leggi_scherma, "taekwondo": leggi_taekwondo, "wrestling": leggi_lotta}


def uno(nome, prima):
    inizio, disc = time.time(), SPORT[nome][0]
    vecchi = prima.get(disc, [])
    dal = (OGGI - timedelta(days=GIORNI_POI if len(vecchi) >= TORNEI else GIORNI_PRIMA)).isoformat()
    try:
        righe = DIRETTI[nome](dal) if nome in DIRETTI else da_lettore(nome, dal)
        nuovi = {disc: in_tornei(nome, righe)}
        if nome == "rowing":
            nuovi = {n: in_tornei(nome, [r for r in righe if r.get("Disciplina") == p]) for n, p in (("Rowing", "Rowing"), ("Coastal Rowing", "Rowing Coastal"))}
        print(f"OK   {nome}: {len(righe)} righe, tornei {', '.join(t['t'] for l in nuovi.values() for t in l) or 'nessuno nuovo'} ({time.time() - inizio:.0f}s)", flush=True)
        return nuovi, None
    except Exception as e:
        print(f"ERRORE {nome}: {type(e).__name__} {str(e)[:500]}", flush=True)
        return {}, f"{disc}: {type(e).__name__}"


def main():
    scelti = [s for s in sys.argv[1:] if s in SPORT] or list(SPORT)
    try: prima = json.loads(USCITA.read_text("utf-8")).get("risultati", {})
    except (OSError, ValueError): prima = {}
    dopo, errori = dict(prima), []
    # i lettori in processi separati vanno insieme; gli altri uno alla volta (condividono browser e variabili)
    fuori = [s for s in scelti if s not in DIRETTI]
    with ThreadPoolExecutor(6) as ex: esiti = list(ex.map(lambda s: uno(s, prima), fuori))
    esiti += [uno(s, prima) for s in scelti if s in DIRETTI]
    for nuovi, err in esiti:
        if err: errori.append(err)
        for disc, l in nuovi.items():
            tutti = {(t["t"], t["a"][:4]): t for t in prima.get(disc, [])} | {(t["t"], t["a"][:4]): t for t in l}
            dopo[disc] = sorted(tutti.values(), key=lambda t: t["a"], reverse=True)[:TORNEI]
    USCITA.write_text(json.dumps({"aggiornato": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%MZ"), "errori": errori, "risultati": {k: v for k, v in sorted(dopo.items()) if v}}, ensure_ascii=False, separators=(",", ":")), "utf-8")
    print(f"\n{sum(map(len, dopo.values()))} tornei in {sum(bool(v) for v in dopo.values())} discipline; sport con errori: {', '.join(errori) or 'nessuno'}")
    if len(errori) == len(scelti): sys.exit(1)


if __name__ == "__main__": main()
