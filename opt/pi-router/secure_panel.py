import panel_auth as auth
from urllib.parse import urlsplit, quote
import hashlib
import ssl
import atexit
import signal
import sqlite3
import console_view
import repeater_card
import block_screen
import household_pages
from device_monitor import Monitor, PERIODS
from status import *
from dns_page import dns_page
from wifi_lan import WIFI_GATEWAY, PREVIOUS_WIFI_GATEWAY, ROUTER_MODE
from zapret_page import zapret_page
from home_pages import lan_page, wifi_page
from time import monotonic

CREDS = Path(os.environ["CREDENTIALS_DIRECTORY"])
PASSWORD = STATE / "admin-hash.json"
NAV.update({"/dns":"DNS", "/lan":"LAN и DHCP", "/wifi":"Wi-Fi", "/access": "Доступ", "/clients": "Устройства", "/traffic": "Трафик", "/admin": "Администратор"})
NAV["/zapret"] = "Zapret"
NAV["/maintenance"] = "Обслуживание"
MONITOR = Monitor(STATE, event, panel_events)


def admin():
    return card("Сменить пароль входа", f'<form method="post"><input type="hidden" name="csrf" value="{TOKEN}">'
                '<label>Новый пароль<input required minlength="12" maxlength="128" type="password" autocomplete="new-password" name="new"></label>'
                '<label>Повтори пароль<input required type="password" autocomplete="new-password" name="again"></label>'
                '<button>Изменить пароль</button></form>')


def clients():
    return household_pages.devices(rule_request)


def counters():
    stats = {}
    for name in ("eth0", "wlan0", default_route().get("dev")):
        if not name or name in stats:
            continue
        directory = Path("/sys/class/net") / name / "statistics"
        if directory.is_dir():
            stats[name] = {key: int((directory / (key + "_bytes")).read_text()) for key in ("rx", "tx")}
    return {"time": monotonic(), "interfaces": stats}


def traffic():
    rows = "".join(card(name, "<dl>"+info("Получено, МиБ", round(values["rx"]/1048576, 2))
                        +info("Отправлено, МиБ", round(values["tx"]/1048576, 2))
                        +f'<dt>Приём / передача</dt><dd id="rate-{e(name)}">Идёт измерение…</dd></dl>')
                   for name, values in counters()["interfaces"].items())
    return '<div class="cards">' + rows + """</div><script>
let last;
async function sample(){
 try{
 const response=await fetch('/api/traffic'); if(!response.ok) throw Error();
 const now=await response.json();
 if(last) for(const [dev, v] of Object.entries(now.interfaces)){
 const node=document.getElementById('rate-'+dev), old=last.interfaces[dev];
 if(node && old && now.time>last.time){
 const rate=k=>(Math.max(0,v[k]-old[k])/(now.time-last.time)/1024).toFixed(1);
 node.textContent=rate('rx')+' / '+rate('tx')+' КиБ/с';}}
 last=now;
 }catch{document.querySelectorAll('[id^=rate-]').forEach(n=>n.textContent='Нет данных');}
 setTimeout(sample,2000);
}sample();</script>"""


