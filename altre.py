"""Fonti ufficiali aggiunte al ponte: World Aquatics, FIH, IHF, WBSC, World Gymnastics, World Lacrosse, World Athletics.

Ogni fonte e' una classe con tre cose:
  calendario()      -> tornei [{sport, n, da, a, sede, noc, url, ...}] (letti una volta per lancio)
  attive(eventi)    -> quelli da seguire adesso
  leggi(eventi)     -> gare, nella stessa forma di ponte.gara
"""
import json, re, time
from datetime import date, datetime, timedelta, timezone
from html import unescape
from zoneinfo import ZoneInfo
import ponte
from ponte import adesso, attivo, gara, lato, pulisci, scarica

GIOVANI = re.compile(r"\bU-?\d\d\b|under[- ]?\d\d|junior|youth|cadet|masters|\bpara\b|wheelchair|beach|\b4x4\b|\b5s\b|indoor|\bclubs?\b|champions league", re.I)
utc = lambda s: s and re.sub(r"(\.\d+)?Z?$", "Z", s)
oggi = lambda: adesso().date()


def classifica(ident, sport, comp, nome, righe, stato, url, **altro):
    return {"id": ident, "sport": sport, "comp": comp, "nome": nome, "turno": altro.pop("turno", ""), "righe": righe, "stato": stato,
            "dett": "In corso" if stato == "live" else "", "url": url, **altro}


def zuppa(html):
    from bs4 import BeautifulSoup
    return BeautifulSoup(html, "html.parser")


def vicino(t, prima=20, dopo=240):
    """Il momento t (ISO con fuso) e' adesso, con un margine in minuti."""
    m = (datetime.now(timezone.utc) - datetime.fromisoformat(t.replace("Z", "+00:00"))).total_seconds() / 60
    return -prima <= m <= dopo


