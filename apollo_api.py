import base64, hashlib, json, os, secrets, sqlite3, time
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlparse

DB_URL = os.environ.get("DATABASE_URL", "").strip()
DB_PATH = os.environ.get("APOLLO_DB", "apollo.db")
USE_PG = DB_URL.startswith("postgres")
if USE_PG:
    import psycopg2

SESSIONS = {}
SERVERS = {}

def get_conn():
    if USE_PG:
        return psycopg2.connect(DB_URL)
    return sqlite3.connect(DB_PATH)

def init_storage():
    conn = get_conn()
    cur = conn.cursor()
    if USE_PG:
        cur.execute("CREATE TABLE IF NOT EXISTS users (username TEXT PRIMARY KEY, passhash TEXT, created_at BIGINT, skin_b64 TEXT)")
    else:
        cur.execute("CREATE TABLE IF NOT EXISTS users (username TEXT PRIMARY KEY, passhash TEXT, created_at INTEGER, skin_b64 TEXT)")
    conn.commit()
    cur.close()
    conn.close()

def hash_pw(pw):
    return hashlib.sha256(("apollo_salt_" + pw).encode("utf-8")).hexdigest()

def render_portal(msg="", is_err=False):
    color = "#ff5c5c" if is_err else "#ebb234"
    banner = f'\x3cdiv style="padding:10px;margin-bottom:14px;border:1px solid {color};color:{color};border-radius:6px;"\x3e{msg}\x3c/div\x3e' if msg else ""
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("SELECT COUNT(*) FROM users")
    user_count = cur.fetchone()[0]
    cur.close()
    conn.close()
    db_mode = "PostgreSQL (Persistent)" if USE_PG else "SQLite (Local)"
    return f"""\x3c!DOCTYPE html\x3e\x3chtml\x3e\x3chead\x3e\x3cmeta charset="utf-8"\x3e\x3cmeta name="viewport" content="width=device-width,initial-scale=1"\x3e
\x3ctitle\x3eClassiCube Apollo\x3c/title\x3e\x3cstyle\x3e
body{{background:#121622;color:#f0f4ff;font-family:sans-serif;display:flex;justify-content:center;padding:20px;margin:0}}
.card{{background:#1e2436;border:1px solid #262e44;border-radius:10px;max-width:400px;width:100%;padding:22px}}
h1{{color:#ebb234;margin:0 0 6px;font-size:22px}} .sub{{color:#9aa5c4;font-size:13px;margin-bottom:16px}}
label{{display:block;font-size:13px;margin:10px 0 4px}} input{{width:100%;box-sizing:border-box;padding:9px;border-radius:6px;border:1px solid #384366;background:#121622;color:#fff}}
button{{width:100%;margin-top:12px;padding:10px;border:none;border-radius:6px;background:#ebb234;color:#121622;font-weight:bold;cursor:pointer}}
hr{{border:0;border-top:1px solid #262e44;margin:18px 0}} .stats{{font-size:12px;color:#9aa5c4;margin-top:12px;text-align:center}}
\x3c/style\x3e\x3c/head\x3e\x3cbody\x3e\x3cdiv class="card"\x3e\x3ch1\x3eClassiCube Apollo\x3c/h1\x3e
\x3cdiv class="sub"\x3eCreate your Apollo account or upload a PNG skin.\x3c/div\x3e{banner}
\x3cform method="POST" action="/acc/register/"\x3e\x3clabel\x3eUsername (2-16 chars)\x3c/label\x3e\x3cinput type="text" name="username" maxlength="16" required\x3e
\x3clabel\x3ePassword\x3c/label\x3e\x3cinput type="password" name="password" required\x3e
\x3cbutton type="submit"\x3eCreate Apollo Account\x3c/button\x3e\x3c/form\x3e\x3chr\x3e
\x3clabel\x3eUpload Skin (PNG)\x3c/label\x3e\x3cinput type="text" id="su" placeholder="Username"\x3e
\x3cinput type="password" id="sp" placeholder="Password" style="margin-top:8px"\x3e
\x3cinput type="file" id="sf" accept="image/png" style="margin-top:8px"\x3e
\x3cbutton type="button" onclick="upSkin()"\x3eUpload Skin\x3c/button\x3e
\x3cdiv class="stats"\x3ePlayers: {user_count} | Servers: {len(SERVERS)} | DB: {db_mode}\x3c/div\x3e\x3c/div\x3e
\x3cscript\x3easync function upSkin(){{const f=document.getElementById('sf').files[0];if(!f)return alert('Pick a PNG');const r=new FileReader();r.onload=async()=>{{const res=await fetch('/api/skin_upload',{{method:'POST',headers:{{'Content-Type':'application/json'}},body:JSON.stringify({{username:document.getElementById('su').value,password:document.getElementById('sp').value,png_b64:r.result.split(',')[1]}})}});const j=await res.json();alert(j.ok?'Skin uploaded!':j.error)}};r.readAsDataURL(f)}}\x3c/script\x3e
\x3c/body\x3e\x3c/html\x3e""".encode("utf-8")

