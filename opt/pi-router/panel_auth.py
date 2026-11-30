"""Browser sign-in and session management for the LAN panel."""
from collections import deque
from hashlib import pbkdf2_hmac
from html import escape
from http.cookies import SimpleCookie, CookieError
from pathlib import Path
import json
import re
from secrets import compare_digest, token_urlsafe
from threading import Lock
from time import monotonic
from urllib.parse import parse_qs

SESSION = "__Host-pi_session"
CHALLENGE = "__Host-pi_login"
IDLE = 30 * 60
MAX_AGE = 12 * 60 * 60
SESSIONS = {}
FAILURES = {}
GATE = Lock()


def cookie_value(handler, name):
    cookies = SimpleCookie()
    try:
        cookies.load(handler.headers.get("Cookie", ""))
    except CookieError:
        return ""
    return cookies[name].value if name in cookies else ""


def cookie(name, value, age):
    return f"{name}={value}; Path=/; Secure; HttpOnly; SameSite=Strict; Max-Age={age}"


def credential(path, bootstrap):
    if path.exists():
        record = json.loads(path.read_text())
        return record["hash"], bytes.fromhex(record["salt"])
    return bootstrap.read_text().strip(), None


def new_session(version):
    now = monotonic()
    handle = token_urlsafe(32)
    with GATE:
        expired = [k for k, (_, seen, end, _) in SESSIONS.items() if now-seen >= IDLE or now >= end]
        for key in expired:
            del SESSIONS[key]
        if len(SESSIONS) >= 128:
            del SESSIONS[min(SESSIONS, key=lambda k: SESSIONS[k][1])]
        SESSIONS[handle] = (version, now, now+MAX_AGE, token_urlsafe(32))
    return handle


def session(handler, version):
    key = cookie_value(handler, SESSION)
    now = monotonic()
    with GATE:
        record = SESSIONS.get(key)
        if record:
            old, seen, end, csrf = record
            if now-seen < IDLE and now < end and compare_digest(old,version):
                SESSIONS[key] = (old,now,end,csrf)
                return csrf
            SESSIONS.pop(key,None)
    return None


def drop_session(handler):
    with GATE:
        SESSIONS.pop(cookie_value(handler,SESSION),None)


def check_password(address, username, password, version, salt):
    now = monotonic()
    with GATE:
        for ip in list(FAILURES):
            if now-FAILURES[ip][-1] >= 300:
                del FAILURES[ip]
        attempts = FAILURES.setdefault(address,deque())
        while attempts and now-attempts[0] >= 300:
            attempts.popleft()
        if len(attempts) >= 10:
            return 429
        attempts.append(now)
    raw = password.encode()
    test = pbkdf2_hmac("sha256",raw,salt,300000).hex() if salt is not None else password
    if compare_digest(test.encode(), version.encode()) and username == "admin":
        with GATE:
            FAILURES.pop(address,None)
        return 200
    return 401


def read_form(handler):
    length = handler.headers.get("Content-Length","")
    if not length.isascii() or not length.isdecimal() or len(length)>4 or int(length)>8192:
        raise ValueError("Некорректный размер формы.")
    if handler.headers.get_content_type() != "application/x-www-form-urlencoded":
        raise ValueError("Ожидалась форма панели.")
    fields=parse_qs(handler.rfile.read(int(length)).decode(), max_num_fields=16)
    return {key:values[0] for key,values in fields.items()}


def redirect(handler, location, cookies=()):
    handler.send_response(303)
    handler.send_header("Location", location)
    handler.send_header("Cache-Control","no-store")
    handler.send_header("Content-Length","0")
    for item in cookies:
        handler.send_header("Set-Cookie", item)
    handler.end_headers()


def login_page(handler, destination="/", error="", status=200):
    challenge = cookie_value(handler, CHALLENGE)
    if not re.fullmatch(r"[A-Za-z0-9_-]{43}", challenge):
        challenge = token_urlsafe(32)
    template = Path(__file__).with_name("signin.html").read_text()
    alert = '<p class="alert" role="alert">'+escape(error)+'</p>' if error else ""
    content=template.replace("@@CSRF@@",challenge).replace("@@NEXT@@",escape(destination,quote=True)).replace("@@ALERT@@",alert).encode()
    handler.send_response(status)
    handler.send_header("Content-Type","text/html; charset=utf-8")
    handler.send_header("Cache-Control","no-store")
    handler.send_header("X-Frame-Options","DENY")
    handler.send_header("Referrer-Policy","same-origin")
    handler.send_header("Content-Security-Policy","default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'")
    if status == 429:
        handler.send_header("Retry-After","300")
    handler.send_header("Set-Cookie",cookie(CHALLENGE,challenge,900))
    handler.send_header("Content-Length",str(len(content)))
    handler.end_headers()
    handler.wfile.write(content)

