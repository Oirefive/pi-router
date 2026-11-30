from html import escape

from dns_page import hidden
from status import TOKEN, card, notice


def zapret_page(request):
    state = request({"action": "zapret-list"})
    enabled = state["enabled"]
    groups = state["groups"]
    active = sum(g["active"] for g in groups.values())

    def form(action, content, **values):
        fields = {"csrf": TOKEN, "revision": state["revision"], "action": "zapret-" + action, **values}
        return '<form method="post" action="/zapret">' + "".join(hidden(k, v) for k, v in fields.items()) + content + '</form>'

    def editor(key="", name="", domains=()):
        fields = (f'<label>Название сервиса<input name="name" maxlength="64" required value="{escape(name)}"></label>'
                  '<label>Домены, по одному на строке'
                  f'<textarea name="domains" rows="5" required autocapitalize="none" spellcheck="false">{escape(chr(10).join(domains))}</textarea></label>'
                  '<button>Сохранить список</button>')
        return form("save", fields, key=key)

    if not enabled:
        status = "Выключен"
    elif not active:
        status = "В ожидании выбора сайтов"
    elif state["service"] == "active":
        status = "Работает"
    else:
        status = "Служба не запущена"
    parts = [card("Состояние", notice(f"{status} · Выбрано сервисов: {active} из {len(groups)}",
                                     "ok" if state["service"] == "active" else "note")
                  + form("power", "<button>" + ("Выключить zapret" if enabled else "Включить zapret") + "</button>", on="0" if enabled else "1")
                  + '<p class="muted">Действует для устройств, у которых Raspberry Pi служит шлюзом. Выбор сохраняется после перезагрузки.</p>')]
    rows = []
    for key, g in groups.items():
        name = escape(g["name"])
        chosen = g["active"]
        rows.append(f'<article class="zg"><div class="zg-head"><strong>{name}</strong><span>{"Выбран" if chosen else "Отключён"}</span>'
                    + form("toggle", "<button>" + ("Отключить" if chosen else "Выбрать") + "</button>", key=key, on="0" if chosen else "1")
                    + f'</div><p class="zg-domains">{escape(", ".join(g["domains"]))}</p>'
                    + '<details><summary>Изменить домены</summary>' + editor(key, g["name"], g["domains"]) + '</details>'
                    + '<details><summary>Удалить сервис</summary>' + form("delete", f'<button>Удалить «{name}»</button>', key=key) + '</details></article>')
    parts.append(card("Сервисы", '<p class="muted">Каждый домен включает поддомены. Для Telegram список охватывает веб-версию и ссылки. Для стороннего плеера Anixart можно добавить его домен.</p>'
                      + ("".join(rows) if rows else "<p>Список пуст.</p>")
                      + '<details class="zg-add"><summary>Добавить сервис</summary>' + editor() + '</details>'))
    return "".join(parts) + """<style>.zg{padding:1rem 0;border-top:1px solid var(--line)}.zg-head{display:flex;align-items:center;gap:.7rem;flex-wrap:wrap}.zg-head span,.zg-domains{color:var(--muted);font-size:.88rem}.zg-domains{overflow-wrap:anywhere}.zg-head button{font-size:.88rem}.zg summary,.zg-add summary{cursor:pointer;color:var(--green)}.zg details,.zg-add{margin-top:.6rem}.zg details form,.zg-add form{margin:.8rem 0}.zg textarea,.zg-add textarea{font:inherit;resize:vertical;max-width:100%;background:var(--base);color:inherit;border:1px solid var(--line);padding:.65rem}</style>"""