def internet():
    html = wan(True).replace("Сохранить черновик", "Сохранить профиль WAN").replace(
        "Профиль хранится как черновик. Текущий интернет работает в тестовой схеме через Tenda.",
        "Сохранение создаёт профиль NetworkManager без автоматического переключения.")
    if Path("/opt/pi-router/pppoe-router-mode").is_file():
        session = next((r for r in json.loads(ip("route","show","default")) if r.get("dev") == "ppp0"), None)
        connected = "PPPoE подключён · провайдер выдал маршрут через ppp0."
        pending = "Кабель подключён. Активной сессии PPPoE пока нет."
        status = connected if session else (pending if Path("/sys/class/net/eth0/operstate").read_text().strip() == "up" else "Нет физического соединения на порту провайдера.")
        html = notice(status, "ok" if session else "note") + html.replace(
            "Сохранение создаёт профиль NetworkManager без автоматического переключения.",
            "Для PPPoE введи логин и пароль провайдера. Сохранение запускает подключение и включает автозапуск.").replace(
            "<button>Сохранить профиль WAN</button>", "<button>Сохранить настройки</button>").replace(
            "const update = () =>", "const submit = kind.form.querySelector('button'); const caption = () => {submit.textContent = kind.value === 'pppoe' ? 'Сохранить и подключить PPPoE' : 'Сохранить настройки';}; kind.addEventListener('change', caption); caption(); const update = () =>")
    return html.replace('<label>Имя сервера PPPoE<input', '<label hidden>Имя сервера PPPoE<input disabled').replace(
        '<label>Тип подключения', '<p>Проводной WAN при переходе: eth0</p><label>Тип подключения')


def rule_request(data):
    with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as backend:
        backend.settimeout(35)
        backend.connect("/run/pi-wan-profile.sock")
        backend.sendall(json.dumps(data).encode()+b"\n")
        result=json.loads(backend.makefile("rb").readline(262144))
    if "error" in result:
        raise ValueError(result["error"])
    return result


def access():
    try:
        items=rule_request({"action":"list"})["rules"]
    except (OSError,ValueError):
        return notice("Служба управления доступом недоступна.")
    rows=[]
    for item in items:
        label={"allow":"Доступ разрешён","block":"Интернет заблокирован","schedule":"Доступ по расписанию"}[item["mode"]]
        if item.get("start"):
            label+=": "+item["start"]+"–"+item["end"]
        if item.get("up"):
            label+=f' · отдача {item["up"]} КиБ/с'
        if item.get("down"):
            label+=f' · загрузка {item["down"]} КиБ/с'
        rows.append(info(item["mac"],label))
    choices="".join(f'<option value="{e(row["lladdr"])}">{e(row["dst"])}</option>'
                    for row in json.loads(ip("neigh","show","dev","wlan0" if ROUTER_MODE else "eth0")) if row.get("lladdr"))
    return card("Действующие правила", "<dl>"+"".join(rows)+"</dl>" if rows else "Ограничений нет.") + card("Правило для устройства",f"""
<form method="post"><input type="hidden" name="csrf" value="{TOKEN}">
<label>MAC-адрес LAN-устройства<input name="mac" required list="macs" placeholder="00:11:22:33:44:55"></label><datalist id="macs">{choices}</datalist>
<label>Интернет<select name="mode"><option value="allow">Разрешить</option><option value="block">Заблокировать</option><option value="schedule">Разрешать ежедневно в заданное время</option></select></label>
<fieldset><legend>Расписание по времени Raspberry Pi</legend><label>С<input type="time" name="start"></label><label>До<input type="time" name="end"></label></fieldset>
<label>Максимальная отдача, КиБ/с<input type="number" min="1" name="up" placeholder="Без ограничения"></label>
<label>Максимальная загрузка IPv4, КиБ/с<input type="number" min="1" name="down" placeholder="Без ограничения"></label>
{'' if ROUTER_MODE else '<label>IPv4 для ограничения загрузки<input name="ip" placeholder="192.168.50.…"></label>'}
<p class="muted">Для снятия правила выбери «Разрешить» и оставь ограничения скорости пустыми.</p>
<button>Применить к устройству</button></form>""")


