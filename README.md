# LA28 Livescore

App a sé stante: gare in diretta, calendario e risultati delle 50 discipline di LA28 (tennis escluso).
Usa solo fonti pubbliche in rete: ogni torneo e ogni evento porta il link alla sua fonte. Nessuna password.

| File | A cosa serve |
|---|---|
| `index.html`, `fonti.js` | l'app e le fonti lette in diretta dal browser |
| `ponte.py`, `altre.py`, `pubblica.sh` | durante le gare leggono i siti ufficiali chiusi al browser: scherma, taekwondo, lotta, sport acquatici, hockey, pallamano, softball, ginnastica, lacrosse (ramo `live`) |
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
- GitHub può saltare i lanci programmati anche per ore. Per questo il ponte, se una gara comincia entro 9 ore, resta acceso ad aspettarla; dopo 5 ore e mezza si rilancia da solo.

## Solo nazionali
Negli sport di squadra non ci sono competizioni di club: calcio con l'elenco `CALCIO`, cricket solo partite internazionali, pallavolo senza campionati e coppe di club (`nazionali` in `fonti.js`), baseball solo World Baseball Classic e tornei WBSC per nazionali.

## Senza punteggi
Ogni 12 ore il ponte riprova la fonte (`SONDE` in `altre.py`) e scrive l'esito nella pagina «Sport e fonti»:
- atletica: World Athletics chiede una verifica anti-bot; se smette, i risultati si attivano da soli;
- canoa slalom e velocità: il server ICF non risponde a GitHub; per lo slalom il lettore c'è già e viene riprovato due volte al giorno;
- boxe (xboxing.world): il lettore è pronto, ma il servizio rifiuta le richieste che non vengono dal suo sito (403). Si riprova ogni 12 ore; se apre, gli incontri si attivano da soli.
- 3x3 (FIBA vieta la lettura automatica): se la fonte si apre va scritto il lettore.

## Calendari
- `calendari.py` legge ogni giorno i calendari delle federazioni e scrive `federazioni.json`. Se una fonte non risponde restano gli eventi del giorno prima.
- `maggiori.json` contiene gli eventi inseriti a mano, ciascuno con la sua fonte: atletica, surf, canoa, flag football, sollevamento pesi, taekwondo, boxe. Non si aggiornano da soli.
Flag football e skateboard non hanno una fonte ufficiale leggibile da riprovare.