class ApolloHandler(BaseHTTPRequestHandler):
    def send_json(self, obj, status=200, cookie=None):
        body = json.dumps(obj).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        if cookie:
            self.send_header("Set-Cookie", cookie)
        self.end_headers()
        self.wfile.write(body)

    def send_html(self, html_bytes, status=200):
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(html_bytes)))
        self.end_headers()
        self.wfile.write(html_bytes)

    def get_session_user(self):
        for part in self.headers.get("Cookie", "").split(";"):
            part = part.strip()
            if part.startswith("apollo_sid="):
                return SESSIONS.get(part.split("=", 1)[1])
        return None

    def do_GET(self):
        path = urlparse(self.path).path.rstrip("/") or "/"
        p = "%s" if USE_PG else "?"
        if path == "/api/login":
            user = self.get_session_user()
            self.send_json({"username": user, "authenticated": user is not None, "token": secrets.token_hex(16), "errors": []})
        elif path == "/api/servers":
            now = int(time.time())
            expired = [k for k, v in SERVERS.items() if now - v.get("last_hb", now) > 120]
            for k in expired:
                del SERVERS[k]
            req_ip = self.headers.get("X-Forwarded-For", self.client_address[0]).split(",")[0].strip()
            out = [{"hash": s["hash"], "name": s["name"], "ip": ("127.0.0.1" if req_ip == s["ip"] else s["ip"]), "port": s["port"], "mppass": s["mppass"], "players": s["players"], "maxplayers": s["maxplayers"], "software": s["software"], "featured": s.get("featured", False), "uptime": max(1, now - s["start_time"]), "country_abbr": s.get("country_abbr", "RU")} for s in SERVERS.values()]
            self.send_json({"servers": out})
        elif path.startswith("/api/server/"):
            s = SERVERS.get(path.split("/")[-1])
            if not s:
                return self.send_json({"servers": []})
            req_ip = self.headers.get("X-Forwarded-For", self.client_address[0]).split(",")[0].strip()
            target_ip = "127.0.0.1" if req_ip == s["ip"] else s["ip"]
            self.send_json({"servers": [{"hash": s["hash"], "name": s["name"], "ip": target_ip, "port": s["port"], "mppass": s["mppass"], "players": s["players"], "maxplayers": s["maxplayers"], "software": s["software"], "uptime": 60, "country_abbr": "RU"}]})
        elif path.startswith("/skin/") and path.endswith(".png"):
            uname = os.path.basename(path)[:-4].lower()
            conn = get_conn()
            cur = conn.cursor()
            cur.execute(f"SELECT skin_b64 FROM users WHERE LOWER(username)={p}", (uname,))
            row = cur.fetchone()
            cur.close()
            conn.close()
            if row and row[0]:
                png = base64.b64decode(row[0])
                self.send_response(200)
                self.send_header("Content-Type", "image/png")
                self.send_header("Content-Length", str(len(png)))
                self.end_headers()
                self.wfile.write(png)
            else:
                self.send_response(404)
                self.end_headers()
        elif path.endswith("/builds.json") or path == "/builds.json":
            ts = time.time()
            self.send_json({"latest_ts": ts, "release_ts": ts, "release_version": "1.4.0"})
        else:
            self.send_html(render_portal())

    def do_POST(self):
        path = urlparse(self.path).path.rstrip("/")
        raw = self.rfile.read(int(self.headers.get("Content-Length", 0))).decode("utf-8", errors="ignore")
        p = "%s" if USE_PG else "?"
        if path == "/acc/register":
            data = parse_qs(raw)
            user = data.get("username", [""])[0].strip()
            pw = data.get("password", [""])[0]
            if len(user) < 2 or len(user) > 16 or not user.replace("_", "").isalnum():
                return self.send_html(render_portal("Invalid username (2-16 letters, numbers, or _).", True))
            if len(pw) < 3:
                return self.send_html(render_portal("Password must be at least 3 characters.", True))
            conn = get_conn()
            cur = conn.cursor()
            cur.execute(f"SELECT 1 FROM users WHERE LOWER(username)=LOWER({p})", (user,))
            if cur.fetchone():
                cur.close()
                conn.close()
                return self.send_html(render_portal("Username already taken!", True))
            cur.execute(f"INSERT INTO users (username, passhash, created_at, skin_b64) VALUES ({p}, {p}, {p}, NULL)", (user, hash_pw(pw), int(time.time())))
            conn.commit()
            cur.close()
            conn.close()
            self.send_html(render_portal(f"Account '{user}' created! You can now Sign In inside ClassiCube Apollo."))
        elif path == "/api/login":
            data = parse_qs(raw)
            user = data.get("username", [""])[0].strip()
            pw = data.get("password", [""])[0]
            conn = get_conn()
            cur = conn.cursor()
            cur.execute(f"SELECT username, passhash FROM users WHERE LOWER(username)=LOWER({p})", (user,))
            row = cur.fetchone()
            cur.close()
            conn.close()
            if not row:
                return self.send_json({"username": None, "authenticated": False, "token": "", "errors": ["username"]})
            if row[1] != hash_pw(pw):
                return self.send_json({"username": None, "authenticated": False, "token": "", "errors": ["password"]})
            sid = secrets.token_hex(16)
            SESSIONS[sid] = row[0]
            self.send_json({"username": row[0], "authenticated": True, "token": secrets.token_hex(16), "errors": []}, cookie=f"apollo_sid={sid}; Path=/; HttpOnly")
        elif path == "/api/skin_upload":
            try:
                b = json.loads(raw)
                conn = get_conn()
                cur = conn.cursor()
                cur.execute(f"SELECT username, passhash FROM users WHERE LOWER(username)=LOWER({p})", (b.get("username", "").strip(),))
                row = cur.fetchone()
                b64 = b.get("png_b64", "")
                png = base64.b64decode(b64)
                if not row or row[1] != hash_pw(b.get("password", "")) or not png.startswith(b"\x89PNG"):
                    cur.close()
                    conn.close()
                    return self.send_json({"ok": False, "error": "Invalid login or non-PNG file"})
                cur.execute(f"UPDATE users SET skin_b64={p} WHERE username={p}", (b64, row[0]))
                conn.commit()
                cur.close()
                conn.close()
                self.send_json({"ok": True})
            except Exception as e:
                self.send_json({"ok": False, "error": str(e)})
        elif path in ("/heartbeat.jsp", "/api/heartbeat"):
            d = parse_qs(raw)
            ip = self.headers.get("X-Forwarded-For", self.client_address[0]).split(",")[0].strip()
            port = int(d.get("port", ["25565"])[0])
            h = hashlib.md5(f"{ip}:{port}".encode()).hexdigest()[:12]
            SERVERS[h] = {"hash": h, "name": d.get("name", ["Apollo Server"])[0], "players": int(d.get("users", ["0"])[0]), "maxplayers": int(d.get("max", ["20"])[0]), "ip": ip, "port": port, "mppass": d.get("salt", ["apollopass"])[0], "software": d.get("software", ["MCGalaxy Apollo"])[0], "featured": True, "country_abbr": "RU", "start_time": int(time.time()), "last_hb": int(time.time())}
            url = f"{self.headers.get('X-Forwarded-Proto', 'http')}://{self.headers.get('Host', '127.0.0.1:8080')}/play/{h}".encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/plain")
            self.send_header("Content-Length", str(len(url)))
            self.end_headers()
            self.wfile.write(url)

if __name__ == "__main__":
    init_storage()
    p = int(os.environ.get("PORT", 8080))
    print(f"ClassiCube Apollo Web & API running on port {p} (PG={USE_PG})")
    HTTPServer(("0.0.0.0", p), ApolloHandler).serve_forever()
