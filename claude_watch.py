"""Lettura passiva delle sessioni di Claude Code.

Non modifica nulla di Claude. Legge:
  1. i processi attivi (ps, lsof) per sapere quali sessioni sono aperte,
     in quale cartella e in quale terminale;
  2. i file di sessione che Claude Code scrive gia in ~/.claude/projects,
     per capire lo stato (al lavoro, ti aspetta, finito).

Il formato dei file di sessione e interno a Claude Code: se un aggiornamento
lo cambia, va adattata la funzione session_state.
"""

import json
import os
import re
import subprocess
import threading
import time
from datetime import datetime

PROJECTS_DIR = os.path.expanduser("~/.claude/projects")
CACHE_SECONDS = 1.5
TAIL_BYTES = 262144
HEAD_BYTES = 131072

ITERM_ID = "com.googlecode.iterm2"

_lock = threading.Lock()
_cache = {"at": 0.0, "sessions": []}
_head_cache = {}


# ---------------------------------------------------------------- utilita

def _run(cmd, timeout=5):
    try:
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return res.stdout
    except (OSError, subprocess.TimeoutExpired):
        return ""


def _etime_to_seconds(s):
    s = s.strip()
    days = 0
    if "-" in s:
        d, s = s.split("-", 1)
        days = int(d)
    parts = [int(x) for x in s.split(":") if x != ""]
    while len(parts) < 3:
        parts.insert(0, 0)
    h, m, sec = parts[-3:]
    return days * 86400 + h * 3600 + m * 60 + sec


def _parse_ts(value):
    if not value:
        return None
    try:
        v = value.replace("Z", "+00:00")
        # Python 3.9 accetta solo 3 o 6 cifre decimali
        m = re.match(r"^(.*\.\d{1,6})\d*(\+.*)$", v)
        if m:
            frac = m.group(1).split(".")
            v = frac[0] + "." + frac[1].ljust(6, "0") + m.group(2)
        return datetime.fromisoformat(v).timestamp()
    except ValueError:
        return None


def _encode_dir(cwd):
    return re.sub(r"[^A-Za-z0-9]", "-", cwd)


def _user_text(entry):
    content = (entry.get("message") or {}).get("content")
    if isinstance(content, str):
        text = content
    elif isinstance(content, list):
        text = " ".join(
            c.get("text", "") for c in content
            if isinstance(c, dict) and c.get("type") == "text"
        )
    else:
        text = ""
    return " ".join(text.split())


def _is_tool_result(entry):
    content = (entry.get("message") or {}).get("content")
    return isinstance(content, list) and any(
        isinstance(c, dict) and c.get("type") == "tool_result" for c in content
    )


# ---------------------------------------------------------------- processi

def _process_table():
    """pid -> {ppid, start, tty, comm, args}"""
    now = time.time()
    table = {}
    out = _run(["ps", "-axo", "pid=,ppid=,etime=,tty=,comm="])
    for line in out.splitlines():
        parts = line.split(None, 4)
        if len(parts) < 5:
            continue
        try:
            pid, ppid = int(parts[0]), int(parts[1])
            start = now - _etime_to_seconds(parts[2])
        except ValueError:
            continue
        tty = parts[3]
        table[pid] = {
            "ppid": ppid,
            "start": start,
            "tty": None if tty in ("?", "??", "-") else "/dev/" + tty,
            "comm": parts[4].strip(),
            "args": "",
        }
    out = _run(["ps", "-axo", "pid=,args="])
    for line in out.splitlines():
        parts = line.strip().split(None, 1)
        if len(parts) == 2:
            try:
                pid = int(parts[0])
            except ValueError:
                continue
            if pid in table:
                table[pid]["args"] = parts[1]
    return table


def _is_claude(proc):
    base = os.path.basename(proc["comm"])
    args = proc["args"]
    if base == "claude":
        pass
    elif base in ("node", "bun") and re.search(r"(/claude(\s|$)|@anthropic-ai/claude-code)", args):
        pass
    else:
        return False
    # sessioni non interattive o servizi interni: non sono chat
    if re.search(r"\s(-p|--print|mcp)(\s|$)", " " + args + " "):
        return False
    return True


def _ancestors(pid, table):
    seen = []
    cur = table.get(pid, {}).get("ppid")
    while cur and cur in table and cur not in seen and len(seen) < 40:
        seen.append(cur)
        cur = table[cur]["ppid"]
    return seen


def _descendants(pid, table):
    children = {}
    for p, info in table.items():
        children.setdefault(info["ppid"], []).append(p)
    out, stack = [], list(children.get(pid, []))
    while stack:
        p = stack.pop()
        out.append(p)
        stack.extend(children.get(p, []))
    return out


