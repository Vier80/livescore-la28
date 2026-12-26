#!/usr/bin/env python3
"""Ponte di LA28 Livescore: i siti ufficiali che non si lasciano leggere dal browser.

Scherma (FIE), taekwondo (World Taekwondo) e lotta (UWW) sono qui; sport acquatici, hockey, pallamano,
softball e ginnastica in altre.py. Se adesso non ci sono gare si ferma subito; se ce ne sono,
ogni fonte viene riletta con il suo ritmo (30-60 secondi) finché le gare finiscono o scade DURATA.

GitHub tiene ferma per 5 minuti la copia di ogni file già scaricato. Per non aspettare, ogni
pubblicazione esce anche con un nome nuovo, il numero del mezzo minuto (v/59512345.json): la pagina
sa quale nome chiedere e trova sempre il file fresco. Non usa Notion né password.

  python ponte.py --uscita live/ponte.json --dopo ./pubblica.sh     come lo lancia GitHub
  python ponte.py --uscita prova.json --una                         una lettura sola
"""
import argparse, json, re, subprocess, sys, time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

DURATA = 5.4 * 3600                      # durata massima di un lancio
PASSO, COPIE = 30, 24                    # secondi di ogni pubblicazione; quante copie numerate restano
GIORNI_TENUTI = 7                        # per quanti giorni gli incontri restano nel file
TESTATA = {"User-Agent": "Mozilla/5.0 (compatible; LA28-Livescore; progetto personale)", "Accept": "application/json, text/html"}
ROMA = ZoneInfo("Europe/Rome")


def adesso(): return datetime.now(ROMA)
def pulisci(s): return re.sub(r"\s+", " ", str(s or "")).strip()


def scarica(url, **k):
    import requests
    for n in range(3):
        try:
            r = requests.get(url, headers=TESTATA, timeout=30, **k)
            if r.status_code == 404: return None
            r.raise_for_status(); return r
        except requests.RequestException:
            if n == 2: raise
            time.sleep(2 * (n + 1))


def attivo(da, a):
    """Gara in corso. Dopo mezzanotte si segue ancora la gara di ieri (le Americhe finiscono di notte)."""
    ora = adesso(); oggi = ora.date().isoformat()
    return da <= oggi <= a or (ora.hour < 9 and a == (ora.date() - timedelta(days=1)).isoformat())


def gara(ident, sport, comp, turno, a, b, stato, url, **altro):
    return {"id": ident, "sport": sport, "comp": comp, "turno": turno, "a": a, "b": b, "stato": stato, "dett": "In corso" if stato == "live" else "", "url": url, **altro}


def lato(n, noc, s="", w=False, l=None): return {"n": n, "noc": noc or "", "s": "" if s is None else str(s), "w": bool(w), "l": l or []}


# ------------------------------------------------------------------ scherma · FIE
FIE = "https://fie.org"
ARMI = {"F": "Foil", "E": "Epee", "S": "Sabre"}
LIVELLI_FIE = {"A": "Coppa del Mondo", "GP": "Grand Prix", "CHM": "Campionati del Mondo", "CHZ": "Campionati continentali", "JO": "Giochi Olimpici"}


def nome_fie(e):
    liv = LIVELLI_FIE.get(e.get("competitionCategory")) or pulisci(e.get("name"))
    return pulisci(f"{liv} {'' if e.get('location') in (None, 'TBD') else e['location']} {e['startDate'][:4]}")


def calendario_fie(indietro=10):
    oggi = adesso().date()
    j = scarica(FIE + "/api/fie/competitions", params={"fromDate": (oggi - timedelta(days=indietro)).isoformat(), "toDate": f"{oggi.year + 1}-12-31", "pageSize": 1000}).json()
    return [e for e in j.get("items", []) if e.get("category") == "S" and e.get("weapon") in ARMI and e.get("startDate")]


def turno_fie(tabella):
    n = int(re.sub(r"\D", "", tabella) or 0)
    return {2: "Finale", 4: "Semifinale", 8: "Quarti"}.get(n, f"Tabellone da {n}")


