from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from fcntl import flock, LOCK_EX
from html import escape as e
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from ipaddress import IPv4Address, IPv4Interface
import json
import os
from pathlib import Path
import re
from secrets import compare_digest, token_urlsafe
import socket
from subprocess import run
from tempfile import NamedTemporaryFile
from threading import Lock, Thread
from time import time
from urllib.parse import parse_qs
from wifi_lan import WIFI_GATEWAY, ROUTER_MODE

ADDRESS = "192.168.50.1"
STATE = Path("/var/lib/pi-router")
PROFILE = STATE / "wan.json"
SECRET = STATE / "pppoe-secret.json"
EVENTS = STATE / "events.json"
TOKEN = token_urlsafe()
LOCK = Lock()
TYPES = {"dhcp": "Динамический IP", "static": "Статический IP", "pppoe": "PPPoE"}
NAV = {"/": "Обзор", "/wan": "Интернет", "/diagnostics": "Диагностика", "/logs": "Журнал"}


def load(path, default):
    try:
        return json.loads(path.read_text())
    except FileNotFoundError:
        return default


def save(path, value):
    with NamedTemporaryFile(mode="w", encoding="utf-8", dir=STATE, delete=False) as out:
        json.dump(value, out, ensure_ascii=False)
    os.replace(out.name, path)


def panel_events(new=None):
    with (STATE / "events.lock").open("a") as lock:
        flock(lock, LOCK_EX)
        old = load(EVENTS, [])
        cutoff = time() - 7 * 86400
        kept = []
        for row in old:
            if isinstance(row, list) and len(row) == 3 and all(isinstance(v,str) for v in row):
                try:
                    if datetime.fromisoformat(row[0]).timestamp() >= cutoff:
                        kept.append(row)
                except (ValueError, OverflowError):
                    continue
        if new:
            kept.append(new)
        kept = kept[-1000:]
        if kept != old:
            save(EVENTS, kept)
        return kept


def event(level, message):
    panel_events([datetime.now().astimezone().isoformat(timespec="seconds"), level, message])


def ip(*args):
    return run(["/usr/sbin/ip", "-j", "-4", *args], capture_output=True,
               text=True, check=True, timeout=2).stdout


def default_route():
    routes = json.loads(ip("route", "show", "default"))
    return routes[0] if routes else {}


def card(title, body):
    return f"<section><h2>{e(title)}</h2>{body}</section>"


def info(label, value):
    return f"<div><dt>{e(label)}</dt><dd>{e(str(value))}</dd></div>"


def notice(message, level="warn"):
    return f'<p role="status" class="notice {level}">{e(message)}</p>' if message else ""


def overview():
    route = default_route()
    age = int(float(Path("/proc/uptime").read_text().split()[0]))
    link = Path("/sys/class/net/eth0/operstate").read_text().strip() == "up"
    warnings = notice("Нет маршрута в интернет. Проверь подключение в разделе «Диагностика».") if not route else ""
    warnings += notice("Проводной порт LAN без активного соединения.") if not link else ""
    cards = [
        card("Интернет", "<dl>" + info("Интерфейс", route.get("dev", "—"))
             + info("Шлюз", route.get("gateway", "—")) + "</dl>"),
        card("Локальная сеть", "<dl>" + info("Адрес", WIFI_GATEWAY if ROUTER_MODE else ADDRESS)
             + info("Ethernet", "Подключён" if link else "Отключён") + "</dl>"),
        card("Система", "<dl>" + info("Устройство", "Raspberry Pi 5")
             + info("Время работы", f"{age // 3600} ч {(age // 60) % 60} мин") + "</dl>"),
    ]
    return warnings + '<div class="cards">' + "".join(cards) + "</div>"