def _host_of(pid, table):
    for a in _ancestors(pid, table):
        comm = table[a]["comm"]
        if "iTerm" in comm:
            return "iterm"
        if "Terminal.app" in comm:
            return "terminal"
        if "Claude.app" in comm:
            return "claude_app"
        if "Visual Studio Code" in comm or "/Code Helper" in comm:
            return "vscode"
        if "Cursor.app" in comm:
            return "cursor"
    return "other"


def _cwds(pids):
    res = {}
    if not pids:
        return res
    out = _run(["lsof", "-a", "-d", "cwd", "-Fn", "-p", ",".join(str(p) for p in pids)])
    cur = None
    for line in out.splitlines():
        if line.startswith("p"):
            try:
                cur = int(line[1:])
            except ValueError:
                cur = None
        elif line.startswith("n") and cur is not None:
            res[cur] = line[1:]
    for p in pids:
        if p not in res:
            try:
                res[p] = os.readlink("/proc/%d/cwd" % p)
            except OSError:
                pass
    return res


# ---------------------------------------------------------------- file sessione

def _session_files(project_dir):
    files = []
    try:
        names = os.listdir(project_dir)
    except OSError:
        return files
    for name in names:
        if not name.endswith(".jsonl") or name.startswith("agent-"):
            continue
        path = os.path.join(project_dir, name)
        try:
            files.append((os.path.getmtime(path), path))
        except OSError:
            pass
    files.sort(reverse=True)
    return files


def _head_info(path):
    """Primo timestamp e primo messaggio scritto da te nella sessione."""
    cached = _head_cache.get(path)
    if cached and cached["title"]:
        return cached
    first_ts, title = None, ""
    try:
        with open(path, "rb") as f:
            data = f.read(HEAD_BYTES)
    except OSError:
        data = b""
    for raw in data.split(b"\n"):
        try:
            e = json.loads(raw)
        except ValueError:
            continue
        if not isinstance(e, dict):
            continue
        if first_ts is None and e.get("timestamp"):
            first_ts = _parse_ts(e["timestamp"])
        if (not title and e.get("type") == "user" and not e.get("isMeta")
                and not e.get("isSidechain") and not _is_tool_result(e)):
            t = _user_text(e)
            if t and not t.startswith("<") and not t.startswith("[Request interrupted"):
                title = t[:90]
        if first_ts and title:
            break
    info = {"first_ts": first_ts, "title": title}
    _head_cache[path] = info
    return info


def _tail_entries(path):
    try:
        size = os.path.getsize(path)
        with open(path, "rb") as f:
            f.seek(max(0, size - TAIL_BYTES))
            data = f.read()
    except OSError:
        return []
    lines = data.split(b"\n")
    if size > TAIL_BYTES:
        lines = lines[1:]
    entries = []
    for raw in reversed(lines):
        raw = raw.strip()
        if not raw:
            continue
        try:
            e = json.loads(raw)
        except ValueError:
            continue
        if isinstance(e, dict):
            entries.append(e)
        if len(entries) >= 80:
            break
    return entries


def _branch_and_cwd(entries):
    for e in entries:
        if e.get("gitBranch") or e.get("cwd"):
            return e.get("gitBranch") or "", e.get("cwd") or ""
    return "", ""


def _related_activity(path, now, window=5):
    """True se un sotto-agente della stessa sessione ha scritto da poco."""
    base = os.path.dirname(path)
    sid = os.path.splitext(os.path.basename(path))[0]
    candidates = []
    try:
        for name in os.listdir(base):
            if name.startswith("agent-") and name.endswith(".jsonl"):
                candidates.append(os.path.join(base, name))
    except OSError:
        pass
    sub = os.path.join(base, sid)
    if os.path.isdir(sub):
        for root, _dirs, files in os.walk(sub):
            for name in files:
                if name.endswith(".jsonl"):
                    candidates.append(os.path.join(root, name))
    for c in candidates:
        try:
            if now - os.path.getmtime(c) < window:
                return True
        except OSError:
            pass
    return False


def session_state(path, child_starts, now):
    """Ritorna (stato, istante_ultimo_cambio, ramo_git, cartella)."""
    try:
        mtime = os.path.getmtime(path)
    except OSError:
        return "new", now, "", ""
    age = now - mtime
    entries = _tail_entries(path)
    branch, cwd = _branch_and_cwd(entries)
    rel = [
        e for e in entries
        if e.get("type") in ("user", "assistant")
        and not e.get("isSidechain") and not e.get("isMeta")
    ]
    if not rel:
        return "new", mtime, branch, cwd
    last = rel[0]
    if last["type"] == "assistant":
        if last.get("isApiErrorMessage"):
            return "error", mtime, branch, cwd
        msg = last.get("message") or {}
        content = msg.get("content") or []
        pending_tool = isinstance(content, list) and any(
            isinstance(c, dict) and c.get("type") == "tool_use" for c in content
        )
        if pending_tool:
            ts = _parse_ts(last.get("timestamp")) or mtime
            tool_running = any(s >= ts - 2 for s in child_starts)
            if age < 6 or tool_running or _related_activity(path, now):
                return "working", mtime, branch, cwd
            return "waiting", mtime, branch, cwd
        if msg.get("stop_reason") == "end_turn" and age >= 1.5:
            return "done", mtime, branch, cwd
        if age >= 8:
            return "done", mtime, branch, cwd
        return "working", mtime, branch, cwd
    text = _user_text(last)
    if "[Request interrupted by user" in text:
        return "interrupted", mtime, branch, cwd
    return "working", mtime, branch, cwd