def incontri_fie(ev, dati):
    fuori = []
    nome, chi = nome_fie(ev), f"{ARMI[ev['weapon']]} {'Men' if ev['gender'] == 'M' else 'Women'}{' Team' if ev.get('type') == 'E' else ''}"
    url = f"{FIE}/competitions/{ev['season']}/{ev['competitionId']}"
    for suite in (dati or {}).get("tableau") or []:
        for tab, incontri in (suite.get("rounds") or {}).items():
            for n, x in enumerate(incontri):
                f1, f2 = x.get("fencer1") or {}, x.get("fencer2") or {}
                n1, n2 = pulisci(f1.get("name")), pulisci(f2.get("name"))
                if x.get("isBye") or not n1 or not n2 or "BYE" in (n1.upper(), n2.upper()): continue
                fine = f1.get("isWinner") or f2.get("isWinner")
                punti = (f1.get("score") or 0) + (f2.get("score") or 0)
                stato = "post" if fine else "live" if punti else "pre"
                mostra = stato != "pre"
                fuori.append(gara(f"f{ev['season']}-{ev['competitionId']}-{suite.get('suiteTableId')}-{tab}-{n}", "Fencing", nome, f"{chi} · {turno_fie(tab)}",
                                  lato(n1, f1.get("nationality"), f1.get("score") if mostra else "", f1.get("isWinner")),
                                  lato(n2, f2.get("nationality"), f2.get("score") if mostra else "", f2.get("isWinner")), stato, url,
                                  finale=turno_fie(tab) in ("Finale", "Semifinale")))
    return fuori


def leggi_scherma(eventi):
    fuori = []
    for e in eventi:
        r = scarica(f"{FIE}/api/fie/competition/{e['season']}/{e['competitionId']}/results/tableau")
        if r is not None: fuori += incontri_fie(e, r.json())
        time.sleep(1)
    return fuori


# ------------------------------------------------------------------ taekwondo · World Taekwondo
WT = "https://results.worldtaekwondo.org"
MESI = {m: i + 1 for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split())}
OLIMPICHE = {"Men -58kg", "Men -68kg", "Men -80kg", "Men +80kg", "Women -49kg", "Women -57kg", "Women -67kg", "Women +67kg"}
TURNI_WT = {"F": "Finale", "BMC": "Finale 3° posto", "SF": "Semifinale", "QF": "Quarti", "R16": "Ottavi"}


def date_wt(t):
    """'15 - 18 Dec 2026', '13 Dec 2026', '30 Nov - 2 Dec 2026', '28 Dec 2025 - 3 Jan 2026'."""
    anni, senza = re.findall(r"\b\d{4}\b", t), re.sub(r"\b\d{4}\b", " ", t)
    g, m = re.findall(r"\b\d{1,2}\b", senza), [MESI[x.lower()[:3]] for x in re.findall(r"[A-Za-z]{3,}", senza) if x.lower()[:3] in MESI]
    if not (anni and g and m): return None
    try: a, b = date(int(anni[0]), m[0], int(g[0])), date(int(anni[-1]), m[-1], int(g[-1]))
    except ValueError: return None
    if a > b: a = a.replace(year=a.year - 1)
    return a.isoformat(), b.isoformat()


def calendario_wt():
    from bs4 import BeautifulSoup
    fuori = []
    for riga in BeautifulSoup(scarica(WT + "/competitions").text, "html.parser").select("tr[class*='grp-']"):
        celle, img = riga.find_all("td"), riga.find("img")
        d = date_wt(celle[0].get_text(" ")) if celle else None
        slug = next((m[1] for a in riga.find_all("a", href=True) if (m := re.search(r"/competitions/([^/]+)/(?:results|live)$", a["href"]))), None)
        nome = pulisci(img.get("alt")) if img and img.get("alt") else pulisci(celle[2].get_text(" ")) if len(celle) > 2 else ""
        if d and slug and nome and not re.search(r"under|u-?2?1\b|junior|cadet|para|poomsae|kids|club|youth|virtual|beach", nome, re.I): fuori.append({"slug": slug, "nome": nome, "da": d[0], "a": d[1]})
    return fuori


