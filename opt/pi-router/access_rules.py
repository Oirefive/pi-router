import json
import os
import re
from datetime import datetime
from ipaddress import IPv4Address, IPv4Network
from pathlib import Path
from subprocess import run
from tempfile import NamedTemporaryFile
from wifi_lan import ROUTER_MODE

CONFIG = Path("/etc/pi-router-local/rules.json")
NAME = "pi_router_clients"


def read_rules():
    return json.loads(CONFIG.read_text()) if CONFIG.exists() else {}


def normalize(data):
    mac = data.get("mac", "").lower()
    if not re.fullmatch(r"(?:[0-9a-f]{2}:){5}[0-9a-f]{2}", mac) or int(mac[:2],16) & 1:
        raise ValueError("Введи MAC-адрес устройства.")
    policy = {"mac":mac}
    mode = data.get("mode","")
    if mode not in ("allow","block","schedule"):
        raise ValueError("Выбери режим доступа.")
    policy["mode"] = mode
    if mode == "schedule":
        for key in ("start","end"):
            val = data.get(key,"")
            if not re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]",val):
                raise ValueError("Укажи начало и конец интервала.")
            policy[key]=val
        if policy["start"] == policy["end"]:
            raise ValueError("Начало и конец интервала должны различаться.")
    for key in ("up","down"):
        val=data.get(key,"").strip()
        if val:
            if not re.fullmatch(r"[0-9]{1,7}",val) or not 1 <= int(val) <= 1000000:
                raise ValueError("Ограничение скорости должно быть от 1 до 1000000 КиБ/с.")
            policy[key]=int(val)
    if policy.get("down") and not ROUTER_MODE:
        try:
            addr=IPv4Address(data.get("ip",""))
        except ValueError:
            raise ValueError("Укажи IPv4 устройства для ограничения загрузки.") from None
        if addr not in IPv4Network("192.168.50.0/24") or int(addr) & 255 in (0,1,255):
            raise ValueError("Выбери адрес клиента проводной LAN.")
        policy["ip"]=str(addr)
    return policy


def apply(rules):
    hour = datetime.now().strftime("%H:%M")
    lines = [f"add table inet {NAME}", f"flush table inet {NAME}",
             f"add chain inet {NAME} forward {{ type filter hook forward priority -20; policy accept; }}"]
    prefix = f"add rule inet {NAME} forward "
    lan = "wlan0" if ROUTER_MODE else "eth0"
    egress = "pi_device_caps"
    lines.append(f"destroy table netdev {egress}")
    if ROUTER_MODE and any(p.get("down") for p in rules.values()):
        lines.extend([f"add table netdev {egress}",
                      f'add chain netdev {egress} download {{ type filter hook egress device "wlan0" priority 0; policy accept; }}'])
    for p in rules.values():
        outgoing = f'iifname "{lan}" ether saddr ' + p["mac"]
        blocked = p["mode"] == "block"
        if p["mode"] == "schedule":
            a,b=p["start"],p["end"]
            allowed = a <= hour < b if a < b else hour >= a or hour < b
            blocked = not allowed
        if blocked:
            lines.append(prefix+outgoing+" counter drop")
        elif p.get("up"):
            lines.append(prefix+outgoing+f' limit rate over {p["up"]} kbytes/second counter drop')
        if p.get("down"):
            limit = f'limit rate over {p["down"]} kbytes/second counter drop'
            if ROUTER_MODE:
                lines.append(f'add rule netdev {egress} download ether daddr {p["mac"]} ether type {{ ip, ip6 }} {limit}')
            else:
                lines.append(prefix+f'oifname "eth0" ip daddr {p["ip"]} {limit}')
    batch = "\n".join(lines)+"\n"
    run(["/usr/sbin/nft","-f","-"],input=batch,text=True,capture_output=True,check=True,timeout=5)


def update(data):
    rules = read_rules()
    if data.get("action") == "list":
        return {"rules":list(rules.values())}
    item=normalize(data)
    if item["mode"]=="allow" and not item.get("up") and not item.get("down"):
        rules.pop(item["mac"],None)
    else:
        rules[item["mac"]]=item
    old = read_rules()
    apply(rules)
    try:
        with NamedTemporaryFile(mode="w",dir=CONFIG.parent,delete=False) as file:
            json.dump(rules,file)
        os.replace(file.name,CONFIG)
    except OSError:
        apply(old)
        raise
    return {"message":"Правила доступа применены."}


if __name__=="__main__":
    from fcntl import flock, LOCK_EX
    with open("/run/pi-wan-profile.lock","a") as lock:
        flock(lock,LOCK_EX)
        apply(read_rules())