def wan(private=False):
    p = load(PROFILE, {"type": "dhcp"})
    choices = "".join(f'<option value="{key}" {"selected" if p["type"] == key else ""}>{value}</option>'
                      for key, value in TYPES.items())
    def field(name, label, placeholder=""):
        return (f'<label>{label}<input name="{name}" value="{e(str(p.get(name, "")), quote=True)}"'
                f' placeholder="{placeholder}" maxlength="80"></label>')
    credential = (
        '<label>Пароль провайдера<input type="password" name="password" maxlength="256" autocomplete="new-password"></label>'
        '<p class="muted">Оставь поле пустым, чтобы сохранить уже заданный пароль для этого имени пользователя.</p>'
        if private else '<p class="muted">Пароль провайдера задаётся через SSH-туннель.</p>'
    )
    return (notice("Профиль хранится как черновик. Текущий интернет работает в тестовой схеме через Tenda.", "note")
            + card("Профиль подключения", f"""<form method="post" action="/wan">
<input type="hidden" name="csrf" value="{TOKEN}">
<label>Тип подключения<select name="type" id="kind">{choices}</select></label>
{field("mtu", "MTU", "Автоматически")}
<fieldset data-kind="static"><legend>Статический IP</legend>
{field("address", "IPv4-адрес с префиксом", "Например, 192.0.2.10/24")}
{field("gateway", "Шлюз", "Например, 192.0.2.1")}
{field("dns", "DNS-серверы через запятую")}</fieldset>
<fieldset data-kind="pppoe"><legend>PPPoE</legend>{field("login", "Имя пользователя")}
{credential}
{field("service", "Имя службы PPPoE", "Если указал провайдер")}
{field("server", "Имя сервера PPPoE", "Если указал провайдер")}</fieldset>
<button>Сохранить черновик</button></form>
<script>
const kind = document.querySelector('#kind');
const update = () => document.querySelectorAll('[data-kind]').forEach(group => {{
  group.hidden = group.dataset.kind !== kind.value;
  group.disabled = group.hidden;
}});
kind.addEventListener('change', update);
update();
</script>"""))


def parse_profile(data):
    kind = data.get("type", "")
    if kind not in TYPES:
        raise ValueError("Выбери тип подключения из списка.")
    profile = {"type": kind}
    mtu = data.get("mtu", "").strip()
    if mtu:
        if not re.fullmatch(r"[0-9]{1,4}", mtu) or not 576 <= int(mtu) <= (1492 if kind == "pppoe" else 1500):
            raise ValueError("Укажи допустимый MTU: 576–1492 для PPPoE, до 1500 для остальных типов.")
        profile["mtu"] = int(mtu)
    if kind == "static":
        try:
            address = data.get("address", "").strip()
            if "/" not in address:
                raise ValueError()
            profile["address"] = str(IPv4Interface(address))
            profile["gateway"] = str(IPv4Address(data.get("gateway", "").strip()))
            dns = data.get("dns", "").strip()
            if dns:
                profile["dns"] = ", ".join(str(IPv4Address(part.strip())) for part in dns.split(","))
        except ValueError:
            raise ValueError("Проверь IPv4-адрес с префиксом, адрес шлюза и список DNS.") from None
    if kind == "pppoe":
        login = data.get("login", "").strip()
        if not login or len(login) > 80 or not login.isprintable():
            raise ValueError("Укажи имя пользователя PPPoE.")
        profile["login"] = login
        for key in ("service", "server"):
            value = data.get(key, "").strip()
            if value and (len(value) > 80 or not value.isprintable()):
                raise ValueError("Проверь имя службы и сервера PPPoE.")
            if value:
                profile[key] = value
    return profile


def probe_internet():
    with socket.create_connection(("1.1.1.1", 443), timeout=2):
        return True


def probe_dns():
    query = bytes.fromhex("123401000001000000000000076578616d706c6503636f6d0000010001")
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as client:
        client.settimeout(2)
        client.connect((WIFI_GATEWAY if ROUTER_MODE else ADDRESS, 53))
        client.send(query)
        response = client.recv(4096)
    return len(response) >= 12 and response[:2] == query[:2] and response[3] & 15 == 0 and int.from_bytes(response[6:8], "big") > 0