def incontri_wt(ev, html):
    from bs4 import BeautifulSoup
    html = re.sub(r"(<span>[^<]{2,4}</span>)\s*</div>", r"\1", html)      # nel sito c'è un </div> di troppo
    fuori, turno, cat = [], "", ""
    for riga in BeautifulSoup(html, "html.parser").select("tr.rowlink"):
        c = riga.find_all("td")
        if len(c) < 8: continue
        t = [pulisci(x.get_text(" ")) for x in c]
        turno, cat = t[0] or turno, t[1] or cat
        if cat not in OLIMPICHE: continue
        va, vb = "winner" in (c[3].get("class") or []), "winner" in (c[6].get("class") or [])
        s = ([pulisci(x.get_text()) for x in c[4].find_all("span")] + ["", ""])[:2]
        stato = "post" if va or vb else "live" if any(x not in ("", "0") for x in s) else "pre"
        u = re.search(r"/results/([0-9a-f-]{36})", riga.get("onclick", ""))
        n = re.fullmatch(r"R(\d+)", turno)
        fuori.append(gara("k" + (u[1] if u else f"{ev['slug']}{cat}{turno}{t[3]}"), "Taekwondo", ev["nome"], f"{cat} · {TURNI_WT.get(turno) or (f'Tabellone da {n[1]}' if n else turno)}",
                          lato(t[3], t[2], s[0] if stato != "pre" else "", va), lato(t[6], t[7], s[1] if stato != "pre" else "", vb), stato,
                          f"{WT}/competitions/{ev['slug']}/results", finale=turno in ("F", "BMC", "SF"), nota=f"round vinti{', esito ' + t[5] if t[5] else ''}"))
    return fuori


def leggi_taekwondo(eventi):
    fuori = []
    for e in eventi:
        r = scarica(f"{WT}/competitions/{e['slug']}/results") or scarica(f"{WT}/competitions/{e['slug']}/live")
        if r is not None: fuori += incontri_wt(e, r.text)
        time.sleep(1)
    return fuori


# ------------------------------------------------------------------ lotta · UWW
UWW = "https://uww.org"
STILI = {"fs": "Freestyle", "gr": "Greco-Roman", "ww": "Women's Wrestling"}
EVENTO = re.compile(r'"title":"((?:[^"\\]|\\.)*)","slug":"([^"]+)"(?:(?!"type":"node--event").)*?"start":"\$D([\d-]{10})[^"]*","end":"\$D([\d-]{10})[^"]*"(?:(?!"type":"node--event").)*?"age":\[([^\]]*)\],"sport":\[([^\]]*)\]', re.S)


GIOVANI_UWW = re.compile(r"\bU-?\d\d\b|cadet|junior", re.I)


def nome_uww(t):
    """«U17, U20, Senior African Championships» -> «Wrestling African Championships»; None se non e' un torneo senior."""
    if re.fullmatch(r"U-?23 World Championships", pulisci(t), re.I): return "Wrestling U23 World Championships"      # l'unico torneo giovanile seguito
    if re.search(r"postponed|cancel|beach|masters|veteran", t, re.I) or GIOVANI_UWW.search(t) and not re.search("senior", t, re.I): return None
    t = re.sub(r"^.*?\bSenior\s+", "", pulisci(t.replace("\\u0026", "&")), flags=re.I)
    t = re.sub(r"^(\d)(st|nd|rd|th) Ranking Series", r"UWW Ranking Series \1", t)
    return t if re.search("wrestling|uww", t, re.I) else "Wrestling " + t


def calendario_uww(html=None):
    testo = (html if html is not None else scarica(UWW + "/events").text).replace('\\"', '"')
    fuori = {}
    for t, slug, da, a, eta, sport in EVENTO.findall(testo):
        nome = nome_uww(t)
        if nome and ('"senior"' in eta or "U23 World" in nome) and re.search(r'"(fs|gr|ww)"', sport): fuori[slug] = {"slug": slug, "nome": nome, "da": da, "a": a}
    for p in re.sub(r'\\+"', '"', testo).split('"@type":"SportsEvent"')[1:]:      # i prossimi eventi, dai dati strutturati della pagina
        p = p.split('"@type":"SportsEvent"')[0]
        v = [re.search(x, p) for x in (r'/events/([^"/]+)"', r'"name":"([^"]+)"', r'"startDate":"(\d{4}-\d\d-\d\d)', r'"endDate":"(\d{4}-\d\d-\d\d)')]
        if not all(v) or not (nome := nome_uww(v[1][1])): continue
        l = re.search(r'"@type":"Place","name":"([^"]+)"', p)
        fuori[v[0][1]] = {"slug": v[0][1], "nome": nome, "da": v[2][1], "a": v[3][1], "sede": pulisci(l[1]) if l else ""}
    return list(fuori.values())


