from html import escape
from status import TOKEN, card


def hidden(name,value):
    return f'<input type="hidden" name="{name}" value="{escape(value,quote=True)}">'


def form(name="", target=""):
    mode = {"-":"block","!":"picture","":"picture"}.get(target,"address")
    address = target if mode=="address" else ""
    return (f'<form method="post" action="/dns" class="dns-form">{hidden("csrf",TOKEN)}{hidden("action","dns-save")}'
            +hidden("original",name)+hidden("previous",target)
            +f'<label>Домен<input required name="domain" maxlength="253" value="{escape(name)}" placeholder="example.org" autocapitalize="none" spellcheck="false"></label>'
            +f'<label>Действие<select name="mode"><option value="address" {"selected" if mode=="address" else ""}>Вернуть IP-адрес</option>'
            +f'<option value="picture" {"selected" if mode=="picture" else ""}>Блокировать с HTTP-заглушкой</option><option value="block" {"selected" if mode=="block" else ""}>Блокировать на уровне DNS (NXDOMAIN)</option></select></label>'
            +f'<label class="target">IPv4 или IPv6<input name="address" value="{escape(address)}" placeholder="192.168.50.20"></label>'
            +f'<button>{"Сохранить изменения" if name else "Добавить правило"}</button></form>')


def dns_page(request):
    state=request({"action":"dns-list"})
    values,ads=state["records"],state["ads"]
    items=[]
    for name,target in sorted(values.items()):
        title=escape(name)
        result={"-":"Заблокирован","!":"Блокировка с заглушкой"}.get(target,escape(target))
        delete = ('<form method="post" action="/dns">'+hidden("csrf",TOKEN)+hidden("action","dns-delete")
                  +hidden("original",name)+hidden("previous",target)+'<button>Подтвердить удаление</button></form>')
        items.append(f'<li><strong>{title}</strong> · <code>{result}</code><details><summary>Изменить</summary>{form(name,target)}</details>'
                     +f'<details><summary>Удалить</summary>{delete}</details></li>')
    return (card("Реклама и трекеры",f'''<form method="post">{hidden("csrf",TOKEN)}{hidden("action","ads-toggle")}
            <label><span><input type="checkbox" name="enabled" value="yes" {"checked" if ads["enabled"] else ""}> Фильтровать рекламу и трекеры в домашней сети</span></label>
            <p class="muted">HaGeZi Multi LIGHT · {ads["count"]:,} доменов · обновлено {escape(ads["updated"])}. Список проверяется ежедневно.</p>
            <button>Применить фильтр</button></form>''')
            +card("Новое правило",'<p class="muted">Правило действует для домена и поддоменов. Обычный DNS проходит через Pi. VPN и защищённый DNS могут использовать свой сервер. HTTP показывает заглушку, для HTTPS браузер проверяет сертификат исходного сайта.</p><p><a href="/blocked">Посмотреть заглушку</a></p>'+form())
            +card("Действующие правила",'<ul class="dns-list">'+"".join(items)+'</ul>' if items else '<p>Правил пока нет.</p>')
            +'''<style>.dns-form .target[hidden]{display:none}.dns-list{list-style:none;padding:0}.dns-list li{padding:1rem 0;border-bottom:1px solid var(--line);overflow-wrap:anywhere}.dns-list details{margin-top:.5rem}.dns-list summary{cursor:pointer;color:var(--green)}.dns-list form{margin:.8rem 0}</style>
<script>for(const form of document.querySelectorAll('.dns-form')){const mode=form.elements.mode,field=form.elements.address;function update(){const needed=mode.value==='address';field.required=needed;field.disabled=!needed;field.closest('label').hidden=!needed;}mode.onchange=update;update();}</script>''')
