from datetime import datetime
from html import escape
from zoneinfo import ZoneInfo
from status import TOKEN, card

def hidden(action):
    return f'<input type="hidden" name="csrf" value="{TOKEN}"><input type="hidden" name="action" value="{action}">'

def mbps(value):
    return f'{value*8192/1000000:.2f}'.rstrip("0").rstrip(".") if value else ""

def devices(request):
    state=request({"action":"device-list"})
    cfg=state["settings"]
    rows=[]
    for item in sorted(state["devices"],key=lambda r:(not r["online"],-r["seen"])):
        name=escape(item["alias"] or item["name"] or "Без имени")
        alias=escape(item["alias"],quote=True)
        mac=escape(item["mac"])
        details=" · ".join(escape(x) for x in (item["ip"],item["name"] if item["alias"] else "",mac) if x)
        when=datetime.fromtimestamp(item["seen"],ZoneInfo("Europe/Moscow")).strftime("%d.%m %H:%M")
        badge="В сети" if item["online"] else f"Был в сети {when} МСК"
        down,up=(mbps(item[k]) for k in ("down","up"))
        cap=f'↓ {down or "∞"} · ↑ {up or "∞"} Мбит/с' if down or up else "Без персонального лимита"
        rows.append(f'''<details class="device-row"><summary><span><strong>{name}</strong><small>{details}</small></span>
        <span><b>{badge}</b><small>{cap}</small></span></summary><form method="post">{hidden("device-save")}
        <input type="hidden" name="mac" value="{mac}"><label>Имя в панели<input name="alias" maxlength="64" value="{alias}" placeholder="Например, телевизор в гостиной"></label>
        <label>Профиль загрузки<select class="preset"><option value="custom">Выбрать профиль</option><option value="">Без лимита</option>
        <option value="2">2 Мбит/с · сайты и картинки</option><option value="5">5 Мбит/с · видео 1080p</option><option value="20">20 Мбит/с · видео 4K</option></select></label>
        <label>Загрузка, Мбит/с<input type="number" name="down" min="0.01" max="1000" step="0.01" placeholder="Без лимита" value="{down}"></label>
        <label>Отдача, Мбит/с<input type="number" name="up" min="0.01" max="1000" step="0.01" placeholder="Без лимита" value="{up}"></label>
        <button>Сохранить устройство</button></form></details>''')
    return (card("Мои устройства",'<p class="muted">Выбери устройство, чтобы задать имя и скорость. История хранится 30 дней с последнего подключения.</p>'
                 +("".join(rows) or "<p>Пока нет замеченных устройств.</p>"))
            +card("Распределение скорости",f'''<p>Когда канал занят, CAKE делит доступную полосу между активными устройствами. Одно активное устройство может использовать всю свободную полосу в пределах своего лимита.</p>
            <p class="muted">Очередь настроена на 95% скорости тарифа. При слабом Wi-Fi или перегрузке у провайдера фактическая скорость будет ниже. Профили видео рассчитаны на один поток.</p>
            <form method="post">{hidden("fair-save")}<label>Тариф · загрузка, Мбит/с<input type="number" min="1" max="2500" required name="download" value="{cfg['download']}"></label>
            <label>Тариф · отдача, Мбит/с<input type="number" min="1" max="2500" required name="upload" value="{cfg['upload']}"></label><button>Применить скорость тарифа</button></form>''')
            +'''<style>.device-row{border-top:1px solid var(--line);padding:.8rem 0}.device-row summary{display:flex;gap:1rem;align-items:center;justify-content:space-between;cursor:pointer}.device-row summary span{min-width:0}.device-row summary span:last-child{text-align:right}.device-row summary small{display:block;color:var(--muted);overflow-wrap:anywhere}.device-row summary b{color:var(--green);font-weight:500}.device-row form{margin-top:1rem}</style>
<script>for(const s of document.querySelectorAll('.preset'))s.onchange=()=>{if(s.value!=='custom')s.form.elements.down.value=s.value;};</script>''')

def maintenance(request):
    state=request({"action":"night-state"})
    cfg=state["settings"]
    last=escape(state.get("last") or "Ещё не выполнялась")
    return card("Ночная перезагрузка",f'''<p>Pi перезагрузится один раз за ночное окно, если он проработал больше суток и трафик WAN и Wi-Fi оставался ниже порога каждую минуту заданного периода.</p>
    <form method="post">{hidden("night-save")}<label><span><input type="checkbox" name="enabled" value="yes" {"checked" if cfg["night"] else ""}> Включить ночную перезагрузку</span></label>
    <label>Начало окна, МСК<input required type="time" name="start" value="{cfg['start']}"></label>
    <label>Конец окна, МСК<input required type="time" name="end" value="{cfg['end']}"></label>
    <label>Период тишины, минут<input required type="number" name="idle_minutes" min="3" max="60" value="{cfg['idle_minutes']}"></label>
    <label>Порог трафика, КиБ/с<input required type="number" name="idle_kib" min="1" max="4096" value="{cfg['idle_kib']}"></label>
    <button>Сохранить расписание</button></form><p class="muted">Последняя автоматическая перезагрузка — {last}.</p>''')

