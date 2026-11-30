#!/usr/bin/env python3
"""
TelegramParser verification kit (no new features, only measurements).

Zero third-party dependencies: needs Python 3.9+, Docker (compose) and the stack
from docker-compose.yml. Talks to the management API over HTTP and to PostgreSQL
through `docker exec ... psql`.

Run `python testkit/run_tests.py <command> --help` for options.
Commands: env | auth | collect | completeness | provenance | restart | perf | async
Every command appends a section to  testkit/results/<date>/summary.md  and stores raw
logs / CSV files next to it.
"""
import argparse, csv, datetime as dt, getpass, hashlib, io, json, os, platform, re, shutil
import subprocess, sys, threading, time, urllib.error, urllib.parse, urllib.request, zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MGMT_URL = os.environ.get("MGMT_URL", "http://localhost:8030").rstrip("/")
AUDIENCE_URL = os.environ.get("AUDIENCE_URL", "http://localhost:8010").rstrip("/")
DETECT_URL = os.environ.get("DETECT_URL", "http://localhost:8020").rstrip("/")
PG_CONTAINER = os.environ.get("PG_CONTAINER", "telegram_parser_db")
PG_USER = os.environ.get("POSTGRES_USER", "postgres")
PG_DB = os.environ.get("POSTGRES_DB", "telegram")
SLEEP_PER_ITEM = 0.5  # hard-coded pause in telegram_management_service.py


# ----------------------------------------------------------------------------- utils
def now_iso():
    return dt.datetime.now().astimezone().isoformat(timespec="seconds")


def utc_iso():
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def fmt_s(x):
    return "n/a" if x is None else f"{x:.2f} s"


def sha256_bytes(b):
    return hashlib.sha256(b).hexdigest()


def sha256_file(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def run(cmd, timeout=None, check=False):
    p = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, encoding="utf-8",
                       errors="replace", timeout=timeout)
    if check and p.returncode != 0:
        raise RuntimeError(f"{' '.join(cmd)} failed: {p.stderr.strip()[:400]}")
    return p


_compose = None


def dc(*args):
    """docker compose wrapper (plugin or legacy docker-compose)."""
    global _compose
    if _compose is None:
        _compose = ["docker", "compose"] if run(["docker", "compose", "version"]).returncode == 0 else ["docker-compose"]
    return _compose + list(args)


def read_const(relpath, name):
    """Read a string constant (API key) from the project sources instead of copying secrets into the kit."""
    try:
        txt = (ROOT / relpath).read_text(encoding="utf-8")
        m = re.search(rf'{name}\s*=\s*"([^"]+)"', txt)
        return m.group(1) if m else None
    except OSError:
        return None


API_KEY = os.environ.get("API_KEY") or read_const("TelegramParser.ServerPy/app.py", "API_KEY")
API_TOKEN = os.environ.get("API_TOKEN") or read_const("TelegramParser.ChannelAudience/app.py", "API_TOKEN")


class Resp:
    def __init__(self, status, body, elapsed, error=None):
        self.status, self.body, self.elapsed, self.error = status, body, elapsed, error

    @property
    def text(self):
        return (self.body or b"").decode("utf-8", errors="replace")

    @property
    def json(self):
        try:
            return json.loads(self.text)
        except ValueError:
            return {}


def http(method, url, body=None, headers=None, timeout=60):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    if body is not None:
        req.add_header("Content-Type", "application/json")
    for k, v in (headers or {}).items():
        req.add_header(k, v)
    t0 = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return Resp(r.status, r.read(), time.perf_counter() - t0)
    except urllib.error.HTTPError as e:
        return Resp(e.code, e.read(), time.perf_counter() - t0, f"HTTP {e.code}")
    except Exception as e:  # timeout, connection refused, ...
        return Resp(None, b"", time.perf_counter() - t0, f"{type(e).__name__}: {e}")


def api(method, path, body=None, timeout=60):
    return http(method, MGMT_URL + path, body, {"X-Api-Key": API_KEY or ""}, timeout)


def wait_ready(timeout=180):
    t0 = time.perf_counter()
    while time.perf_counter() - t0 < timeout:
        if http("GET", MGMT_URL + "/openapi.json", timeout=3).status == 200:
            return time.perf_counter() - t0
        time.sleep(1)
    return None


def wait_db(timeout=120):
    t0 = time.perf_counter()
    while time.perf_counter() - t0 < timeout:
        p = run(["docker", "exec", PG_CONTAINER, "pg_isready", "-U", PG_USER])
        if p.returncode == 0:
            return time.perf_counter() - t0
        time.sleep(1)
    return None


def psql(sql):
    p = run(["docker", "exec", "-i", PG_CONTAINER, "psql", "-U", PG_USER, "-d", PG_DB, "-X", "-A", "-t",
             "-F", "\t", "-c", sql])
    if p.returncode != 0:
        raise RuntimeError(f"psql error: {p.stderr.strip()[:500]}\nSQL: {sql}")
    return [line.split("\t") for line in p.stdout.splitlines() if line != ""]


