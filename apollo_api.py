import base64, hashlib, html, json, os, secrets, sqlite3, time
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlparse

DB_URL = os.environ.get("DATABASE_URL", "").strip()
DB_PATH = os.environ.get("APOLLO_DB", "apollo.db")
USE_PG = DB_URL.startswith("postgres")
if USE_PG:
    import psycopg2

SESSIONS = {}
SERVERS = {}
GH_BASE = "https://github.com"

def get_conn():
    return psycopg2.connect(DB_URL) if USE_PG else sqlite3.connect(DB_PATH)

def init_storage():
    conn = get_conn(); cur = conn.cursor()
    id_col = "SERIAL PRIMARY KEY" if USE_PG else "INTEGER PRIMARY KEY AUTOINCREMENT"
    ts_col = "BIGINT" if USE_PG else "INTEGER"
    cur.execute(f"CREATE TABLE IF NOT EXISTS users (username TEXT PRIMARY KEY, passhash TEXT, created_at {ts_col}, skin_b64 TEXT, bio TEXT)")
    cur.execute(f"CREATE TABLE IF NOT EXISTS forum_threads (id {id_col}, title TEXT, author TEXT, body TEXT, created_at {ts_col})")
    cur.execute(f"CREATE TABLE IF NOT EXISTS forum_replies (id {id_col}, thread_id INTEGER, author TEXT, body TEXT, created_at {ts_col})")
    conn.commit(); cur.close(); conn.close()

def hash_pw(pw):
    return hashlib.sha256(("apollo_salt_" + pw).encode("utf-8")).hexdigest()

def esc(s):
    return html.escape(str(s or ""))

def fmt_time(ts):
    return datetime.fromtimestamp(int(ts or 0), tz=timezone.utc).strftime("%Y-%m-%d %H:%M UTC")

def page_shell(title, body_html, user=None, msg="", is_err=False):
    color = "#ff5c5c" if is_err else "#ebb234"
    banner = f'\x3cdiv style="padding:10px;margin-bottom:14px;border:1px solid {color};color:{color};border-radius:6px;"\x3e{esc(msg)}\x3c/div\x3e' if msg else ""
    auth_nav = f'\x3ca href="/player/{esc(user)}"\x3e{esc(user)}\x3c/a\x3e \x3ca href="/skin"\x3eSkin\x3c/a\x3e \x3ca href="/logout"\x3eLogout\x3c/a\x3e' if user else '\x3ca href="/login"\x3eSign In\x3c/a\x3e \x3ca href="/register"\x3eRegister\x3c/a\x3e \x3ca href="/skin"\x3eSkin\x3c/a\x3e'
    return f"""\x3c!DOCTYPE html\x3e\x3chtml\x3e\x3chead\x3e\x3cmeta charset="utf-8"\x3e\x3cmeta name="viewport" content="width=device-width,initial-scale=1"\x3e
\x3ctitle\x3e{esc(title)} - ClassiCube Apollo\x3c/title\x3e\x3cstyle\x3e
body{{background:#121622;color:#f0f4ff;font-family:sans-serif;margin:0;padding:0}}
.nav{{background:#181e30;border-bottom:1px solid #262e44;padding:12px 16px;display:flex;flex-wrap:wrap;gap:12px;align-items:center}}
.brand{{color:#ebb234;font-weight:bold;font-size:17px;text-decoration:none;margin-right:auto}}
.nav a{{color:#f0f4ff;text-decoration:none;font-size:13px}} .nav a:hover{{color:#ebb234}}
.wrap{{max-width:680px;margin:18px auto;padding:0 14px}}
.card{{background:#1e2436;border:1px solid #262e44;border-radius:10px;padding:18px;margin-bottom:16px}}
h1,h2{{color:#ebb234;margin:0 0 10px}} h1{{font-size:21px}} h2{{font-size:17px}}
label{{display:block;font-size:13px;margin:10px 0 4px}}
input,textarea{{width:100%;box-sizing:border-box;padding:9px;border-radius:6px;border:1px solid #384366;background:#121622;color:#fff;font-family:inherit}}
button,.btn{{display:inline-block;margin-top:10px;padding:9px 14px;border:none;border-radius:6px;background:#ebb234;color:#121622;font-weight:bold;cursor:pointer;text-decoration:none;font-size:13px}}
.row{{padding:10px 0;border-bottom:1px solid #262e44}} .row:last-child{{border-bottom:none}}
.muted{{color:#9aa5c4;font-size:12px}} a{{color:#ebb234;text-decoration:none}}
.skin-box{{width:48px;height:48px;image-rendering:pixelated;border:1px solid #384366;border-radius:6px;background:#121622}}
\x3c/style\x3e\x3c/head\x3e\x3cbody\x3e
\x3cdiv class="nav"\x3e\x3ca class="brand" href="/"\x3e★ ClassiCube Apollo\x3c/a\x3e
\x3ca href="/"\x3eHome\x3c/a\x3e\x3ca href="/servers"\x3eServers\x3c/a\x3e\x3ca href="/players"\x3ePlayers\x3c/a\x3e\x3ca href="/forum"\x3eForums\x3c/a\x3e\x3ca href="/downloads"\x3eDownloads\x3c/a\x3e{auth_nav}\x3c/div\x3e
\x3cdiv class="wrap"\x3e{banner}{body_html}\x3c/div\x3e\x3c/body\x3e\x3c/html\x3e""".encode("utf-8")