# ------------------------------------------------------------------ World Aquatics
class Acqua:
    """Nuoto, tuffi, sincro, acque libere, pallanuoto: il servizio «results/live» del sito ufficiale."""
    API = "https://api.worldaquatics.com/fina/"
    SPORT = {"SW": "Swimming", "DV": "Diving", "SY": "Artistic Swimming", "OW": "Open Water Swimming", "WP": "Water Polo"}

    def __init__(self): self.dettagli = {}

    def calendario(self):
        fuori, pag = [], 0
        while pag < 5:
            j = scarica(self.API + "competitions", params={"pageSize": 100, "page": pag, "group": "FINA", "sort": "dateFrom,asc", "venueDateFrom": f"{oggi() - timedelta(days=5)}T00:00:00+00:00", "venueDateTo": f"{oggi().year + 1}-12-31T00:00:00+00:00"}).json()
            for c in j.get("content", []):
                nome = pulisci(c.get("name")); disc = [d for d in c.get("disciplines", []) if d in self.SPORT]
                if not disc or GIOVANI.search(nome): continue
                l = c.get("location") or {}
                for d in disc:
                    fuori.append({"sport": self.SPORT[d], "n": nome, "da": c["venueDateFrom"][:10], "a": c["venueDateTo"][:10], "sede": l.get("city") or "", "noc": l.get("countryCode") or "", "url": f"https://www.worldaquatics.com/competitions/{c['id']}", "id": c["id"]})
            pag += 1
            if pag >= (j.get("pageInfo") or {}).get("numPages", 1): break
        return fuori

    def attive(self, ev): return [e for e in ev if attivo(e["da"], e["a"])]

    def leggi(self, ev):
        ids, g = {e["id"]: e for e in ev}, oggi()
        j = scarica(self.API + "results/live", params={"venueDateFrom": f"{g - timedelta(days=1)}T00:00:00Z", "venueDateTo": f"{g + timedelta(days=1)}T23:59:00Z"}).json()
        fuori = []
        for c in j.get("content", []):
            if c["id"] in ids: fuori += self.gare(c, ids[c["id"]])
        return fuori

    @staticmethod
    def stato(s, ha, t):
        s = (s or "").upper()
        if s in ("OFFICIAL", "UNOFFICIAL", "FINISHED", "PROTESTED"): return "post"
        if ha or re.search(r"LIVE|RUNNING|PROGRESS|INTERMEDIATE|PARTIAL", s): return "live"
        return "pre"

    def dettaglio(self, disc, finito):
        """La scheda completa della prova: quando tutto e' ufficiale non cambia piu' e si tiene."""
        v = self.dettagli.get(disc)
        if v and (v[1] and finito or time.time() - v[0] < 40): return v[2]
        r = scarica(f"{self.API}events/{disc}"); d = r.json() if r is not None else {}
        self.dettagli[disc] = (time.time(), finito, d)
        return d

    def gare(self, c, ev):
        comp, fuori, prove = ev["n"], [], {}
        g = oggi(); giorni = {(g + timedelta(days=n)).isoformat() for n in (-1, 0, 1)}
        for s in c.get("schedule", []):
            if s.get("sportCode") in self.SPORT and (s.get("utcDateTime") or s.get("date") or "")[:10] in giorni: prove.setdefault(s["disciplineId"], []).append(s)
        for disc, voci in prove.items():
            finito = all((v.get("resultStatus") or "").upper() == "OFFICIAL" for v in voci)
            iniziato = any(v.get("resultStatus") or (v.get("utcDateTime") and vicino(utc(v["utcDateTime"]), 5, 1440)) for v in voci)
            schede = {}
            if iniziato:
                for h in self.dettaglio(disc, finito).get("Heats") or []: schede[(h.get("PhaseName"), h.get("Name"))] = h
            for v in voci:
                h = schede.get((v.get("phaseName"), v.get("name"))) or {}; res = h.get("Results") or []
                sport, t = self.SPORT[v["sportCode"]], utc(v.get("utcDateTime"))
                ident = f"q{disc[:8]}-{v.get('phaseName')}-{v.get('name')}".replace(" ", "")
                stato_h = h.get("ResultStatus") or v.get("resultStatus")
                fin = bool(re.search(r"final|gold|bronze|medal", f"{v.get('phaseName')} {v.get('name')}", re.I)) and not re.search(r"semi", f"{v.get('phaseName')} {v.get('name')}", re.I)
                url = ev["url"]
                if v["sportCode"] == "WP":
                    m = res[0] if res else {}; a, b = m.get("FinalScoreHome"), m.get("FinalScoreAway")
                    st = self.stato(stato_h, a not in (None, "") and (int(a) + int(b or 0) > 0), t)
                    par = lambda k: [str(m[f"Q{i}Score{k}"]) for i in (1, 2, 3, 4) if m.get(f"Q{i}Score{k}") is not None] if st != "pre" else []
                    v1, v2 = int(a or 0), int(b or 0)
                    x = gara(ident, sport, comp, pulisci(f"{v['disciplineName'].replace(chr(39) + 's', '')} · {v['name']}"), lato(v.get("teamHomeName") or "Da definire", v.get("teamHomeCode"), a if st != "pre" else "", st == "post" and v1 > v2, par("Home")),
                             lato(v.get("teamAwayName") or "Da definire", v.get("teamAwayCode"), b if st != "pre" else "", st == "post" and v2 > v1, par("Away")), st, url, finale=fin)
                else:
                    def nome(r):
                        if r.get("Competitors"): return " / ".join(pulisci(f"{p.get('LastName', '')} {p.get('FirstName', '')}") for p in r["Competitors"][:2]) if len(r["Competitors"]) <= 2 else r.get("Nationality") or r.get("NAT") or ""
                        return pulisci(r.get("FullName") or f"{r.get('LastName') or ''} {r.get('FirstName') or ''}") or r.get("CountryName") or r.get("NAT") or ""
                    ha = [r for r in res if r.get("Time") or r.get("TotalPoints")]
                    righe = [[r.get("Rank") or r.get("HeatRank") or n + 1, nome(r), r.get("NAT") or r.get("Nationality") or "", str(r.get("Time") or r.get("TotalPoints") or "")] for n, r in enumerate(ha[:10])]
                    st = self.stato(stato_h, ha, t)
                    x = classifica(ident, sport, comp, v["disciplineName"], righe if st != "pre" else [], st, url, turno=pulisci(v.get("name") if v.get("name", "").lower().startswith(("semi", "final", "heat")) else f"{v.get('phaseName')} {v.get('name')}"), finale=fin)
                if t: x["t"] = t
                fuori.append(x)
        return fuori


