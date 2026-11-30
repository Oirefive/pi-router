from datetime import datetime
from html import escape
from pathlib import Path
from zoneinfo import ZoneInfo

from wifi_lan import WIFI_GATEWAY

ROOT = Path(__file__).parent
CSS = (ROOT / "console.css").read_text()
JS = (ROOT / "dashboard.js").read_text()
EVENT_JS = (ROOT / "event_list.js").read_text()
AUTHOR_LINK = '''<a class="author-link" href="https://github.com/Oirefive" target="_blank"
rel="noopener noreferrer" aria-label="Автор проекта: @Oirefive на GitHub (в новой вкладке)">
<img src="/assets/author-avatar.jpg" width="36" height="36" alt="">
<span><small>Автор на GitHub</small><strong>@Oirefive</strong></span></a>'''
MOSCOW = ZoneInfo("Europe/Moscow")
GROUPS = [
    ("Мониторинг", ("/", "/traffic", "/logs")),
    ("Домашняя сеть", ("/wan", "/wifi", "/lan", "/clients", "/dns")),
    ("Правила", ("/access", "/zapret")),
    ("Система", ("/diagnostics", "/maintenance", "/admin")),
]
ICONS = {
    "/": "M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z",
    "/traffic": "M2 13h4l4-9 4 16 3-8h5",
    "/logs": "M5 3h14v18H5z M8 8h8 M8 12h8 M8 16h5",
    "/wan": "M3 12h18 M12 3a9 9 0 1 0 .01 0 M12 3c-5 4-5 14 0 18 5-4 5-14 0-18",
    "/wifi": "M2 8q10-9 20 0 M5 12q7-7 14 0 M8 16q4-4 8 0 M11 20q1-1 2 0",
    "/lan": "M9 3h6v5H9z M12 8v5 M4 17v-4h16v4 M1 17h6v4H1z M17 17h6v4h-6z",
    "/clients": "M2 4h14v11H2z M6 19h6 M9 15v4 M17 9h5v12h-5z",
    "/dns": "M4 4h16v6H4z M4 14h16v6H4z M7 7h2 M7 17h2",
    "/access": "M12 2l8 4v6q0 6-8 10-8-4-8-10V6z M8 12l3 3 5-6",
    "/zapret": "M13 2L4 14h7l-1 8 10-14h-8z",
    "/diagnostics": "M3 3v18h18 M6 14l4-5 4 3 6-7",
    "/admin": "M8 10V7a4 4 0 1 1 8 0v3 M5 10h14v11H5z M12 14v3",
    "/maintenance":"M20 13a8 8 0 0 1-15-5 7 7 0 0 0 15 5z",
    "cpu": "M6 6h12v12H6z M9 2v4 M15 2v4 M9 18v4 M15 18v4 M2 9h4 M2 15h4 M18 9h4 M18 15h4",
    "temp": "M9 14V5a3 3 0 1 1 6 0v9a5 5 0 1 1-6 0 M12 8v9",
    "ram": "M2 6h20v11H2z M6 9v5 M10 9v5 M14 9v5 M18 9v5 M5 17v3 M9 17v3 M13 17v3 M17 17v3",
    "disk": "M5 5h14l3 10v4H2v-4z M2 15h20 M17 17h2",
}


def icon(name):
    return f'<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linejoin="round" stroke-linecap="round" aria-hidden="true"><path d="{ICONS[name]}"/></svg>'


def layout(path, body, nav, signout):
    groups = []
    for group, routes in GROUPS:
        links = []
        for url in routes:
            active = ' aria-current="page"' if path == url else ""
            links.append(f'<a href="{url}"{active}>{icon(url)}<span>{escape(nav[url])}</span></a>')
        groups.append(f'<div class="nav-group"><p>{group}</p>{"".join(links)}</div>')
    group_name = next(name for name, routes in GROUPS if path in routes)
    title = escape(nav[path])
    return f'''<!doctype html><html lang="ru"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="color-scheme" content="dark"><title>{title} · Pi Router</title><style>{CSS}</style></head><body>
<a class="skip" href="#main">К содержимому</a><header class="mobile"><b><i>&gt;_</i> Pi Router</b>{AUTHOR_LINK}<button id="menu" aria-expanded="false" aria-controls="rail">Меню</button></header>
<aside id="rail"><div class="brand"><i>&gt;_</i><span>Pi Router</span></div><nav aria-label="Разделы панели">{"".join(groups)}</nav><footer class="rail-footer">{AUTHOR_LINK}<div class="rail-foot"><code>{WIFI_GATEWAY}</code>{signout}</div></footer></aside>
<main id="main"><header class="page-head"><div><p class="crumb">{group_name}</p><h1>{title}</h1></div></header>{body}</main>
<script>const menu=document.getElementById('menu');menu.onclick=()=>{{const open=document.body.classList.toggle('menu-open');menu.setAttribute('aria-expanded',String(open));}};document.addEventListener('keydown',e=>{{if(e.key==='Escape'&&document.body.classList.contains('menu-open')){{menu.click();menu.focus();}}}});</script></body></html>'''