class Db:
    """Resolves the real (case-sensitive) table/column names, then builds queries with quoted identifiers."""

    def __init__(self):
        tabs = [r[0] for r in psql("select table_name from information_schema.tables where table_schema='public'")]
        self.tables = tabs
        self.t = next((t for t in tabs if t.lower() == "comments"), None)
        if not self.t:
            raise RuntimeError(f"Table Comments not found. Tables in DB: {tabs}")
        cols = psql(f"select column_name, is_nullable, data_type from information_schema.columns "
                    f"where table_schema='public' and table_name='{self.t}' order by ordinal_position")
        self.cols = {c[0].lower(): c[0] for c in cols}
        self.col_info = {c[0]: (c[1], c[2]) for c in cols}
        self.T = f'"{self.t}"'

    def c(self, name):
        return f'"{self.cols[name.lower()]}"'

    def count(self, channel=None):
        w = f" where {self.c('ChannelUserName')} = '{channel.replace(chr(39), chr(39) * 2)}'" if channel else ""
        return int(psql(f"select count(*) from {self.T}{w}")[0][0])

    def dup_groups(self, channel=None):
        key = ", ".join(self.c(n) for n in ("ChannelUserName", "PostId", "CommentId"))
        w = f" where {self.c('ChannelUserName')} = '{channel.replace(chr(39), chr(39) * 2)}'" if channel else ""
        r = psql(f"select count(*), coalesce(sum(n-1),0) from (select count(*) n from {self.T}{w} "
                 f"group by {key} having count(*)>1) t")[0]
        return int(r[0]), int(r[1])


class Report:
    def __init__(self, outdir):
        self.dir = Path(outdir)
        self.dir.mkdir(parents=True, exist_ok=True)
        self.md = self.dir / "summary.md"

    def _w(self, text):
        print(text)
        with open(self.md, "a", encoding="utf-8") as f:
            f.write(text + "\n")

    def h(self, title):
        self._w(f"\n## {title}\n_{now_iso()}_\n")

    def p(self, text):
        self._w(text + "\n")

    def table(self, headers, rows):
        self._w("| " + " | ".join(headers) + " |")
        self._w("|" + "|".join("---" for _ in headers) + "|")
        for r in rows:
            self._w("| " + " | ".join(str(x).replace("|", "/").replace("\n", " ") for x in r) + " |")
        self._w("")

    def save(self, name, text, binary=False):
        path = self.dir / name
        if binary:
            path.write_bytes(text)
        else:
            path.write_text(text, encoding="utf-8")
        return path


def confirm(args, question):
    if args.yes:
        return True
    return input(f"{question} [type YES to continue]: ").strip() == "YES"


def get_creds():
    aid = os.environ.get("APP_ID") or input("Telegram app_id: ").strip()
    ahash = os.environ.get("APP_HASH") or getpass.getpass("Telegram app_hash: ").strip()
    return int(aid), ahash


def show_qr(link):
    print("\n  Scan this QR in Telegram: Settings -> Devices -> Link Desktop Device")
    try:
        import qrcode  # optional
        q = qrcode.QRCode(border=1)
        q.add_data(link)
        q.print_ascii(invert=True)
    except Exception:
        print("  (pip install qrcode  -> QR will be drawn in the console)")
    print(f"  link: {link}\n  Fallback: run the same login in the web UI (http://localhost:5002), "
          "the session is shared.\n")


def say(msg):
    print(f"  [{time.strftime('%H:%M:%S')}] {msg}", flush=True)


QR_WAIT = 40          # seconds to wait for a scan before asking for a fresh QR (Telegram QR tokens live ~30 s)
QR_ATTEMPTS = int(os.environ.get("QR_ATTEMPTS", "8"))


def auth_call(creds, interactive=True):
    """Same protocol as LoginForm.jsx, but the QR is regenerated every ~40 s because the app itself never
    refreshes it and Telegram answers AUTH_TOKEN_EXPIRED for an old token. Returns dict with status/qr/time info."""
    t0 = time.perf_counter()
    say("POST /qr/start ...")
    r = api("POST", "/api/telegram/qr/start", {"app_id": creds[0], "app_hash": creds[1]}, timeout=90)
    t_start = time.perf_counter() - t0
    say(f"/qr/start answered in {t_start:.1f} s (HTTP {r.status})")
    if r.status != 200:
        return dict(qr="?", status=f"error: {r.error or r.text[:100]}", t_start=t_start, t_total=t_start, sid=None, refreshed=0)
    d = r.json
    sid = d.get("sessionId")
    if d.get("status") == "authorized":
        return dict(qr="no", status=f"authorized ({d.get('username')})", t_start=t_start, t_total=t_start, sid=sid, refreshed=0)
    if not d.get("qrLink"):
        return dict(qr="?", status=f"unexpected: {r.text[:100]}", t_start=t_start, t_total=t_start, sid=sid, refreshed=0)
    if not interactive:
        return dict(qr="yes", status="qr_required (not scanned)", t_start=t_start, t_total=t_start, sid=sid, refreshed=0)
    link, st, attempt = d["qrLink"], None, 1
    while True:
        show_qr(link)
        say(f"QR #{attempt}: scan it NOW (valid ~30 s, waiting {QR_WAIT} s) ...")
        c = api("POST", "/api/telegram/qr/confirm", {"sessionId": sid}, timeout=QR_WAIT)
        st = c.json.get("status") if c.status == 200 else None
        say(f"/qr/confirm -> {st or c.error}")
        if st == "need_password":
            pw = getpass.getpass("  Telegram 2FA cloud password: ")
            pr = api("POST", "/api/telegram/qr/password", {"sessionId": sid, "password": pw}, timeout=60)
            st = pr.json.get("status", f"error {pr.error}")
            break
        if st in ("authorized", "error"):
            break
        if attempt >= QR_ATTEMPTS:
            break
        attempt += 1
        r2 = api("POST", "/api/telegram/qr/start", {"app_id": creds[0], "app_hash": creds[1]}, timeout=90)
        d2 = r2.json
        if d2.get("status") == "authorized":
            st = "authorized"
            break
        link = d2.get("qrLink") or link
    status = "authorized" if st == "authorized" else (st or "not confirmed")
    return dict(qr="yes", status=status, t_start=t_start, t_total=time.perf_counter() - t0, sid=sid, refreshed=attempt - 1)