# ------------------------------------------------------------------ FIH: hockey
class Hockey:
    URL = "https://www.fih.hockey/default.aspx"
    PARTE = {"methodtype": 3, "client": "8696669363", "sport": 5, "league": 0, "timezone": "0000", "language": "en"}
    PAGINA = "https://www.fih.hockey/schedule-fixtures-results"

    def partite(self, stato):
        r = scarica(self.URL, params={**self.PARTE, "gamestate": stato})
        return [m for m in (r.json().get("matches") or []) if m.get("category_code") in ("SR", "", None) and not GIOVANI.search(m.get("series_name") or "")]

    def calendario(self):
        serie = {}
        for m in self.partite(2) + self.partite(4):
            s = serie.setdefault(m["series_id"], {"sport": "Hockey", "n": pulisci(m["series_name"]), "da": m["series_start_date"], "a": m["series_end_date"], "sede": "", "noc": "", "url": self.PAGINA, "orari": set()})
            s["orari"].add(m["start_date"])
        for s in serie.values(): s["orari"] = sorted(s["orari"])
        return list(serie.values())

    def attive(self, ev): return [e for e in ev if any(vicino(t, 45, 180) for t in e["orari"])]

    def leggi(self, ev):
        viste = {m["game_id"]: m for s in (4, 2, 1) for m in self.partite(s)}      # 1 = in corso: vince sulle altre
        g = oggi(); giorni = {(g + timedelta(days=n)).isoformat() for n in (-2, -1, 0, 1)}
        return [self.gara(m) for m in viste.values() if m["start_date"][:10] in giorni]

    def gara(self, m):
        p = sorted(m.get("participants") or [], key=lambda x: x.get("is_home") != "1") + [{}, {}]
        st = {"R": "post", "U": "pre"}.get(m.get("event_state"), "live"); a, b = p[0], p[1]
        n = lambda v: int(v) if str(v or "").isdigit() else 0
        va, vb = (n(a.get("value")), n(a.get("secondary_score"))), (n(b.get("value")), n(b.get("secondary_score")))
        x = gara("h" + str(m["game_id"]), "Hockey", pulisci(m["series_name"]), pulisci(" · ".join(k for k in (m.get("event_stage"), m.get("event_name")) if k)),
                 lato(a.get("name") or "Da definire", a.get("short_name"), a.get("value") if st != "pre" else "", st == "post" and va > vb),
                 lato(b.get("name") or "Da definire", b.get("short_name"), b.get("value") if st != "pre" else "", st == "post" and vb > va), st, self.PAGINA, t=m["start_date"].replace("+00:00", "Z"), sede=pulisci(m.get("venue_name")))
        if st == "live": x["dett"] = pulisci(m.get("event_sub_status") or m.get("event_status")) or "In corso"
        if va[1] or vb[1]: x["nota"] = f"shoot-out {va[1]}-{vb[1]}"
        return x


# ------------------------------------------------------------------ IHF: pallamano
class Pallamano:
    SITO = "https://www.ihf.info"
    SI = re.compile(r"world-championship|olympic|qualif", re.I)
    NO = re.compile(r"-u-?1\d|-u-?2\d|\bu1\d|junior|youth|beach|wheelchair|trophy|emerging|club|games-dakar", re.I)

    def calendario(self):
        html = scarica(self.SITO + "/competitions").text; fuori = []
        for p in dict.fromkeys(re.findall(r'href="(/competitions/(?:men|women)/\d+/[^"/]+/\d+)"', html)):
            slug = p.split("/")[4]
            anno = re.search(r"20(2[6-9])", slug)
            if not self.SI.search(slug) or self.NO.search(p) or not anno: continue
            giorni = self.giorni(p)
            if not giorni: continue
            nome = pulisci(re.sub(r"-+", " ", slug)).replace("ihf ", "IHF ").replace("mens ", "Men's ").replace("womens ", "Women's ")
            fuori.append({"sport": "Handball", "n": " ".join(w if re.match(r"\d|IHF", w) else w[0].upper() + w[1:] for w in nome.split()), "da": giorni[0], "a": giorni[-1], "sede": "", "noc": "", "url": self.SITO + p, "giorni": giorni})
            time.sleep(1)
        return fuori

    def giorni(self, p):
        r = scarica(self.SITO + p)
        if r is None: return []
        d = re.search(r"/matches/(20\d\d-\d\d-\d\d)", r.text)
        if not d: return []
        r = scarica(f"{self.SITO}{p}/matches/{d[1]}")
        return sorted(set(re.findall(r"/matches/(20\d\d-\d\d-\d\d)", r.text if r is not None else "")) | {d[1]})

    def attive(self, ev): return [e for e in ev if any(attivo(g, g) for g in e["giorni"])]

    def leggi(self, ev):
        fuori = []
        for e in ev:
            for g in e["giorni"]:
                if abs((date.fromisoformat(g) - oggi()).days) <= 1:
                    if g < oggi().isoformat() and g in getattr(self, "chiusi", set()): continue
                    r = scarica(f"{e['url']}/matches/{g}")
                    x = self.partite(e, g, r.text) if r is not None else []
                    if x and all(k["stato"] == "post" for k in x): self.chiusi = getattr(self, "chiusi", set()) | {g}
                    fuori += x
        return fuori

    def partite(self, e, g, html):
        fuori = []
        for m in zuppa(html).select(".matchDetails[data-ihf-competitions-match-id]"):
            ident = m["data-ihf-competitions-match-id"]; sq = [pulisci(c.get_text(" ")) for c in m.select(".country")]
            if len(sq) < 2: continue
            p = re.search(r"(\d+)\s*-\s*(\d+)", (m.select_one(f"#ihf-competitions-score-{ident}") or m).get_text(" ")) if m.select_one(f"#ihf-competitions-score-{ident}") else None
            st = "post" if m.get("data-ihf-competitions-match-status") == "E" else "live" if p else "pre"
            a, b = (int(p[1]), int(p[2])) if p else ("", "")
            x = gara("p" + ident, "Handball", e["n"], pulisci((m.select_one(".groupName") or m).get_text(" ")), lato(sq[0] or "Da definire", "", a, st == "post" and a > b), lato(sq[1] or "Da definire", "", b, st == "post" and b > a), st, e["url"], sede=pulisci((m.select_one(".arena") or m).get_text(" ")), g=g)
            t = m.select_one("time[datetime]")
            if t: x["tl"] = t["datetime"][:16]                         # ora del palazzetto
            fuori.append(x)
        return fuori


