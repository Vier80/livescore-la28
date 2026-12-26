"""Calendari internazionali dalle federazioni -> federazioni.json, una volta al giorno.

Ogni fonte e' una funzione che restituisce tornei [sport, nome, inizio, fine, sede, NOC, indirizzo]. Se una fonte non
risponde restano i suoi tornei del giorno prima. Gli eventi annunciati dopo compaiono da soli al giro successivo.
Solo tornei senior; negli sport di squadra solo nazionali."""
import json, re, sys, time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
import requests
import ponte
from altre import GIOVANI, zuppa
from ponte import pulisci, scarica

OGGI, FINO = date.today(), date(date.today().year + 1, 12, 31)
FILE = Path("federazioni.json")
MESI = {m: n for n, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split(), 1)}


def json_di(url, **p):
    r = scarica(url, params=p or None)
    if r is None: raise RuntimeError("pagina non trovata")
    return r.json()


def periodo(testo):
    """«13 - 18 Jan 2027», «27 Feb - 05 Mar 2026» -> due date."""
    m = re.search(r"(\d{1,2})\s*([A-Za-z]{3})?[a-z]*\s*(20\d\d)?\s*[-–]\s*(\d{1,2})\s*([A-Za-z]{3})[a-z]*\s*(20\d\d)", testo)
    if not m: return None
    a2, m2 = int(m[6]), MESI[m[5].lower()]; m1 = MESI[(m[2] or m[5]).lower()]; a1 = int(m[3] or (a2 - 1 if m1 > m2 else a2))
    return date(a1, m1, int(m[1])).isoformat(), date(a2, m2, int(m[4])).isoformat()


def fiba():
    t = scarica("https://www.fiba.basketball/en/events").text
    s = "".join(json.loads(x) for x in re.findall(r'self\.__next_f\.push\(\[1,("(?:[^"\\]|\\.)*")\]\)', t)); fuori = {}
    for m in re.finditer(r'"events":\[', s):
        try: l = json.JSONDecoder().raw_decode(s, m.end() - 1)[0]
        except ValueError: continue
        for e in l:
            if not isinstance(e, dict) or not e.get("eventDateStart") or e.get("fibaCompetitionType") != "nationalteam" or e.get("fibaAgeCategory") not in ("senior", "$undefined", None) or GIOVANI.search(e.get("title") or ""): continue
            tre = "3x3" in f"{e.get('fibaDiscipline')} {e['title']}"
            h = e.get("fibaHostJson") or []; h = h[0] if h and isinstance(h[0], dict) else {}
            fuori[e["slug"]] = ["3x3 Basketball" if tre else "Basketball", e["title"], e["eventDateStart"][:10], (e.get("eventDateEnd") or e["eventDateStart"])[:10], h.get("city") or h.get("name") or "", h.get("code") or "", f"https://www.fiba.basketball/en/events/{e['slug']}"]
    return list(fuori.values())


def issf():
    fuori = []
    for a in zuppa(scarica("https://www.issf-sports.org/competitions").text).select('a[href^="/competitions/"]'):
        p, d = a.select_one("p"), periodo(a.get_text(" "))
        if p and d: fuori.append(["Shooting", pulisci(p.get_text()), *d, pulisci(a.select_one(".uppercase").get_text()).split(",")[0] if a.select_one(".uppercase") else "", "", "https://www.issf-sports.org" + a["href"]])
    return fuori


def uipm():
    fuori = []
    for n in range(8):
        r = scarica("https://www.uipmworld.org/events/pentathlon-tetrathlon", params={"page": n} if n else None)
        righe = zuppa(r.text).select(".views-row") if r is not None else []
        for x in righe:
            t = [i["datetime"] for i in x.select("time[datetime]")][:2]
            titolo = next((pulisci(i.get_text(" ")) for i in x.select("h2,h3,h4,a[href*='/event/']") if len(pulisci(i.get_text())) > 6), "")
            l = x.select_one("a[href*='/event/']")
            if not t or not titolo or GIOVANI.search(titolo) or re.search(r"laser|obstacle|biathle|triathle|tetrathlon", titolo, re.I): continue
            g = [datetime.strptime(i.strip(), "%d %b %Y").date().isoformat() for i in t]
            fuori.append(["Modern Pentathlon", titolo, g[0], g[-1], "", "", requests.compat.urljoin("https://www.uipmworld.org", l["href"]) if l else "https://www.uipmworld.org/events"])
        if not righe or not zuppa(r.text).select(".pager-next a"): break
        time.sleep(1)
    return fuori