def get_session(creds):
    r = auth_call(creds)
    if not r["status"].startswith("authorized"):
        raise SystemExit(f"Not authorized: {r['status']}. Run `auth` first.")
    return r["sid"]


def parse_csv(body):
    txt = body.decode("utf-8", errors="replace") if isinstance(body, (bytes, bytearray)) else body
    rows = list(csv.DictReader(io.StringIO(txt)))
    return rows


def keyset(rows):
    return {(r.get("ChannelUserName"), r.get("PostId"), r.get("CommentId")) for r in rows}


def sessions_listing():
    d = ROOT / "sessions"
    out = []
    if d.exists():
        for p in sorted(d.glob("*.session")):
            st = p.stat()
            out.append((p.name, st.st_size, dt.datetime.fromtimestamp(st.st_mtime).isoformat(timespec="seconds")))
    return out


# ----------------------------------------------------------------------------- env
def cmd_env(a, rep):
    rep.h("Environment")
    lines = []

    def add(k, v):
        lines.append(f"{k}: {v}")

    add("Host OS", platform.platform())
    add("Host CPU", cpu_name())
    add("Logical cores", os.cpu_count())
    add("Host RAM", ram_text())
    add("Docker", run(["docker", "--version"]).stdout.strip())
    add("Docker Compose", run(dc("version")).stdout.strip())
    try:
        add("PostgreSQL", psql("select version()")[0][0])
    except Exception as e:
        add("PostgreSQL", f"unavailable: {e}")
    wanted = ("fastapi", "uvicorn", "telethon", "sqlalchemy", "asyncpg", "aiohttp", "pandas", "numpy",
              "scikit-learn", "scipy", "networkx", "openpyxl")
    for svc in ("management-app", "channel-audience-app", "detection-app"):
        py = run(dc("exec", "-T", svc, "python", "--version"))
        fr = run(dc("exec", "-T", svc, "python", "-m", "pip", "freeze"))
        pk = [l for l in fr.stdout.splitlines() if l.split("==")[0].lower() in wanted]
        add(svc, (py.stdout.strip() or py.stderr.strip() or "container not running") + " | " + ", ".join(pk))
    g = run(["git", "rev-parse", "HEAD"])
    add("git commit", g.stdout.strip() or "n/a")
    add("git commit date", run(["git", "log", "-1", "--format=%cI"]).stdout.strip())
    dirty = [l for l in run(["git", "status", "--porcelain"]).stdout.splitlines() if l.strip()]
    add("git working tree", f"DIRTY ({len(dirty)} changed files) - commit before testing!" if dirty else "clean")
    add("Images", run(dc("images")).stdout.strip().replace("\n", " / "))
    txt = "\n".join(lines)
    rep.save("env.txt", txt)
    rep.p("```\n" + txt + "\n```")


def cpu_name():
    try:
        if os.name == "nt":
            p = run(["powershell", "-NoProfile", "-Command", "(Get-CimInstance Win32_Processor).Name"])
            return p.stdout.strip() or platform.processor()
        if Path("/proc/cpuinfo").exists():
            for l in Path("/proc/cpuinfo").read_text().splitlines():
                if l.startswith("model name"):
                    return l.split(":", 1)[1].strip()
        if sys.platform == "darwin":
            return run(["sysctl", "-n", "machdep.cpu.brand_string"]).stdout.strip()
    except Exception:
        pass
    return platform.processor() or "n/a"


def ram_text():
    try:
        if os.name == "nt":
            import ctypes

            class MS(ctypes.Structure):
                _fields_ = [("l", ctypes.c_ulong), ("m", ctypes.c_ulong), ("total", ctypes.c_ulonglong),
                            ("a", ctypes.c_ulonglong), ("b", ctypes.c_ulonglong), ("c", ctypes.c_ulonglong),
                            ("d", ctypes.c_ulonglong), ("e", ctypes.c_ulonglong), ("f", ctypes.c_ulonglong)]
            ms = MS()
            ms.l = ctypes.sizeof(MS)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(ms))
            return f"{ms.total / 2**30:.1f} GiB"
        if Path("/proc/meminfo").exists():
            kb = int(Path("/proc/meminfo").read_text().split()[1])
            return f"{kb / 2**20:.1f} GiB"
        if sys.platform == "darwin":
            return f"{int(run(['sysctl', '-n', 'hw.memsize']).stdout) / 2**30:.1f} GiB"
    except Exception:
        pass
    return "n/a"


