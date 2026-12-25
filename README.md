# LA28 Livescore

App a sé stante: gare in diretta, calendario e risultati delle 50 discipline di LA28 (tennis escluso).
Usa solo fonti pubbliche in rete: ogni torneo e ogni evento porta il link alla sua fonte. Nessuna password.

| File | A cosa serve |
|---|---|
| `index.html`, `fonti.js` | l'app e le fonti lette in diretta dal browser |
| `ponte.py`, `altre.py`, `pubblica.sh` | durante le gare leggono i siti ufficiali chiusi al browser: scherma, taekwondo, lotta, sport acquatici, hockey, pallamano, softball, ginnastica (ramo `live`) |
| `raccogli.py`, `lettori/` → `risultati.json` | ultimi tornei di ogni sport, dai siti ufficiali, due volte al giorno |
| `calendario.json` | qualificazioni LA28 (Totallympics; date corrette dalla fonte ufficiale dove indicato) |
| `icone/`, `app.webmanifest` | icona e dati per salvarla nel Dock o sul telefono |
| `maggiori.json` | altri grandi eventi, con fonte: si modifica a mano |

I lettori in `lettori/` girano sempre in modalità prova: leggono i siti e non scrivono da nessuna parte.

## Mettere online
1. Settings → Pages → Deploy from a branch → `main`, cartella `/ (root)`.
2. Settings → Actions → General → Workflow permissions → **Read and write**.
3. Actions → «Risultati dai siti ufficiali» → Run workflow, poi «Ponte live» → Run workflow.

## Ritardi
- Fonti lette dal browser: ogni 10-45 secondi se la gara è in corso (`ritmo` in `fonti.js`).
- Fonti del ponte: ogni sito si rilegge ogni 30-60 secondi (`FONTI` in `altre.py`) e si pubblica ogni 30 secondi, con un nome di file sempre nuovo per non aspettare i 5 minuti di copia ferma di GitHub.
- Il ponte parte alle :11 e alle :41: l'inizio di una gara può comparire in ritardo.

## Senza punteggi
Atletica (il sito World Athletics oppone una verifica anti-bot ai server), boxe (sito live ufficiale xboxing.world, non verificato), 3x3 (l'API FIBA vieta la lettura automatica), canoa slalom (il server ICF non risponde a GitHub), canoa velocità, flag football, skateboard: solo calendario e sito ufficiale.