def diagnostics(check=False):
    results = ""
    if check:
        statuses = [("Маршрут по умолчанию", bool(default_route()))]
        with ThreadPoolExecutor(max_workers=2) as pool:
            for name, future in [(name, pool.submit(probe)) for name, probe in
                                 [("TCP до 1.1.1.1", probe_internet), ("Ответ локального DNS", probe_dns)]]:
                try:
                    passed = future.result()
                except OSError:
                    passed = False
                statuses.append((name, passed))
        results = "<dl>" + "".join(info(name, "Работает" if passed else "Проверка не прошла")
                                   for name, passed in statuses) + "</dl>"
        failed = [name for name, passed in statuses if not passed]
        event("Ошибка" if failed else "Успех",
              "Не прошли проверки: " + ", ".join(failed) if failed else "Диагностика пройдена")
        results += notice("Проверь соединение с Tenda и настройки DNS." if failed
                          else "Все три проверки пройдены.", "warn" if failed else "ok")
    return card("Проверка с Raspberry Pi", results + f"""<form method="post" action="/diagnostics">
<input type="hidden" name="csrf" value="{TOKEN}"><button>Запустить проверку</button></form>""")


def logs():
    events = reversed(panel_events())
    rows = "".join(f'<li><time>{e(when)}</time><strong>{e(level)}</strong><span>{e(message)}</span></li>'
                   for when, level, message in events)
    return card("События панели", f'<ol class="events">{rows}</ol>' if rows else "<p>Событий пока нет.</p>")


def document(path, body):
    title = NAV[path]
    nav = "".join(f'<a href="{url}" {"aria-current=page" if url == path else ""}>{label}</a>'
                  for url, label in NAV.items())
    return f"""<!doctype html><html lang="ru"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="dark"><title>{title} · Pi 5</title>
<style>
:root{{--base:#0a100e;--card:#111b17;--line:#2b473b;--text:#e3f4eb;--muted:#a3bcb0;--green:#82f9ac}}
*{{box-sizing:border-box}}body{{margin:0;background:var(--base);color:var(--text);font:1rem system-ui,sans-serif}}
header{{border-bottom:1px solid var(--line)}}.bar,main{{max-width:68rem;margin:auto;padding:1rem clamp(1rem,4vw,3rem)}}
.bar,nav{{display:flex;align-items:center;flex-wrap:wrap;gap:.75rem}}.bar{{justify-content:space-between}}
a{{color:var(--muted);text-decoration:none;border-radius:.3rem;padding:.45rem .6rem}}a:hover,a[aria-current]{{color:var(--green);background:#16291e}}
.brand,dd,time{{font-family:ui-monospace,Consolas,monospace}}.brand,dd{{color:var(--green)}}main{{padding-block:clamp(1.5rem,6vw,4rem)}}
h1{{font-size:clamp(2rem,6vw,3.4rem);margin:0 0 1.4rem;letter-spacing:-.04em}}h2{{font-size:1.1rem;margin:0 0 1rem}}
.cards{{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,15rem),1fr));gap:1rem}}
section{{background:var(--card);border:1px solid var(--line);border-radius:.55rem;padding:1.2rem}}dt,.muted,time{{color:var(--muted)}}dd{{margin:.2rem 0 .65rem}}dl{{margin:0}}
form,fieldset{{display:grid;gap:.9rem}}form{{max-width:32rem}}fieldset{{border:1px solid var(--line);min-width:0}}fieldset[hidden]{{display:none}}
label{{display:grid;gap:.35rem}}input,select,button{{font:inherit;color:inherit;background:var(--base);border:1px solid var(--line);border-radius:.3rem;padding:.6rem}}
button{{background:var(--green);color:#0a2014;font-weight:650;width:fit-content;cursor:pointer}}:focus-visible{{outline:2px solid var(--green);outline-offset:2px}}
.notice{{padding:.8rem 1rem;border-left:3px solid currentColor;background:#17231c}}.warn{{color:#ffd18b}}.ok{{color:var(--green)}}.note{{color:#bfd9cb}}
section+section,section+.cards,.cards+section{{margin-top:1rem}}.cards>section{{margin-top:0}}table{{border-collapse:collapse;width:100%;font-size:.92rem}}th,td{{text-align:left;padding:.65rem .5rem;border-bottom:1px solid var(--line)}}th{{color:var(--muted);font-weight:500}}.events{{padding:0;list-style:none;margin:0}}.events li{{display:flex;flex-wrap:wrap;gap:.5rem 1rem;padding:.6rem 0;border-bottom:1px solid var(--line)}}
</style><header><div class="bar"><strong class="brand">&gt;_ PI 5</strong><nav aria-label="Разделы">{nav}</nav></div></header>
<main><h1>{title}</h1>{body}</main></html>"""