# ----------------------------------------------------------------------------- 1. auth
def cmd_auth(a, rep):
    creds = get_creds()
    wanted = set(a.only.split(",")) if a.only else {"first", "repeat", "restart", "repeat2"}
    rep.h("1. Authorization and session persistence")
    rows = []
    rep.p("Session files at start: " + (", ".join(f"{n} ({s} B, {m})" for n, s, m in sessions_listing()) or "none"))
    prev_sid = None

    if "first" in wanted:
        if confirm(a, "Scenario 'first authorization' will STOP management-app and MOVE existing sessions/*.session "
                      "to sessions/_backup_<time>/ (nothing is deleted). Continue?"):
            say("stopping management-app ...")
            run(dc("stop", "management-app"), check=True)
            bk = ROOT / "sessions" / f"_backup_{dt.datetime.now():%Y%m%d_%H%M%S}"
            bk.mkdir(parents=True, exist_ok=True)
            for p in (ROOT / "sessions").glob("*.session*"):
                shutil.move(str(p), str(bk / p.name))
            say(f"session moved to {bk.name}; starting management-app ...")
            run(dc("start", "management-app"), check=True)
            say(f"waiting for API to become ready (up to 180 s) ...")
            rd = wait_ready()
            say(f"API ready after {fmt_s(rd)}")
            r = auth_call(creds)
            rows.append(("First authorization (no session file)", r["qr"], r["status"],
                         f"start call {fmt_s(r['t_start'])}; total incl. manual scan {fmt_s(r['t_total'])}",
                         f"sessionId={r['sid']}; QR regenerated {r['refreshed']} time(s); API ready {fmt_s(rd)} after start"))
            prev_sid = r["sid"]
    if "repeat" in wanted:
        r = auth_call(creds)
        rows.append(("Repeat login without restart (/qr/start)", r["qr"], r["status"], fmt_s(r["t_total"]),
                     f"sessionId same as previous: {r['sid'] == prev_sid}" if prev_sid else f"sessionId={r['sid']}"))
        prev_sid = r["sid"]
    if "restart" in wanted:
        t0 = time.perf_counter()
        run(dc("restart", "management-app"), check=True)
        t_restart = time.perf_counter() - t0
        t_ready = wait_ready()
        r = auth_call(creds)
        rows.append(("After management-app restart", r["qr"], r["status"], fmt_s(r["t_total"]),
                     f"container restart {fmt_s(t_restart)}, API ready after {fmt_s(t_ready)}; "
                     f"sessionId same as before restart: {r['sid'] == prev_sid}"))
        prev_sid = r["sid"]
    if "repeat2" in wanted:
        r = auth_call(creds)
        rows.append(("Repeat /qr/start after restart", r["qr"], r["status"], fmt_s(r["t_total"]),
                     f"sessionId same as previous: {r['sid'] == prev_sid}"))
    rep.table(["Scenario", "QR required", "Status", "Time", "Notes"], rows)
    rep.p("Session files at end: " + (", ".join(f"{n} ({s} B, {m})" for n, s, m in sessions_listing()) or "none"))


# ----------------------------------------------------------------------------- 2. collect
def do_collect(creds, sid, channel, posts, comments, country, timeout):
    qs = urllib.parse.urlencode({"sessionId": sid, "posts": posts, "comments": comments, "country": country})
    return api("GET", f"/api/telegram/comments/channel/{urllib.parse.quote(channel)}?{qs}", timeout=timeout)


def cmd_collect(a, rep):
    db = Db()
    creds = get_creds()
    sid = get_session(creds)
    rep.h(f"2. Repeated / incremental collection: {a.channel}, posts={a.posts}, comments={a.comments}")
    rows, prev = [], None
    for i in range(1, a.runs + 1):
        b_all, b_ch = db.count(), db.count(a.channel)
        started = now_iso()
        r = do_collect(creds, sid, a.channel, a.posts, a.comments, a.country, a.timeout)
        recs = parse_csv(r.body) if r.status == 200 else []
        a_all, a_ch = db.count(), db.count(a.channel)
        new = a_ch - b_ch
        dg, dsur = db.dup_groups(a.channel)
        fname = f"collect_{a.label}_run{i}.csv"
        rep.save(fname, r.body or b"", binary=True)
        keys = keyset(recs)
        diff = "" if prev is None else f"vs previous run: +{len(keys - prev)} keys, -{len(prev - keys)} keys"
        rows.append((f"{a.label}#{i}", len(recs), new, len(recs) - new,
                     f"{a_all} (channel: {a_ch})", fmt_s(r.elapsed),
                     r.status if r.status else r.error, dg, sha256_file(rep.dir / fname)[:16], started,
                     len(keys) != len(recs) and f"CSV has {len(recs) - len(keys)} repeated keys" or diff or "-"))
        prev = keys
        print(f"  run {i}: received={len(recs)} new={new} elapsed={r.elapsed:.1f}s")
    rep.table(["Run", "Received", "New inserted", "Already existing", "DB total", "Runtime", "HTTP",
               "Duplicate key groups (channel)", "CSV sha256[:16]", "Started", "Notes"], rows)
    rep.p("`New inserted` = growth of DB rows for this channel; `Already existing` = Received - New inserted "
          "(API returns only CSV, no counters). Empty CSV with HTTP 200 means: unknown session or entity is not a Channel.")