def equitazione():
    fuori = []; g = lambda s: datetime.strptime(s, "%d.%m.%Y").date().isoformat()
    for a in (OGGI.year, OGGI.year + 1):
        for e in json_di("https://results.hippo-server.net/api/jsonGetCalendar.php", year=a, tz="Europe/Rome"):
            if not e.get("canceled") and e.get("start_date"): fuori.append(["Equestrian", f"{pulisci(e['name'])}" + (f" · {pulisci(e['type'])}" if e.get("type") and e["type"] != "Other events" else ""), g(e["start_date"]), g(e.get("end_date") or e["start_date"]), pulisci(e.get("city")), e.get("ioc_code") or "", e.get("event_url") or "https://www.longinestiming.com"])
    return fuori


def vela():
    CLASSI = re.compile(r"^(ILCA [67]|49er(FX)?|Nacra 17|470.*|iQFOiL|IKA - Formula Kite)$", re.I); fuori = []
    d = json_di("https://datafeed.sailing.org/stats/api/regatta", **{"filter[endDate]": f"{OGGI} 00:00:00", "filterOptions[endDate]": "greaterThanEqualTo", "include": "venue.country,level,events.boatClass", "sort[startDate]": "asc", "page": 1, "paginate": 400})["data"]
    for r in d:
        cl = sorted({pulisci((e.get("boatClass") or {}).get("name")) for e in r.get("events") or []}); buone = [c for c in cl if CLASSI.match(c)]
        if not buone or GIOVANI.search(r["name"]) or re.search(r"youth|master|para", (r.get("level") or {}).get("name") or "", re.I): continue
        p = ((r.get("venue") or {}).get("country") or {})
        fuori.append(["Sailing", f"{pulisci(r['name'])} ({', '.join(c.replace('IKA - ', '') for c in buone)})", r["startDate"][:10], r["endDate"][:10], pulisci((r.get("venue") or {}).get("name")), p.get("iocCode") or p.get("code") or "", r.get("website") or "https://www.sailing.org/events/"])
    return fuori


def arrampicata():
    import raccogli
    m = raccogli.modulo("climbing", DRY_RUN="true", DATA_INIZIO=OGGI.isoformat()); sito = m.Sito(); fuori = []
    for a in (OGGI.year, OGGI.year + 1):
        sid = m.codice_stagione(sito, a); d = sito.json(f"/api/v1/seasons/{sid}") or {} if sid else {}
        leghe = {l["url"].rsplit("/", 1)[-1]: l["name"] for l in d.get("leagues", [])}
        for e in d.get("events", []):
            if re.search(r"youth|para|master|promot", f"{leghe.get(str(e.get('league_season_id')), '')} {e['event']}", re.I) or "cancel" in e["event"].lower(): continue
            fuori.append(["Sport Climbing", pulisci(e["event"]), e["local_start_date"], e["local_end_date"], pulisci(e.get("location")).split(",")[0], e.get("country") or "", f"https://ifsc.results.info/event/{e['event_id']}"])
    return fuori


def triathlon():
    xml = scarica("https://triathlon.org/events/__sitemap__/en.xml").text; fuori = []
    NO = re.compile(r"age-group|junior|youth|para|duathlon|aquathlon|aquabike|cross|winter|u23|multisport|development|long-distance|masters|training|camp|congress", re.I)
    for s in sorted(set(re.findall(r"triathlon\.org/events/((?:20\d\d)-[^<\s/]+)\s*<", xml))):
        if int(s[:4]) not in (OGGI.year, OGGI.year + 1) or NO.search(s) or not re.search(r"championship|series|world-triathlon-cup|world-cup|triathlon-cup|premium|games|qualif", s): continue
        r = scarica("https://triathlon.org/events/api/event/" + s); e = (r.json() or {}).get("event") if r is not None else None; time.sleep(.3)
        if e and (e.get("finish_date") or "") >= OGGI.isoformat() and e.get("status") not in ("cancelled", "postponed"): fuori.append(["Triathlon", pulisci(e["name"]), e["start_date"], e["finish_date"], pulisci(e.get("city")), (e.get("country_id") or {}).get("noc_a3") or "", "https://triathlon.org/events/" + s])
    return fuori


