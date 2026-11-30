from html import escape
from status import TOKEN, card
from wifi_lan import ROUTER_MODE, WIFI_LAN, WIFI_GATEWAY
import repeater_card


def hidden(action):
    return f'<input type="hidden" name="csrf" value="{TOKEN}"><input type="hidden" name="action" value="{action}">'


def lan_page(request):
    state = request({"action":"lan-state"})
    leases = state["leases"]
    rows = "".join(f'<tr><td>{escape(r["name"] or "—")}</td><td>{escape(r["ip"])}</td><td>{escape(r["mac"])}</td></tr>' for r in leases)
    table = ('<div style="overflow:auto"><table><thead><tr><th>Устройство</th><th>IP</th><th>MAC</th></tr></thead><tbody>'+rows+'</tbody></table></div>') if leases else '<p>Действующих аренд пока нет.</p>'
    ranges = card("Диапазон DHCP", f'''<form method="post">{hidden("set-pool")}
<p class="muted">Домашняя сеть {WIFI_LAN.network if ROUTER_MODE else "192.168.50.0/24"}. Изменение пула кратковременно переподключает клиентов.</p>
<label>Первый адрес<input required name="start" value="{escape(state['start'])}"></label>
<label>Последний адрес<input required name="end" value="{escape(state['end'])}"></label>
<label>Аренда, секунд<input required type="number" min="120" max="31536000" name="seconds" value="{state['seconds']}"></label>
<button>Применить DHCP</button></form>''')
    reservations = "".join(f'<li>{escape(mac)} → {escape(ip)}</li>' for mac,ip in state["reservations"].items())
    options = "".join(f'<option value="{escape(r["mac"])}">{escape(r["name"])} · {escape(r["ip"])}</option>' for r in leases)
    addresses = card("Закрепление адреса", f'''<ul>{reservations}</ul><form method="post">{hidden("reserve")}
<label>MAC устройства<input required name="mac" list="leased"><datalist id="leased">{options}</datalist></label>
<label>Закреплённый IPv4<input name="ip" placeholder="Пустое поле снимает привязку"></label>
<button>Сохранить привязку</button></form>''')
    return card("Действующие аренды",table)+ '<div class="cards">'+ranges+addresses+'</div>'


def wifi_page(request):
    p=request({"action":"wifi-state"})
    selected=lambda active: " selected" if active else ""
    channels = "".join(f'<option value="{n}"{selected(n==p["channel"])}>{n or "Авто"}</option>' for n in (0,1,6,11,36,40,44,48))
    test = ""
    if p["ssid"] and not ROUTER_MODE:
        if p["trial_end"]:
            test = card("Пробное включение",f'<p>Идёт проверка Wi-Fi. Возврат к предыдущему подключению выполняется автоматически.</p><form method="post">{hidden("restore-wifi")}<button>Вернуться сейчас</button></form>')
        else:
            test = card("Проверить Wi-Fi на две минуты",f'<p>Оставь кабель между ноутбуком и Pi. На время проверки Pi отключится от Tenda, и устройства за Pi временно потеряют интернет. Подключи телефон к домашнему SSID и открой https://{WIFI_GATEWAY}/. Через две минуты Pi сама вернётся к Tenda.</p><form method="post">{hidden("test-wifi")}<button>Начать двухминутную проверку</button></form>')
    repeater = repeater_card.panel(p.get("repeater",{})) if ROUTER_MODE else ""
    return repeater + card("Домашняя точка доступа", f'''<form method="post">{hidden("save-wifi")}
<p class="muted">Домашняя сеть {WIFI_LAN.network}, защита WPA2.</p>
<label>Имя сети (SSID)<input required maxlength="32" name="ssid" value="{escape(p["ssid"],quote=True)}"></label>
<label>Пароль Wi-Fi<input type="password" name="psk" minlength="8" maxlength="63" autocomplete="new-password" placeholder="{'Оставь пустым, чтобы сохранить пароль' if p['ssid'] else '8–63 символа ASCII'}"></label>
<label>Диапазон<select name="band" id="band"><option value="bg"{selected(p["band"]=="bg")}>2,4 ГГц</option><option value="a"{selected(p["band"]=="a")}>5 ГГц</option></select></label>
<label>Канал<select name="channel" id="channel">{channels}</select></label>
<label><span><input type="checkbox" name="hidden" value="yes" {"checked" if p["hidden"] else ""}> Скрыть SSID</span></label><button>Сохранить профиль точки доступа</button></form>
<script>const band=document.querySelector('#band'), chan=document.querySelector('#channel');
function filter(){{for(const opt of chan.options){{const n=Number(opt.value);opt.disabled=n>0 && ((band.value==='a')!==(n>=36));}}if(chan.selectedOptions[0]?.disabled)chan.value='0';}}
band.onchange=filter;filter();</script>''') + test