class Panel(BaseHTTPRequestHandler):
    timeout = 5

    def page(self, body, status=200):
        content = document(self.path, body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'")
        self.send_header("Content-Length", str(len(content)))
        self.end_headers()
        self.wfile.write(content)

    @property
    def private(self):
        return self.server.server_address[0] == "127.0.0.1"

    def allowed_host(self):
        expected = "127.0.0.1:18080" if self.private else f"{ADDRESS}:8080"
        if self.headers.get("Host") != expected:
            self.send_error(400)
            return False
        return True

    def do_GET(self):
        if not self.allowed_host():
            return
        render = {"/": overview, "/wan": lambda: wan(self.private), "/diagnostics": diagnostics, "/logs": logs}
        if self.path not in render:
            self.send_error(404)
            return
        self.page(render[self.path]())

    def do_POST(self):
        if not self.allowed_host():
            return
        if self.path not in ("/wan", "/diagnostics"):
            self.send_error(404)
            return
        length = self.headers.get("Content-Length", "")
        if (not length.isascii() or not length.isdecimal() or len(length) > 4
                or not 0 < int(length) <= 4096):
            self.send_error(400)
            return
        try:
            params = parse_qs(self.rfile.read(int(length)).decode(), max_num_fields=12)
        except ValueError:
            self.send_error(400)
            return
        data = {key: values[0] for key, values in params.items()}
        if not compare_digest(data.get("csrf", "").encode(), TOKEN.encode()):
            self.send_error(403)
            return
        if self.path == "/diagnostics":
            self.page(diagnostics(check=True))
            return
        password = data.get("password", "")
        if password and not self.private:
            self.send_error(403)
            return
        try:
            profile = parse_profile(data)
            if password and (profile["type"] != "pppoe" or len(password) > 256
                             or not password.isprintable()):
                raise ValueError("Проверь пароль провайдера PPPoE.")
            with LOCK:
                if self.private and profile["type"] == "pppoe":
                    previous = load(SECRET, {})
                    if not password and previous.get("login") != profile["login"]:
                        raise ValueError("Укажи пароль провайдера для этого имени пользователя.")
                    if password:
                        save(SECRET, {"login": profile["login"], "password": password})
                save(PROFILE, profile)
        except ValueError as error:
            self.page(notice(str(error)) + wan(self.private), 422)
            return
        event("Интернет", f"Сохранён черновик: {TYPES[profile['type']]}")
        self.page(notice("Черновик сохранён.", "ok") + wan(self.private))


if __name__ == "__main__":
    with ThreadingHTTPServer((ADDRESS, 8080), Panel) as lan:
        with ThreadingHTTPServer(("127.0.0.1", 18080), Panel) as private:
            Thread(target=private.serve_forever, daemon=True).start()
            lan.serve_forever()