def local_time(value):
    return datetime.fromisoformat(value).astimezone(MOSCOW).strftime("%d.%m.%Y · %H:%M:%S")


def event_rows(events):
    rows = []
    for when, source, message in events:
        rows.append(f'<li class="log-row"><time datetime="{escape(when)}">{local_time(when)}</time>'
                    f'<span class="log-source">{escape(source)}</span><span>{escape(message)}</span></li>')
    return "".join(rows)


def journal(events):
    categories = sorted({source for _, source, _ in events})
    options = "".join(f'<option>{escape(s)}</option>' for s in categories)
    return f'''<section><div class="section-head"><h2>События панели и устройства</h2>
<label class="inline">Категория<select id="category"><option value="">Все</option>{options}</select></label></div>
<p class="muted">Московское время · хранение 7 дней, до 1000 последних событий.</p><ul class="log-list" id="events">{event_rows(reversed(events))}</ul>
<p id="no-events" hidden>В этой категории пока нет событий.</p><button class="secondary" id="more" hidden>Показать ещё</button></section>
<script>{EVENT_JS}</script>'''


def dashboard(events, route):
    tiles = []
    for key, label in (("cpu", "Процессор"), ("temp", "Температура CPU"), ("ram", "Оперативная память"), ("disk", "Накопитель")):
        tiles.append(f'<section class="tile {key}"><h2>{icon(key)}{label}</h2><strong id="v-{key}">—</strong>'
                     f'<span class="tile-detail" id="s-{key}">Получение данных…</span></section>')
    via = escape(route.get("dev", "—"))
    last = event_rows(reversed(events[-3:])) or '<li class="muted">Событий пока нет.</li>'
    return f'''<div class="device-head"><b>Raspberry Pi 5</b><span id="fresh" role="status">Подключение к датчикам…</span></div>
<div class="tiles">{"".join(tiles)}</div>
<div class="dash-grid"><section class="chart-card"><div class="section-head"><h2>История нагрузки</h2>
<div class="seg" aria-label="Период графика"><button data-period="1h" aria-pressed="true">Час</button><button data-period="24h" aria-pressed="false">Сутки</button><button data-period="7d" aria-pressed="false">7 дней</button></div></div>
<div class="chart-tools"><label class="inline">Показатель<select id="metric"><option value="1">Загрузка CPU</option><option value="2">Температура CPU</option><option value="3">Занятая память</option></select></label><span class="muted">Время МСК</span></div>
<div id="chart" tabindex="0" role="group" aria-label="История измерений. Стрелки влево и вправо выбирают точку."><canvas aria-hidden="true"></canvas></div>
<div class="chart-foot"><span id="chart-value" aria-live="polite">Загрузка истории…</span><span id="chart-step"></span></div></section>
<section class="device-info"><h2>Состояние роутера</h2><dl>
<div><dt>Интернет</dt><dd id="wan">{'PPPoE подключён' if via=='ppp0' else via}</dd></div>
<div><dt>Шлюз Wi-Fi</dt><dd>{WIFI_GATEWAY}</dd></div><div><dt>Интерфейс WAN</dt><dd>{via}</dd></div>
<div><dt>Время работы</dt><dd id="uptime">—</dd></div></dl></section></div>
<section><div class="section-head"><h2>Последние события</h2><a class="text-link" href="/logs">Весь журнал</a></div><ul class="log-list" id="events">{last}</ul></section>
<script>{JS}</script><script>{EVENT_JS}</script>'''
