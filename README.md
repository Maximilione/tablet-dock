# iPad Deck

Un "Stream Deck" per il MacBook, che gira su un vecchio **iPad mini 1 (iOS 9.3.6)**, con un'interfaccia ispirata a CarPlay.

Il Mac fa girare un piccolo server Python. L'iPad apre in Safari una pagina con dashboard, pulsanti, calendario, sessioni di Claude Code e un player musicale. Ogni pulsante esegue sul Mac un'azione definita in `config.json`. iPad e Mac comunicano via Wi-Fi e devono stare sulla stessa rete.

- **Mac**: solo Python 3 di sistema (libreria standard). Niente pip, brew o dipendenze esterne.
- **iPad**: Safari di iOS 9. Nessuna app da installare, nessun jailbreak.
- **Gestione**: una pagina web sul Mac, `http://localhost:8765/admin`, per modificare pulsanti e impostazioni senza toccare il JSON.

---

## Indice

1. [Installazione sul Mac](#1-installazione-sul-mac)
2. [Configurazione dell'iPad](#2-configurazione-dellipad)
3. [Cosa c'è sull'iPad](#3-cosa-cè-sullipad)
4. [Pagina di gestione sul Mac](#4-pagina-di-gestione-sul-mac)
5. [Permessi macOS](#5-permessi-macos)
6. [config.json](#6-configjson)
7. [Icone](#7-icone)
8. [Comandi utili](#8-comandi-utili)
9. [Problemi frequenti](#9-problemi-frequenti)
10. [Per chi sviluppa](#10-per-chi-sviluppa)

---

## 1. Installazione sul Mac

1. Metti la cartella `ipad-deck` nella tua home, per esempio `~/Programs/ipad-deck`.
   **Non** metterla in Scrivania, Documenti o Download: macOS blocca i servizi in background che leggono da quelle cartelle.
2. Apri il Terminale nella cartella ed esegui:
   ```sh
   chmod +x install.sh uninstall.sh restart.sh
   ./install.sh
   ```
   Lo script installa un servizio di avvio automatico (LaunchAgent `com.22hbg.ipaddeck`). Il server parte da solo a ogni accensione o login.
   Se manca `python3`, macOS propone di installare gli strumenti da riga di comando: accetta e rilancia `./install.sh`.
3. Lo script stampa due indirizzi, per esempio:
   ```
   http://192.168.1.20:8765/?t=AbCdEf123456
   http://MacBook-di-Massimiliano.local:8765/?t=AbCdEf123456
   ```
   Quello con `.local` resta valido anche se cambia l'IP del Mac.
   Il codice dopo `t=` è il **token**: senza, nessuno sulla rete può premere i tuoi pulsanti. Sta nel file `.token`. Per cambiarlo, cancella il file e riavvia.
4. Se macOS chiede di accettare connessioni in entrata per Python, rispondi **Consenti**.

Gli stessi indirizzi, con un QR code da inquadrare, sono anche nella pagina di gestione (`http://localhost:8765/admin`).

---

## 2. Configurazione dell'iPad

1. Apri Safari e digita l'indirizzo con `.local`. In alternativa, copia il link dalla pagina di gestione e mandalo all'iPad con AirDrop o in una Nota: la fotocamera di iOS 9 non legge i QR da sola.
2. Tocca **Condividi → Aggiungi a Home**. L'icona apre il deck a schermo intero, senza le barre di Safari.
3. **Impostazioni → Generali → Blocco automatico → Mai.**
4. Modalità chiosco senza jailbreak: **Impostazioni → Generali → Accessibilità → Accesso Guidato** e attivalo. Apri il deck, premi tre volte il tasto Home e tocca **Avvia**. Per uscire premi di nuovo tre volte Home e inserisci il codice.
5. Tienilo in carica e in **orizzontale**.

---

## 3. Cosa c'è sull'iPad

### Barra in alto
Mostra ora, prossimo evento (con il giorno se non è oggi), brano in riproduzione e, a destra, spazio libero su disco e batteria del Mac (verde quando è in carica).
Ogni sezione nasconde le informazioni che mostra già: in Home non compaiono brano ed evento, in Calendario non compare l'evento, in Musica non compare il brano.
Tocca l'evento per vedere gli eventi di oggi.

### Barra sotto (dock)
Icona con il nome sotto, una voce per sezione: **Home, Claude, Calendario** e le pagine di `config.json` (oggi **Lavoro** e **Musica**). La sezione attiva è evidenziata. Sull'icona di Claude compare un pallino rosso col numero delle sessioni che ti aspettano.

### Home
È la schermata iniziale: una dashboard con un widget per sezione. Tocca l'intestazione di un widget ("Apri ›") per andare alla sezione.
- **Claude**: occupa tutta la colonna sinistra. Mostra le sessioni con stato colorato. Toccando una sessione la porti in primo piano sul Mac.
- **Calendario**: i prossimi eventi di oggi.
- **Lavoro**: tutti i pulsanti, premibili da lì. Il widget scorre.
- **Musica**: striscia con copertina, titolo, artista e tasti, colorata con il colore della copertina.

Per togliere una pagina dalla Home, usa la casella **In Home** nella pagina di gestione.

### Claude
Una card per ogni sessione di Claude Code aperta sul Mac, con lo stato:

| Colore | Stato |
|---|---|
| blu (puntino pulsante) | al lavoro |
| arancio (campanella) | ti aspetta |
| verde (spunta) | finita |
| grigio | interrotta |
| rosso | errore |

Sotto lo stato ci sono progetto, branch e titolo. Tocca una card per portare quella sessione in primo piano sul Mac. Se le sessioni sono più di 6, la pagina scorre.
Le sessioni vengono lette solo in lettura (processi attivi e file in `~/.claude/projects`). Claude Code non viene modificato in nessun modo.

### Calendario
- **Griglia del mese**:
  - oggi è un cerchio rosso;
  - in ogni giorno compaiono fino a 2 eventi, nel colore reale del loro calendario;
  - frecce per cambiare mese e un pulsante "Oggi".
- **Anteprima**: tocca un giorno e a destra compaiono i suoi eventi, con orario, titolo, calendario e luogo.
- **Dettaglio**: tocca un evento per vedere data, orario, calendario, luogo e note complete. I link degli inviti Meet e Teams sono ripuliti.

I dati vengono dall'app Calendario del Mac, quindi includono anche gli account Google ed Exchange aggiunti lì. Serve il permesso Calendari (vedi [§5](#5-permessi-macos)).

### Lavoro (e ogni pagina di pulsanti)
Pulsanti uguali allo stile di CarPlay: riquadro scuro con l'icona in un quadratino colorato e il nome sotto. Il campo `color` di un pulsante colora il quadratino.
Le righe impostate in `grid.rows` sono quelle visibili. Se i pulsanti sono di più, la pagina scorre e la riga dopo spunta da sotto.
- Bordo verde sul pulsante: azione riuscita.
- Bordo rosso: errore, con un messaggio.

### Notifiche
Le ultime notifiche del Mac (app, tempo, titolo, testo) su schede in due colonne, più un widget in Home. Il pallino rosso nel dock conta le nuove notifiche e si azzera quando apri la tab. Arrivano anche quelle di Teams, Slack, Mail eccetera.
La sezione compare **solo se** il Mac riesce a leggerle, cioè se Python ha il permesso **Accesso completo al disco** (vedi [§5](#5-permessi-macos)). Si attiva con `"notifications_enabled": true` o dall'interruttore nella pagina di gestione.

**Mail.** Con `"mail_enabled": true` (o l'interruttore Mail nella pagina di gestione) la sezione mostra anche le mail **non lette** in Entrata dall'app Mail del Mac, di tutti gli account. Non serve l'Accesso completo al disco: basta il permesso Automazione per Mail, chiesto alla prima lettura. Mail deve essere configurata (si apre da sola se è chiusa); una mail letta altrove, per esempio in Spark, sparisce perché lo stato letto si sincronizza. Quando arriva qualcosa di nuovo l'iPad mostra un banner in alto per 6 secondi: toccalo per aprire Notifiche.

### Musica (player a schermo intero)
È una pagina con `"music_player": true`. Mostra copertina grande, titolo, artista e app, i tasti precedente, play/pausa e successivo, e sotto i pulsanti extra della pagina (oggi Volume −, Volume + e Audio muto).
Lo sfondo prende il colore della copertina. In pausa la traccia resta visibile, con la scritta "In pausa".
Funziona con l'app **Musica** e con **Spotify**: i comandi vanno all'app che sta suonando, altrimenti a quella aperta.
I pulsanti della pagina con icona `skip-back.svg`, `play-pause.svg` o `skip-forward.svg` non vengono ripetuti tra gli extra, perché ci sono già i tasti grandi.

---

## 4. Pagina di gestione sul Mac

Apri **`http://localhost:8765/admin`** su questo Mac. Funziona solo dal Mac: dall'iPad o da altri dispositivi risponde "Solo dal Mac".

- **Collegamento**: QR code e link dell'iPad, con un pulsante "Copia link".
- **Pulsanti e pagine**:
  - per ogni pagina puoi impostare nome, icona, casella **In Home** (mostra il widget in Home) e casella **Player** (la pagina diventa il player musicale);
  - le pagine si possono riordinare o eliminare;
  - per ogni pulsante puoi impostare etichetta, icona, colore, widget e azione, e provarlo con **Prova** prima di salvare.
- **Griglia e sezioni**:
  - colonne e righe della griglia;
  - interruttori per la tab Claude, il Calendario e le pagine contestuali;
  - pulsante **Autorizza Calendario** se il permesso manca.
- **Salva tutto**: scrive `config.json` e ne tiene una copia in `backups/config.json.bak-<data>`. L'iPad riceve le modifiche entro 30 secondi.

---

## 5. Permessi macOS

Ogni permesso lo chiede macOS alla prima occorrenza. Concedilo a **Python / python3**.

| Cosa | Permesso | Dove |
|---|---|---|
| Pulsanti `keys` (scorciatoie da tastiera) | Accessibilità | Impostazioni di Sistema → Privacy e sicurezza → Accessibilità |
| Musica/Spotify, AppleScript verso app, pagine contestuali | Automazione (una voce per ogni app) | macOS chiede al primo uso: Consenti |
| Calendario | Calendari | Pagina di gestione → **Autorizza Calendario**, poi Consenti nel dialogo che compare sul Mac |
| Notifiche | Accesso completo al disco | Impostazioni → Privacy e sicurezza → Accesso completo al disco → **+** → `Python.app` del Python che fa girare il servizio |

**Notifiche**: il database del Centro Notifiche (`~/Library/Group Containers/group.com.apple.usernoted/db2/db`) è protetto, e il servizio lo legge solo in lettura. Il permesso va dato al Python che esegue il servizio. Per sapere quale, guarda `ps aux | grep server.py`: con Homebrew è qualcosa come `/opt/homebrew/Cellar/python@3.14/<versione>/Frameworks/Python.framework/Versions/3.14/Resources/Python.app`.
Attenzione: quel Python potrà leggere qualunque file. Se Homebrew aggiorna Python, il percorso cambia e il permesso va ridato. Finché manca, la sezione resta nascosta.

Il permesso Calendari va chiesto **dal servizio in esecuzione**: per questo c'è il pulsante nella pagina di gestione. Lanciare l'helper a mano dal Terminale non basta, perché macOS dà il permesso al Terminale e non al servizio.

---

## 6. config.json

Puoi modificarlo dalla pagina di gestione oppure a mano con un editor. Le modifiche arrivano all'iPad entro 30 secondi, senza riavviare nulla.

### Impostazioni generali
```json
{
  "port": 8765,
  "title": "Deck",
  "grid": { "columns": 4, "rows": 3 },
  "claude_enabled": true,
  "calendar_enabled": true,
  "contextual_pages_enabled": false,
  "contextual_pages": { "Figma": "Lavoro" },
  "contextual_schedule": [ { "start": "09:00", "end": "18:00", "page": "Lavoro" } ],
  "pages": [ ... ]
}
```
- `claude_enabled`: mostra la tab Claude. È attiva se la chiave manca.
- `calendar_enabled`: mostra la tab Calendario.
- `notifications_enabled`: mostra la sezione Notifiche, se il permesso c'è.
- `mail_enabled`: aggiunge alla sezione Notifiche le mail non lette dell'app Mail.
- `contextual_pages_enabled`: l'iPad cambia pagina da solo in base all'app in primo piano sul Mac (`contextual_pages`, nome app → nome pagina) oppure all'orario (`contextual_schedule`). Dopo un tocco manuale aspetta 15 secondi prima di cambiare di nuovo.

### Pagine
```json
{ "name": "Musica", "icon": "music-notes.svg", "music_player": true, "hide_on_home": false, "buttons": [ ... ] }
```
- `icon`: icona della sezione nel dock e in Home (file in `static/icons/`).
- `music_player`: la pagina diventa il player a schermo intero.
- `hide_on_home`: non mostrare il widget in Home.

### Pulsanti
```json
{ "label": "Teams", "icon": "microsoftteams.svg", "color": "#3b3f8f", "action": { "type": "open", "app": "Microsoft Teams" } }
```
- `label`: testo.
- `icon`: un file `.svg` di `static/icons/` oppure un'emoji.
- `color`: `#rrggbb`, colora il quadratino dell'icona. I grigi restano neutri.
- `widget` (facoltativo): `clock`, `nowplaying` o `macstatus`. Mostra un dato vivo sotto l'etichetta.

### Tipi di azione

| Tipo | Esempio |
|---|---|
| Comando rapido (app Comandi) | `{ "type": "shortcut", "name": "Focus Lavoro" }` |
| Scorciatoia da tastiera | `{ "type": "keys", "key": "s", "modifiers": ["command", "shift"] }` |
| Tasto speciale | `{ "type": "keys", "keycode": 49 }` (49 spazio, 36 Invio, 53 Esc, 123–126 frecce) |
| Aprire un'app | `{ "type": "open", "app": "Figma" }` |
| Aprire un sito o un file | `{ "type": "open", "url": "https://social.22hbg.com" }` |
| AppleScript | `{ "type": "applescript", "script": "tell application \"Music\" to playpause" }` |
| Comando Terminale | `{ "type": "shell", "command": "open ~/Downloads" }` |
| Sequenza | `{ "type": "sequence", "steps": [ ... ] }` |

Modificatori ammessi: `command`, `shift`, `option`, `control`.
Facoltativo su ogni azione: `"timeout": 30` (secondi, default 15).
Se un AppleScript restituisce un testo (`return "..."`), l'iPad lo mostra.

---

## 7. Icone

Le icone sono file SVG monocromatici dentro `static/icons/`, copiati nel progetto e non caricati da internet. Vengono da [Phosphor Icons](https://phosphoricons.com) (icone generiche) e [Simple Icons](https://simpleicons.org) (loghi). L'iPad le colora da solo.

Per aggiungerne una:
```sh
cd static/icons
curl -o rocket.svg https://cdn.jsdelivr.net/npm/@phosphor-icons/core@2/assets/regular/rocket.svg
```
Poi usala in `config.json` (`"icon": "rocket.svg"`). Per farla comparire nel menu della pagina di gestione, aggiungila anche a `ICON_LIST` in `static/admin.html`.

---

## 8. Comandi utili

```sh
./restart.sh                  # riavvia il servizio e mostra gli indirizzi
./uninstall.sh                # rimuove l'avvio automatico
DECK_DRY_RUN=1 python3 server.py   # prova senza eseguire azioni (stampa solo i comandi)
```
Il log del servizio è in `~/Library/Logs/ipad-deck.log`. Registra anche ogni caricamento della pagina dall'iPad (`hh:mm:ss deck caricato da <ip>`), utile per capire se Safari si è riavviato da solo.

---

## 9. Problemi frequenti

**"Mac non raggiungibile"**
Controlla che iPad e Mac siano sulla stessa rete Wi-Fi. Le reti ospiti e alcune reti aziendali isolano i dispositivi tra loro: in quel caso usa l'hotspot del telefono o un'altra rete.

**"Token non valido"**
Riapri l'indirizzo completo con `?t=...` e rifai Aggiungi a Home.

**Le scorciatoie (`keys`) non fanno nulla**
Manca il permesso Accessibilità (§5).
Se una scorciatoia di sistema con ⇧ (es. ⌘⇧4 screenshot) non scatta con `"key"`, prova con il codice fisico del tasto: `"keycode": 21` è il tasto 4.

**"Permesso Calendari mancante"**
Pagina di gestione → Autorizza Calendario → Consenti sul Mac.

**I tasti musica mostrano "Apri Musica o Spotify sul Mac"**
Nessuna delle due app è aperta. Spotify non serve se usi Musica.

**L'iPad si blocca o ricarica da capo**
L'iPad mini 1 ha solo 512 MB di RAM e Safari, se la memoria finisce, chiude e ricarica la pagina. Per questo le copertine sono ridotte a 360 px in JPEG. Controlla nel log le righe "deck caricato da" per vedere quando succede.

**Il servizio non parte**
Leggi `~/Library/Logs/ipad-deck.log`. Se compare "Operation not permitted", la cartella sta in Scrivania, Documenti o Download (§1).

**Tornare all'iPad originale**
Non serve jailbreak. Per ripristinarlo in ogni caso: collega l'iPad al Mac, apri il Finder, seleziona l'iPad e clicca **Ripristina iPad**. Apple firma ancora iOS 9.3.6.

---

## 10. Per chi sviluppa

### File
```
server.py                    server HTTP (libreria standard), API, azioni, musica, calendario
claude_watch.py              lettura passiva delle sessioni di Claude Code
helper/calendar_helper.swift helper EventKit, ricompilato dal server se cambia il sorgente
static/index.html            il deck per l'iPad (unico file: HTML, CSS, JS)
static/admin.html            pagina di gestione per il Mac
static/tokens.js             valori di design condivisi
static/icons/                icone SVG
config.json                  pulsanti e impostazioni
install.sh / uninstall.sh / restart.sh
```

### Vincoli (da rispettare sempre)
- **`static/index.html` deve funzionare su Safari di iOS 9**:
  - JavaScript ES5: niente `let`/`const`, arrow function, template literal, `fetch`;
  - chiamate al server con `XMLHttpRequest` (helper `request()`);
  - niente CSS grid: il layout è calcolato in JS con posizioni assolute;
  - prefissi `-webkit-` per flex, transform e mask.
- I tocchi passano dall'helper `onTap()`. Un handler globale blocca lo scroll della pagina: le aree che devono scorrere hanno la classe `scroller`.
- Animazioni solo su `transform` e `opacity`, perché il chip A5 è lento.
- Le icone si creano con `maskStyle(el, 'file.svg')`. Il dock e la Home vengono ricostruiti solo se cambiano la configurazione o le dimensioni, così le icone non si ridisegnano a ogni cambio tab.
- `server.py` usa solo la libreria standard di Python. I campi nuovi di pagine o pulsanti vanno aggiunti a `public_config()`, altrimenti non arrivano all'iPad.
- `static/admin.html` è per i browser moderni del Mac e non ha questi vincoli.

### API principali
| Endpoint | Note |
|---|---|
| `GET /api/config` | configurazione pubblica, senza comandi né script |
| `POST /api/press` | esegue un pulsante |
| `GET /api/claude`, `POST /api/claude/focus` | sessioni di Claude Code |
| `GET /api/calendar`, `GET /api/calendar/month` | eventi di oggi, prossimo evento, mese |
| `GET /api/nowplaying`, `GET /api/nowplaying/art`, `POST /api/nowplaying/control` | musica: traccia, copertina, comandi `playpause`/`next`/`prev` |
| `GET /api/notifications` | ultime notifiche del Mac (`authorized: false` se manca il permesso) |
| `GET /api/macstatus`, `GET /api/frontmost` | batteria, disco, app in primo piano |
| `/admin`, `/api/admin/*` | solo da `localhost` |

Tutte le API dell'iPad richiedono `?t=<token>`.

### Parametri URL per i test
- `&page=claude`, `&page=calendar`, `&page=notif` o `&page=<n>`: apre direttamente una sezione (`n` parte da 1).
- `&calday=YYYY-MM-DD`: apre il calendario su quel giorno. `&calev=N` apre anche il dettaglio dell'evento numero N.
- `&debug=1`: contatore FPS.