def render_home(user=None, msg="", is_err=False):
    conn = get_conn(); cur = conn.cursor()
    cur.execute("SELECT COUNT(*) FROM users"); u_cnt = cur.fetchone()[0]
    cur.execute("SELECT id, title, author, created_at FROM forum_threads ORDER BY id DESC LIMIT 5")
    recent = "".join([f'\x3cdiv class="row"\x3e\x3ca href="/forum/thread/{t[0]}"\x3e\x3cb\x3e{esc(t[1])}\x3c/b\x3e\x3c/a\x3e \x3cspan class="muted"\x3eby {esc(t[2])} • {fmt_time(t[3])}\x3c/span\x3e\x3c/div\x3e' for t in cur.fetchall()]) or '\x3cdiv class="muted"\x3eNo forum threads yet.\x3c/div\x3e'
    cur.close(); conn.close()
    cta = f'\x3ca class="btn" href="/player/{esc(user)}"\x3eMy Profile\x3c/a\x3e \x3ca class="btn" href="/skin"\x3eUpload Skin\x3c/a\x3e \x3ca class="btn" href="/downloads"\x3eDownload Game\x3c/a\x3e' if user else '\x3ca class="btn" href="/register"\x3eCreate Account\x3c/a\x3e \x3ca class="btn" href="/login"\x3eSign In\x3c/a\x3e \x3ca class="btn" href="/downloads"\x3eDownload Game\x3c/a\x3e'
    body = f"""\x3cdiv class="card"\x3e\x3ch1\x3eWelcome to ClassiCube Apollo\x3c/h1\x3e
\x3cp\x3eCustom sandbox multiplayer client & MCGalaxy network for Windows and Android.\x3c/p\x3e{cta}
\x3cdiv class="muted" style="margin-top:14px"\x3eRegistered Players: {u_cnt} | Live Servers: {len(SERVERS)}\x3c/div\x3e\x3c/div\x3e
\x3cdiv class="card"\x3e\x3ch2\x3eRecent Forum Discussions\x3c/h2\x3e{recent}\x3c/div\x3e"""
    return page_shell("Home", body, user, msg, is_err)