# ------------------------------------------------------------------ WBSC: softball e baseball
class Diamante:
    SITO = "https://www.wbsc.org"

    def calendario(self):
        fuori = []
        for anno in (oggi().year, oggi().year + 1):
            for disc, sport in (("softball", "Softball"), ("baseball", "Baseball")):
                r = scarica(f"{self.SITO}/en/calendar/{anno}/{disc}")
                for tr in zuppa(r.text).select("tr[onclick]") if r is not None else []:
                    d, u = [pulisci(x.get_text()) for x in tr.select("td.date")], re.search(r"'(https?://[^']+)/home'", tr["onclick"])
                    nome = pulisci((tr.select_one("td.name") or tr).get_text(" "))
                    if len(d) < 2 or not u or GIOVANI.search(nome) or (sport == "Baseball" and re.search(r"women|baseball5|classic", nome, re.I)): continue
                    if sport == "Softball" and re.search(r"\bmen'?s", nome, re.I) and not re.search(r"women", nome, re.I): continue     # ai Giochi c'e' solo il femminile
                    da, a = ("-".join(reversed(x.split("/"))) for x in d[:2])
                    fuori.append({"sport": sport, "n": nome, "da": da, "a": a, "sede": "", "noc": "", "url": u[1] + "/schedule-and-results"})
                time.sleep(1)
        return list({e["url"]: e for e in fuori}.values())

    def attive(self, ev): return [e for e in ev if attivo(e["da"], e["a"])]

    def leggi(self, ev):
        fuori = []
        for e in ev:
            r = scarica(e["url"]); m = re.search(r'data-page="([^"]+)"', r.text) if r is not None else None
            if m: fuori += self.partite(e, json.loads(unescape(m[1]))["props"].get("games") or [])
        return fuori

    def partite(self, e, giochi):
        fuori, vicini = [], {(oggi() + timedelta(days=n)).isoformat() for n in (-2, -1, 0, 1)}
        for m in giochi:
            if str(m.get("start"))[:10] not in vicini: continue
            t = datetime.fromisoformat(m["start"]).replace(tzinfo=ZoneInfo(m.get("start_tz") or "UTC")).astimezone(timezone.utc)
            testo, h, a = pulisci(m.get("gamestatustext")), m.get("homeruns"), m.get("awayruns")
            st = "post" if m.get("gamestatus") == 3 or re.match(r"F\b|final", testo, re.I) else "live" if re.search(r"top|bot|mid|end|^\d|live|▲|▼", testo, re.I) or ((h or 0) + (a or 0) > 0) else "pre"
            inn = int(m.get("innings") or 0)
            par = lambda k: [str(m.get(f"runs{k}{i}") if m.get(f"runs{k}{i}") is not None else "") for i in range(1, min(inn, 9) + 1)] if st != "pre" else []
            x = gara(f"s{m['id']}", e["sport"], e["n"], pulisci(m.get("gametypelabel")), lato(m.get("awaylabel") or "Da definire", m.get("awayioc"), a if st != "pre" else "", st == "post" and (a or 0) > (h or 0), par("away")),
                     lato(m.get("homelabel") or "Da definire", m.get("homeioc"), h if st != "pre" else "", st == "post" and (h or 0) > (a or 0), par("home")), st, e["url"], t=t.strftime("%Y-%m-%dT%H:%MZ"), sede=pulisci(m.get("location")), finale=bool(m.get("medal_game")))
            if st == "live" and testo: x["dett"] = testo
            fuori.append(x)
        return fuori