# ----------------------------------------------------------------------------- 3. completeness
def cmd_completeness(a, rep):
    db = Db()
    where = f" where {db.c('ChannelUserName')} = '{a.channel}'" if a.channel else ""
    rep.h("3. Data completeness" + (f" (channel {a.channel})" if a.channel else " (whole table)"))
    total = int(psql(f"select count(*) from {db.T}{where}")[0][0])
    rows = [("Total records", total, "", "")]
    for col in ("ChannelUserName", "PostId", "CommentId", "CommentDate", "SenderId", "CommentText"):
        cc = db.c(col)
        text = db.col_info[db.cols[col.lower()]][1] == "text"
        cond = f"{cc} is not null" + (f" and {cc} <> ''" if text else "")
        ok = int(psql(f"select count(*) from {db.T}{where}" + (" and " if where else " where ") + cond)[0][0])
        nullable = db.col_info[db.cols[col.lower()]][0]
        rows.append((col, ok, total - ok, f"column nullable={nullable}"))
    m1 = int(psql(f"select count(*) from {db.T}{where}" + (" and " if where else " where ") + f"{db.c('SenderId')} = -1")[0][0])
    dg, dsur = db.dup_groups(a.channel)
    rows.append(("SenderId = -1 (unknown author)", m1, "", ""))
    rows.append(("Duplicate natural keys (groups)", dg, "", f"surplus rows: {dsur}"))
    ext = psql(f"select count(distinct {db.c('ChannelUserName')}), count(distinct {db.c('SenderId')}), "
               f"count(distinct ({db.c('ChannelUserName')},{db.c('PostId')})), min({db.c('CommentDate')}), "
               f"max({db.c('CommentDate')}) from {db.T}{where}")[0]
    rows.append(("Distinct channels / senders / posts", f"{ext[0]} / {ext[1]} / {ext[2]}", "", f"dates {ext[3]} .. {ext[4]}"))
    rep.table(["Field", "Filled / value", "Missing", "Notes"], rows)
    with open(rep.dir / "completeness.csv", "w", newline="", encoding="utf-8") as f:
        csv.writer(f).writerows([("field", "filled", "missing", "notes"), *rows])
    rep.p("Country distribution: " + ", ".join(f"{r[0]}={r[1]}" for r in psql(
        f"select {db.c('Country')}, count(*) from {db.T}{where} group by 1 order by 2 desc")))


# ----------------------------------------------------------------------------- 4/5. provenance + storage
def scan_repo(patterns):
    hits = {p: [] for p in patterns}
    for base in ("TelegramParser.ServerPy",):
        for f in (ROOT / base).rglob("*"):
            if f.suffix in (".py", ".sql") and f.is_file():
                txt = f.read_text(encoding="utf-8", errors="ignore")
                for p in patterns:
                    if re.search(p, txt, re.I):
                        hits[p].append(f.name)
    return hits


def implementation_status(rep, db):
    tables = db.tables if db else []
    cols = list(db.cols.values()) if db else []
    hits = scan_repo([r"hashlib|sha256|sha512", r"audit", r"\bworm\b", r"collection_id|run_id", r"provenance|version"])
    compose = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    ro = ":ro" in compose
    out_dir = ROOT / "output-management"
    raw_files = [p.name for p in out_dir.rglob("*") if p.is_file()] if out_dir.exists() else []
    uniq = []
    if db:
        uniq = [r[0] for r in psql(f"select indexdef from pg_indexes where tablename='{db.t}' and indexdef ilike '%unique%'")]
    hist_tbl = [t for t in tables if re.search(r"run|collect|history|audit|version|hash", t, re.I)]
    rows = [
        ("Persistent DB volume (pg_data)", "implemented" if "pg_data:/var/lib/postgresql/data" in compose else "not implemented", "docker-compose.yml"),
        ("Persistent Telegram session (./sessions)", "implemented" if "./sessions:/app/sessions" in compose else "not implemented", "docker-compose.yml"),
        ("RAW storage", "not implemented" if not raw_files else "partially implemented",
         f"output-management/ files: {len(raw_files)}; only parsed rows are stored in Comments"),
        ("WORM / read-only storage", "implemented" if ro else "not implemented", "no ':ro' volumes in docker-compose.yml" if not ro else ":ro volume found"),
        ("Hash of RAW / exports", "not implemented" if not hits[r"hashlib|sha256|sha512"] else "check code", f"hashlib/sha* in ServerPy: {hits[r'hashlib|sha256|sha512'] or 'none'}"),
        ("Audit log", "not implemented" if not hits[r"audit"] and not [t for t in tables if 'audit' in t.lower()] else "check code", f"tables: {hist_tbl or 'none'}"),
        ("History / versioning of repeated collections", "not implemented" if not hist_tbl and not hits[r"collection_id|run_id"] else "check code",
         f"no run/collection table; Comments columns: {', '.join(cols)}"),
        ("collection_id / provenance fields", "not implemented" if not hits[r"collection_id|run_id"] else "check code", "no such column/field"),
        ("Unique key (Channel, Post, Comment) in DB",
         "implemented" if any("commentid" in u.lower() for u in uniq) else "not implemented (application-level check only)",
         f"unique indexes on Comments: {uniq or 'none'}"),
    ]
    rep.table(["Capability", "Status", "Evidence"], rows)


