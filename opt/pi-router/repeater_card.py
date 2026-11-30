from datetime import datetime
from html import escape
from zoneinfo import ZoneInfo

LABELS={"ok":"На связи","partial":"Есть потери ping","no_reply":"Wi-Fi подключён · нет ответа на ping",
        "offline":"Wi-Fi разъединён","no_address":"Wi-Fi подключён · адрес DHCP неизвестен",
        "probe_error":"Wi-Fi подключён · ошибка проверки ping","unknown":"Нет данных о радиолинии"}

def stamp(ts):
    return datetime.fromtimestamp(ts,ZoneInfo("Europe/Moscow")).strftime("%d.%m %H:%M:%S")

def details(data):
    sample=data.get("last")
    if not sample:
        if data.get("error"):
            return '<p>История повторителя временно недоступна.</p>'
        return '<p>Ожидание первой проверки повторителя.</p>'
    stale=data["stale"]
    state="Нет свежих измерений" if stale else LABELS.get(sample["state"],"Нет данных")
    connected=sample["connected"]
    age="—" if connected is None or stale else f"{connected//3600} ч {(connected%3600)//60} мин"
    rtt="—" if sample["rtt"] is None or stale else f'{sample["rtt"]:.1f} мс'.replace(".",",")
    speeds="—" if stale or sample["tx"] is None or sample["rx"] is None else f'{sample["tx"]:g} / {sample["rx"]:g} Мбит/с'.replace(".",",")
    stats=data["stats"]
    sent,received=stats["sent"] or 0,stats["received"] or 0
    lost=f"{sent-received} из {sent} запросов" if sent else "Пока нет запросов"
    radio=f'{stats["known"]-stats["offline"]} из {stats["known"]} проверок' if stats["known"] else "Пока нет измерений"
    events="".join(f'<li><time>{stamp(item["ts"])} МСК</time> · {escape(item["message"])}</li>' for item in data["events"])
    address=escape(sample["address"] or "")
    admin=f'<a href="http://{address}/" rel="noreferrer">Панель Tenda · {address}</a>' if address and not stale else ""
    return f'''<p><strong>{state}</strong> · {stamp(sample["ts"])} МСК</p>
<dl><dt>Время текущего Wi-Fi-соединения</dt><dd>{age}</dd>
<dt>Скорость радиолинии · передача / приём на Pi</dt><dd>{speeds}</dd>
<dt>Средний ping в последней проверке</dt><dd>{rtt}</dd>
<dt>Wi-Fi подключён за последние 24 часа</dt><dd>{radio}</dd>
<dt>Потери ping за последние 24 часа</dt><dd>{lost}</dd></dl>
<p class="muted">Pi проверяет соединение с Tenda раз в минуту. В статистику входят только выполненные измерения.</p>
{admin}<h3>Последние изменения за 7 дней</h3><ul>{events}</ul>'''

def panel(data):
    return ('<section id="repeater"><h2>Повторитель Tenda</h2><div id="repeater-result">'+details(data)
            +'</div><p id="repeater-error" class="muted" hidden>Обновление недоступно. Показана последняя проверка.</p></section>'
            +'''<script>
async function refreshRepeater(){
 const warning=document.getElementById('repeater-error');
 try{
  const res=await fetch('/wifi/repeater-status',{cache:'no-store',redirect:'error'});
  if(!res.ok)throw Error();
  document.getElementById('repeater-result').innerHTML=await res.text();
  warning.hidden=true;
 }catch{warning.hidden=false;}
 setTimeout(refreshRepeater,60000);
}
setTimeout(refreshRepeater,60000);
</script>''')