# ------------------------------------------------------------------ World Gymnastics: Mondiali con punteggio in diretta
class Ginnastica:
    API, LIVE = "https://www.gymnastics.sport/api", "https://live.gymnastics.sport/"
    CODICI = {"MAG": "Artistic Gymnastics", "WAG": "Artistic Gymnastics", "RGI": "Rhythmic Gymnastics", "RGG": "Rhythmic Gymnastics", "TRA": "Trampoline"}

    def calendario(self):
        j = scarica(self.API + "/sportevents/", params={"from": (oggi() - timedelta(days=12)).isoformat(), "to": f"{oggi().year + 1}-12-31", "level": "", "discipline": "", "statut": "", "city": "", "country": "", "title": "", "id": ""}).json(); fuori = []
        for e in j.get("data") or []:
            sport = {self.CODICI[d["code"]] for d in e.get("disciplines") or [] if d.get("code") in self.CODICI}; nome = pulisci(e.get("title"))
            if not sport or GIOVANI.search(nome) or "age group" in nome.lower() or not re.search(r"world|olymp|continental|european|asian|african|pan am|games|oceania", nome, re.I): continue
            c = e.get("city") or {}
            for s in sport: fuori.append({"sport": s, "n": nome, "da": e["startevent"], "a": e["endevent"], "sede": pulisci(c.get("name")).title(), "noc": (c.get("country") or {}).get("code") or "", "url": f"{self.LIVE}schedule.php?idevent={e['id']}" if "live.gymnastics" in (e.get("minisiteUrl") or "") else "https://www.gymnastics.sport", "id": e["id"], "vivo": "World Championships" in nome or "Olympic" in nome})
        return fuori

    def attive(self, ev): return list({e["id"]: e for e in ev if e["vivo"] and attivo(e["da"], e["a"])}.values())

    def leggi(self, ev):
        fuori = []
        for e in ev:
            r = scarica(f"{self.LIVE}schedule.php?idevent={e['id']}")
            if r is None: continue
            for link, giorno in self.prove(r.text):
                p = scarica(self.LIVE + link)
                if p is not None: fuori += self.classifica(e, link, giorno, p.text)
                time.sleep(.5)
        return fuori

    def prove(self, html):
        """I link «Live Scoring» delle gare di oggi (ora della sede; dopo mezzanotte anche ieri)."""
        g, visti = oggi().isoformat(), {}
        for it in zuppa(html).select(".schedule-item"):
            d = it.select_one("[data-starttime]"); giorno = d["data-starttime"][:10] if d else ""
            if giorno != g and not (adesso().hour < 9 and giorno == (oggi() - timedelta(days=1)).isoformat()): continue
            for a in it.select('[data-label="Live Scoring"] a[href]'): visti[a["href"]] = giorno
        return list(visti.items())

    def classifica(self, e, link, giorno, html):
        z = zuppa(html); testo = lambda s, r=z: pulisci(r.select_one(s).get_text(" ")) if r.select_one(s) else ""
        disc, titolo = testo(".standings-current-disc"), testo(".standings-current-title")
        sport = "Rhythmic Gymnastics" if "Rhythmic" in disc + titolo else "Trampoline" if "Trampoline" in disc and "Double" not in disc + titolo else "Artistic Gymnastics" if "Artistic" in disc else ""
        if not sport: return []
        righe = []
        for a in z.select("article.result-row")[:10]:
            v = testo(".result-total-main", a) or testo(".result-total", a)
            if v: righe.append([testo(".rank-number", a) or len(righe) + 1, testo(".competitor-table-name", a) or testo(".result-competitor-text", a), testo(".nf", a), v])
        st = "pre" if not righe else "post" if testo(".standings-status-pill").upper().startswith("OFFICIAL") else "live"
        chi = "Uomini · " if disc.startswith("Men") else "Donne · " if disc.startswith("Women") else ""
        return [classifica(f"g{e['id']}-{link.split('=')[-1]}", sport, e["n"], chi + titolo, righe, st, self.LIVE + link, finale="Final" in titolo, g=giorno)]