def zip_parts(path):
    with zipfile.ZipFile(path) as z:
        return {n: sha256_bytes(z.read(n)) for n in z.namelist()}


def cmd_provenance(a, rep):
    db = Db()
    rep.h("4./5. Hash / provenance / versioning / storage capabilities")
    implementation_status(rep, db)
    creds = get_creds()
    _ = get_session(creds)
    top = [int(r[0]) for r in psql(f"select {db.c('SenderId')} from {db.T} where {db.c('SenderId')} <> -1 "
                                   f"group by 1 order by count(*) desc limit {a.senders}")]
    body = {"senderIds": top, "country": "Both"}
    exports = []
    for i in (1, 2):
        t = utc_iso()
        r = api("POST", "/api/telegram/comments/export_excel", body, timeout=600)
        p = rep.save(f"export_{i}.xlsx", r.body or b"", binary=True)
        exports.append((t, r.status, p))
        time.sleep(2)
    (t1, s1, p1), (t2, s2, p2) = exports
    h1, h1b, h2 = sha256_file(p1), sha256_file(p1), sha256_file(p2)
    try:
        parts1, parts2 = zip_parts(p1), zip_parts(p2)
        differ = [n for n in parts1 if parts1.get(n) != parts2.get(n)]
    except Exception as e:
        differ = [f"not comparable (HTTP {s1}/{s2}: {e})"]
    try:
        import openpyxl
        ws = openpyxl.load_workbook(p1).active
        nrec = ws.max_row - 1
    except Exception:
        nrec = "n/a (openpyxl not installed)"
    commit = run(["git", "rev-parse", "HEAD"]).stdout.strip()
    dirty = bool(run(["git", "status", "--porcelain"]).stdout.strip())
    rep.table(["Field", "Value", "Provided by"], [
        ("collection_id", "not implemented yet", "system"),
        ("channel(s)", "several (export by SenderId)", "-"),
        ("collected_at", "not stored (only CommentDate from Telegram); export time " + t1, "kit"),
        ("parameters posts/comments", "not stored", "system"),
        ("records in export", nrec, "kit"),
        ("system version / commit", f"not exposed by API; git HEAD {commit}{' (dirty tree)' if dirty else ''}", "kit (git)"),
        ("SHA-256 of export_1.xlsx", h1, "kit (external)"),
        ("SHA-256 re-check of same file", f"{h1b} -> {'MATCH' if h1 == h1b else 'MISMATCH'}", "kit (external)"),
        ("SHA-256 of a fresh re-export (same query)", f"{h2} -> {'MATCH' if h1 == h2 else 'DIFFERENT'}", "kit (external)"),
        ("ZIP parts that differ between exports", ", ".join(differ) or "none", "kit"),
    ])
    rep.p(f"Export senders: {top}. Excel files embed a creation timestamp in docProps/core.xml, so byte-level "
          "hashes of two exports usually differ even when the data is identical; if `differ` lists only "
          "docProps parts, the data content is identical.")


# ----------------------------------------------------------------------------- 5. restart
def cmd_restart(a, rep):
    db = Db()
    creds = get_creds()
    sid = get_session(creds)
    rep.h("5. Restart / persistence")
    if not confirm(a, "This runs `docker compose down` (WITHOUT -v, volumes are kept) and `up -d`. Continue?"):
        return
    r1 = do_collect(creds, sid, a.channel, a.posts, a.comments, a.country, a.timeout)
    n1 = len(parse_csv(r1.body))
    cnt_before = db.count()
    sess_before = sessions_listing()
    rep.save("compose_ps_before.txt", run(dc("ps", "-a")).stdout)
    t0 = time.perf_counter()
    run(dc("down"), check=True)
    run(dc("up", "-d"), check=True)
    ready = wait_ready(300)
    dbready = wait_db()
    t_up = time.perf_counter() - t0
    rep.save("compose_ps_after.txt", run(dc("ps", "-a")).stdout)
    db = Db()
    cnt_after = db.count()
    sess_after = sessions_listing()
    t1 = time.perf_counter()
    r = auth_call(creds, interactive=False)
    restored = r["status"].startswith("authorized") and r["qr"] == "no"
    sid2 = r["sid"]
    c0 = db.count(a.channel)
    r2 = do_collect(creds, sid2, a.channel, a.posts, a.comments, a.country, a.timeout)
    n2 = len(parse_csv(r2.body)) if r2.status == 200 else 0
    c1 = db.count(a.channel)
    rep.table(["DB persisted", "Session restored", "Collection after restart", "Result"], [(
        f"{'yes' if cnt_after == cnt_before else 'NO'} (rows {cnt_before} -> {cnt_after})",
        f"{'yes' if restored else 'NO'} ({r['status']}, /qr/start {fmt_s(r['t_total'])}; session files before/after: "
        f"{[x[0] + ':' + str(x[1]) for x in sess_before]} / {[x[0] + ':' + str(x[1]) for x in sess_after]})",
        f"HTTP {r2.status}, received {n2} (before restart: {n1}), new inserted {c1 - c0}, {fmt_s(r2.elapsed)}",
        "OK" if cnt_after == cnt_before and restored and r2.status == 200 else "CHECK")])
    rep.p(f"Stack came back after {fmt_s(t_up)} (API ready: {fmt_s(ready)}, DB ready: {fmt_s(dbready)}). "
          "Static storage capability table: run `provenance`.")


