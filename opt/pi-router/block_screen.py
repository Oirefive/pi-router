import base64
from html import escape
from pathlib import Path
from dns_rules import domain_name, records

def picture_host(header):
    name, sep, port = (header or "").partition(":")
    if sep and port!="80":
        return ""
    try:
        host=domain_name(name)
    except ValueError:
        return ""
    labels=host.split(".")
    rules=records()
    for i in range(len(labels)):
        suffix=".".join(labels[i:])
        if suffix in rules:
            return host if rules[suffix]=="!" else ""
    return ""

def show(handler, host=""):
    art=base64.b64encode(Path(__file__).with_name("gate-cat.jpg").read_bytes()).decode()
    subject=f"<code>{escape(host)}</code>" if host else "Этот адрес"
    html=f'''<!doctype html><html lang="ru"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Сайт заблокирован · Pi Router</title><style>*{{box-sizing:border-box}}body{{margin:0;min-height:100vh;display:grid;place-items:center;background:#0a1113;color:#e8f1ed;font:17px/1.55 system-ui;text-align:center;padding:1.25rem}}main{{max-width:34rem}}img{{width:min(100%,24rem);border-radius:1rem}}h1{{font-size:clamp(2rem,7vw,3.6rem);letter-spacing:-.055em;line-height:1.06;margin:.6em 0 .2em}}p{{color:#acbdb9}}code{{color:#9be7b7;overflow-wrap:anywhere}}</style>
<main><img src="data:image/jpeg;base64,{art}" alt="Рыжий кот охраняет сетевой кабель у шлагбаума"><h1>Кот закрыл проход.</h1>
<p>{subject} заблокирован правилами домашней сети.</p></main></html>'''.encode()
    handler.send_response(403 if host else 200)
    handler.send_header("Content-Type","text/html; charset=utf-8")
    handler.send_header("Content-Length",str(len(html)))
    handler.send_header("Cache-Control","no-store")
    handler.send_header("Referrer-Policy","no-referrer")
    handler.send_header("Content-Security-Policy","default-src 'none'; img-src data:; style-src 'unsafe-inline'; frame-ancestors 'none'")
    handler.end_headers()
    if handler.command!="HEAD":
        handler.wfile.write(html)