def estrai_incontri(testo):
    for riga in testo.split("\n"):
        m = re.match(r"^[0-9a-zA-Z]+:(.*)$", riga, re.S)
        if not m: continue
        try: o = json.loads(m[1])
        except ValueError: continue
        if isinstance(o, dict) and isinstance(o.get("data"), list): yield from (f for f in o["data"] if isinstance(f, dict) and "entry1" in f)


def incontro_uww(ev, f):
    def chi(e):
        n = ((e or {}).get("athlete") or {}).get("name") or {}
        return pulisci(f"{n.get('lastname', '')} {n.get('firstname', '')}"), (((e or {}).get("team") or {}).get("country") or {}).get("ioc_code") or ((e or {}).get("team") or {}).get("code") or ""
    peso = ((f.get("sub_event") or {}).get("weight_category")) or {}
    if "U23" not in ev["nome"] and GIOVANI_UWW.search(json.dumps(f.get("sub_event") or {})): return None      # tornei con piu' fasce d'eta': solo i senior
    if not peso.get("is_olympic") or peso.get("sport") not in STILI: return None
    (n1, c1), (n2, c2) = chi(f.get("entry1")), chi(f.get("entry2"))
    if not n1 or not n2: return None
    vince = (f.get("winner") or {}).get("id") if isinstance(f.get("winner"), dict) else None
    p = f.get("technical_points") if isinstance(f.get("technical_points"), dict) else {}
    p1, p2 = p.get("entry1"), p.get("entry2")
    stato = "post" if vince else "live" if (p1 or 0) + (p2 or 0) else "pre"
    fine = str(f.get("end") or "").removeprefix("$D")
    giorno = fine[:10] if re.match(r"\d{4}-\d\d-\d\d", fine) else None
    turno, vt = pulisci(f.get("round")), f.get("victory_type")
    x = gara("l" + str(f.get("id")), "Wrestling", f"{ev['nome']} {ev['da'][:4]}" if ev["da"][:4] not in ev["nome"] else ev["nome"], f"{STILI[peso['sport']]} {peso.get('weight')} kg · {turno}",
             lato(n1, c1, p1 if stato != "pre" else "", vince and vince == f["entry1"].get("id")), lato(n2, c2, p2 if stato != "pre" else "", vince and vince == f["entry2"].get("id")),
             stato, f"{UWW}/events/{ev['slug']}", finale=bool(re.search(r"final 1-2|final 3-5|bronze|1/2|semi", turno, re.I)), nota=f"punti tecnici{', ' + vt if isinstance(vt, str) and not vt.startswith('$') else ''}")
    if giorno: x["g"] = giorno
    if stato == "live" and f.get("mat"): x["dett"] = f"Tappeto {f['mat']}"
    return x


