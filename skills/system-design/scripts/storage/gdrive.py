"""Google Drive backend (Drive REST v3 over urllib; no third-party packages).

Auth: OAuth "Desktop app" client + refresh token, scope drive.file (the app
only sees files it created). Get the refresh token once with
`sysdb.py auth-google`, which runs the loopback + PKCE flow in your browser.
"""
import base64
import hashlib
import http.server
import json
import secrets
import urllib.error
import urllib.parse
import urllib.request
import uuid
import webbrowser
from pathlib import Path

from .base import StorageBackend, StorageError, register

API = "https://www.googleapis.com/drive/v3"
UPLOAD = "https://www.googleapis.com/upload/drive/v3"
TOKEN_URL = "https://oauth2.googleapis.com/token"
AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
SCOPE = "https://www.googleapis.com/auth/drive.file"


def _post_form(url, fields):
    req = urllib.request.Request(url, data=urllib.parse.urlencode(fields).encode(), method="POST",
                                 headers={"Content-Type": "application/x-www-form-urlencoded"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        raise StorageError(f"Google OAuth error {e.code}: {e.read().decode(errors='replace')[:300]}") from None


def _client(env):
    cid, secret = env.get("GDRIVE_CLIENT_ID"), env.get("GDRIVE_CLIENT_SECRET")
    if not cid or not secret:
        raise StorageError("gdrive needs GDRIVE_CLIENT_ID and GDRIVE_CLIENT_SECRET (OAuth Desktop app client)")
    return cid, secret


@register("gdrive")
class GoogleDriveBackend(StorageBackend):
    def __init__(self, env):
        super().__init__(env)
        self.client_id, self.client_secret = _client(env)
        self.refresh_token = env.get("GDRIVE_REFRESH_TOKEN")
        if not self.refresh_token:
            raise StorageError("gdrive has no GDRIVE_REFRESH_TOKEN; run: python3 skills/system-design/scripts/sysdb.py auth-google")
        self.folder_id = env.get("GDRIVE_FOLDER_ID") or None
        self._token = None

    @property
    def id(self):
        return f"gdrive:{self.folder_id or 'root'}/{self.filename}"

    # -- http
    def _access_token(self):
        if not self._token:
            self._token = _post_form(TOKEN_URL, {
                "client_id": self.client_id, "client_secret": self.client_secret,
                "refresh_token": self.refresh_token, "grant_type": "refresh_token",
            })["access_token"]
        return self._token

    def _request(self, method, url, data=None, headers=None, raw=False):
        h = {"Authorization": f"Bearer {self._access_token()}", **(headers or {})}
        req = urllib.request.Request(url, data=data, method=method, headers=h)
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                body = r.read()
        except urllib.error.HTTPError as e:
            raise StorageError(f"Drive {method} {url.split('?')[0]} -> {e.code}: "
                               f"{e.read().decode(errors='replace')[:300]}") from None
        return body if raw else json.loads(body or b"{}")

    def _find(self):
        name = self.filename.replace("\\", "\\\\").replace("'", "\\'")
        q = f"name = '{name}' and trashed = false"
        if self.folder_id:
            q += f" and '{self.folder_id}' in parents"
        url = f"{API}/files?" + urllib.parse.urlencode({
            "q": q, "spaces": "drive", "orderBy": "modifiedTime desc", "pageSize": 10,
            "fields": "files(id,version,modifiedTime)"})
        files = self._request("GET", url).get("files", [])
        return files[0] if files else None

    # -- interface
    def revision(self):
        f = self._find()
        return str(f["version"]) if f else None

    def download(self, dest):
        f = self._find()
        if not f:
            return None
        Path(dest).write_bytes(self._request("GET", f"{API}/files/{f['id']}?alt=media", raw=True))
        return str(f["version"])

    def upload(self, src, expected_revision=None, check=True):
        f = self._find()
        self._check(str(f["version"]) if f else None, expected_revision, check)
        data = Path(src).read_bytes()
        if f:
            resp = self._request("PATCH", f"{UPLOAD}/files/{f['id']}?uploadType=media&fields=id,version",
                                 data=data, headers={"Content-Type": "application/octet-stream"})
        else:
            meta = {"name": self.filename, "mimeType": "application/x-sqlite3"}
            if self.folder_id:
                meta["parents"] = [self.folder_id]
            boundary = uuid.uuid4().hex
            body = (f"--{boundary}\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n"
                    f"{json.dumps(meta)}\r\n--{boundary}\r\nContent-Type: application/octet-stream\r\n\r\n"
                    ).encode() + data + f"\r\n--{boundary}--\r\n".encode()
            resp = self._request("POST", f"{UPLOAD}/files?uploadType=multipart&fields=id,version", data=body,
                                 headers={"Content-Type": f"multipart/related; boundary={boundary}"})
        return str(resp["version"])


def authorize(env, save):
    """Interactive loopback OAuth (PKCE). Calls save(refresh_token); never prints the token."""
    cid, secret = _client(env)
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    state = secrets.token_urlsafe(16)
    result = {}

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            if "code" in q or "error" in q:
                result.update({k: v[0] for k, v in q.items()})
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(b"<h3>Done - you can close this tab and return to the terminal.</h3>")

        def log_message(self, *a):
            pass

    server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
    redirect = f"http://127.0.0.1:{server.server_port}"
    url = AUTH_URL + "?" + urllib.parse.urlencode({
        "client_id": cid, "redirect_uri": redirect, "response_type": "code", "scope": SCOPE,
        "access_type": "offline", "prompt": "consent", "state": state,
        "code_challenge": challenge, "code_challenge_method": "S256"})
    print(f"Opening browser for Google sign-in. If it does not open, visit:\n{url}\n", flush=True)
    webbrowser.open(url)
    server.timeout = 300
    while "code" not in result and "error" not in result:
        server.handle_request()
    server.server_close()
    if "error" in result:
        raise StorageError(f"authorization failed: {result['error']}")
    if result.get("state") != state:
        raise StorageError("authorization failed: state mismatch")
    tok = _post_form(TOKEN_URL, {
        "client_id": cid, "client_secret": secret, "code": result["code"], "code_verifier": verifier,
        "redirect_uri": redirect, "grant_type": "authorization_code"})
    if "refresh_token" not in tok:
        raise StorageError("Google returned no refresh_token; revoke the app's access and retry")
    save(tok["refresh_token"])