def skateboard():
    fuori = []
    for c in zuppa(scarica("https://www.worldskate.org/skateboarding/events-skateboarding/competitions.html").text).select(".eve_card"):
        nome = pulisci(c.select_one("h3").get_text()) if c.select_one("h3") else ""; a = re.search(r"20\d\d", nome)
        g = [int(x.get_text()) for x in c.select(".giorno")]; m = [MESI.get(pulisci(x.get_text())[:3].lower()) for x in c.select(".mese")]; l = c.select_one("a[href]")
        if nome and a and g and all(m): fuori.append(["Skateboarding", nome.replace("WST ", "World Skateboarding Tour "), date(int(a[0]), m[0], g[0]).isoformat(), date(int(a[0]), m[-1], g[-1]).isoformat(), "", "", requests.compat.urljoin("https://www.worldskate.org", l["href"])])
    return fuori


def taekwondo():
    """GMS, il sistema ufficiale delle iscrizioni di World Taekwondo: grand prix, mondiali e tornei open, solo combattimento senior."""
    BASE = "https://worldtkd.simplycompete.com"; righe = []

    def elenco(x):
        if isinstance(x, list): return x if x and isinstance(x[0], dict) and "startDate" in x[0] else None
        if isinstance(x, dict): return next((l for v in x.values() if (l := elenco(v))), None)
    for p in range(1, 30):
        l = elenco(json_di(BASE + "/events/eventList", da="true", eventType="All", invitationStatus="all", isArchived="false", itemsPerPage=12, pageNumber=p)) or []
        righe += l
        if len(l) < 12: break
        time.sleep(1)
    g = lambda s: datetime.strptime(s, "%m/%d/%Y").date().isoformat(); fuori = []
    TORNEO = "11e6eef3-fd40-4500-92b4-12f817a4f090"      # le altre voci sono corsi per arbitri
    forme = {(re.sub(r" (Para Poomsae).*", "", e["name"]), e["startDate"]) for e in righe if "Para Poomsae" in e["name"]}      # tornei di forme senza scriverlo nel nome
    for e in righe:
        n = pulisci(e["name"])
        if e.get("eventType") != TORNEO or (e["name"], e["startDate"]) in forme: continue
        if re.search(r"postponed|cancel|poomsae|\bpara\b|parapan|youth|cadet|junior|under 21|\bclub\b|virtual|beach", n, re.I): continue
        n = re.sub(r"^\((Kyorugi|Seniors)\)\s*", "", n); sede = pulisci(e.get("location"))
        fuori.append(["Taekwondo", n if "taekwondo" in n.lower() else n + " (taekwondo)", g(e["startDate"]), g(e["endDate"]), "" if sede == "TBC" else re.sub(r"^City TB[CD], ", "", sede), "", f"{BASE}/eventDetails/{e['id']}/1"])
    return fuori


def raggruppa(partite, vuoto=5):
    """Le partite di un torneo diventano finestre: «Nations League, 24-30 marzo»."""
    fuori = []
    for (sport, nome, url), giorni in partite.items():
        g = sorted(giorni); inizio = prima = g[0]
        for x in g[1:] + [None]:
            if x is None or (date.fromisoformat(x) - date.fromisoformat(prima)).days > vuoto: fuori.append([sport, nome, inizio, prima, "", "", url]); inizio = x
            prima = x
    return fuori