# ------------------------------------------------------------------ World Athletics: risultati ufficiali prova per prova
class Atletica:
    SITO = "https://www.worldathletics.org/en"
    CATEGORIE = {4: "OW", 11: "DF", 5: "GW", 6: "GL", 1: "A"}      # Mondiali e Giochi, finali, Diamond League, maratone major, meeting Gold

    def __init__(self): self.azione = None; self.chiuse = {}

    def calendario(self):
        fuori = {}
        for k in self.CATEGORIE:
            salto = 0
            while salto < 300:
                j = scarica(self.SITO + "/api/competitions", params={"toggle": "all", "today": oggi().isoformat(), "from": (oggi() - timedelta(days=5)).isoformat(), "to": f"{oggi().year + 1}-12-31", "top": 50, "skip": salto, "rankingCategoryId": k}).json()
                for c in j.get("documents") or []:
                    v = c.get("Venue") or {}
                    if GIOVANI.sub("", c["Name"]) != c["Name"] and not re.search(r"indoor", c["Name"], re.I): continue
                    fuori[c["Id"]] = {"sport": "Athletics", "n": pulisci(c["Name"]), "da": c["ISOStartDate"], "a": c["ISOEndDate"], "sede": pulisci(v.get("Name")).split(",")[-1].strip(), "noc": v.get("CountryCode") or "", "url": f"{self.SITO}/competitions/calendar-results/results/{c['Id']}", "id": c["Id"], "cat": k}
                salto += 50
                if salto >= (j.get("count") or 0): break
                time.sleep(.5)
        return list(fuori.values())

    def attive(self, ev):
        """Oggi, piu' ieri: i risultati ufficiali possono arrivare dopo."""
        ieri = (oggi() - timedelta(days=1)).isoformat()
        return [e for e in ev if e["da"] <= oggi().isoformat() and e["a"] >= ieri and self.chiuse.get(e["id"], 0) < 6 and (e["a"] >= oggi().isoformat() or adesso().hour < 12)]

    @staticmethod
    def oggetto(testo, chiave):
        i = testo.find(chiave)
        if i < 0: return None
        i += len(chiave)
        try: return json.JSONDecoder().raw_decode(testo, i)[0]
        except ValueError: return None

    @staticmethod
    def flusso(html): return "".join(json.loads(x) for x in re.findall(r'self\.__next_f\.push\(\[1,("(?:[^"\\]|\\.)*")\]\)', html))

    def giornata(self, e, n, html):
        """La pagina da' solo il primo giorno: gli altri si chiedono come fa il menu «Day» del sito."""
        import requests
        if not self.azione:
            for js in dict.fromkeys(re.findall(r'src="(/en/_next/[^"]+\.js[^"]*)"', html)):
                r = scarica("https://www.worldathletics.org" + js); m = re.search(r'createServerReference\)?\("([0-9a-f]{20,})"[^()]*?"getCompetitionResultsView"', r.text if r is not None else "")
                if m: self.azione = m[1]; break
        if not self.azione: return None
        r = requests.post(e["url"], data=json.dumps([int(e["id"]), n]), headers={**ponte.TESTATA, "next-action": self.azione, "accept": "text/x-component", "content-type": "text/plain;charset=UTF-8"}, timeout=30)
        if r.status_code != 200 or '"groups"' not in r.text: self.azione = None; return None
        r.encoding = "utf-8"
        return self.oggetto(r.text, "\n1:")

    def leggi(self, ev):
        fuori = []
        for e in ev:
            r = scarica(e["url"])
            if r is None: continue
            vista = self.oggetto(self.flusso(r.text), '"initialView":') or {}
            giorni = [d["value"] for d in vista.get("dayOptions") or []] or ["1"]
            da = date.fromisoformat(e["da"])
            for d in giorni:
                g = (da + timedelta(days=int(d) - 1)).isoformat()
                if abs((date.fromisoformat(g) - oggi()).days) > 1: continue
                v = vista if d == str(vista.get("selectedDay") or "1") else self.giornata(e, int(d), r.text)
                if v: fuori += self.prove(e, d, g, v)
            time.sleep(.5)
        return fuori

    def prove(self, e, d, g, vista):
        fuori = []
        for gr in vista.get("groups") or []:
            if not isinstance(gr, dict) or re.search(r"national|U20|U18|under|para|T\d\d|promo|B race|extra", gr.get("heading") or "", re.I): continue
            for disc in gr.get("disciplines") or []:
                for n, p in enumerate(disc.get("races") or []):
                    righe = []
                    for r in p.get("rows") or []:
                        a = r.get("athlete") or {}; chi = pulisci(f"{a.get('lastName') or ''} {a.get('firstName') or ''}")
                        if r.get("result"): righe.append([str(r.get("rank") or "").rstrip("."), chi, a.get("nationalityCode") or "", r["result"]])
                    if not righe: continue
                    batt = f" {p['heatNumber']}" if p.get("heatNumber") else ""
                    fuori.append(classifica(f"x{e['id']}-{d}-{disc.get('id')}-{p.get('roundLabel')}{n}".replace(" ", ""), "Athletics", e["n"], p.get("disciplineName") or "", righe[:10], "post", e["url"], turno=pulisci((p.get("roundLabel") or "").capitalize() + batt), finale=(p.get("roundLabel") or "").upper() == "FINAL", g=g))
        return fuori