class SecurePanel(Panel):
    def valid_host(self):
        address, port = self.server.server_address
        allowed = {f"{address}:{port}"}
        if port == 443:
            allowed.add(address)
        hosts = self.headers.get_all("Host", [])
        if len(hosts) != 1 or hosts[0] not in allowed:
            self.send_error(400)
            return False
        return True

    def current_credential(self):
        return auth.credential(PASSWORD, CREDS / "bootstrap")

    def authorized(self):
        self.csrf = auth.session(self,self.current_credential()[0])
        if self.csrf:
            return True
        if self.path.startswith("/api/"):
            self.send_error(401)
        elif self.command == "POST":
            auth.login_page(self, error="Сеанс завершён. Войди снова.", status=401)
        else:
            target = self.path if self.path in NAV else "/"
            auth.redirect(self, "/login?next="+quote(target,safe=""))
        return False

    def sign_in(self):
        try:
            fields = auth.read_form(self)
        except ValueError:
            self.send_error(400)
            return
        challenge = auth.cookie_value(self,auth.CHALLENGE)
        origin = self.headers.get("Origin")
        if origin and origin != "https://"+self.headers["Host"]:
            auth.login_page(self,error="Обнови страницу входа и отправь форму с адреса панели.",status=403)
            return
        if not challenge:
            auth.login_page(self,error="Браузер не передал cookie входа. Разреши cookie для этого адреса панели и обнови страницу.",status=403)
            return
        if not compare_digest(challenge.encode(),fields.get("csrf","").encode()):
            auth.login_page(self,error="Обнови страницу и повтори вход.",status=403)
            return
        target = fields.get("next","/")
        if target not in NAV:
            target = "/"
        version, salt = self.current_credential()
        status = auth.check_password(self.client_address[0],fields.get("username",""),fields.get("password",""),version,salt)
        if status != 200:
            message = "Слишком много попыток. Повтори через пять минут." if status == 429 else "Логин или пароль не подошли."
            auth.login_page(self,target,message,status)
            return
        handle = auth.new_session(version)
        auth.redirect(self,target,[auth.cookie(auth.SESSION,handle,auth.MAX_AGE),auth.cookie(auth.CHALLENGE,"",0)])

    def page(self, body, status=200):
        signout = f'<form method="post" action="/logout"><input type="hidden" name="csrf" value="{self.csrf}"><button>Выйти</button></form>'
        body = body.replace(f'name="csrf" value="{TOKEN}"', f'name="csrf" value="{self.csrf}"')
        content = console_view.layout(self.path,body,NAV,signout).encode()
        self.send_response(status)
        self.send_header("Content-Type","text/html; charset=utf-8")
        self.send_header("Cache-Control","no-store")
        self.send_header("X-Frame-Options","DENY")
        self.send_header("Content-Security-Policy","default-src 'self'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; connect-src 'self'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'")
        self.send_header("Content-Length",str(len(content)))
        self.end_headers()
        self.wfile.write(content)

    def do_GET(self):
        if not self.valid_host():
            return
        route = urlsplit(self.path)
        if route.path == "/blocked":
            return block_screen.show(self)
        if route.path == "/login":
            target = parse_qs(route.query).get("next",["/"])[0]
            target = target if target in NAV else "/"
            if auth.session(self,self.current_credential()[0]):
                auth.redirect(self,target)
            else:
                auth.login_page(self,target)
            return
        if not self.authorized():
            return
        if route.path == "/assets/author-avatar.jpg":
            avatar = (console_view.ROOT / "author-avatar.jpg").read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "image/jpeg")
            self.send_header("Content-Length", str(len(avatar)))
            self.send_header("Cache-Control", "private, max-age=3600")
            self.end_headers()
            self.wfile.write(avatar)
            return
        if route.path == "/wifi/repeater-status":
            try:
                fragment=repeater_card.details(rule_request({"action":"repeater-state"})).encode()
            except (OSError,ValueError):
                self.send_error(503)
                return
            self.send_response(200)
            self.send_header("Content-Type","text/html; charset=utf-8")
            self.send_header("Cache-Control","no-store")
            self.send_header("Content-Length",str(len(fragment)))
            self.end_headers()
            self.wfile.write(fragment)
            return
        if route.path in ("/api/traffic", "/api/device", "/api/device/history", "/api/device/events"):
            if route.path == "/api/device/history":
                period = parse_qs(route.query).get("period", ["1h"])[0]
                if period not in PERIODS:
                    self.send_error(400)
                    return
                try:
                    payload = MONITOR.history(period)
                except sqlite3.Error:
                    self.send_error(503)
                    return
            elif route.path == "/api/device":
                payload = MONITOR.live
            elif route.path == "/api/device/events":
                items = panel_events()
                if parse_qs(route.query).get("recent") == ["1"]:
                    items = items[-3:]
                payload = [[when,console_view.local_time(when),source,msg] for when,source,msg in reversed(items)]
            else:
                payload = counters()
            content = json.dumps(payload, ensure_ascii=False).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(content)
            return
        views = {"/zapret":lambda: zapret_page(rule_request), "/dns":lambda: dns_page(rule_request), "/lan":lambda: lan_page(rule_request), "/wifi":lambda: wifi_page(rule_request), "/": lambda: console_view.dashboard(panel_events(),default_route()), "/access": access, "/clients": clients, "/traffic": traffic, "/admin": admin,
                 "/logs": lambda: console_view.journal(panel_events()), "/maintenance":lambda: household_pages.maintenance(rule_request), "/diagnostics": diagnostics, "/wan": internet}
        if self.path in views:
            try:
                self.page(views[self.path]())
            except (ValueError, OSError):
                self.page(notice("Не удалось получить сетевые параметры. Обнови страницу."),503)
        else:
            self.send_error(404)

    def do_POST(self):
        if not self.valid_host():
            return
        if self.path == "/login":
            return self.sign_in()
        if not self.authorized():
            return
        if self.path not in ("/wan","/admin","/access","/lan","/wifi","/logout","/diagnostics","/dns","/zapret","/clients","/maintenance"):
            self.send_error(404)
            return
        length = self.headers.get("Content-Length", "")
        if not re.fullmatch(r"[0-9]{1,4}", length) or int(length)>8192:
            self.send_error(400)
            return
        try:
            data = {k:v[0] for k,v in parse_qs(self.rfile.read(int(length)).decode(), max_num_fields=16).items()}
            if not compare_digest(data.pop("csrf","").encode(), self.csrf.encode()):
                self.send_error(403)
                return
            routes = {"/dns":(("dns-save","dns-delete","ads-toggle"),dns_page),
                      "/zapret":(("zapret-save","zapret-delete","zapret-power","zapret-toggle"),zapret_page),
                      "/clients":(("device-save","fair-save"),household_pages.devices),
                      "/maintenance":(("night-save",),household_pages.maintenance)}
            if self.path in routes:
                allowed, view = routes[self.path]
                if data.get("action") not in allowed:
                    self.send_error(400)
                    return
                try:
                    reply=rule_request(data)
                except (ValueError,OSError) as error:
                    self.page(notice(str(error))+view(rule_request),422)
                    return
                event(NAV[self.path],reply["message"])
                auth.redirect(self,self.path)
                return
            if self.path == "/logout":
                auth.drop_session(self)
                auth.redirect(self,"/login",[auth.cookie(auth.SESSION,"",0)])
                return
            if self.path == "/diagnostics":
                self.page(diagnostics(check=True))
                return
            if self.path in ("/lan","/wifi"):
                allowed = {"set-pool","reserve"} if self.path == "/lan" else {"save-wifi","test-wifi","restore-wifi"}
                if data.get("action") not in allowed:
                    self.send_error(400)
                    return
                result = rule_request(data)
                event(NAV[self.path],result["message"])
                view = lan_page if self.path == "/lan" else wifi_page
                self.page(notice(result["message"],"ok")+view(rule_request))
                return
            if self.path == "/access":
                data["action"]="access"
                reply=rule_request(data)
                event("Доступ",reply["message"])
                self.page(notice(reply["message"],"ok")+access())
                return
            if self.path == "/admin":
                new = data.get("new","")
                if not 12 <= len(new) <= 128 or new != data.get("again"):
                    raise ValueError("Введи совпадающие пароли длиной от 12 до 128 символов.")
                salt = os.urandom(16)
                digest = hashlib.pbkdf2_hmac("sha256", new.encode(), salt, 300000)
                save(PASSWORD, {"salt":salt.hex(),"hash":digest.hex()})
                event("Администратор","Пароль входа изменён")
                auth.redirect(self,"/login",[auth.cookie(auth.SESSION,"",0)])
                return
            data.pop("action",None)
            profile = parse_profile(data)
            with LOCK:
                with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as backend:
                    backend.settimeout(15)
                    backend.connect("/run/pi-wan-profile.sock")
                    backend.sendall(json.dumps(data).encode()+b"\n")
                    reply = json.loads(backend.makefile("rb").readline(8192))
                if "error" in reply:
                    raise ValueError(reply["error"])
                save(PROFILE,profile)
            event("Интернет","Сохранён профиль NetworkManager: "+TYPES[profile["type"]])
            self.page(notice(reply["message"],"ok")+internet())
        except (ValueError,OSError) as err:
            if self.path in ("/lan","/wifi"):
                self.page(notice(str(err))+'<a href="">Вернуться к настройкам</a>',422)
                return
            self.page(notice(str(err))+(admin() if self.path=="/admin" else access() if self.path == "/access" else internet()),422)