# ----------------------------------------------------------------------------- 6. perf
FLOOD_RE = re.compile(r"flood|wait of \d+ seconds|FloodWait|Traceback|Exception|Error", re.I)


def cmd_perf(a, rep):
    db = Db()
    creds = get_creds()
    sid = get_session(creds)
    sizes = [int(x) for x in a.sizes.split(",")]
    worst = sum(s * a.comments * SLEEP_PER_ITEM + s * SLEEP_PER_ITEM for s in sizes)
    print(f"Worst case (every post has >= {a.comments} comments, 0.5 s pause per item): ~{worst / 60:.0f} min total. "
          "Typical runs are shorter because many posts have fewer comments.")
    if not confirm(a, "Start performance runs?"):
        return
    rep.h(f"6. Collection performance: {a.channel}, comments={a.comments}")
    rows = []
    for n in sizes:
        since = utc_iso()
        b = db.count(a.channel)
        r = do_collect(creds, sid, a.channel, n, a.comments, a.country, a.timeout)
        recs = parse_csv(r.body) if r.status == 200 else []
        new = db.count(a.channel) - b
        logs = run(dc("logs", "--no-color", "--timestamps", "--since", since, "management-app")).stdout
        rep.save(f"perf_{n}_management.log", logs)
        flood = sorted({l.strip()[:160] for l in logs.splitlines() if FLOOD_RE.search(l)
                        and "INSERT" not in l and "SELECT" not in l})[:5]
        err = r.error or ("" if r.status == 200 else f"HTTP {r.status}")
        posts_done = len({x.get("PostId") for x in recs})
        rep.save(f"perf_{n}.csv", r.body or b"", binary=True)
        rows.append((n, f"{posts_done} (posts that returned >=1 comment)", len(recs), new, fmt_s(r.elapsed),
                     f"{len(recs) / r.elapsed:.2f}" if r.elapsed and recs else "0",
                     (err + " | " if err else "") + ("; ".join(flood) if flood else "none in logs")))
        print(f"  {n} posts: {len(recs)} comments in {r.elapsed:.0f}s  {err}")
        if r.status != 200 and not a.continue_on_error:
            rep.p(f"Stopped after failure at {n} posts (result is itself a finding).")
            break
    rep.table(["Posts requested", "Posts processed", "Comments collected", "New rows", "Runtime", "comments/sec",
               "Errors / FloodWait"], rows)
    rep.p("`Posts processed` is derived from the CSV (posts without comments leave no trace); the API does not "
          "report how many posts were iterated. FloodWait shorter than 60 s is handled silently inside Telethon "
          "(it just sleeps) and only shows up as a longer runtime.")


# ----------------------------------------------------------------------------- 7. async analytics
TS_RE = re.compile(r"(\d{4}-\d\d-\d\d)T(\d\d:\d\d:\d\d)(\.\d+)?Z")


def parse_ts(line):
    m = TS_RE.search(line)
    if not m:
        return None
    frac = (m.group(3) or ".0")[1:7].ljust(6, "0")
    return dt.datetime.fromisoformat(f"{m.group(1)}T{m.group(2)}.{frac}+00:00")


def latest_result(base):
    r = http("GET", base + "/results", headers={"ApiToken": API_TOKEN or ""}, timeout=10)
    d = r.json if r.status == 200 else {}
    return d.get("folder") or d.get("latest_run"), d.get("files") or []