# ---------------------------------------------------------------- scansione

def _scan():
    now = time.time()
    table = _process_table()
    claude_pids = [p for p, info in table.items() if _is_claude(info)]
    # una sessione sola per albero: scarta i processi claude figli di altri claude
    claude_set = set(claude_pids)
    claude_pids = [p for p in claude_pids if not (set(_ancestors(p, table)) & claude_set)]
    cwds = _cwds(claude_pids)

    by_dir = {}
    for pid in claude_pids:
        cwd = cwds.get(pid)
        if not cwd:
            continue
        by_dir.setdefault(cwd, []).append(pid)

    sessions = []
    for cwd, pids in by_dir.items():
        project_dir = os.path.join(PROJECTS_DIR, _encode_dir(cwd))
        pids.sort(key=lambda p: table[p]["start"])
        oldest_start = table[pids[0]]["start"]
        files = [f for f in _session_files(project_dir) if f[0] >= oldest_start - 5]
        files = files[:len(pids)]
        files.sort(key=lambda f: _head_info(f[1])["first_ts"] or f[0])
        for i, pid in enumerate(pids):
            proc = table[pid]
            path = files[i][1] if i < len(files) else None
            child_starts = [table[c]["start"] for c in _descendants(pid, table)]
            if path:
                state, changed, branch, file_cwd = session_state(path, child_starts, now)
                title = _head_info(path)["title"]
            else:
                state, changed, branch, file_cwd, title = "new", proc["start"], "", "", ""
            host = _host_of(pid, table)
            if not path and host == "claude_app":
                continue  # processi interni dell'app senza chat
            if host == "other":
                continue  # sessioni headless (es. worker interni di claude-mem), non avviate in un terminale/app
            sessions.append({
                "id": str(pid),
                "project": os.path.basename(cwd.rstrip("/")) or cwd,
                "cwd": cwd,
                "branch": branch,
                "title": title,
                "state": state,
                "age": max(0, int(now - changed)),
                "host": host,
                "tty": proc["tty"],
                "start": proc["start"],
            })
    sessions.sort(key=lambda s: s["start"])
    return sessions


def get_sessions():
    with _lock:
        now = time.time()
        if now - _cache["at"] > CACHE_SECONDS:
            _cache["sessions"] = _scan()
            _cache["at"] = now
        return _cache["sessions"]


def public_sessions():
    out = []
    for s in get_sessions():
        out.append({k: s[k] for k in ("id", "project", "branch", "title", "state", "age", "host")})
    return out


# ---------------------------------------------------------------- apertura sul Mac

def _as_str(text):
    return '"' + str(text).replace("\\", "\\\\").replace('"', '\\"') + '"'


ITERM_SCRIPT = """tell application id "%s"
  repeat with w in windows
    repeat with t in tabs of w
      repeat with s in sessions of t
        if tty of s is %s then
          tell w to select
          tell t to select
          tell s to select
          activate
          return "ok"
        end if
      end repeat
    end repeat
  end repeat
end tell
return "notfound"
"""

TERMINAL_SCRIPT = """tell application "Terminal"
  repeat with w in windows
    repeat with t in tabs of w
      if tty of t is %s then
        set selected of t to true
        set index of w to 1
        activate
        return "ok"
      end if
    end repeat
  end repeat
end tell
return "notfound"
"""

APP_NAMES = {
    "claude_app": "Claude",
    "vscode": "Visual Studio Code",
    "cursor": "Cursor",
    "iterm": "iTerm",
    "terminal": "Terminal",
}


def focus_command(session):
    host, tty = session["host"], session["tty"]
    if host == "iterm" and tty:
        return ["osascript", "-e", ITERM_SCRIPT % (ITERM_ID, _as_str(tty))]
    if host == "terminal" and tty:
        return ["osascript", "-e", TERMINAL_SCRIPT % _as_str(tty)]
    if host in APP_NAMES:
        return ["open", "-a", APP_NAMES[host]]
    if tty:
        # terminale non riconosciuto: prova comunque iTerm2
        return ["osascript", "-e", ITERM_SCRIPT % (ITERM_ID, _as_str(tty))]
    return None


def find_session(session_id):
    with _lock:
        _cache["at"] = 0.0
    for s in get_sessions():
        if s["id"] == str(session_id):
            return s
    return None
