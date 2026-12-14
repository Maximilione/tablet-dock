#!/usr/bin/env python3
"""iPad Deck: server locale per macOS.

Serve la pagina dei pulsanti all'iPad e, quando premi un pulsante,
esegue sul Mac l'azione definita in config.json.

Solo libreria standard di Python 3. Nessuna dipendenza da installare.
Variabile DECK_DRY_RUN=1: stampa i comandi senza eseguirli (per test).
"""

import calendar
import json
import os
import re
import secrets
import shutil
import plistlib
import socket
import sqlite3
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import claude_watch

BASE = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(BASE, "config.json")
TOKEN_PATH = os.path.join(BASE, ".token")
STATIC_DIR = os.path.join(BASE, "static")
HELPER_DIR = os.path.join(BASE, "helper")
CALENDAR_HELPER_SRC = os.path.join(HELPER_DIR, "calendar_helper.swift")
CALENDAR_HELPER_BIN = os.path.join(HELPER_DIR, "calendar-helper")
DRY_RUN = os.environ.get("DECK_DRY_RUN") == "1"

ALLOWED_MODIFIERS = {"command", "shift", "option", "control"}
STATIC_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".png": "image/png",
    ".ico": "image/x-icon",
    ".ttf": "font/ttf",
    ".svg": "image/svg+xml",
}


def log(msg):
    print(msg, flush=True)