def calcio(giorni=200):
    riga = re.search(r"const CALCIO = \{(.+?)\};", Path("fonti.js").read_text("utf-8"))[1]
    nomi = {k: a or b for k, a, b in re.findall(r"""(\d+):(?:'([^']*)'|"([^"]*)")""", riga)}; partite = {}
    for n in range(giorni):
        g = OGGI + timedelta(days=n)
        for e in json_di("https://site.api.espn.com/apis/site/v2/sports/soccer/all/scoreboard", limit=900, dates=f"{g:%Y%m%d}").get("events") or []:
            k = re.search(r"l:(\d+)", e.get("uid") or "")
            if k and k[1] in nomi: partite.setdefault(("Football", nomi[k[1]], "https://www.espn.com/soccer/schedule"), set()).add(e["date"][:10])
        time.sleep(.1)
    return raggruppa(partite)


def cricket(giorni=200):
    partite, persi, giri = {}, [], [OGGI + timedelta(days=n) for n in range(giorni)]
    for i, g in enumerate(giri):
        try: d = json_di("https://site.web.api.espn.com/apis/v2/scoreboard/header", sport="cricket", dates=f"{g:%Y%m%d}")
        except requests.RequestException:      # un giorno illeggibile non fa perdere gli altri
            persi.append(g)
            if len(persi) > 45: raise
            if i < giorni: giri.append(g)      # si riprova una volta in fondo al giro
            else: print(f"     cricket {g}: giorno non letto")
            continue
        for s in d.get("sports") or []:
            for l in s.get("leagues") or []:
                for e in l.get("events") or []:
                    if int((e.get("class") or {}).get("internationalClassId") or 0): partite.setdefault(("Cricket", pulisci(l["name"]), "https://www.espncricinfo.com/live-cricket-match-schedule-fixtures"), set()).update({e["date"][:10], (e.get("endDate") or e["date"])[:10]})
        time.sleep(.1)
    return raggruppa(partite, 12)


FONTI = {"FIBA": fiba, "ISSF": issf, "UIPM": uipm, "Equitazione (Longines Timing)": equitazione, "World Sailing": vela, "World Climbing": arrampicata, "World Triathlon": triathlon, "World Skate": skateboard, "World Taekwondo": taekwondo, "Calcio nazionali (ESPN)": calcio, "Cricket internazionale (ESPN)": cricket}


def main():
    scelte = sys.argv[1:]
    try: prima = json.loads(FILE.read_text("utf-8"))
    except (OSError, ValueError): prima = {"eventi": [], "fonti": {}}
    eventi, stato = [], {}
    for nome, f in FONTI.items():
        vecchi, v = [e for e in prima["eventi"] if e["f"] == nome], prima["fonti"].get(nome, {})
        if scelte and not any(s.lower() in nome.lower() for s in scelte): eventi += vecchi; stato[nome] = v or {"t": "2026-01-01T00:00:00Z", "n": 0, "errore": "mai letta"}; continue
        t0 = time.time()
        try:
            l = [dict(zip(("sport", "n", "da", "a", "sede", "noc", "url"), x), f=nome) for x in f()]
            l = [e for e in l if e["da"] <= e["a"] and e["a"] >= (OGGI - timedelta(days=30)).isoformat() and e["da"] <= FINO.isoformat()]
            if not l and vecchi: raise RuntimeError("elenco vuoto")
            eventi += l; stato[nome] = {"t": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "n": len(l)}; print(f"OK   {nome}: {len(l)} eventi, fino al {max((e['a'] for e in l), default='-')} ({time.time() - t0:.0f}s)")
            for e in l[:3]: print("      ", e["da"], e["a"], e["n"][:90], "|", e["sede"], e["noc"])
        except Exception as e:
            eventi += vecchi; stato[nome] = {**v, "n": len(vecchi), "t": v.get("t") or "2026-01-01T00:00:00Z", "errore": f"{type(e).__name__}: {str(e)[:120]}"}; print(f"ERRORE {nome}: {type(e).__name__} {str(e)[:300]}")
        sys.stdout.flush()
    FILE.write_text(json.dumps({"fonti": stato, "eventi": sorted(eventi, key=lambda e: (e["da"], e["n"]))}, ensure_ascii=False, indent=0), "utf-8")


if __name__ == "__main__": main()