# ------------------------------------------------------------------ World Lacrosse: nazionali
class Lacrosse:
    SITO = "https://worldlacrosse.sport"

    def calendario(self):
        html, fuori = scarica(self.SITO + "/events/").text, []
        for slug in sorted(set(re.findall(r'href="https://worldlacrosse\.sport/events/(20\d\d-[a-z0-9-]*championships?)/"', html))):
            anno = int(slug[:4])
            if anno < oggi().year or re.search(r"-u\d\d|division|box", slug): continue
            time.sleep(10)                                              # la pausa chiesta dal sito (Crawl-delay)
            r = scarica(f"{self.SITO}/events/{slug}/schedule/")
            giorni = [g for g, _ in self.gruppi(r.text, anno)] if r is not None else []
            if giorni: fuori.append({"sport": "Lacrosse", "n": slug.replace("-", " ").title().replace("Mens", "Men's").replace("Womens", "Women's"), "da": min(giorni), "a": max(giorni), "sede": "", "noc": "", "url": f"{self.SITO}/events/{slug}/schedule/", "anno": anno})
        return fuori

    def attive(self, ev): return [e for e in ev if attivo(e["da"], e["a"])]

    @staticmethod
    def gruppi(html, anno):
        for b in zuppa(html).select(".date-group"):
            t = pulisci(b.select_one(".date-header").get_text(" ")) if b.select_one(".date-header") else ""
            try: yield datetime.strptime(f"{t.split(',')[-1].strip()} {anno}", "%B %d %Y").date().isoformat(), b
            except ValueError: continue

    def leggi(self, ev):
        fuori = []
        for n, e in enumerate(ev):
            if n: time.sleep(10)
            r = scarica(e["url"]); fuori += self.partite(e, r.text) if r is not None else []
        return fuori

    def partite(self, e, html):
        fuori = []
        for g, b in self.gruppi(html, e["anno"]):
            if abs((date.fromisoformat(g) - oggi()).days) > 2: continue
            for m in b.select(".game-row[data-game-id]"):
                testo = lambda s: pulisci(m.select_one(s).get_text(" ")) if m.select_one(s) else ""
                sq = [((x.select_one("img") or {}).get("alt") or pulisci(x.get_text(" ")), testo_noc(x)) for x in m.select(".team-section")]
                if len(sq) < 2: continue
                p = [pulisci(x.get_text()) for x in m.select(".team-score")]; cl = " ".join((m.select_one(".game-status") or {}).get("class") or [])
                num = len(p) == 2 and all(x.isdigit() for x in p)
                st = "post" if re.search(r"completed|final|official", cl + " " + testo(".status-text"), re.I) else "live" if re.search(r"live|progress|running", cl, re.I) or num and int(p[0]) + int(p[1]) > 0 else "pre"
                a, b2 = (int(p[0]), int(p[1])) if num else (0, 0); s = lambda v: v if num and st != "pre" else ""
                x = gara("l" + m["data-game-id"] + "-" + e["url"].split("/")[4], "Lacrosse", e["n"], testo(".round-info").capitalize(), lato(sq[0][0] or "Da definire", sq[0][1], s(a), st == "post" and a > b2), lato(sq[1][0] or "Da definire", sq[1][1], s(b2), st == "post" and b2 > a), st, e["url"], sede=testo(".venue-info"), g=g)
                o = re.search(r"\d\d:\d\d", testo(".game-time"))
                if o: x["tl"] = f"{g}T{o[0]}"
                if st == "live" and testo(".status-text"): x["dett"] = testo(".status-text")
                fuori.append(x)
        return fuori


def testo_noc(x):
    t = pulisci(x.select_one(".team-name").get_text()) if x.select_one(".team-name") else ""
    return t if re.fullmatch(r"[A-Z]{3}", t) else ""