def cmd_async(a, rep):
    creds = get_creds()
    sid = get_session(creds)
    rep.h("7. Asynchronous analytics timeline")
    before = {"audience": latest_result(AUDIENCE_URL)[0], "detection": latest_result(DETECT_URL)[0]}
    t0_dt = dt.datetime.now(dt.timezone.utc)
    logf = open(rep.dir / "async_compose.log", "w", encoding="utf-8")
    lp = subprocess.Popen(dc("logs", "-f", "--no-color", "--timestamps", "--since", t0_dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
                             "management-app", "detection-app", "channel-audience-app"),
                          cwd=ROOT, stdout=logf, stderr=subprocess.STDOUT, text=True)
    time.sleep(2)
    r = do_collect(creds, sid, a.channel, a.posts, a.comments, a.country, a.timeout)
    t_resp = dt.datetime.now(dt.timezone.utc)
    seen = {}
    deadline = time.time() + a.wait_minutes * 60
    while time.time() < deadline and len(seen) < 2:
        for name, base in (("audience", AUDIENCE_URL), ("detection", DETECT_URL)):
            if name in seen:
                continue
            folder, files = latest_result(base)
            if folder and folder != before[name] and ("done.txt" in files or "error.log" in files):
                seen[name] = (dt.datetime.now(dt.timezone.utc), folder, "error.log" in files)
        time.sleep(5)
    time.sleep(3)
    lp.terminate()
    logf.close()
    lines = (rep.dir / "async_compose.log").read_text(encoding="utf-8", errors="replace").splitlines()
    ev = []
    for l in lines:
        ts = parse_ts(l)
        if not ts:
            continue
        svc = "management" if "management" in l.split("|")[0] else ("detection" if "detection" in l.split("|")[0] else "audience")
        if svc == "management" and "update_sender_cross_country_statistics" in l:
            ev.append((ts, svc, "statistics SQL executed"))
        elif svc == "management" and l.rstrip().endswith("COMMIT"):
            ev.append((ts, svc, "COMMIT"))
        elif "POST /analyze" in l:
            ev.append((ts, svc, "/analyze received"))
        elif "StatisticsUpdateWorker" in l or "Data analysis POST" in l:
            ev.append((ts, svc, l.split("|", 1)[-1].strip()[:80]))
        elif svc == "management" and "GET /api/telegram/comments/channel" in l:
            ev.append((ts, svc, "collection HTTP response logged"))
    ev.sort()
    stats = [e for e in ev if e[2] == "statistics SQL executed"]
    commits = [e for e in ev if e[2] == "COMMIT"]
    dur = []
    for s in stats:
        c = next((x for x in commits if x[0] >= s[0]), None)
        dur.append((c[0] - s[0]).total_seconds() if c else None)
    analyze = {k: [e for e in ev if e[1] == k and e[2] == "/analyze received"] for k in ("detection", "audience")}
    t_end = max([v[0] for v in seen.values()] + [t_resp])

    def sec(x, y):
        return "n/a" if not x or not y else f"{(y - x).total_seconds():.2f} s"
    timeline = "\n".join(f"{(e[0] - t0_dt).total_seconds():9.2f}s  {e[1]:11s} {e[2]}" for e in ev)
    rep.save("async_timeline.txt", f"collection started (t=0) {t0_dt.isoformat()}\n"
                                   f"collection response      {(t_resp - t0_dt).total_seconds():.2f}s  HTTP {r.status}\n" + timeline)
    rep.table(["Collection response", "Statistics update", "Analytics", "Total"], [(
        f"{fmt_s(r.elapsed)} (HTTP {r.status}, {len(parse_csv(r.body)) if r.status == 200 else 0} rows)",
        (f"{len(stats)} execution(s); durations {', '.join('n/a' if d is None else f'{d:.2f}s' for d in dur)}; "
         f"first started {sec(t_resp, stats[0][0]) if stats else 'n/a'} after response"),
        "; ".join(f"{k}: /analyze x{len(analyze[k])}, finished {sec(analyze[k][0][0] if analyze[k] else t_resp, v[0])} after "
                  f"{'/analyze' if analyze[k] else 'response'} ({'ERROR' if v[2] else 'done'}, folder {v[1]}, poll resolution 5 s)"
                  for k, v in seen.items()) or f"not finished within {a.wait_minutes} min",
        sec(t0_dt, t_end))])
    rep.p("Event timeline (raw, seconds from collection start):\n```\n" + timeline + "\n```")
    rep.p("Note: the worker's own INFO messages are not visible unless logging is configured; the timeline uses the "
          "SQLAlchemy echo (`update_sender_cross_country_statistics()`, `COMMIT`) and uvicorn access lines instead.")


# ----------------------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", help="results directory (default testkit/results/<date>)")
    ap.add_argument("--yes", action="store_true", help="do not ask confirmations")
    sub = ap.add_subparsers(dest="cmd", required=True)

    def add(name, fn, **kw):
        p = sub.add_parser(name, **kw)
        p.set_defaults(fn=fn)
        return p

    add("env", cmd_env, help="versions, OS, CPU, RAM, commit")
    p = add("auth", cmd_auth, help="scenario 1")
    p.add_argument("--only", help="comma list: first,repeat,restart,repeat2")

    def chan(p, posts=50, comments=100):
        p.add_argument("--channel", required=True, help="public channel username exactly as typed in the UI")
        p.add_argument("--posts", type=int, default=posts)
        p.add_argument("--comments", type=int, default=comments)
        p.add_argument("--country", default="UK", choices=["UK", "RU"])
        p.add_argument("--timeout", type=int, default=14400, help="HTTP read timeout, seconds")
    p = add("collect", cmd_collect, help="scenario 2")
    chan(p)
    p.add_argument("--runs", type=int, default=2)
    p.add_argument("--label", default="run", help="use e.g. 'later' for a 3rd run done days after")
    p = add("completeness", cmd_completeness, help="scenario 3")
    p.add_argument("--channel", help="limit to one channel (default: whole table)")
    p = add("provenance", cmd_provenance, help="scenarios 4 + storage capability table")
    p.add_argument("--senders", type=int, default=5)
    p = add("restart", cmd_restart, help="scenario 5")
    chan(p, 10, 20)
    p = add("perf", cmd_perf, help="scenario 6")
    chan(p)
    p.add_argument("--sizes", default="10,50,100,250")
    p.add_argument("--continue-on-error", action="store_true", help="do not stop after the first failed run")
    p = add("async", cmd_async, help="scenario 7")
    chan(p, 10, 20)
    p.add_argument("--wait-minutes", type=int, default=30)

    a = ap.parse_args()
    if not API_KEY:
        sys.exit("API_KEY not found: set env API_KEY or run from the repository root.")
    out = a.out or (ROOT / "testkit" / "results" / dt.datetime.now().strftime("%Y%m%d"))
    a.fn(a, Report(out))
    print(f"\nResults folder: {out}")


if __name__ == "__main__":
    main()