class Lotta:
    """La pagina UWW chiede gli incontri un peso alla volta. Il primo giro clicca tutti i pesi e si segna
    le richieste; i giri dopo ripetono solo quelle richieste, che bastano pochi secondi."""
    PESO, STILE = re.compile(r"\d+\s*kg", re.I), re.compile(r"freestyle|greco|women", re.I)

    def __init__(self): self.pw = self.browser = None; self.pagine = {}

    def apri(self, ev):
        if not self.browser:
            from playwright.sync_api import sync_playwright
            self.pw = sync_playwright().start(); self.browser = self.pw.chromium.launch()
        pag, richieste, testi = self.browser.new_page(viewport={"width": 1400, "height": 2000}), {}, []

        def risposta(r):
            try:
                a = r.request.headers.get("next-action")
                if r.request.method == "POST" and a:
                    t = r.text()
                    if '"entry1"' in t: richieste[r.request.post_data] = a; testi.append(t)
            except Exception: pass
        pag.on("response", risposta)
        pag.goto(f"{UWW}/events/{ev['slug']}", wait_until="domcontentloaded", timeout=60000); pag.wait_for_timeout(8000)
        scelta = pag.locator("[data-slot='select-trigger']").filter(has_text=self.STILE).first
        stili = [None]
        try:
            scelta.click(timeout=8000); pag.wait_for_timeout(800)
            stili = [pulisci(o.inner_text()) for o in pag.get_by_role("option").all()] or [None]
            pag.keyboard.press("Escape")
        except Exception: pass
        for s in stili:
            try:
                if s:
                    scelta.click(timeout=8000); pag.wait_for_timeout(600)
                    pag.get_by_role("option", name=s, exact=True).first.click(timeout=8000); pag.wait_for_timeout(3500)
                pesi = pag.locator("button[data-slot='button']").filter(has_text=self.PESO)
                n = pesi.count()
                for i in [*range(1, n), 0][:n]: pesi.nth(i).click(timeout=8000); pag.wait_for_timeout(1500)
            except Exception as e: print(f"  UWW {s}: {type(e).__name__}")
        pag.wait_for_timeout(3000)
        self.pagine[ev["slug"]] = (pag, richieste)
        print(f"  UWW {ev['nome']}: {len(richieste)} categorie di peso")
        return testi

    def leggi(self, eventi):
        fuori = {}
        for ev in eventi:
            if ev["slug"] not in self.pagine or not self.pagine[ev["slug"]][1]: testi = self.apri(ev)
            else:
                pag, richieste = self.pagine[ev["slug"]]
                testi = [pag.evaluate("""async ([corpo, azione]) => { const r = await fetch(location.href, {method: 'POST', body: corpo,
                    headers: {'next-action': azione, 'accept': 'text/x-component', 'content-type': 'text/plain;charset=UTF-8'}}); return r.ok ? r.text() : ''; }""", [c, a]) for c, a in richieste.items()]
                if not any('"entry1"' in t for t in testi): self.pagine.pop(ev["slug"]); pag.close(); testi = self.apri(ev)   # il sito è cambiato: si ricomincia
            for t in testi:
                for f in estrai_incontri(t):
                    x = incontro_uww(ev, f)
                    if x: fuori[x["id"]] = x
        return list(fuori.values())


# ------------------------------------------------------------------ giro
def unisci(vecchio, nuove, oggi):
    """Ogni incontro resta nel giorno in cui è stato visto finito (o in corso) la prima volta."""
    prima = {x["id"]: x for x in vecchio.get("gare", [])}
    for x in nuove:
        v = prima.get(x["id"])
        if "g" not in x: x["g"] = x["t"][:10] if x.get("t") else v["g"] if v and v["stato"] == "post" else oggi
        prima[x["id"]] = x
    limite = (date.fromisoformat(oggi) - timedelta(days=GIORNI_TENUTI)).isoformat()
    return [x for x in prima.values() if x["g"] >= limite]


class Semplice:
    """Scherma, taekwondo e lotta con la stessa forma delle fonti di altre.py."""
    def __init__(self, cal, leggi, eventi): self.calendario, self.leggi, self.eventi = cal, leggi, eventi
    def attive(self, ev): return [e for e in ev if attivo(e.get("startDate") or e["da"], e.get("endDate") or e.get("startDate") or e["a"])]


def eventi_fie(cal):
    nuovi = {}
    for e in cal:
        v = nuovi.setdefault((nome_fie(e), e["startDate"][:7]), {"sport": "Fencing", "n": f"{nome_fie(e)} · {ARMI[e['weapon']]}", "da": e["startDate"], "a": e.get("endDate") or e["startDate"], "sede": e.get("location") or "", "noc": e.get("federation") or "", "url": f"{FIE}/competitions/{e['season']}/{e['competitionId']}"})
        v["da"], v["a"] = min(v["da"], e["startDate"]), max(v["a"], e.get("endDate") or e["startDate"])
    return list(nuovi.values())


def eventi_semplici(sport, u): return lambda cal: [{"sport": sport, "n": e["nome"], "da": e["da"], "a": e["a"], "sede": e.get("sede", ""), "noc": "", "url": u.format(e["slug"])} for e in cal]
def eventi_altre(cal): return [{k: e[k] for k in ("sport", "n", "da", "a", "sede", "noc", "url")} for e in cal]