class ApolloHandler(BaseHTTPRequestHandler):
    def send_json(self, obj, status=200, cookie=None):
        body = json.dumps(obj).encode("utf-8")
        self.send_response(status); self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(body)))
        if cookie: self.send_header("Set-Cookie", cookie)
        self.end_headers(); self.wfile.write(body)

    def send_html(self, html_bytes, status=200, cookie=None):
        self.send_response(status); self.send_header("Content-Type", "text/html; charset=utf-8"); self.send_header("Content-Length", str(len(html_bytes)))
        if cookie: self.send_header("Set-Cookie", cookie)
        self.end_headers(); self.wfile.write(html_bytes)

    def redirect(self, loc, cookie=None):
        self.send_response(302); self.send_header("Location", loc)
        if cookie: self.send_header("Set-Cookie", cookie)
        self.end_headers()

    def get_session_user(self):
        for part in self.headers.get("Cookie", "").split(";"):
            part = part.strip()
            if part.startswith("apollo_sid="): return SESSIONS.get(part.split("=", 1)[1])
        return None

    def do_GET(self):
        path = urlparse(self.path).path.rstrip("/") or "/"
        p = "%s" if USE_PG else "?"
        user = self.get_session_user()
        if path == "/api/login":
            self.send_json({"username": user, "authenticated": user is not None, "token": secrets.token_hex(16), "errors": []})
        elif path == "/api/servers":
            now = int(time.time())
            for k in [k for k, v in SERVERS.items() if now - v.get("last_hb", now) > 120]: del SERVERS[k]
            req_ip = self.headers.get("X-Forwarded-For", self.client_address[0]).split(",")[0].strip()
            out = [{"hash": s["hash"], "name": s["name"], "ip": ("127.0.0.1" if req_ip == s["ip"] else s["ip"]), "port": s["port"], "mppass": s["mppass"], "players": s["players"], "maxplayers": s["maxplayers"], "software": s["software"], "featured": s.get("featured", False), "uptime": max(1, now - s["start_time"]), "country_abbr": s.get("country_abbr", "RU")} for s in SERVERS.values()]
            self.send_json({"servers": out})
        elif path.startswith("/api/server/"):
            s = SERVERS.get(path.split("/")[-1])
            if not s: return self.send_json({"servers": []})
            req_ip = self.headers.get("X-Forwarded-For", self.client_address[0]).split(",")[0].strip()
            self.send_json({"servers": [{"hash": s["hash"], "name": s["name"], "ip": ("127.0.0.1" if req_ip == s["ip"] else s["ip"]), "port": s["port"], "mppass": s["mppass"], "players": s["players"], "maxplayers": s["maxplayers"], "software": s["software"], "uptime": 60, "country_abbr": "RU"}]})
        elif path.startswith("/skin/") and path.endswith(".png"):
            uname = os.path.basename(path)[:-4].lower()
            conn = get_conn(); cur = conn.cursor()
            cur.execute(f"SELECT skin_b64 FROM users WHERE LOWER(username)={p}", (uname,))
            row = cur.fetchone(); cur.close(); conn.close()
            if row and row[0]:
                png = base64.b64decode(row[0])
                self.send_response(200); self.send_header("Content-Type", "image/png"); self.send_header("Content-Length", str(len(png))); self.end_headers(); self.wfile.write(png)
            else:
                self.send_response(404); self.end_headers()
        elif path.endswith("/builds.json") or path == "/builds.json":
            ts = time.time(); self.send_json({"latest_ts": ts, "release_ts": ts, "release_version": "1.4.0"})
        elif path == "/logout":
            self.redirect("/", cookie="apollo_sid=; Path=/; Max-Age=0")
        elif path == "/login":
            body = '\x3cdiv class="card"\x3e\x3ch1\x3eSign In\x3c/h1\x3e\x3cform method="POST" action="/web/login"\x3e\x3clabel\x3eUsername\x3c/label\x3e\x3cinput type="text" name="username" required\x3e\x3clabel\x3ePassword\x3c/label\x3e\x3cinput type="password" name="password" required\x3e\x3cbutton type="submit"\x3eSign In\x3c/button\x3e\x3c/form\x3e\x3cp class="muted"\x3eNeed an account? \x3ca href="/register"\x3eRegister here\x3c/a\x3e\x3c/p\x3e\x3c/div\x3e'
            self.send_html(page_shell("Sign In", body, user))
        elif path in ("/register", "/acc/register"):
            body = '\x3cdiv class="card"\x3e\x3ch1\x3eCreate Apollo Account\x3c/h1\x3e\x3cform method="POST" action="/acc/register"\x3e\x3clabel\x3eUsername (2-16 chars)\x3c/label\x3e\x3cinput type="text" name="username" maxlength="16" required\x3e\x3clabel\x3ePassword\x3c/label\x3e\x3cinput type="password" name="password" required\x3e\x3cbutton type="submit"\x3eCreate Account\x3c/button\x3e\x3c/form\x3e\x3cp class="muted"\x3eAlready registered? \x3ca href="/login"\x3eSign In\x3c/a\x3e\x3c/p\x3e\x3c/div\x3e'
            self.send_html(page_shell("Register", body, user))
        elif path == "/skin":
            u_val = f'value="{esc(user)}"' if user else 'placeholder="Username"'
            body = f'\x3cdiv class="card"\x3e\x3ch1\x3eUpload Player Skin (PNG)\x3c/h1\x3e\x3clabel\x3eUsername\x3c/label\x3e\x3cinput type="text" id="su" {u_val}\x3e\x3clabel\x3ePassword\x3c/label\x3e\x3cinput type="password" id="sp" placeholder="Password"\x3e\x3clabel\x3ePNG Skin File\x3c/label\x3e\x3cinput type="file" id="sf" accept="image/png"\x3e\x3cbutton type="button" onclick="upSkin()"\x3eUpload Skin\x3c/button\x3e\x3c/div\x3e\x3cscript\x3easync function upSkin(){{const f=document.getElementById(\'sf\').files[0];if(!f)return alert(\'Pick a PNG\');const r=new FileReader();r.onload=async()=>{{const res=await fetch(\'/api/skin_upload\',{{method:\'POST\',headers:{{\'Content-Type\':\'application/json\'}},body:JSON.stringify({{username:document.getElementById(\'su\').value,password:document.getElementById(\'sp\').value,png_b64:r.result.split(\',\')[1]}})}});const j=await res.json();alert(j.ok?\'Skin uploaded!\':j.error)}};r.readAsDataURL(f)}}\x3c/script\x3e'
            self.send_html(page_shell("Upload Skin", body, user))
        elif path == "/servers":
            now = int(time.time())
            rows = "".join([f'\x3cdiv class="row"\x3e\x3cb\x3e{esc(s["name"])}\x3c/b\x3e ({s["players"]}/{s["maxplayers"]})\x3cbr\x3e\x3cspan class="muted"\x3eSoftware: {esc(s["software"])} | Uptime: {max(1, now - s["start_time"])}s\x3c/span\x3e\x3c/div\x3e' for s in SERVERS.values()]) or '\x3cdiv class="muted"\x3eNo servers online right now.\x3c/div\x3e'
            self.send_html(page_shell("Servers", f'\x3cdiv class="card"\x3e\x3ch1\x3eLive Servers\x3c/h1\x3e{rows}\x3c/div\x3e', user))
        elif path == "/players":
            conn = get_conn(); cur = conn.cursor()
            cur.execute("SELECT username, bio FROM users ORDER BY created_at DESC LIMIT 50")
            rows = "".join([f'\x3cdiv class="row" style="display:flex;align-items:center;gap:12px"\x3e\x3cimg class="skin-box" src="/skin/{esc(r[0].lower())}.png" onerror="this.style.display=\'none\'"\x3e\x3cdiv\x3e\x3ca href="/player/{esc(r[0])}"\x3e\x3cb\x3e{esc(r[0])}\x3c/b\x3e\x3c/a\x3e\x3cbr\x3e\x3cspan class="muted"\x3e{esc(r[1] or "Apollo Explorer")}\x3c/span\x3e\x3c/div\x3e\x3c/div\x3e' for r in cur.fetchall()])
            cur.close(); conn.close()
            self.send_html(page_shell("Players", f'\x3cdiv class="card"\x3e\x3ch1\x3eApollo Players\x3c/h1\x3e{rows}\x3c/div\x3e', user))
        elif path.startswith("/player/"):
            target = os.path.basename(path)
            conn = get_conn(); cur = conn.cursor()
            cur.execute(f"SELECT username, bio, created_at FROM users WHERE LOWER(username)=LOWER({p})", (target,))
            u_row = cur.fetchone()
            if not u_row:
                cur.close(); conn.close(); return self.send_html(page_shell("Not Found", '\x3cdiv class="card"\x3e\x3ch1\x3ePlayer Not Found\x3c/h1\x3e\x3c/div\x3e', user), 404)
            cur.execute(f"SELECT id, title, created_at FROM forum_threads WHERE LOWER(author)=LOWER({p}) ORDER BY id DESC LIMIT 10", (u_row[0],))
            t_rows = "".join([f'\x3cdiv class="row"\x3e\x3ca href="/forum/thread/{t[0]}"\x3e{esc(t[1])}\x3c/a\x3e \x3cspan class="muted"\x3e({fmt_time(t[2])})\x3c/span\x3e\x3c/div\x3e' for t in cur.fetchall()]) or '\x3cdiv class="muted"\x3eNo forum threads yet.\x3c/div\x3e'
            cur.close(); conn.close()
            edit_form = f'\x3chr\x3e\x3cform method="POST" action="/profile/bio"\x3e\x3clabel\x3eEdit Your Bio\x3c/label\x3e\x3cinput type="text" name="bio" maxlength="160" value="{esc(u_row[1] or "")}"\x3e\x3cbutton type="submit"\x3eSave Bio\x3c/button\x3e\x3c/form\x3e' if user and user.lower() == u_row[0].lower() else ""
            body = f'\x3cdiv class="card"\x3e\x3cdiv style="display:flex;align-items:center;gap:14px"\x3e\x3cimg class="skin-box" src="/skin/{esc(u_row[0].lower())}.png" onerror="this.style.display=\'none\'"\x3e\x3cdiv\x3e\x3ch1 style="margin:0"\x3e{esc(u_row[0])}\x3c/h1\x3e\x3cdiv class="muted"\x3eJoined {fmt_time(u_row[2])}\x3c/div\x3e\x3c/div\x3e\x3c/div\x3e\x3cp\x3e{esc(u_row[1] or "Apollo Explorer")}\x3c/p\x3e{edit_form}\x3chr\x3e\x3ch2\x3eForum Threads\x3c/h2\x3e{t_rows}\x3c/div\x3e'
            self.send_html(page_shell(u_row[0], body, user))
        elif path == "/forum":
            conn = get_conn(); cur = conn.cursor()
            cur.execute("SELECT id, title, author, created_at FROM forum_threads ORDER BY id DESC LIMIT 30")
            t_list = "".join([f'\x3cdiv class="row"\x3e\x3ca href="/forum/thread/{t[0]}"\x3e\x3cb\x3e{esc(t[1])}\x3c/b\x3e\x3c/a\x3e\x3cbr\x3e\x3cspan class="muted"\x3eBy \x3ca href="/player/{esc(t[2])}"\x3e{esc(t[2])}\x3c/a\x3e • {fmt_time(t[3])}\x3c/span\x3e\x3c/div\x3e' for t in cur.fetchall()]) or '\x3cdiv class="muted"\x3eNo discussions yet—start the first thread!\x3c/div\x3e'
            cur.close(); conn.close()
            new_box = '\x3cdiv class="card"\x3e\x3ch2\x3eNew Discussion\x3c/h2\x3e\x3cform method="POST" action="/forum/new"\x3e\x3cinput type="text" name="title" placeholder="Thread title" maxlength="80" required\x3e\x3ctextarea name="body" rows="3" placeholder="Write your post..." style="margin-top:8px" required\x3e\x3c/textarea\x3e\x3cbutton type="submit"\x3ePost Thread\x3c/button\x3e\x3c/form\x3e\x3c/div\x3e' if user else '\x3cdiv class="card muted"\x3e\x3ca href="/login"\x3eSign in\x3c/a\x3e to post threads or replies.\x3c/div\x3e'
            self.send_html(page_shell("Forums", f'{new_box}\x3cdiv class="card"\x3e\x3ch1\x3eApollo Forums\x3c/h1\x3e{t_list}\x3c/div\x3e', user))
        elif path.startswith("/forum/thread/"):
            tid = int(path.split("/")[-1]) if path.split("/")[-1].isdigit() else 0
            conn = get_conn(); cur = conn.cursor()
            cur.execute(f"SELECT id, title, author, body, created_at FROM forum_threads WHERE id={p}", (tid,))
            th = cur.fetchone()
            if not th:
                cur.close(); conn.close(); return self.send_html(page_shell("Not Found", '\x3cdiv class="card"\x3e\x3ch1\x3eThread Not Found\x3c/h1\x3e\x3c/div\x3e', user), 404)
            cur.execute(f"SELECT author, body, created_at FROM forum_replies WHERE thread_id={p} ORDER BY id ASC", (tid,))
            reps = "".join([f'\x3cdiv class="row"\x3e\x3cb\x3e\x3ca href="/player/{esc(r[0])}"\x3e{esc(r[0])}\x3c/a\x3e\x3c/b\x3e \x3cspan class="muted"\x3e({fmt_time(r[2])})\x3c/span\x3e\x3cp style="margin:6px 0 0"\x3e{esc(r[1])}\x3c/p\x3e\x3c/div\x3e' for r in cur.fetchall()]) or '\x3cdiv class="muted"\x3eNo replies yet.\x3c/div\x3e'
            cur.close(); conn.close()
            reply_box = f'\x3chr\x3e\x3cform method="POST" action="/forum/reply/{tid}"\x3e\x3ctextarea name="body" rows="3" placeholder="Write a reply..." required\x3e\x3c/textarea\x3e\x3cbutton type="submit"\x3ePost Reply\x3c/button\x3e\x3c/form\x3e' if user else '\x3chr\x3e\x3cdiv class="muted"\x3e\x3ca href="/login"\x3eSign in\x3c/a\x3e to reply.\x3c/div\x3e'
            body = f'\x3cdiv class="card"\x3e\x3ch1\x3e{esc(th[1])}\x3c/h1\x3e\x3cdiv class="muted"\x3ePosted by \x3ca href="/player/{esc(th[2])}"\x3e{esc(th[2])}\x3c/a\x3e • {fmt_time(th[4])}\x3c/div\x3e\x3cp\x3e{esc(th[3])}\x3c/p\x3e\x3chr\x3e\x3ch2\x3eReplies\x3c/h2\x3e{reps}{reply_box}\x3c/div\x3e'
            self.send_html(page_shell(th[1], body, user))
        elif path == "/downloads":
            body = f"""\x3cdiv class="card"\x3e\x3ch1\x3eDownload ClassiCube Apollo (v1.4.0)\x3c/h1\x3e
\x3cdiv class="row"\x3e\x3cb\x3eWindows (64-bit)\x3c/b\x3e\x3cbr\x3e\x3ca class="btn" href="{GH_BASE}/MutantBloodcell/ClassiCube-Apollo/releases/download/v1.4.0/ClassiCube-Apollo-x64.exe"\x3eDownload ClassiCube-Apollo-x64.exe\x3c/a\x3e\x3c/div\x3e
\x3cdiv class="row"\x3e\x3cb\x3eWindows (32-bit / XP / 2000)\x3c/b\x3e\x3cbr\x3e\x3ca class="btn" href="{GH_BASE}/MutantBloodcell/ClassiCube-Apollo/releases/download/v1.4.0/ClassiCube-Apollo-x86.exe"\x3eDownload ClassiCube-Apollo-x86.exe\x3c/a\x3e\x3c/div\x3e
\x3cdiv class="row"\x3e\x3cb\x3eAndroid Mobile (ARM64)\x3c/b\x3e\x3cbr\x3e\x3ca class="btn" href="{GH_BASE}/MutantBloodcell/ClassiCube-Apollo/releases/download/v1.4.0/ClassiCube-Apollo.apk"\x3eDownload ClassiCube-Apollo.apk\x3c/a\x3e\x3c/div\x3e
\x3cdiv class="row"\x3e\x3cb\x3eMCGalaxy Apollo Server\x3c/b\x3e\x3cbr\x3e\x3ca class="btn" href="{GH_BASE}/MutantBloodcell/MCGalaxy-Apollo/releases/download/release/MCGalaxy-Apollo-Server.zip"\x3eDownload MCGalaxy-Apollo-Server.zip\x3c/a\x3e\x3c/div\x3e\x3c/div\x3e"""
            self.send_html(page_shell("Downloads", body, user))
        else:
            self.send_html(render_home(user))

    def do_POST(self):
        path = urlparse(self.path).path.rstrip("/")
        raw = self.rfile.read(int(self.headers.get("Content-Length", 0))).decode("utf-8", errors="ignore")
        p = "%s" if USE_PG else "?"
        user = self.get_session_user()
        if path == "/acc/register":
            d = parse_qs(raw); u = d.get("username", [""])[0].strip(); pw = d.get("password", [""])[0]
            if len(u) < 2 or len(u) > 16 or not u.replace("_", "").isalnum():
                return self.send_html(page_shell("Register", "", user, "Invalid username (2-16 letters, numbers, or _).", True))
            if len(pw) < 3:
                return self.send_html(page_shell("Register", "", user, "Password must be at least 3 characters.", True))
            conn = get_conn(); cur = conn.cursor()
            cur.execute(f"SELECT 1 FROM users WHERE LOWER(username)=LOWER({p})", (u,))
            if cur.fetchone():
                cur.close(); conn.close(); return self.send_html(page_shell("Register", "", user, "Username already taken!", True))
            cur.execute(f"INSERT INTO users (username, passhash, created_at, skin_b64, bio) VALUES ({p}, {p}, {p}, NULL, '')", (u, hash_pw(pw), int(time.time())))
            conn.commit(); cur.close(); conn.close()
            self.send_html(render_home(user, f"Account '{u}' created! Click Sign In in the top menu."))
        elif path == "/web/login":
            d = parse_qs(raw); u = d.get("username", [""])[0].strip(); pw = d.get("password", [""])[0]
            conn = get_conn(); cur = conn.cursor()
            cur.execute(f"SELECT username, passhash FROM users WHERE LOWER(username)=LOWER({p})", (u,))
            row = cur.fetchone(); cur.close(); conn.close()
            if not row or row[1] != hash_pw(pw):
                return self.send_html(page_shell("Sign In", "", user, "Wrong username or password.", True))
            sid = secrets.token_hex(16); SESSIONS[sid] = row[0]
            self.redirect("/", cookie=f"apollo_sid={sid}; Path=/; HttpOnly")
        elif path == "/profile/bio" and user:
            bio = parse_qs(raw).get("bio", [""])[0].strip()[:160]
            conn = get_conn(); cur = conn.cursor()
            cur.execute(f"UPDATE users SET bio={p} WHERE LOWER(username)=LOWER({p})", (bio, user))
            conn.commit(); cur.close(); conn.close()
            self.redirect(f"/player/{user}")
        elif path == "/forum/new" and user:
            d = parse_qs(raw); title = d.get("title", [""])[0].strip()[:80]; body = d.get("body", [""])[0].strip()[:2000]
            if title and body:
                conn = get_conn(); cur = conn.cursor()
                cur.execute(f"INSERT INTO forum_threads (title, author, body, created_at) VALUES ({p}, {p}, {p}, {p})", (title, user, body, int(time.time())))
                conn.commit(); cur.close(); conn.close()
            self.redirect("/forum")
        elif path.startswith("/forum/reply/") and user:
            tid = int(path.split("/")[-1]) if path.split("/")[-1].isdigit() else 0
            body = parse_qs(raw).get("body", [""])[0].strip()[:2000]
            if tid and body:
                conn = get_conn(); cur = conn.cursor()
                cur.execute(f"INSERT INTO forum_replies (thread_id, author, body, created_at) VALUES ({p}, {p}, {p}, {p})", (tid, user, body, int(time.time())))
                conn.commit(); cur.close(); conn.close()
            self.redirect(f"/forum/thread/{tid}")
        elif path == "/api/login":
            d = parse_qs(raw); u = d.get("username", [""])[0].strip(); pw = d.get("password", [""])[0]
            conn = get_conn(); cur = conn.cursor()
            cur.execute(f"SELECT username, passhash FROM users WHERE LOWER(username)=LOWER({p})", (u,))
            row = cur.fetchone(); cur.close(); conn.close()
            if not row: return self.send_json({"username": None, "authenticated": False, "token": "", "errors": ["username"]})
            if row[1] != hash_pw(pw): return self.send_json({"username": None, "authenticated": False, "token": "", "errors": ["password"]})
            sid = secrets.token_hex(16); SESSIONS[sid] = row[0]
            self.send_json({"username": row[0], "authenticated": True, "token": secrets.token_hex(16), "errors": []}, cookie=f"apollo_sid={sid}; Path=/; HttpOnly")
        elif path == "/api/skin_upload":
            try:
                b = json.loads(raw); conn = get_conn(); cur = conn.cursor()
                cur.execute(f"SELECT username, passhash FROM users WHERE LOWER(username)=LOWER({p})", (b.get("username", "").strip(),))
                row = cur.fetchone(); b64 = b.get("png_b64", ""); png = base64.b64decode(b64)
                if not row or row[1] != hash_pw(b.get("password", "")) or not png.startswith(b"\x89PNG"):
                    cur.close(); conn.close(); return self.send_json({"ok": False, "error": "Invalid login or non-PNG file"})
                cur.execute(f"UPDATE users SET skin_b64={p} WHERE username={p}", (b64, row[0]))
                conn.commit(); cur.close(); conn.close(); self.send_json({"ok": True})
            except Exception as e:
                self.send_json({"ok": False, "error": str(e)})
        elif path in ("/heartbeat.jsp", "/api/heartbeat"):
            d = parse_qs(raw); ip = self.headers.get("X-Forwarded-For", self.client_address[0]).split(",")[0].strip()
            port = int(d.get("port", ["25565"])[0]); h = hashlib.md5(f"{ip}:{port}".encode()).hexdigest()[:12]
            SERVERS[h] = {"hash": h, "name": d.get("name", ["Apollo Server"])[0], "players": int(d.get("users", ["0"])[0]), "maxplayers": int(d.get("max", ["20"])[0]), "ip": ip, "port": port, "mppass": d.get("salt", ["apollopass"])[0], "software": d.get("software", ["MCGalaxy Apollo"])[0], "featured": True, "country_abbr": "RU", "start_time": int(time.time()), "last_hb": int(time.time())}
            url = f"{self.headers.get('X-Forwarded-Proto', 'http')}://{self.headers.get('Host', '127.0.0.1:8080')}/play/{h}".encode()
            self.send_response(200); self.send_header("Content-Type", "text/plain"); self.send_header("Content-Length", str(len(url))); self.end_headers(); self.wfile.write(url)

if __name__ == "__main__":
    init_storage()
    p = int(os.environ.get("PORT", 8080))
    print(f"ClassiCube Apollo Community Portal running on port {p} (PG={USE_PG})")
    HTTPServer(("0.0.0.0", p), ApolloHandler).serve_forever()