# ------------------------------------------------------------------ World Boxing: il servizio risultati ufficiale (xboxing.world)
class Boxe:
    SITO = "https://bul.xboxing.world"
    API = SITO + "/v1/website/event/"

    def voci(self, percorso, **p):
        d = (scarica(self.API + percorso, params=p).json() or {}).get("data") or {}
        return d.get("list") or d.get("item_list") or []

    def calendario(self):
        g = lambda t: (datetime.fromisoformat(t.replace("Z", "+00:00")) + timedelta(hours=12)).date().isoformat()      # mezzanotte della sede, scritta in UTC
        fuori = []
        for e in self.voci("list", page=1, page_size=100):
            nome = pulisci(e.get("name")).replace("Word Boxing", "World Boxing")
            if GIOVANI.search(nome) or re.search("futures", nome, re.I): continue
            fuori.append({"sport": "Boxing", "n": nome, "da": g(e["start_time"]), "a": g(e["end_time"]), "sede": pulisci(e.get("address")), "noc": "", "url": f"{self.SITO}/schedule?matchId={e['id']}&isNationality=1", "id": e["id"]})
        return fuori

    def attive(self, ev): return [e for e in ev if attivo(e["da"], e["a"])]

    def leggi(self, ev):
        fuori, vicini = [], {(oggi() + timedelta(days=n)).isoformat() for n in (-1, 0, 1)}
        for e in ev:
            for s in self.voci("session/list", event_id=e["id"]):
                if str(s.get("event_time"))[:10] in vicini: fuori += self.incontri(e, self.voci("battle/list", event_id=e["id"], session_id=s["id"]))
        return fuori

    def incontri(self, e, l):
        fuori = []
        for m in l:
            if m.get("bye_status"): continue
            r, b, w = m.get("red_reg_player_id"), m.get("blue_reg_player_id"), m.get("win_reg_player_id")
            st = "post" if w or m.get("status") == 2 else "live" if m.get("status") == 1 else "pre"; p = lambda v: v if st != "pre" else ""
            x = gara(f"bx{m['id']}", "Boxing", e["n"], f"{'Donne' if m.get('gender') == 'female' else 'Uomini'} · {str(m.get('weight_name') or '').replace('Kg', ' kg')}", lato(pulisci(m.get("red_player_name")).title() or "Da definire", m.get("red_boxer_country_code"), p(m.get("red_score")), bool(w) and w == r),
                     lato(pulisci(m.get("blue_player_name")).title() or "Da definire", m.get("blue_boxer_country_code"), p(m.get("blue_score")), bool(w) and w == b), st, e["url"], sede=pulisci(m.get("ring_name")), g=str(m.get("foresee_start_time"))[:10] or oggi().isoformat())
            if re.match(r"20\d\d-\d\d-\d\d \d\d:\d\d", str(m.get("foresee_start_time"))): x["tl"] = m["foresee_start_time"].replace(" ", "T")[:16]
            if st == "post" and m.get("win_reason") and m["win_reason"] != "WP": x["nota"] = m["win_reason"]
            fuori.append(x)
        return fuori


# ------------------------------------------------------------------ sport ancora senza punteggi: ogni 12 ore si riprova la fonte
OGNI = 12 * 3600


def prova_atletica():
    r = scarica(Atletica.SITO + "/api/competitions", params={"toggle": "all", "today": oggi().isoformat(), "from": oggi().isoformat(), "to": f"{oggi().year + 1}-12-31", "top": 1, "skip": 0, "rankingCategoryId": 5})
    return (True, "il sito risponde: i risultati si attivano da soli") if r is not None and "json" in r.headers.get("content-type", "") else (False, "il sito chiede ancora una verifica anti-bot")


def prova_icf():
    r = scarica("https://infoicf.mev.atos.net/webICF/searcherOneSport?page=ZZS100R_@@@@@@@@@@@@@@@@@@@@@ENG")
    return (True, "il server dei risultati risponde") if r is not None and len(r.text) > 500 else (False, "il server dei risultati non risponde")


def prova_3x3():
    r = scarica("https://fiba3x3.com/robots.txt")
    vieta = r is not None and re.search(r"(?im)^disallow:\s*/api", r.text)
    return (False, "FIBA vieta la lettura automatica dei dati") if vieta or r is None else (True, "FIBA non vieta piu' la lettura: va scritto il lettore")


def prova_boxe():
    """Il servizio risultati di World Boxing accetta solo le richieste del proprio sito: finche' rifiuta, niente punteggi."""
    import requests
    r = requests.get(Boxe.API + "list", params={"page": 1, "page_size": 1}, headers=ponte.TESTATA, timeout=30)
    return (True, "World Boxing ha aperto i dati: gli incontri si attivano da soli") if r.ok else (False, f"World Boxing rifiuta le richieste esterne al suo sito ({r.status_code})")


SONDE = {"Athletics": prova_atletica, "Boxing": prova_boxe, "Canoe Slalom": prova_icf, "Canoe Sprint": prova_icf, "3x3 Basketball": prova_3x3}


def sonda(prima):
    """Un solo tentativo ogni 12 ore per ogni sport; l'esito resta in ponte.json e si legge nella pagina."""
    fuori, fatte = {}, {}
    for sport, f in SONDE.items():
        v = prima.get(sport)
        if v and time.time() - datetime.fromisoformat(v["t"]).timestamp() < OGNI: fuori[sport] = v; continue
        if f not in fatte:
            try: fatte[f] = f()
            except Exception as e: fatte[f] = (False, f"il sito non risponde ({type(e).__name__})")
        ok, nota = fatte[f]
        fuori[sport] = {"t": datetime.now(timezone.utc).isoformat(timespec="seconds"), "ok": ok, "nota": nota}; print(f"Tentativo {sport}: {nota}")
    return fuori


# nome -> (lettore, ogni quanti secondi si rilegge)
FONTI = {"Sport acquatici": (Acqua, 30), "Hockey": (Hockey, 30), "Pallamano": (Pallamano, 30), "Softball e baseball": (Diamante, 45), "Ginnastica": (Ginnastica, 60), "Lacrosse": (Lacrosse, 60), "Boxe": (Boxe, 30), "Atletica": (Atletica, 150)}
