/* fonti.js · le fonti in diretta dell'app LA28 Livescore
   Ogni fonte ha giorno(d) -> elenco di gare del giorno d (Date a mezzanotte locale).
   Alcune hanno anche anno(a) -> elenco di tornei per il calendario.
   Gara: {id, sport, comp, turno, t (millisecondi, o null), stato: live|pre|post, dett, a, b, righe, url, carica}
   a/b (incontri) = {n nome, noc, s punteggio, w vincitore}; righe (classifiche) = [[posto, nome, noc, valore]]
   carica = funzione che scarica le righe solo quando si apre la gara. */
const FONTI = (() => {
  const J = async (u, ms = 25000) => { const r = await fetch(u, {signal: AbortSignal.timeout(ms)}); if (!r.ok) throw Error('HTTP ' + r.status); return r.json(); };
  const iso = d => d.getFullYear() + '-' + String(d.getMonth() + 1).padStart(2, '0') + '-' + String(d.getDate()).padStart(2, '0');
  const piu = (d, n) => { const x = new Date(d); x.setDate(x.getDate() + n); return x; };
  const delGiorno = (t, d) => t >= +d && t < +piu(d, 1);
  const giovani = /\bU-?(1[3-9]|2[0-3])\b|under[- ]?(1\d|2[0-3])|junior|cadet|youth|masters? regatta|\bpara\b|para[- ]|virtual|indoor champ/i;

  /* ---------- ESPN: calcio, basket, baseball, lacrosse, golf, cricket ---------- */
  const E = 'https://site.api.espn.com/apis/site/v2/sports/';
  // competizioni di calcio seguite: numero ESPN -> nome
  const CALCIO = {606:'FIFA World Cup',795:"FIFA Women's World Cup",5501:'FIFA Club World Cup',3924:'Giochi Olimpici (uomini)',3925:'Giochi Olimpici (donne)',3922:'Amichevoli nazionali',3923:'Amichevoli nazionali femminili',5694:'FIFA U20 World Cup',786:'Qualificazioni Mondiali UEFA',21211:"Women's World Cup Playoff",775:'UEFA Champions League',776:'UEFA Europa League',20296:'UEFA Conference League',19483:"UEFA Women's Champions League",2395:'UEFA Nations League',781:'UEFA EURO',3947:'Qualificazioni EURO',17915:"UEFA Women's EURO",23088:"UEFA Women's Nations League",5693:'UEFA Euro U21',20114:'Qualificazioni Euro U21',3908:'Africa Cup of Nations',8315:"Qualificazioni Coppa d'Africa",23523:"Women's Africa Cup of Nations",780:'Copa América',20703:'Copa América Femenina',783:'Copa Libertadores',5454:'Copa Sudamericana',4004:'Concacaf Gold Cup',19267:'Concacaf Nations League',22060:'Concacaf W Gold Cup',18969:'Concacaf W Championship',5699:'Concacaf Champions Cup',20219:'AFC Asian Cup',3902:'AFC Champions League Elite',23537:"AFC Women's Asian Cup",730:'Serie A',3956:'Coppa Italia',8103:'Supercoppa italiana',700:'Premier League',740:'LaLiga',720:'Bundesliga',710:'Ligue 1',8097:"Women's Super League",20956:'Liga F',20955:'Première Ligue femminile',8301:'NWSL',770:'MLS',725:'Eredivisie',715:'Primeira Liga',630:'Brasileirão',745:'Liga Profesional Argentina',5462:'UEFA Super Cup',2391:'CAF Champions League'};
  // competizioni che qualificano ai Giochi (o sono i Giochi)
  const CALCIO_Q = new Set(['5693', '23088', '3924', '3925']);
  const statoE = s => ({in: 'live', post: 'post'})[s?.type?.state] || 'pre';
  const linkE = e => (e.links || []).find(l => /^https/.test(l.href))?.href || '';
  function partitaE(e, sport, comp, q) {
    const c = e.competitions?.[0]; if (!c) return null;
    const p = c.competitors || [], A = p.find(x => x.homeAway === 'home') || p[0], B = p.find(x => x !== A); if (!A || !B) return null;
    const st = c.status || e.status, stato = statoE(st), n = st?.type?.name || '';
    const nome = x => x.team?.displayName || x.athlete?.displayName || '?';
    const lato = x => ({n: nome(x), noc: '', s: stato === 'pre' ? '' : String(x.score ?? ''), w: !!x.winner, l: stato === 'pre' ? [] : (x.linescores || []).map(v => v.displayValue ?? v.value)});
    const morto = /CANCEL|POSTPON|ABANDON/.test(n);
    return {id: 'e' + e.id, sport, comp, q, turno: c.notes?.[0]?.headline || '', t: Date.parse(e.date), stato, dett: morto ? (/POSTP/.test(n) ? 'Rinviata' : 'Annullata') : stato === 'live' ? (st.type.shortDetail || st.displayClock) : '',
      morto, a: lato(A), b: lato(B), url: linkE(e), sede: [c.venue?.fullName, c.venue?.address?.city].filter(Boolean).join(', ')};
  }
  // ESPN ragiona sui giorni di New York: il giorno italiano ne tocca due
  const chiusi = {};      // un giorno di New York gia' passato e con tutte le gare finite non si riscarica
  async function giornoE(percorso, x) {
    const k = percorso + iso(x); if (chiusi[k]) return chiusi[k];
    const j = await J(E + percorso + '/scoreboard?limit=900&dates=' + iso(x).replaceAll('-', ''));
    if (+x < +piu(new Date(), -1.4) && (j.events || []).every(e => (e.competitions?.[0]?.status || e.status)?.type?.state === 'post')) chiusi[k] = j;
    return j;
  }
  async function espn(percorso, d) {
    const due = await Promise.all([piu(d, -1), d].map(x => giornoE(percorso, x)));
    return [...new Map(due.flatMap(j => (j.events || []).map(e => [e.id, e]))).values()].filter(e => delGiorno(Date.parse(e.date), d));
  }
  const semplice = (percorso, sport, comp, q) => async d => (await espn(percorso, d)).map(e => partitaE(e, sport, comp, q)).filter(Boolean);

  async function calcio(d) {
    return (await espn('soccer/all', d)).map(e => { const l = (e.uid.match(/l:(\d+)/) || [])[1]; return CALCIO[l] && partitaE(e, 'Football', CALCIO[l], CALCIO_Q.has(l)); }).filter(Boolean);
  }
  async function golf(d) {
    const giri = [['pga', 'PGA Tour'], ['lpga', 'LPGA Tour'], ['eur', 'DP World Tour']];
    const r = await Promise.allSettled(giri.map(([k]) => J(E + 'golf/' + k + '/scoreboard?dates=' + iso(d).replaceAll('-', ''))));
    if (r.every(x => x.status === 'rejected')) throw r[0].reason;
    return r.flatMap((x, i) => (x.value?.events || []).filter(e => Date.parse(e.date) < +piu(d, 1) && Date.parse(e.endDate || e.date) >= +d).map(e => {
      const c = e.competitions?.[0] || {}, g = [...(c.competitors || [])].sort((a, b) => a.order - b.order);
      return {id: 'g' + e.id, sport: 'Golf', comp: giri[i][1], nome: e.name, turno: '', t: Date.parse(e.date), stato: statoE(c.status || e.status), dett: (c.status || e.status)?.type?.shortDetail || (c.status || e.status)?.type?.description || '', piuGiorni: true,
        righe: g.slice(0, 10).map(p => [p.order, p.athlete?.displayName || p.team?.displayName || '', p.athlete?.flag?.alt || '', String(p.score?.displayValue ?? p.score ?? '')]), url: linkE(e)};
    }));
  }
  const CRICKET_SI = /ICC|World Cup|T20I|Asia Cup|Champions Trophy|Big Bash|Indian Premier|Premier League|International League T20|SA20|Hundred|Olympic|tour of/i;
  async function cricket(d) {
    const due = await Promise.all([piu(d, -1), d].map(x => J('https://site.web.api.espn.com/apis/v2/scoreboard/header?sport=cricket&dates=' + iso(x).replaceAll('-', ''))));
    const visti = new Map();
    for (const l of due.flatMap(j => (j.sports || []).flatMap(s => s.leagues || []))) {
      if (!CRICKET_SI.test(l.name) || /under-?19|division|street|bcb/i.test(l.name)) continue;
      for (const e of l.events || []) {
        const da = Date.parse(e.date), a = Date.parse(e.endDate || e.date), test = /test|first/i.test(e.class?.generalClassCard || e.eventType || '');
        if (test ? !(da < +piu(d, 1) && a >= +d) : !delGiorno(da, d)) continue;
        const [A, B] = e.competitors || []; if (!A || !B) continue;
        const stato = ({in: 'live', post: 'post'})[e.fullStatus?.type?.state || e.status] || 'pre';
        const lato = x => ({n: x.displayName, noc: '', s: stato === 'pre' ? '' : String(x.score || '').replace(/\s*\(.*/, ''), w: x.winner === true || x.winner === 'true', l: []});
        visti.set(e.id, {id: 'c' + e.id, sport: 'Cricket', comp: l.name, turno: [e.title, e.class?.generalClassCard].filter(Boolean).join(' · '), t: da, stato, dett: stato === 'live' ? (e.fullStatus?.type?.shortDetail || 'In corso') : '', a: lato(A), b: lato(B), url: e.link || '', sede: e.location || '', lungo: true});
      }
    }
    return [...visti.values()];
  }

  /* ---------- World Rugby: rugby a 7 ---------- */
  async function rugby7(d) {
    const j = await J(`https://api.wr-rims-prod.pulselive.com/rugby/v3/match?startDate=${iso(piu(d, -1))}&endDate=${iso(piu(d, 1))}&sort=asc&pageSize=100&sport=mrs,wrs`);
    return (j.content || []).filter(m => delGiorno(m.time?.millis, d)).map(m => {
      const stato = /^C/.test(m.status) ? 'post' : /^(U|P)/.test(m.status) && !/^(PO|PP)/.test(m.status) ? 'pre' : 'live', s = m.scores || [];
      const lato = i => ({n: (m.teams?.[i]?.name || '?').replace(/ 7s$/, ''), noc: m.teams?.[i]?.abbreviation || '', s: stato === 'pre' ? '' : String(s[i] ?? ''), w: stato === 'post' && s[i] > s[1 - i], l: []});
      return {id: 'r' + m.matchId, sport: 'Rugby Sevens', comp: m.competition || m.events?.[0]?.label || '', turno: (m.eventPhase || '').replace('Pool Pool', 'Pool'), t: m.time.millis, stato, dett: stato === 'live' ? (m.clock?.label || 'In corso') : '', a: lato(0), b: lato(1), url: 'https://www.world.rugby/sevens', sede: [m.venue?.name, m.venue?.city].filter(Boolean).join(', ')};
    });
  }

  /* ---------- FIVB (VIS): pallavolo e beach volley ---------- */
  async function vis(richieste) {
    const r = await fetch('https://www.fivb.org/vis2009/XmlRequest.asmx?Request=' + encodeURIComponent('<Requests>' + richieste + '</Requests>'), {signal: AbortSignal.timeout(30000)});
    if (!r.ok) throw Error('HTTP ' + r.status);
    return new DOMParser().parseFromString(await r.text(), 'text/xml');
  }
  const nodi = (x, n) => [...x.getElementsByTagName(n)].map(e => k => e.getAttribute(k) || '');
  const periodo = (a, b) => `<Filter FirstDate="${a}" LastDate="${b}"/>`;
  const VOLLEY_SI = /Lega Pallavolo|FIVB|Nations League|World|Olympic|European Champ|EuroVolley|Asian|African|NORCECA|South American|Pan.?Am|Games|Coppa Italia|SuperLega|Champions League|CEV/i;
  const setV = [1, 2, 3, 4, 5];
  function incontroV(g, d, beach, torneo) {
    const t = Date.parse(g(beach ? 'BeginDateTimeUtc' : 'DateTimeUtc')) || Date.parse(g(beach ? 'LocalDate' : 'DateLocal') + 'T' + (g(beach ? 'LocalTime' : 'TimeLocal') || '12:00:00'));
    if (!delGiorno(t, d)) return null;
    const A = +g('MatchPointsA') || 0, B = +g('MatchPointsB') || 0, sets = setV.map(i => [g('PointsTeamASet' + i), g('PointsTeamBSet' + i)]).filter(s => s[0] || s[1]);
    const fine = beach ? ['12', '13', '14', '15'].includes(g('Status')) || Math.max(A, B) >= 2 : Math.max(A, B) >= 3;
    const stato = fine ? 'post' : t < Date.now() && t > Date.now() - 4 * 36e5 && (sets.length || A + B) ? 'live' : t < Date.now() - 4 * 36e5 ? 'post' : 'pre';
    const lato = (n, c, s, o, i) => ({n: n || 'Da definire', noc: c, s: stato === 'pre' ? '' : String(s), w: fine && s > o, l: sets.map(x => x[i])});
    return {id: (beach ? 'b' : 'v') + g('No'), sport: beach ? 'Beach Volleyball' : 'Volleyball', comp: torneo, turno: g('RoundName'), t, stato, dett: stato === 'live' ? `${sets.length}° set` : '',
      a: beach ? lato(g('TeamAName'), g('TeamAFederationCode'), A, B, 0) : lato(g('TeamNameA'), g('TeamCodeA'), A, B, 0), b: beach ? lato(g('TeamBName'), g('TeamBFederationCode'), B, A, 1) : lato(g('TeamNameB'), g('TeamCodeB'), B, A, 1), sede: g('City'), url: 'https://www.volleyballworld.com'};
  }
  const campiSet = setV.map(i => `PointsTeamASet${i} PointsTeamBSet${i}`).join(' ');
  async function volley(d) {
    const f = periodo(iso(piu(d, -1)), iso(piu(d, 1)));
    const x = await vis(`<Request Type="GetVolleyMatchList" Fields="No NoTournament DateLocal TimeLocal DateTimeUtc TeamNameA TeamNameB TeamCodeA TeamCodeB MatchPointsA MatchPointsB Status City ${campiSet}">${f}</Request><Request Type="GetVolleyTournamentList" Fields="No Name Gender">${periodo(iso(piu(d, -240)), iso(piu(d, 60)))}</Request>`);
    const T = new Map(nodi(x, 'VolleyballTournament').map(g => [g('No'), g('Name')]));
    return nodi(x, 'VolleyballMatch').map(g => { const n = T.get(g('NoTournament')) || ''; return VOLLEY_SI.test(n) && !giovani.test(n) ? incontroV(g, d, false, n) : null; }).filter(Boolean);
  }
  async function beach(d) {
    const f = periodo(iso(piu(d, -1)), iso(piu(d, 1)));
    const s3 = [1, 2, 3].map(i => `PointsTeamASet${i} PointsTeamBSet${i}`).join(' ');
    const x = await vis(`<Request Type="GetBeachMatchList" Fields="No NoTournament LocalDate LocalTime BeginDateTimeUtc TeamAName TeamBName TeamAFederationCode TeamBFederationCode MatchPointsA MatchPointsB Status TournamentName RoundName ${s3}">${f}</Request><Request Type="GetBeachTournamentList" Fields="No Name Type Gender">${periodo(iso(piu(d, -14)), iso(piu(d, 14)))}</Request>`);
    const T = new Map(nodi(x, 'BeachTournament').map(g => [g('No'), g]));
    return nodi(x, 'BeachMatch').map(g => { const t = T.get(g('NoTournament')); if (t && !BEACH_TIPI.has(t('Type'))) return null;
      return giovani.test(g('TournamentName')) ? null : incontroV(g, d, true, g('TournamentName') + (t ? (t('Gender') === '1' ? ' · Women' : ' · Men') : '')); }).filter(Boolean);
  }
  const BEACH_TIPI = new Set(['5', '4', '54', '33', '3', '51', '52']);   // Giochi, Mondiali, Finals, World Series, Elite, Challenge

  /* ---------- IJF: judo ---------- */
  const ijf = p => J('https://data.ijf.org/api/get_json?' + Object.entries(p).map(([k, v]) => `params[${k}]=${encodeURIComponent(v)}`).join('&'));
  const memo = {};
  const una = (k, f) => memo[k] ||= f().catch(e => { delete memo[k]; throw e; });
  const tg = s => (s || '').replaceAll('/', '-').slice(0, 10);
  const gareJudo = a => una('ijf' + a, async () => (await ijf({action: 'competition.get_list', year: a})).filter(c => (c.ages || []).includes('sen') && !/kata|camp|\bITC\b|ne-waza|veteran|junior|cadet|european cup/i.test(c.name)));
  async function judo(d) {
    const g = iso(d), attive = (await gareJudo(d.getFullYear())).filter(c => tg(c.date_from) <= g && tg(c.date_to) >= g);
    const r = await Promise.all(attive.map(c => ijf({action: 'contest.find', id_competition: c.id_competition, order_by: 'cnum', limit: 5000}).then(j => (j.contests || []).map(m => ({c, m})))));
    return r.flat().filter(({c, m}) => delGiorno(+m.date_start_ts || Date.parse(tg(c.date_from) + 'T12:00'), d) && m.id_person_white && m.id_person_blue && m.id_person_white !== '0' && m.id_person_blue !== '0').map(({c, m}) => {
      const t = +m.date_start_ts || +d + 432e5, fine = m.is_finished === '1', via = +m.first_hajime_at_ts > 0;
      const stato = fine ? 'post' : via && Date.now() - m.first_hajime_at_ts * 1000 < 18e5 ? 'live' : g < iso(new Date()) ? 'post' : 'pre';
      const lato = (k, z) => ({n: m['person_' + k], noc: m['country_short_' + k], s: stato === 'pre' ? '' : [m['ippon_' + z] | 0, m['waza_' + z] | 0, m['yuko_' + z] | 0].join('-'), w: fine && m.id_winner === m['id_person_' + k], l: []});
      return {id: 'j' + m.id_fight, sport: 'Judo', comp: c.name, turno: `${m.weight} kg · ${m.round_name}`, t, stato, dett: stato === 'live' ? 'Tatami ' + m.mat : '', nota: 'ippon-waza-yuko', finale: /^(final|bronze)/i.test(m.round_name), molti: true, a: lato('white', 'w'), b: lato('blue', 'b'), sede: c.city, url: `https://www.ijf.org/competition/${c.id_competition}/contests`};
    });
  }

  /* ---------- World Archery: tiro con l'arco ---------- */
  const WA = 'https://api.worldarchery.org/v4/';
  const lista = x => Array.isArray(x) ? x : x.items || [];
  const gareArco = (da, a) => una('wa' + da, async () => lista(await J(`${WA}COMPETITIONS/?RBP=300&StartDate=${da}&EndDate=${a}`)).filter(c => c.ComLevel <= 6 && c.ComDis === 1 && !giovani.test(c.Name) && !c.IsCancelled));
  const FASI = {0: 'Finale', 1: 'Finale 3° posto', 2: 'Semifinale', 4: 'Quarti', 8: 'Ottavi', 16: '1/16', 32: '1/32', 24: '1/24', 48: '1/48'};
  async function arco(d) {
    const g = iso(d), attive = (await gareArco(iso(piu(d, -20)), iso(piu(d, 20)))).filter(c => c.DFrom <= g && c.DTo >= g);
    const cat = [['INDIVIDUALMATCHES', ['RM', 'RW']], ['TEAMMATCHES', ['RM', 'RW', 'RX', 'CX']]];
    const r = await Promise.all(attive.flatMap(c => cat.flatMap(([p, k]) => k.map(async s => {
      const j = await J(`${WA}${p}/?CompId=${c.ID}&CatCode=${s}&RBP=All`).catch(() => []);
      return lista(j).flatMap(x => x.Matches || []).map(m => ({c, s, p, m}));
    }))));
    return r.flat().filter(({m}) => delGiorno(m.TimeStamp * 1000, d) && !m.Competitor1?.Bye && !m.Competitor2?.Bye).map(({c, s, p, m}) => {
      const fine = m.Competitor1?.WinLose || m.Competitor2?.WinLose, stato = m.IsLive ? 'live' : fine ? 'post' : 'pre';
      const lato = x => ({n: x?.Athlete ? `${x.Athlete.FName.toUpperCase()} ${x.Athlete.GName}` : x?.TeamName || x?.Name || x?.NOC || 'Da definire', noc: x?.Athlete?.NOC || x?.NOC || '', s: stato === 'pre' ? '' : String(x?.Score ?? ''), w: !!x?.WinLose, l: (x?.SP || '').split('|').filter(Boolean)});
      return {id: `a${c.ID}${p[0]}${s}${m.Phase}-${m.Competitor1?.MatchNo}`, sport: 'Archery', comp: c.Name, turno: `${{RM: 'Recurve Men', RW: 'Recurve Women', RX: 'Recurve Mixed', CX: 'Compound Mixed'}[s]}${p[0] === 'T' && s !== 'RX' && s !== 'CX' ? ' Team' : ''} · ${FASI[m.Phase] || 'Turno'}`, t: m.TimeStamp * 1000, senzaOra: true, stato, dett: stato === 'live' ? 'In corso' : '', finale: m.Phase <= 1, molti: true, a: lato(m.Competitor1), b: lato(m.Competitor2), sede: c.Place, url: 'https://www.worldarchery.sport'};
    });
  }

  /* ---------- World Rowing: canottaggio e coastal ---------- */
  const WR = 'https://world-rowing-api.soticcloud.net/stats/api/';
  const BARCHE = /^([MW](1x|2x|2-|4x|4-|8\+)|C[MW]1x|CMix2x)$/;
  const gareRemo = a => una('wr' + a, async () => (await J(`${WR}competition?filter[Year]=${a}`)).data.filter(c => /world rowing (champ|cup|coastal|beach)|european rowing (champ|coastal|beach)|(asian|african|americas|pan am|oceania).*(champ|beach)|qualif|olympic|games|beach sprint/i.test(c.DisplayName) && !giovani.test(c.DisplayName) && !/master|endurance|u19|u23|para /i.test(c.DisplayName)));
  async function remo(d) {
    const g = iso(d), attive = (await gareRemo(d.getFullYear())).filter(c => c.StartDate.slice(0, 10) <= g && c.EndDate.slice(0, 10) >= g);
    const r = await Promise.all(attive.map(c => J(`${WR}race?filter[event.competitionId]=${c.id}&sort[Date]=asc&include=racePhase,raceStatus,event.boatClass,raceBoats.country&perPage=500`).then(j => (j.data || []).map(x => ({c, x})))));
    return r.flat().filter(({x}) => BARCHE.test(x.event?.boatClass?.DisplayName || '') && delGiorno(Date.parse(x.DateString || x.Date), d)).map(({c, x}) => {
      const b = [...(x.raceBoats || [])].sort((p, q) => (p.Rank || 99) - (q.Rank || 99)), s = x.raceStatus?.DisplayName || '', stato = /official/i.test(s) || b.some(v => v.Rank) ? 'post' : /progress|live|start/i.test(s) ? 'live' : 'pre';
      const sigla = x.event.boatClass.DisplayName;
      return {id: 'w' + x.id, sport: /^C/.test(sigla) ? 'Coastal Rowing' : 'Rowing', comp: c.DisplayName, nome: x.DisplayName, turno: '', t: Date.parse(x.DateString || x.Date), stato, dett: stato === 'live' ? 'In acqua' : '', finale: /final/i.test(x.DisplayName), molti: true,
        righe: b.map(v => [v.Rank || '', v.DisplayName, v.country?.CountryCode || '', (v.ResultTime || '').replace(/^00:/, '').replace(/^0/, '')]), url: 'https://worldrowing.com/events/'};
    });
  }

  /* ---------- UCI: strada, pista, MTB, BMX ---------- */
  const UCI = 'https://uci-competition.tech.uci.ch/api/competitions';
  const UCI_SPORT = {ROA: 'Road Cycling', CTR: 'Track Cycling', MTB: 'Mountain Bike', BMX: 'BMX Racing', BFR: 'BMX Freestyle'};
  const UCI_CLASSI = {JO: 'Giochi Olimpici', CM: 'Campionati del Mondo', CDM: 'Coppa del Mondo', CC: 'Campionati continentali', '1.UWT': 'WorldTour', '2.UWT': 'WorldTour', '1.WWT': "Women's WorldTour", '2.WWT': "Women's WorldTour", JR: 'Giochi multisport'};
  const PROVE = {ROA: ['IRR', 'ITT'], CTR: null, MTB: ['XCO'], BMX: null, BFR: null};
  async function gareUci(da, a) {
    const r = await Promise.all(Object.keys(UCI_CLASSI).map(async k => {
      let tutte = [], salto = 0, j;
      do { j = await J(`${UCI}?dateFrom=${da}&dateTo=${a}&classCode=${k}&sortBy=startDate&sortOrder=asc&limit=50&offset=${salto}`); tutte.push(...(j.items || [])); salto += 50; } while (salto < (j.count || 0) && salto < 200);
      return tutte.filter(c => c.classCode === k);
    }));
    return r.flat().filter(c => UCI_SPORT[c.disciplineCode] && !giovani.test(c.name) && !/snow bike|XCE|XCM$|EDR$|eliminator/i.test(c.name) && (!(c.categoryCodes || []).length || c.categoryCodes.some(x => x === 'ME' || x === 'WE')) && (c.disciplineCode !== 'MTB' || /XCO/.test(c.name) || (c.raceTypes || []).some(t => t.code === 'XCO')));
  }
  async function ciclismo(d) {
    const g = iso(d), attive = (await una('uci' + g, () => gareUci(g, g))).filter(c => c.startDate <= g && c.endDate >= g);
    const r = await Promise.all(attive.map(async c => {
      const x = await una('uciD' + c.id, () => J(UCI + '/' + c.id)), oggi = iso(new Date());
      return (x.races || []).filter(p => /^(ME|WE)$/.test(p.categoryCode) && !/qualifying/i.test(p.name) && (c.disciplineCode !== 'ROA' || (p.startDate <= g && p.endDate >= g)) && (!PROVE[c.disciplineCode] || PROVE[c.disciplineCode].includes(p.raceTypeCode))).map(p => {
        const ev = (p.events || []).find(e => (e.date || '').slice(0, 10) === g && /^(ST|FNGE|GE)$/.test(e.classificationCode)) || (p.events || []).find(e => e.classificationCode === 'FNGE') || p.events?.[0];
        return {id: 'u' + p.id, sport: UCI_SPORT[c.disciplineCode], comp: c.name, nome: p.name, turno: UCI_CLASSI[c.classCode], t: null, stato: g < oggi ? 'post' : g === oggi ? 'oggi' : 'pre', giorni: c.endDate > c.startDate && c.disciplineCode !== 'ROA', dett: '', molti: c.disciplineCode === 'CTR', righe: [], sede: c.venue, url: `https://uci-competition.tech.uci.ch/competitions/${c.id}`,
          carica: ev && (async () => ((await J(`${UCI}/${c.id}/events/${ev.id}/results`)).results || []).filter(v => v.rank).slice(0, 10).map(v => [v.rank, [v.lastName, v.firstName].filter(Boolean).join(' ') || v.teamName || '', [v.nationalityCode, v.nationality].find(k => k && !k.includes('*')) || '', v.result || '']))};
      });
    }));
    return r.flat();
  }

  /* ---------- BWF: badminton ---------- */
  const BWF = 'https://extranet-lv.bwfbadminton.com/api/';
  const BWF_SI = /world tour|tour super|grade 1 . (individual|team) tournaments|continental|international (challenge|series)|olympic|games/i, BWF_NO = /junior|para|senior tournaments|\bU-?\d\d\b|youth|cancelled|qualification/i;
  const gareBwf = (da, a) => una('bwf' + da + a, async () => {
    let tutte = [], p = 1, j;
    do { j = await J(`${BWF}vue-tournaments-search?startDate=${da}&endDate=${a}&page=${p}&perPage=100&drawCount=1&activeTab=1&t=${Date.now()}`); const l = j.results?.data || []; tutte.push(...l); if (l.length < 100) break; } while (++p < 6);
    return tutte.filter(t => t.code && BWF_SI.test(t.category || '') && !BWF_NO.test(t.category + ' ' + t.name) && !/cancel/i.test(t.status?.code || ''));
  });
  async function badminton(d) {
    const g = iso(d), attivi = (await gareBwf(iso(piu(d, -16)), iso(piu(d, 16)))).filter(t => t.start_date.slice(0, 10) <= iso(piu(d, 1)) && t.end_date.slice(0, 10) >= iso(piu(d, -1)));
    // il giorno di gara e' quello del palazzetto: si leggono anche i giorni accanto e si tiene cio' che cade oggi da noi
    const r = await Promise.all(attivi.flatMap(t => [-1, 0, 1].map(n => iso(piu(d, n))).filter(x => x >= t.start_date.slice(0, 10) && x <= t.end_date.slice(0, 10)).map(x =>
      fetch(`${BWF}tournaments/day-matches?tournamentCode=${t.code}&date=${x}&order=2&court=0&t=${Date.now()}`, {signal: AbortSignal.timeout(25000)}).then(v => v.status === 404 ? [] : v.json()).then(l => (Array.isArray(l) ? l : []).map(m => ({t, m}))))));
    return r.flat().map(({t, m}) => {
      const quando = Date.parse((m.matchTimeUtc || m.matchTime || '').replace(' ', 'T') + 'Z'), sets = (m.score || []).filter(x => x.home || x.away);
      if (!delGiorno(quando, d)) return null;
      const stato = m.matchStatus === 'F' ? 'post' : m.matchStatus === 'N' && !sets.length ? 'pre' : 'live', chiusi = stato === 'live' ? sets.slice(0, -1) : sets;
      const squadra = m.isTeamMatch && m.team1?.teamName;
      const lato = (x, k, o, n) => ({n: squadra ? x.teamName : (x?.players || []).map(p => p.nameDisplay).join(' / ') || 'Da definire', noc: x?.countryCode || x?.players?.[0]?.countryCode || '', s: stato === 'pre' ? '' : String(chiusi.filter(v => v[k] > v[o]).length), w: m.winner === n && stato === 'post', l: sets.map(v => v[k])});
      return {id: 'bw' + m.id, sport: 'Badminton', comp: t.name, turno: [m.eventName, m.roundName].filter(Boolean).join(' · '), t: quando, stato, dett: stato === 'live' ? (sets.length ? `${sets.length}° game` : 'In campo') : '', nota: m.scoreStatusValue && m.scoreStatusValue !== 'Normal' ? m.scoreStatusValue : '', finale: /^(F|SF|Final|Semi)/i.test(m.roundName || ''), molti: true,
        a: lato(m.team1, 'home', 'away', 1), b: lato(m.team2, 'away', 'home', 2), sede: [m.courtName, m.locationName].filter(Boolean).join(', '), url: t.url || 'https://bwfbadminton.com'};
    }).filter(Boolean);
  }

  /* ---------- WTT: tennistavolo ---------- */
  const WTT = 'https://wtt-web-frontdoor-cthahjeqhbh6aqe3.a01.azurefd.net/';
  const WTT_NO = /youth|feeder|veteran|master|para|junior/i, WTT_TIPI = new Set([64, 65, 35, 34, 75]);   // Smash, Champions, Star Contender, Contender, Finals
  const gareWtt = () => una('wtt', async () => (await J(WTT + 'websitestaticapifiles/general/wtt_upcoming_only_events_list.json', 60000)).filter(e => (WTT_TIPI.has(e.tournamentCategoryId) || /world|olympic|games|continental|championships/i.test(e.eventName)) && !WTT_NO.test(e.eventName + ' ' + e.event_Tier_name)).map(e => ({id: e.eventId, n: e.eventName.trim(), da: e.startDateTime.slice(0, 10), a: e.endDateTime.slice(0, 10), noc: e.countryCode, sede: e.city || ''})));
  const TURNI_TT = {'FNL-': 'Finale', SFNL: 'Semifinale', QFNL: 'Quarti', '8FNL': 'Ottavi', 'R32-': '1/16', 'R64-': '1/32', R128: '1/64'};
  const schede = {};      // le schede degli incontri finiti non cambiano piu'
  async function tennistavolo(d) {
    const g = iso(d), attivi = (await gareWtt()).filter(e => e.da <= g && e.a >= g);
    const r = await Promise.all(attivi.map(async e => {
      const [prog, vivi] = await Promise.all([J(`${WTT}websitecacheddata/${e.id}/schedule/schedule.json?q=${Math.floor(Date.now() / 3e4)}`), g === iso(new Date()) ? J(`${WTT}websitestaticapifiles/running-events/${e.id}/${e.id}_livematchids.json?q=${Math.floor(Date.now() / 1e4)}`).catch(() => []) : []]);
      const inCorso = new Set((Array.isArray(vivi) ? vivi : []).map(v => (v.d || v.documentCode || '').padEnd(42, '-')));
      // il programma WTT ripete lo stesso incontro a ogni cambio di stato: si tiene lo stato piu' avanzato
      const passo = u => /official|finished/i.test(u.ScheduleStatus || '') ? 3 : /running|live|progress/i.test(u.ScheduleStatus || '') ? 2 : /start/i.test(u.ScheduleStatus || '') ? 1 : 0, uno = new Map();
      for (const u of (Array.isArray(prog) ? prog : [prog]).flatMap(x => x.Competition?.Unit || [])) if (!uno.has(u.Code) || passo(u) > passo(uno.get(u.Code))) uno.set(u.Code, u);
      const unita = [...uno.values()].filter(u => (u.StartDate || '').slice(0, 10) === g && (!u.EventCategory || u.EventCategory === 'SEN'));
      return Promise.all(unita.map(async u => {
        const doc = u.Code.padEnd(42, '-'), live = inCorso.has(doc), fine = !live && /official|finished|unofficial/i.test(u.ScheduleStatus || ''), [A, B] = u.StartList?.Start || [];
        if (!A?.Competitor && !B?.Competitor) return null;
        let c = schede[e.id + doc];
        if (!c && (live || fine)) { c = await J(`${WTT}matchdata/${e.id}/${doc}.json?q=${Math.floor(Date.now() / 5e3)}`).catch(() => null); if (c && fine) schede[e.id + doc] = c; }
        const tot = (c?.resultOverallScores || c?.overallScores || '').split('-'), stato = live ? 'live' : fine ? 'post' : 'pre';
        const lato = (x, i) => { const k = c?.competitiors?.[i], z = x?.Competitor; return {n: k?.competitiorName || z?.Description?.TeamName || 'Da definire', noc: k?.competitiorOrg || z?.Organization || '', s: stato === 'pre' ? '' : tot[i] || '', w: fine && +tot[i] > +tot[1 - i], l: (k?.scores || '').split(',').filter(Boolean)}; };
        return {id: 't' + e.id + u.Code, sport: 'Table Tennis', comp: e.n, turno: [u.SubEvent, TURNI_TT[u.Round] || u.Round].filter(Boolean).join(' · '), t: Date.parse(u.StartDate), oraSede: true, stato, dett: live ? (c?.currentGameNumber ? `${c.currentGameNumber}° game` : 'In corso') : '', finale: /FNL-$|SFNL/.test(u.Round || '') && u.Round !== '8FNL', molti: true, a: lato(A, 0), b: lato(B, 1), sede: [u.VenueDescription?.LocationName, u.VenueDescription?.VenueName].filter(Boolean).join(', '), url: `https://www.worldtabletennis.com/eventInfo?eventId=${e.id}`};
      }));
    }));
    return r.flat().filter(Boolean);
  }

  /* ---------- PSA: squash ---------- */
  const PSA = 'https://www.psasquashtour.com/wp-json/wp/v2/tournament?';
  const TURNI_SQ = {1: 'Finale', 2: 'Semifinale', 3: 'Quarti'};
  const giornoPsa = s => `${s.slice(0, 4)}-${s.slice(4, 6)}-${s.slice(6, 8)}`;
  const garePsa = () => una('psa', async () => (await J(PSA + 'per_page=100&tournament-level=1714,1715,1716,1717,1718&orderby=modified&_fields=slug,title,link,meta.start_date,meta.end_date,meta.location')).filter(t => t.meta?.start_date && t.meta.end_date)
    .map(t => ({slug: t.slug, n: new DOMParser().parseFromString(t.title.rendered, 'text/html').body.textContent, da: giornoPsa(t.meta.start_date), a: giornoPsa(t.meta.end_date), sede: (t.meta.location || '').split(',')[0], noc: (t.meta.location || '').split(',').pop().trim(), url: t.link})));
  async function squash(d) {
    const g = iso(d), attivi = (await garePsa()).filter(t => t.da <= g && t.a >= g);
    const r = await Promise.all(attivi.map(async t => {
      const j = (await J(`${PSA}slug=${encodeURIComponent(t.slug)}&_fields=meta.competitions`))[0];
      return JSON.parse(j?.meta?.competitions || '[]').flatMap(c => (c.draws || []).flatMap(b => (b.rounds || []).flatMap(q => (q.matches || []).filter(m => m.date === g && !m.bye && m.players?.length === 2).map(m => {
        const p = [...m.players].sort((x, y) => x.num - y.num), giochi = [...(m.games || [])].sort((x, y) => x.num - y.num), stato = m.winner ? 'post' : giochi.length ? 'live' : 'pre';
        const lato = x => ({n: x.name || 'Da definire', noc: (x.flag?.match(/\/([A-Z]{3})\.png/) || [])[1] || '', s: stato === 'pre' ? '' : String(x.games ?? 0), w: m.winner === x.num, l: giochi.map(v => v.players?.find(k => k.player_id === x.player_id)?.score ?? '')});
        return {id: 'sq' + m.match_id, sport: 'Squash', comp: t.n, turno: `${c.name} · ${TURNI_SQ[q.round_type_id] || (q.matches.length > 4 ? `Turno da ${q.matches.length * 2}` : `${q.num}° turno`)}`, t: Date.parse(`${m.date}T${m.time || '12:00'}`), oraSede: true, senzaOra: !m.time || m.time === '00:00', stato, dett: stato === 'live' ? `${giochi.length}° game` : '', finale: q.round_type_id <= 2, molti: true, a: lato(p[0]), b: lato(p[1]), sede: t.sede, url: t.url};
      }))));
    }));
    return r.flat();
  }

  /* ---------- Ponte: i siti ufficiali che non si lasciano leggere dal browser ----------
     ponte.py li legge da GitHub durante le gare e scrive nel ramo «live» di questo repo ponte.json e, ogni
     mezzo minuto, una copia con un nome nuovo: v/<numero del mezzo minuto>.json. GitHub tiene ferma per 5 minuti la
     copia di un file gia' scaricato, ma un nome mai chiesto arriva sempre fresco. */
  const PROPRIETARIO = location.hostname.endsWith('.github.io') ? location.hostname.split('.')[0] : '', REPO = location.pathname.split('/')[1];
  const RAMO = PROPRIETARIO ? `https://raw.githubusercontent.com/${PROPRIETARIO}/${REPO}/live/` : '';
  const FETTA = 30000, MARGINE = 9000;      // si chiede una copia solo quando e' di sicuro uscita
  let base = 0, stato = null, corso = null; const provate = new Set();
  async function aggiornaPonte() {
    if (!stato || Date.now() - base > 3e5) {
      try { const j = await J(RAMO + 'ponte.json'); base = Date.now(); stato = !stato || (j.fetta || 0) >= (stato.fetta || 0) ? j : {...stato, eventi: j.eventi}; }
      catch (e) { if (!stato) throw e; base = Date.now() - 24e4; }
    }
    if (stato.vivo) {
      const ultima = Math.floor((Date.now() - MARGINE) / FETTA) - 1;
      for (let n = ultima; n > Math.max(stato.fetta || 0, ultima - 10); n--) {
        if (provate.has(n)) continue; provate.add(n);
        try { const j = await J(`${RAMO}v/${n}.json`, 8000); stato = {...j, eventi: stato.eventi}; break; } catch {}
      }
    }
    return stato;
  }
  const leggiPonte = () => corso ||= aggiornaPonte().finally(() => { corso = null; });
  // se il ponte tace da 10 minuti una gara «in corso» non e' piu' credibile
  const ponte = async d => (await leggiPonte()).gare.map(e => ({...e, ...(e.stato === 'live' && Date.now() - Date.parse(stato.t) > 6e5 ? {stato: 'oggi', dett: ''} : {}), t: e.t ? Date.parse(e.t) : e.tl ? Date.parse(e.tl) : null, oraSede: !!e.tl, molti: true})).filter(e => e.t && !e.oraSede ? delGiorno(e.t, d) : e.g === iso(d));
  const statoPonte = () => stato && {t: Date.parse(stato.t), vivo: stato.vivo, errori: stato.errori || []};

  /* ---------- Tornei dell'anno, per il calendario ---------- */
  const ev = (sport, n, da, a, sede, noc, url) => ({sport, n, da, a, sede: sede || '', noc: noc || '', url: url || ''});
  const anni = {
    badminton: async a => (await gareBwf(a + '-01-01', a + '-12-31')).filter(t => !/international (challenge|series)/i.test(t.category)).map(t => ev('Badminton', t.name.trim(), t.start_date.slice(0, 10), t.end_date.slice(0, 10), (t.location || '').split(',')[0], '', t.url)),
    tennistavolo: async a => (await gareWtt()).filter(e => e.da.startsWith(a)).map(e => ev('Table Tennis', e.n, e.da, e.a, e.sede, e.noc, `https://www.worldtabletennis.com/eventInfo?eventId=${e.id}`)),
    squash: async a => (await garePsa()).filter(e => e.da.startsWith(a)).map(e => ev('Squash', e.n, e.da, e.a, e.sede, e.noc, e.url)),
    'siti ufficiali via ponte': async a => ((await leggiPonte()).eventi || []).filter(e => e.da.startsWith(a)).map(e => ev(e.sport, e.n, e.da, e.a, e.sede, e.noc, e.url)),
    judo: async a => (await gareJudo(a)).filter(c => /grand|world|masters|championships|games|olympic/i.test(c.name)).map(c => ev('Judo', c.name.replace(/\s+/g, ' '), tg(c.date_from), tg(c.date_to), c.city, c.country_short, `https://www.ijf.org/competition/${c.id_competition}`)),
    arco: async a => (await gareArco(a + '-01-01', a + '-12-31')).map(c => ev('Archery', c.Name, c.DFrom, c.DTo, c.Place, c.Country)),
    remo: async a => (await gareRemo(a)).map(c => ev(/coastal|beach/i.test(c.DisplayName) ? 'Coastal Rowing' : 'Rowing', c.DisplayName, c.StartDate.slice(0, 10), c.EndDate.slice(0, 10))),
    ciclismo: async a => (await gareUci(a + '-01-01', a + '-12-31')).map(c => ev(UCI_SPORT[c.disciplineCode], c.name, c.startDate, c.endDate, c.venue, c.countryCode, `https://uci-competition.tech.uci.ch/competitions/${c.id}`)),
    volley: async a => {
      const f = periodo(a + '-01-01', a + '-12-31');
      const x = await vis(`<Request Type="GetVolleyTournamentList" Fields="No Name StartDate EndDate">${f}</Request><Request Type="GetBeachTournamentList" Fields="No Name Type Gender StartDateMainDraw EndDateMainDraw CountryCode">${f}</Request>`);
      const v = nodi(x, 'VolleyballTournament').filter(g => VOLLEY_SI.test(g('Name')) && !giovani.test(g('Name'))).map(g => ev('Volleyball', g('Name'), g('StartDate'), g('EndDate')));
      const b = nodi(x, 'BeachTournament').filter(g => BEACH_TIPI.has(g('Type')) && !giovani.test(g('Name'))).map(g => ev('Beach Volleyball', g('Name').trim(), g('StartDateMainDraw'), g('EndDateMainDraw')));
      return [...new Map([...v, ...b].filter(e => e.da.startsWith(a)).map(e => [e.sport + e.n + e.da, e])).values()];
    },
  };

  // ogni quanti secondi si rilegge una fonte quando ha gare in corso
  const ritmo = {'Calcio (ESPN)': 20, 'Golf (ESPN)': 45, 'Cricket (ESPN)': 20, 'Pallavolo (FIVB)': 20, 'Beach volley (FIVB)': 25, 'Judo (IJF)': 25, "Tiro con l'arco (World Archery)": 30, 'Canottaggio (World Rowing)': 20, 'Ciclismo (UCI)': 120, 'Squash (PSA)': 30, 'Siti ufficiali via ponte': 10};

  return {iso, piu, J, anni, ritmo, statoPonte, giorno: {
    'Calcio (ESPN)': calcio,
    'Basket FIBA (ESPN)': semplice('basketball/fiba', 'Basketball', 'FIBA World Cup', true),
    'WNBA (ESPN)': semplice('basketball/wnba', 'Basketball', 'WNBA'),
    'World Baseball Classic (ESPN)': semplice('baseball/world-baseball-classic', 'Baseball', 'World Baseball Classic', true), 'MLB (ESPN)': semplice('baseball/mlb', 'Baseball', 'MLB'),
    'Lacrosse PLL (ESPN)': semplice('lacrosse/pll', 'Lacrosse', 'Premier Lacrosse League'), 'Lacrosse NLL (ESPN)': semplice('lacrosse/nll', 'Lacrosse', 'National Lacrosse League'),
    'Golf (ESPN)': golf, 'Cricket (ESPN)': cricket, 'Rugby a 7 (World Rugby)': rugby7, 'Pallavolo (FIVB)': volley, 'Beach volley (FIVB)': beach,
    'Judo (IJF)': judo, "Tiro con l'arco (World Archery)": arco, 'Canottaggio (World Rowing)': remo, 'Ciclismo (UCI)': ciclismo,
    'Badminton (BWF)': badminton, 'Tennistavolo (WTT)': tennistavolo, 'Squash (PSA)': squash, 'Siti ufficiali via ponte': ponte}};
})();