class Redirect(BaseHTTPRequestHandler):
    def do_GET(self):
        address, port = self.server.server_address
        if port in (80,443) and self.headers.get("Host") not in (address,f"{address}:{port}"):
            host=block_screen.picture_host(self.headers.get("Host")) if port==80 else ""
            if host:
                return block_screen.show(self,host)
            self.send_error(421)
            return
        if port == 8080:
            target = f"https://{ADDRESS}:8443/"
        else:
            path = self.path if self.path in NAV or self.path == "/login" else "/"
            target = f"https://{WIFI_GATEWAY}{path}"
        self.send_response(302)
        self.send_header("Location", target)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", "0")
        self.end_headers()

    do_HEAD = do_GET


if __name__ == "__main__":
    MONITOR.start()
    atexit.register(MONITOR.flush)
    def shutdown(signum, frame):
        raise SystemExit(0)
    signal.signal(signal.SIGTERM, shutdown)
    event("Система", "Запущен мониторинг Raspberry Pi.")
    ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.minimum_version=ssl.TLSVersion.TLSv1_2
    ctx.load_cert_chain(CREDS/"cert", CREDS/"key")
    class WifiServer(ThreadingHTTPServer):
        def server_bind(self):
            self.socket.setsockopt(socket.SOL_IP, getattr(socket,"IP_FREEBIND",15), 1)
            super().server_bind()

    wifi_ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    wifi_ctx.minimum_version=ssl.TLSVersion.TLSv1_2
    wifi_ctx.load_cert_chain(CREDS/"wifi-cert", CREDS/"wifi-key")
    def listen(address, port, handler, tls=None):
        listener = WifiServer((address, port), handler)
        if tls:
            listener.socket = tls.wrap_socket(listener.socket, server_side=True)
        Thread(target=listener.serve_forever, daemon=True).start()

    for address in (WIFI_GATEWAY, PREVIOUS_WIFI_GATEWAY):
        listen(address, 80, Redirect)
        listen(address, 8443, SecurePanel, wifi_ctx)
    listen(WIFI_GATEWAY, 443, SecurePanel, wifi_ctx)
    listen(PREVIOUS_WIFI_GATEWAY, 443, Redirect, wifi_ctx)
    with WifiServer((ADDRESS,8443), SecurePanel) as server:
        server.socket=ctx.wrap_socket(server.socket,server_side=True)
        with WifiServer((ADDRESS,8080), Redirect) as redirect:
            Thread(target=redirect.serve_forever,daemon=True).start()
            server.serve_forever()