def presto(e, ore=9):
    """Il torneo comincia entro poche ore: GitHub puo' saltare i lanci programmati, meglio aspettare accesi."""
    ora = datetime.now(timezone.utc); poi = ora + timedelta(hours=ore)
    if "orari" in e: return any(ora < datetime.fromisoformat(t.replace("Z", "+00:00")) <= poi for t in e["orari"])
    g = (adesso() + timedelta(hours=ore)).date().isoformat()
    if "giorni" in e: return g in e["giorni"]
    da = (e.get("startDate") or e["da"])[:10]
    return da <= g <= (e.get("endDate") or e.get("startDate") or e["a"])[:10]


def main():
    import altre
    ap = argparse.ArgumentParser(); ap.add_argument("--uscita", default="ponte.json"); ap.add_argument("--dopo"); ap.add_argument("--una", action="store_true"); ap.add_argument("--prova")
    arg = ap.parse_args(); file, inizio = Path(arg.uscita), time.time()
    try: dati = json.loads(file.read_text("utf-8"))
    except (OSError, ValueError): dati = {"gare": [], "eventi": []}
    lotta = Lotta()
    if arg.prova and arg.prova.startswith("wt:"):
        for slug in arg.prova[3:].split():
            for giro in (1, 2):
                t0 = time.time(); x = leggi_taekwondo([{"slug": slug, "nome": slug}]); print(f"{slug} giro {giro}: {len(x)} incontri, stati {({s: sum(g['stato'] == s for g in x) for s in ('pre', 'live', 'post')})}, {time.time() - t0:.0f}s")
            for g in x[:4]: print("   ", g["turno"], "|", g["a"]["n"], g["a"]["noc"], g["a"]["s"], "-", g["b"]["s"], g["b"]["n"], g["b"]["noc"], g.get("nota"))
        return
    if arg.prova:      # controllo del lettore della lotta su tornei gia' disputati: legge due volte e non pubblica niente
        for slug in arg.prova.split():
            ev = [{"slug": slug, "nome": "Wrestling U23 World Championships" if slug.startswith("u23") else slug, "da": "2026-01-01", "a": "2026-12-31"}]
            for giro in (1, 2):
                t0 = time.time(); x = lotta.leggi(ev); print(f"{slug} giro {giro}: {len(x)} incontri, stati {({s: sum(g['stato'] == s for g in x) for s in ('pre', 'live', 'post')})}, {time.time() - t0:.0f}s")
            for g in x[:4]: print("   ", g["turno"], "|", g["a"]["n"], g["a"]["noc"], g["a"]["s"], "-", g["b"]["s"], g["b"]["n"], g["b"]["noc"], g.get("nota"), g.get("g"))
        lotta.browser.close(); lotta.pw.stop(); return
    fonti = {"Scherma": (Semplice(calendario_fie, leggi_scherma, eventi_fie), 45), "Taekwondo": (Semplice(calendario_wt, leggi_taekwondo, eventi_semplici("Taekwondo", WT + "/competitions/{}/results")), 40),
             "Lotta": (Semplice(calendario_uww, lotta.leggi, eventi_semplici("Wrestling", UWW + "/events/{}")), 45), **{k: (c(), s) for k, (c, s) in altre.FONTI.items()}}
    errori, continua = {}, file.parent.parent / "continua"
    dati["sonde"] = altre.sonda(dati.get("sonde", {}))
    if not dati["sonde"].get("Athletics", {}).get("ok"): fonti.pop("Atletica", None)      # si attiva da sola quando il sito torna leggibile
    if not dati["sonde"].get("Boxing", {}).get("ok"): fonti.pop("Boxe", None)

    def calendario(k):
        try: x = fonti[k][0].calendario(); print(f"{k}: {len(x)} gare in calendario"); return x
        except Exception as e: errori[k] = f"calendario non letto ({type(e).__name__})"; print(f"{k}: {errori[k]}", str(e)[:200]); return None

    def lettura(k, ev):
        t0 = time.time()
        try: x = fonti[k][0].leggi(ev); errori.pop(k, None); print(f"{adesso():%H:%M:%S} {k}: {len(x)} gare, {sum(g['stato'] == 'live' for g in x)} in corso ({time.time() - t0:.1f}s)"); return x
        except Exception as e: errori[k] = f"lettura fallita ({type(e).__name__})"; print(f"{adesso():%H:%M:%S} {k}: {errori[k]}", str(e)[:200]); return []

    with ThreadPoolExecutor(8) as ex: cal = dict(zip(fonti, ex.map(calendario, fonti)))
    eventi = {k: getattr(fonti[k][0], "eventi", eventi_altre)(c) for k, c in cal.items() if c is not None}
    vecchi = [e for e in dati.get("eventi", []) if e.get("f") not in eventi and not altre.GIOVANI.search(e["n"])]
    dati["eventi"] = sorted(vecchi + [{**e, "f": k} for k, l in eventi.items() for e in l], key=lambda e: e["da"])
    # il sito WBSC a volte rifiuta il calendario: valgono i tornei gia' letti nei lanci precedenti
    if cal.get("Softball e baseball") is None: cal["Softball e baseball"] = [e for e in dati["eventi"] if e.get("f") == "Softball e baseball"]
    cal = {k: c or [] for k, c in cal.items()}
    prossima, in_volo, uscito, nuove, sporco = {k: 0 for k in fonti}, {}, 0, [], True

    def pubblica():
        fetta = int(time.time() // PASSO)
        dati.update(t=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), fetta=fetta, vivo=bool(vivi), errori=[f"{k}: {e}" for k, e in errori.items()])
        testo = json.dumps(dati, ensure_ascii=False, separators=(",", ":"))
        file.parent.mkdir(parents=True, exist_ok=True); file.write_text(testo, "utf-8")
        # la copia numerata porta solo le gare: il calendario sta in ponte.json
        copie = file.parent / "v"; copie.mkdir(exist_ok=True)
        (copie / f"{fetta}.json").write_text(json.dumps({k: v for k, v in dati.items() if k != "eventi"}, ensure_ascii=False, separators=(",", ":")), "utf-8")
        for vecchia in sorted(copie.glob("*.json"))[:-COPIE]: vecchia.unlink()
        if arg.dopo and subprocess.run(["bash", arg.dopo]).returncode: print("pubblicazione non riuscita: riprovo al prossimo giro"); return 0
        return fetta

    vivi = {k: fonti[k][0].attive(c) for k, c in cal.items()}; vivi = {k: v for k, v in vivi.items() if v}
    print("Da seguire adesso:", ", ".join(vivi) or "niente")
    with ThreadPoolExecutor(8) as ex:
        while True:
            ora = time.time(); chiudi = arg.una or ora - inizio > DURATA
            for k, v in vivi.items():
                if k == "Lotta" or k in in_volo or ora < prossima[k]: continue
                in_volo[k] = ex.submit(lettura, k, v); prossima[k] = ora + fonti[k][1]
            if "Lotta" in vivi and ora >= prossima["Lotta"]:            # il browser di Playwright vuole restare in questo filo
                prossima["Lotta"] = ora + fonti["Lotta"][1]; nuove += lettura("Lotta", vivi["Lotta"])
            if chiudi:
                for f in in_volo.values(): f.exception()
            for k in [k for k, f in in_volo.items() if f.done()]: nuove += in_volo.pop(k).result()
            gare = unisci(dati, nuove, adesso().date().isoformat()); cambiato = gare != dati.get("gare"); nuove = []; dati["gare"] = gare
            sporco = sporco or cambiato or bool(vivi) and time.time() // PASSO - uscito >= 4      # un segno di vita ogni 2 minuti
            if sporco and (chiudi or not vivi or int(time.time() // PASSO) > uscito):
                fatto = pubblica(); sporco = not fatto; uscito = fatto or uscito
            nuovi_vivi = {k: v for k, c in cal.items() if (v := fonti[k][0].attive(c))}
            if vivi and not nuovi_vivi and not in_volo: vivi = {}; pubblica()
            attesa = not nuovi_vivi and any(presto(e) for c in cal.values() for e in c)
            if chiudi:
                if not arg.una and (nuovi_vivi or attesa): continua.touch()      # il workflow si rilancia: niente buchi tra un turno e l'altro
                break
            if not nuovi_vivi and not attesa: break
            vivi = nuovi_vivi; sys.stdout.flush(); time.sleep(2 if vivi else 60)
    if lotta.browser: lotta.browser.close(); lotta.pw.stop()


if __name__ == "__main__": main()