def load_config():
    with open(CONFIG_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


def load_token():
    if os.path.exists(TOKEN_PATH):
        with open(TOKEN_PATH, "r", encoding="utf-8") as f:
            tok = f.read().strip()
            if tok:
                return tok
    tok = secrets.token_urlsafe(12)
    with open(TOKEN_PATH, "w", encoding="utf-8") as f:
        f.write(tok)
    try:
        os.chmod(TOKEN_PATH, 0o600)
    except OSError:
        pass
    return tok


def bonjour_host():
    host = socket.gethostname()
    if not host.endswith(".local"):
        host += ".local"
    return host


def lan_ip():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        # Nessun pacchetto parte: serve solo a scoprire l'interfaccia di rete attiva.
        s.connect(("10.255.255.255", 1))
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


def as_applescript_string(text):
    return '"' + str(text).replace("\\", "\\\\").replace('"', '\\"') + '"'


def build_command(action):
    kind = action.get("type")
    if kind == "shortcut":
        return ["shortcuts", "run", action["name"]]
    if kind == "applescript":
        return ["osascript", "-e", action["script"]]
    if kind == "keys":
        mods = action.get("modifiers", [])
        bad = [m for m in mods if m not in ALLOWED_MODIFIERS]
        if bad:
            raise ValueError("Modificatori non validi: " + ", ".join(bad))
        if "keycode" in action:
            body = "key code %d" % int(action["keycode"])
        else:
            body = "keystroke " + as_applescript_string(action["key"])
        using = ""
        if mods:
            using = " using {" + ", ".join(m + " down" for m in mods) + "}"
        script = 'tell application "System Events" to ' + body + using
        return ["osascript", "-e", script]
    if kind == "open":
        if "app" in action:
            return ["open", "-a", action["app"]]
        return ["open", action["url"]]
    if kind == "shell":
        return ["/bin/zsh", "-lc", action["command"]]
    raise ValueError("Tipo di azione sconosciuto: %r" % kind)


def run_action(action):
    if action.get("type") == "sequence":
        return run_sequence(action)
    cmd = build_command(action)
    if DRY_RUN:
        log("[dry-run] " + " | ".join(cmd))
        return True, ""
    timeout = float(action.get("timeout", 15))
    try:
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return False, "Tempo scaduto"
    except FileNotFoundError as e:
        return False, "Comando non trovato: %s" % e.filename
    out = (res.stdout or "").strip()
    err = (res.stderr or "").strip()
    if res.returncode != 0:
        return False, err[-200:] or "Errore %d" % res.returncode
    return True, out[-120:]


def run_sequence(action):
    """Esegue ogni passo in ordine; un passo fallito non blocca i successivi."""
    fails = []
    for idx, step in enumerate(action.get("steps") or []):
        try:
            ok, msg = run_action(step)
        except (ValueError, KeyError) as e:
            ok, msg = False, str(e)
        if not ok:
            fails.append("passo %d: %s" % (idx + 1, msg or "errore"))
            log("ERR sequence passo %d: %s" % (idx + 1, msg))
        time.sleep(0.18)
    if fails:
        return False, "; ".join(fails)
    return True, ""


def public_config(cfg):
    """Config da mandare all'iPad: etichette e colori, mai i comandi."""
    pages = []
    for page in cfg.get("pages", []):
        buttons = []
        for b in page.get("buttons", []):
            buttons.append({
                "label": b.get("label", ""),
                "icon": b.get("icon", ""),
                "color": b.get("color", ""),
                "text": b.get("text", ""),
                "widget": b.get("widget") or None,
            })
        pages.append({
            "name": page.get("name", ""),
            "icon": page.get("icon", ""),
            "music_player": page.get("music_player") is True,
            "hide_on_home": page.get("hide_on_home") is True,
            "buttons": buttons,
        })
    return {
        "title": cfg.get("title", "Deck"),
        "grid": cfg.get("grid", {"columns": 4, "rows": 3}),
        "pages": pages,
        "claude_enabled": cfg.get("claude_enabled", True) is not False,
        "calendar_enabled": cfg.get("calendar_enabled") is True,
        "notifications_enabled": cfg.get("notifications_enabled") is True,
        "mail_enabled": cfg.get("mail_enabled") is True,
        "contextual_pages_enabled": cfg.get("contextual_pages_enabled") is True,
        "contextual_pages": cfg.get("contextual_pages") or {},
        "contextual_schedule": cfg.get("contextual_schedule") or [],
    }


def _query_player(app_name):
    """Interroga una sola app, in uno script a se' stante: se l'app non e' installata
    (dizionario AppleScript introvabile) lo script di QUELLA app non compila, ma non
    deve impedire di provare l'app successiva."""
    script = (
        'if application "%s" is running then\n'
        '  tell application "%s"\n'
        '    if player state is playing or player state is paused then\n'
        '      return (player state as text) & (ASCII character 1) & (artist of current track) & (ASCII character 1) & (name of current track)\n'
        '    end if\n'
        '  end tell\n'
        'end if\n'
        'return ""\n'
    ) % (app_name, app_name)
    try:
        res = subprocess.run(["osascript", "-e", script], capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if res.returncode != 0:
        return None
    out = (res.stdout or "").strip()
    if not out:
        return None
    parts = out.split("\x01")
    if len(parts) != 3:
        return None
    # "playing" = c'e' una traccia (anche in pausa), cosi' l'iPad la mostra comunque; "paused" distingue.
    return {"playing": True, "paused": parts[0] == "paused", "source": app_name, "artist": parts[1], "title": parts[2]}


def fetch_now_playing():
    """Spotify, poi Music (ex iTunes). Nessun permesso oltre l'Automazione per-app gia' nota."""
    paused = None
    for app in ("Spotify", "Music"):
        info = _query_player(app)
        if info and not info["paused"]:
            return info
        if info and not paused:
            paused = info
    return paused or {"playing": False}


_ARTWORK_CACHE = {"key": None, "data": None}


def _fetch_spotify_artwork():
    """URL della copertina via AppleScript, poi scaricata con urllib (stdlib, nessuna dipendenza)."""
    script = (
        'if application "Spotify" is running then\n'
        '  tell application "Spotify"\n'
        '    if player state is not stopped then return artwork url of current track\n'
        '  end tell\n'
        'end if\n'
        'return ""\n'
    )
    try:
        res = subprocess.run(["osascript", "-e", script], capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.TimeoutExpired):
        return None
    url = (res.stdout or "").strip()
    if res.returncode != 0 or not url:
        return None
    try:
        with urllib.request.urlopen(url, timeout=5) as resp:
            return resp.read()
    except (OSError, ValueError):
        return None


_ARTWORK_LOCK = threading.Lock()


def fetch_now_playing_artwork():
    # un file temporaneo e una cache condivisi: una richiesta alla volta (player e Home chiedono insieme)
    with _ARTWORK_LOCK:
        return _fetch_now_playing_artwork_locked()


def _fetch_now_playing_artwork_locked():
    """Copertina del brano in riproduzione (Spotify o Music), in PNG/JPEG. None se non disponibile.
    Cache in memoria per (artista, titolo): non ri-esporta/scarica a ogni poll."""
    info = fetch_now_playing()
    if not info.get("playing"):
        return None
    key = (info["artist"], info["title"])
    if _ARTWORK_CACHE["key"] == key:
        return _ARTWORK_CACHE["data"]

    tmp_raw = os.path.join(BASE, ".artwork_tmp")
    tmp_out = tmp_raw + ".jpg"
    try:
        if info["source"] == "Spotify":
            raw = _fetch_spotify_artwork()
            if not raw:
                return None
            with open(tmp_raw, "wb") as f:
                f.write(raw)
        else:
            script = (
                'tell application "Music"\n'
                '  set trk to current track\n'
                '  set artCount to count of artwork of trk\n'
                '  if artCount is 0 then return "noart"\n'
                '  set rawData to data of artwork 1 of trk\n'
                '  set outFile to open for access POSIX file "%s" with write permission\n'
                '  set eof outFile to 0\n'
                '  write rawData to outFile\n'
                '  close access outFile\n'
                '  return "ok"\n'
                'end tell\n'
            ) % tmp_raw
            res = subprocess.run(["osascript", "-e", script], capture_output=True, text=True, timeout=5)
            if res.returncode != 0 or (res.stdout or "").strip() != "ok":
                return None
        # Piccola e JPEG: l'iPad mini 1 ha 512MB, un PNG 800x800 da ~700KB in 2 <img> lo manda in crash.
        conv = subprocess.run(
            ["sips", "-Z", str(ARTWORK_MAX_PX), "-s", "format", "jpeg", "-s", "formatOptions", "80",
             tmp_raw, "--out", tmp_out],
            capture_output=True, text=True, timeout=5,
        )
        if conv.returncode != 0:
            return None
        with open(tmp_out, "rb") as f:
            data = f.read()
    except (OSError, subprocess.TimeoutExpired):
        return None
    finally:
        for p in (tmp_raw, tmp_out):
            try:
                os.remove(p)
            except OSError:
                pass
    _ARTWORK_CACHE["key"] = key
    _ARTWORK_CACHE["data"] = data
    return data


ARTWORK_MAX_PX = 360

# --------------------------------------------------------------- notifiche del Mac
# Il database del Centro Notifiche e' protetto: il Python che fa girare il servizio deve avere
# "Accesso completo al disco". Solo lettura (mode=ro), nulla esce dal Mac se non verso l'iPad col token.
NOTIF_DB = os.path.expanduser("~/Library/Group Containers/group.com.apple.usernoted/db2/db")
MAC_EPOCH = 978307200  # 2001-01-01, origine delle date di macOS
_APP_NAMES = {}


def _app_display_name(bundle_id):
    """Nome leggibile dell'app dal bundle id (Spotlight), con cache. Fallback: ultimo pezzo dell'id."""
    if bundle_id in _APP_NAMES:
        return _APP_NAMES[bundle_id]
    name = bundle_id.rsplit(".", 1)[-1].replace("-", " ").title()
    safe = re.sub(r"[^\w.\-]", "", bundle_id)
    try:
        res = subprocess.run(["mdfind", "kMDItemCFBundleIdentifier == '%s'" % safe],
                             capture_output=True, text=True, timeout=3)
        for line in (res.stdout or "").splitlines():
            if line.endswith(".app"):
                name = os.path.basename(line)[:-4]
                break
    except (OSError, subprocess.TimeoutExpired):
        pass
    _APP_NAMES[bundle_id] = name
    return name


def fetch_notifications(limit=40):
    """Ultime notifiche consegnate. authorized=False se manca il permesso (database non apribile)."""
    try:
        uri = "file:%s?mode=ro" % urllib.parse.quote(NOTIF_DB)
        conn = sqlite3.connect(uri, uri=True, timeout=2)
        try:
            rows = conn.execute(
                "SELECT record.rec_id, app.identifier, record.delivered_date, record.data "
                "FROM record JOIN app ON app.app_id = record.app_id "
                "ORDER BY record.delivered_date DESC LIMIT ?", (limit,)).fetchall()
        finally:
            conn.close()
    except sqlite3.Error as e:
        return {"authorized": False, "error": str(e)}
    items = []
    for rec_id, bundle_id, delivered, data in rows:
        try:
            req = plistlib.loads(data).get("req") or {}
        except Exception:  # ponytail: plist di formato inatteso -> notifica saltata, non l'intero elenco
            continue
        title = str(req.get("titl") or "")
        body = str(req.get("body") or "")
        if not title and not body:
            continue
        items.append({
            "id": rec_id,
            "app": _app_display_name(bundle_id or ""),
            "bundle": bundle_id or "",
            "title": title[:200],
            "subtitle": str(req.get("subt") or "")[:200],
            "body": body[:400],
            "time": int((delivered or 0) + MAC_EPOCH),
        })
    return {"authorized": True, "items": items}


# --------------------------------------------------------------- mail non lette (Mail di Apple)
# Basta il permesso Automazione per Mail, niente Accesso completo al disco. Mail tiene lo stato
# "letto" sincronizzato col server, quindi una mail letta in un altro client (es. Spark) sparisce.
_MAIL_SCRIPT = """
set out to ""
set nowD to current date
tell application "Mail"
  set ms to (messages of inbox whose read status is false)
  set n to count of ms
  set lim to n
  if lim > 20 then set lim to 20
  repeat with i from 1 to lim
    set m to item i of ms
    set out to out & (id of m) & (ASCII character 1) & (extract name from sender of m) & (ASCII character 1) & (subject of m) & (ASCII character 1) & (((date received of m) - nowD) as integer) & (ASCII character 2)
  end repeat
end tell
return out
"""
_MAIL_CACHE = {"at": 0.0, "data": None}
_MAIL_LOCK = threading.Lock()


def fetch_mail():
    """Mail non lette in Entrata (tutti gli account), piu' recenti prima; None se Mail non risponde.
    ponytail: cache 10 s condivisa fra le richieste, AppleScript su Mail costa qualche secondo."""
    with _MAIL_LOCK:
        if _MAIL_CACHE["data"] is not None and time.time() - _MAIL_CACHE["at"] < 10:
            return _MAIL_CACHE["data"]
        try:
            res = subprocess.run(["osascript", "-e", _MAIL_SCRIPT], capture_output=True, text=True, timeout=30)
        except (OSError, subprocess.TimeoutExpired):
            return None
        if res.returncode != 0:
            return None
        now = time.time()
        items = []
        for rec in res.stdout.rstrip("\n").split("\x02"):
            f = rec.split("\x01")
            if len(f) != 4:
                continue
            try:
                ts = int(now + int(f[3]))
            except ValueError:
                ts = int(now)
            items.append({"id": "mail-" + f[0], "app": "Mail", "bundle": "com.apple.mail",
                          "title": f[1][:200], "subtitle": "", "body": f[2][:400], "time": ts})
        _MAIL_CACHE.update(at=now, data=items)
        return items


_MEDIA_VERBS = {"playpause": "playpause", "next": "next track", "prev": "previous track"}


def run_media_command(cmd):
    """Play/pausa, brano succ./prec. Agisce sull'app che sta suonando ora (Spotify poi Music);
    se nessuna sta suonando ma una delle due e' aperta, usa quella."""
    verb = _MEDIA_VERBS.get(cmd)
    if not verb:
        return False, "comando sconosciuto"
    # Uno script per app: se un'app non e' installata (es. Spotify) il suo dizionario non esiste
    # e uno script unico che la nomina non compila affatto (bug: tasti musica sempre in errore).
    target = fetch_now_playing().get("source")  # app che suona, altrimenti quella in pausa
    if not target:
        for app in ("Spotify", "Music"):
            try:
                r = subprocess.run(["osascript", "-e", 'application "%s" is running' % app],
                                   capture_output=True, text=True, timeout=5)
            except (OSError, subprocess.TimeoutExpired):
                continue
            if (r.stdout or "").strip() == "true":
                target = app
                break
    if not target:
        return False, "Apri Musica o Spotify sul Mac"
    try:
        # guardia: se l'app si e' chiusa nel frattempo, non riaprirla
        script = 'if application "%s" is running then tell application "%s" to %s' % (target, target, verb)
        res = subprocess.run(["osascript", "-e", script],
                             capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.TimeoutExpired) as e:
        return False, str(e)
    if res.returncode != 0:
        return False, (res.stderr or "").strip()[:200]
    return True, ""


def fetch_mac_status():
    """Batteria/Wi-Fi/disco: nessun permesso macOS, solo comandi pubblici + stdlib."""
    percent, charging = None, None
    try:
        out = subprocess.run(["pmset", "-g", "batt"], capture_output=True, text=True, timeout=5).stdout or ""
        m = re.search(r"(\d+)%", out)
        if m:
            percent = int(m.group(1))
        if "discharging" in out:
            charging = False
        elif "charging" in out:
            charging = True
        elif "charged" in out:
            charging = False
    except (OSError, subprocess.TimeoutExpired):
        pass

    wifi = None
    try:
        hw = subprocess.run(["networksetup", "-listallhardwareports"], capture_output=True, text=True, timeout=5).stdout or ""
        lines = hw.splitlines()
        iface = None
        for idx, line in enumerate(lines):
            if line.strip() == "Hardware Port: Wi-Fi":
                for nxt in lines[idx + 1:idx + 4]:
                    if nxt.startswith("Device:"):
                        iface = nxt.split(":", 1)[1].strip()
                        break
                break
        if iface:
            out = subprocess.run(["networksetup", "-getairportnetwork", iface], capture_output=True, text=True, timeout=5).stdout or ""
            out = out.strip()
            if ":" in out and "not associated" not in out.lower():
                wifi = out.split(":", 1)[1].strip()
    except (OSError, subprocess.TimeoutExpired):
        pass

    free_gb = None
    try:
        free_gb = round(shutil.disk_usage("/").free / (1024.0 ** 3), 1)
    except OSError:
        pass

    return {"battery_percent": percent, "charging": charging, "wifi": wifi, "free_gb": free_gb}


def fetch_frontmost():
    """Richiede il permesso Automazione per System Events (gia' autorizzato dall'utente)."""
    script = 'tell application "System Events" to get name of first process whose frontmost is true'
    try:
        res = subprocess.run(["osascript", "-e", script], capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.TimeoutExpired) as e:
        return {"app": None, "error": str(e)}
    if res.returncode != 0:
        return {"app": None, "error": (res.stderr or "").strip()[-200:]}
    return {"app": (res.stdout or "").strip() or None}


_HELPER_LOCK = threading.Lock()


def ensure_calendar_helper():
    """Compila l'helper Swift se manca o se il sorgente e' piu' recente. Solo swiftc, mai permessi.
    Lock + compilazione su file temporaneo e rename: mai eseguire un binario scritto a meta'."""
    with _HELPER_LOCK:
        try:
            if (os.path.isfile(CALENDAR_HELPER_BIN)
                    and os.path.getmtime(CALENDAR_HELPER_BIN) >= os.path.getmtime(CALENDAR_HELPER_SRC)):
                return True, ""
            tmp_bin = CALENDAR_HELPER_BIN + ".tmp"
            res = subprocess.run(
                ["swiftc", CALENDAR_HELPER_SRC, "-o", tmp_bin],
                capture_output=True, text=True, timeout=120,
            )
            if res.returncode != 0:
                return False, (res.stderr or "").strip()[-400:]
            os.replace(tmp_bin, CALENDAR_HELPER_BIN)
        except (OSError, subprocess.TimeoutExpired) as e:
            return False, str(e)
        return True, ""


def run_calendar_helper(mode, *extra_args):
    """Esegue 'status', 'fetch' o 'range' dell'helper. Solo 'fetch' puo' far comparire
    il dialog di permesso Calendari: chiamarlo solo quando l'utente ha gia' dato l'ok.
    'fetch' aspetta fino a 2 minuti: il dialog resta a schermo finche' l'utente non clicca."""
    ok, err = ensure_calendar_helper()
    if not ok:
        return None, "Compilazione helper fallita: %s" % err
    try:
        res = subprocess.run(
            [CALENDAR_HELPER_BIN, mode] + list(extra_args),
            capture_output=True, text=True, timeout=(120 if mode == "fetch" else 15),
        )
    except (OSError, subprocess.TimeoutExpired) as e:
        return None, str(e)
    if res.returncode != 0:
        return None, (res.stderr or "").strip()[-300:] or "Errore %d" % res.returncode
    try:
        return json.loads(res.stdout), ""
    except ValueError:
        return None, "Risposta non valida dall'helper"


class Handler(BaseHTTPRequestHandler):
    server_version = "iPadDeck/1.0"
    token = ""

    def log_message(self, fmt, *args):
        pass

    def send_json(self, status, payload):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def authorized(self, query):
        given = query.get("t", [""])[0]
        return secrets.compare_digest(given.encode(), self.token.encode())

    def is_local(self):
        return self.client_address[0] in ("127.0.0.1", "::1")

    def serve_static(self, rel):
        rel = rel.lstrip("/") or "index.html"
        if rel == "admin.html" and not self.is_local():
            self.send_error(403)
            return
        if rel == "index.html" and not self.is_local():
            # ponytail: traccia i (ri)caricamenti del deck, per diagnosticare crash di Safari sull'iPad.
            print(time.strftime("%H:%M:%S"), "deck caricato da", self.client_address[0], flush=True)
        path = os.path.normpath(os.path.join(STATIC_DIR, rel))
        if not path.startswith(STATIC_DIR + os.sep) or not os.path.isfile(path):
            self.send_error(404)
            return
        ctype = STATIC_TYPES.get(os.path.splitext(path)[1], "application/octet-stream")
        with open(path, "rb") as f:
            data = f.read()
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        # icone/font: cache lunga, cosi' iOS non le riscarica a ogni elemento ricreato
        cacheable = rel.startswith("icons/") or rel.endswith(".ttf")
        self.send_header("Cache-Control", "max-age=86400" if cacheable else "no-cache")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        url = urlparse(self.path)
        query = parse_qs(url.query)
        if url.path == "/api/config":
            if not self.authorized(query):
                return self.send_json(403, {"ok": False, "error": "Token non valido"})
            try:
                return self.send_json(200, public_config(load_config()))
            except (OSError, ValueError) as e:
                return self.send_json(500, {"ok": False, "error": "config.json non valido: %s" % e})
        if url.path == "/api/ping":
            return self.send_json(200, {"ok": True})
        if url.path == "/api/claude":
            if not self.authorized(query):
                return self.send_json(403, {"ok": False, "error": "Token non valido"})
            return self.send_json(200, {"sessions": claude_watch.public_sessions()})
        if url.path == "/api/calendar":
            if not self.authorized(query):
                return self.send_json(403, {"ok": False, "error": "Token non valido"})
            try:
                cfg = load_config()
            except (OSError, ValueError) as e:
                return self.send_json(500, {"ok": False, "error": "config.json non valido: %s" % e})
            if cfg.get("calendar_enabled") is not True:
                return self.send_json(200, {"enabled": False})
            data, err = run_calendar_helper("status")
            if err:
                return self.send_json(200, {"enabled": True, "authorized": False, "error": err})
            status = data.get("status") if isinstance(data, dict) else None
            if status != "fullAccess":
                return self.send_json(200, {"enabled": True, "authorized": False, "status": status})
            data, err = run_calendar_helper("fetch")
            if err:
                return self.send_json(200, {"enabled": True, "authorized": False, "error": err})
            data["enabled"] = True
            return self.send_json(200, data)
        if url.path == "/api/calendar/month":
            if not self.authorized(query):
                return self.send_json(403, {"ok": False, "error": "Token non valido"})
            try:
                cfg = load_config()
            except (OSError, ValueError) as e:
                return self.send_json(500, {"ok": False, "error": "config.json non valido: %s" % e})
            if cfg.get("calendar_enabled") is not True:
                return self.send_json(200, {"enabled": False})
            try:
                year = int(query.get("year", [""])[0])
                month = int(query.get("month", [""])[0])
                if not (1 <= month <= 12) or not (1 <= year <= 9999):
                    raise ValueError()
            except ValueError:
                return self.send_json(400, {"ok": False, "error": "year/month non validi"})
            data, err = run_calendar_helper("status")
            if err:
                return self.send_json(200, {"enabled": True, "authorized": False, "error": err})
            status = data.get("status") if isinstance(data, dict) else None
            if status != "fullAccess":
                return self.send_json(200, {"enabled": True, "authorized": False, "status": status})
            tz = datetime.now().astimezone().tzinfo
            last_day = calendar.monthrange(year, month)[1]
            start = datetime(year, month, 1, tzinfo=tz)
            end = datetime(year, month, last_day, 23, 59, 59, tzinfo=tz)
            data, err = run_calendar_helper("range", start.isoformat(), end.isoformat())
            if err:
                return self.send_json(200, {"enabled": True, "authorized": False, "error": err})
            data["enabled"] = True
            return self.send_json(200, data)
        if url.path == "/api/nowplaying":
            if not self.authorized(query):
                return self.send_json(403, {"ok": False, "error": "Token non valido"})
            return self.send_json(200, fetch_now_playing())
        if url.path == "/api/nowplaying/art":
            if not self.authorized(query):
                return self.send_json(403, {"ok": False, "error": "Token non valido"})
            art = fetch_now_playing_artwork()
            if not art:
                return self.send_error(404)
            content_type = "image/jpeg" if art[:2] == b"\xff\xd8" else "image/png"
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(art)))
            self.send_header("Cache-Control", "no-cache")
            self.end_headers()
            self.wfile.write(art)
            return
        if url.path == "/api/notifications":
            if not self.authorized(query):
                return self.send_json(403, {"ok": False, "error": "Token non valido"})
            try:
                cfg = load_config()
            except (OSError, ValueError) as e:
                return self.send_json(500, {"ok": False, "error": "config.json non valido: %s" % e})
            want_notif = cfg.get("notifications_enabled") is True
            want_mail = cfg.get("mail_enabled") is True
            if not want_notif and not want_mail:
                return self.send_json(200, {"enabled": False})
            data = fetch_notifications() if want_notif else {"authorized": False}
            if want_mail:
                mail = fetch_mail()
                if mail is not None:
                    # le notifiche di Mail del Centro Notifiche sarebbero doppioni delle mail lette qui
                    other = [i for i in data.get("items", []) if i["bundle"] != "com.apple.mail"]
                    data["items"] = sorted(mail + other, key=lambda i: i["time"], reverse=True)
                    data["authorized"] = True
                    data["mail"] = True
            data["enabled"] = True
            return self.send_json(200, data)
        if url.path == "/api/macstatus":
            if not self.authorized(query):
                return self.send_json(403, {"ok": False, "error": "Token non valido"})
            return self.send_json(200, fetch_mac_status())
        if url.path == "/api/frontmost":
            if not self.authorized(query):
                return self.send_json(403, {"ok": False, "error": "Token non valido"})
            try:
                cfg = load_config()
            except (OSError, ValueError) as e:
                return self.send_json(500, {"ok": False, "error": "config.json non valido: %s" % e})
            if cfg.get("contextual_pages_enabled") is not True:
                return self.send_json(200, {"enabled": False})
            data = fetch_frontmost()
            data["enabled"] = True
            return self.send_json(200, data)
        if url.path == "/admin":
            if not self.is_local():
                return self.send_error(403)
            return self.serve_static("admin.html")
        if url.path == "/api/admin/info":
            if not self.is_local():
                return self.send_json(403, {"ok": False, "error": "Solo dal Mac"})
            try:
                port = int(load_config().get("port", 8765))
            except (OSError, ValueError):
                port = 8765
            return self.send_json(200, {
                "token": self.token,
                "port": port,
                "lan_ip": lan_ip(),
                "host": bonjour_host(),
            })
        if url.path == "/api/admin/config":
            if not self.is_local():
                return self.send_json(403, {"ok": False, "error": "Solo dal Mac"})
            try:
                return self.send_json(200, load_config())
            except (OSError, ValueError) as e:
                return self.send_json(500, {"ok": False, "error": "config.json non valido: %s" % e})
        if url.path == "/api/admin/calendar_status":
            if not self.is_local():
                return self.send_json(403, {"ok": False, "error": "Solo dal Mac"})
            data, err = run_calendar_helper("status")
            if err:
                return self.send_json(200, {"ok": False, "error": err})
            return self.send_json(200, {"ok": True, "status": data.get("status")})
        return self.serve_static(url.path)

    def do_POST(self):
        url = urlparse(self.path)
        query = parse_qs(url.query)
        if url.path == "/api/claude/focus":
            return self.handle_claude_focus(query)
        if url.path == "/api/admin/config":
            return self.handle_admin_save_config()
        if url.path == "/api/admin/test":
            return self.handle_admin_test()
        if url.path == "/api/admin/calendar_authorize":
            if not self.is_local():
                return self.send_json(403, {"ok": False, "error": "Solo dal Mac"})
            data, err = run_calendar_helper("fetch")
            if err:
                return self.send_json(200, {"ok": False, "error": err})
            status = data.get("status") if isinstance(data, dict) else None
            return self.send_json(200, {"ok": True, "authorized": status == "fullAccess", "status": status})
        if url.path == "/api/nowplaying/control":
            if not self.authorized(query):
                return self.send_json(403, {"ok": False, "error": "Token non valido"})
            try:
                length = int(self.headers.get("Content-Length", "0"))
                data = json.loads(self.rfile.read(min(length, 1024)) or b"{}")
                cmd = str(data.get("cmd", ""))
            except (ValueError, TypeError, AttributeError):
                return self.send_json(400, {"ok": False, "error": "Richiesta non valida"})
            ok, msg = run_media_command(cmd)
            _ARTWORK_CACHE["key"] = None
            return self.send_json(200, {"ok": ok, "message": msg})
        if url.path != "/api/press":
            return self.send_error(404)
        if not self.authorized(query):
            return self.send_json(403, {"ok": False, "error": "Token non valido"})
        try:
            length = int(self.headers.get("Content-Length", "0"))
            data = json.loads(self.rfile.read(min(length, 4096)) or b"{}")
            p, i = int(data["page"]), int(data["button"])
            cfg = load_config()
            button = cfg["pages"][p]["buttons"][i]
        except (ValueError, KeyError, IndexError, TypeError):
            return self.send_json(400, {"ok": False, "error": "Pulsante non trovato"})
        action = button.get("action")
        if not action:
            return self.send_json(200, {"ok": True, "message": ""})
        try:
            ok, msg = run_action(action)
        except (ValueError, KeyError) as e:
            ok, msg = False, str(e)
        log("%s %s%s" % ("OK " if ok else "ERR", button.get("label", "?"), (": " + msg) if msg else ""))
        return self.send_json(200, {"ok": ok, "message": msg})

    def handle_admin_save_config(self):
        if not self.is_local():
            return self.send_json(403, {"ok": False, "error": "Solo dal Mac"})
        try:
            length = int(self.headers.get("Content-Length", "0"))
            new_cfg = json.loads(self.rfile.read(min(length, 1 << 20)) or b"{}")
        except ValueError:
            return self.send_json(400, {"ok": False, "error": "JSON non valido"})
        if not isinstance(new_cfg, dict) or not isinstance(new_cfg.get("pages"), list):
            return self.send_json(400, {"ok": False, "error": "Config non valida"})
        for pg in new_cfg["pages"]:
            if not isinstance(pg, dict) or not all(isinstance(b, dict) for b in pg.get("buttons") or []):
                return self.send_json(400, {"ok": False, "error": "Config non valida: pagina o pulsante malformato"})
        backup_dir = os.path.join(BASE, "backups")
        backup_path = os.path.join(backup_dir, "config.json.bak-" + time.strftime("%Y%m%d-%H%M%S") + "-%03d" % (int(time.time() * 1000) % 1000))
        try:
            os.makedirs(backup_dir, exist_ok=True)
            shutil.copyfile(CONFIG_PATH, backup_path)
            with open(CONFIG_PATH, "w", encoding="utf-8") as f:
                json.dump(new_cfg, f, ensure_ascii=False, indent=2)
                f.write("\n")
        except OSError as e:
            return self.send_json(500, {"ok": False, "error": str(e)})
        return self.send_json(200, {"ok": True})

    def handle_admin_test(self):
        if not self.is_local():
            return self.send_json(403, {"ok": False, "error": "Solo dal Mac"})
        try:
            length = int(self.headers.get("Content-Length", "0"))
            action = json.loads(self.rfile.read(min(length, 1 << 20)) or b"{}")
        except ValueError:
            return self.send_json(400, {"ok": False, "error": "JSON non valido"})
        if not isinstance(action, dict):
            return self.send_json(400, {"ok": False, "error": "Azione non valida"})
        try:
            ok, msg = run_action(action)
        except (ValueError, KeyError) as e:
            ok, msg = False, str(e)
        return self.send_json(200, {"ok": ok, "message": msg})

    def handle_claude_focus(self, query):
        if not self.authorized(query):
            return self.send_json(403, {"ok": False, "error": "Token non valido"})
        try:
            length = int(self.headers.get("Content-Length", "0"))
            data = json.loads(self.rfile.read(min(length, 4096)) or b"{}")
            sid = str(data["id"])
        except (ValueError, KeyError, TypeError):
            return self.send_json(400, {"ok": False, "error": "Richiesta non valida"})
        session = claude_watch.find_session(sid)
        if not session:
            return self.send_json(404, {"ok": False, "error": "Sessione non trovata (potrebbe essersi chiusa)"})
        cmd = claude_watch.focus_command(session)
        if not cmd:
            return self.send_json(200, {"ok": False, "error": "Non so come portarla in primo piano"})
        if DRY_RUN:
            log("[dry-run] " + " | ".join(cmd))
            return self.send_json(200, {"ok": True})
        try:
            res = subprocess.run(cmd, capture_output=True, text=True, timeout=5)
        except (OSError, subprocess.TimeoutExpired) as e:
            return self.send_json(200, {"ok": False, "error": str(e)})
        if res.returncode != 0:
            err = (res.stderr or "").strip()[-200:]
            return self.send_json(200, {"ok": False, "error": err or "Errore %d" % res.returncode})
        out = (res.stdout or "").strip()
        if out == "notfound":
            return self.send_json(200, {"ok": False, "error": "Tab non trovata (forse chiusa)"})
        return self.send_json(200, {"ok": True})


def main():
    try:
        cfg = load_config()
    except (OSError, ValueError) as e:
        sys.exit("Impossibile leggere config.json: %s" % e)
    Handler.token = load_token()
    port = int(cfg.get("port", 8765))
    httpd = ThreadingHTTPServer(("0.0.0.0", port), Handler)
    host = bonjour_host()
    log("iPad Deck attivo%s." % (" (dry run)" if DRY_RUN else ""))
    log("Apri sull'iPad uno di questi indirizzi:")
    log("  http://%s:%d/?t=%s" % (lan_ip(), port, Handler.token))
    log("  http://%s:%d/?t=%s" % (host, port, Handler.token))
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()


if __name__ == "__main__":
    main()
