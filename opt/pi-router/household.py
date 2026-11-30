"""Home device inventory, fair queues and optional idle-night maintenance."""
from contextlib import closing
from datetime import datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from tempfile import NamedTemporaryFile
from zoneinfo import ZoneInfo
import json
import os
import re
import sqlite3
import subprocess
import time

import access_rules
from home_network import clients
from repeater_monitor import DHCP_MAC as REPEATER_DHCP_MAC, STATION as REPEATER_STATION

ROOT = Path("/var/lib/pi-router-policy")
DB = ROOT / "devices.sqlite"
SETTINGS = ROOT / "settings.json"
NIGHT = ROOT / "night.json"
SAMPLES = Path("/run/pi-idle-samples.json")
DEFAULTS = {"download":100, "upload":100, "night":False, "start":"03:00", "end":"05:00",
            "idle_minutes":10, "idle_kib":32}
MONTH = 30 * 86400
MOSCOW = ZoneInfo("Europe/Moscow")

def read(path, default):
    try:
        return json.loads(path.read_text())
    except FileNotFoundError:
        return default

def write(path, value):
    with NamedTemporaryFile(mode="w",dir=path.parent,delete=False) as f:
        json.dump(value,f)
        f.flush()
        os.fsync(f.fileno())
    os.replace(f.name,path)

def cmd(*args):
    return subprocess.run(args,check=True,capture_output=True,text=True,timeout=6).stdout

def db_open():
    db = sqlite3.connect(DB,timeout=6)
    db.execute("CREATE TABLE IF NOT EXISTS devices(mac TEXT PRIMARY KEY, ip TEXT, name TEXT, alias TEXT NOT NULL DEFAULT '', seen INTEGER NOT NULL)")
    return db

def observed():
    stations = set(re.findall(r"^Station ([0-9a-f:]{17}) ",cmd("/usr/sbin/iw","dev","wlan0","station","dump"), re.M))
    leases = {c["mac"].lower():c for c in clients()}
    neighbors = json.loads(cmd("/usr/sbin/ip","-4","-j","neigh","show","dev","wlan0"))
    lease_owner = {lease["ip"]:mac for mac,lease in leases.items()}
    ips = {}
    for neighbor in neighbors:
        mac = neighbor.get("lladdr","").lower()
        if not mac or "FAILED" in neighbor["state"]:
            continue
        ip = neighbor["dst"]
        if mac == REPEATER_STATION:
            # The relay answers ARP on behalf of its clients. DHCP identifies each one.
            owner = lease_owner.get(ip)
            if not owner or REPEATER_STATION not in stations:
                continue
            mac = REPEATER_STATION if owner == REPEATER_DHCP_MAC else owner
        ips[mac] = ip
        if "REACHABLE" in neighbor["state"]:
            stations.add(mac)
    result = {}
    for mac in stations:
        lease = leases.get(REPEATER_DHCP_MAC if mac == REPEATER_STATION else mac,{})
        result[mac] = (ips.get(mac) or lease.get("ip",""), lease.get("name",""))
    return result

def inventory():
    now = int(time.time())
    try:
        online = observed()
    except (OSError,subprocess.SubprocessError):
        online = {}
    with closing(db_open()) as db, db:
        expired = db.execute("SELECT mac FROM devices WHERE seen <= ?",(now-MONTH,)).fetchall()
        limits = access_rules.read_rules() if expired else {}
        for (mac,) in expired:
            if mac in limits and mac not in online and limits[mac]["mode"]=="allow":
                access_rules.update({"mac":mac,"mode":"allow"})
        db.execute("DELETE FROM devices WHERE seen <= ?",(now-MONTH,))
        for mac,(addr,name) in online.items():
            db.execute("""INSERT INTO devices(mac,ip,name,seen) VALUES (?,?,?,?)
              ON CONFLICT(mac) DO UPDATE SET ip=excluded.ip,
              name=CASE WHEN excluded.name='' THEN devices.name ELSE excluded.name END,seen=excluded.seen
              WHERE devices.seen <= excluded.seen-45 OR devices.ip != excluded.ip OR (excluded.name!='' AND devices.name!=excluded.name)""",(mac,addr,name,now))
        rows = db.execute("SELECT mac,ip,name,alias,seen FROM devices ORDER BY seen DESC, mac").fetchall()
    rules = access_rules.read_rules()
    return [{"mac":m,"ip":ip,"name":name,"alias":alias,"seen":seen,"online":m in online,
             "up":rules.get(m,{}).get("up",0),"down":rules.get(m,{}).get("down",0)} for m,ip,name,alias,seen in rows]

def rate(value):
    try:
        n=Decimal(value or "0")
        if not n.is_finite() or not 0 <= n <= 1000 or (n and n < Decimal("0.01")):
            raise ValueError()
        return str(max(1,round(n*1000000/8192))) if n else ""
    except (InvalidOperation,ValueError):
        raise ValueError("Допустимая скорость от 0,01 до 1000 Мбит/с. Для снятия лимита оставь поле пустым.") from None

def save_client(data):
    mac = data.get("mac","")
    if mac not in {r["mac"] for r in inventory()}:
        raise ValueError("Устройство уже удалено из истории.")
    alias = data.get("alias","").strip()
    if len(alias)>64 or (alias and not alias.isprintable()):
        raise ValueError("Имя должно содержать до 64 печатных символов.")
    before = access_rules.read_rules().get(mac,{"mac":mac,"mode":"allow"})
    current_limits = {key:str(before.get(key,"")) for key in ("up","down")}
    limits = {key:rate(data[key]) if key in data else value for key,value in current_limits.items()}
    if limits != current_limits:
        access_rules.update({**before,**limits})
    try:
        with closing(db_open()) as db, db:
            db.execute("UPDATE devices SET alias=? WHERE mac=?",(alias,mac))
    except Exception:
        if limits != current_limits:
            access_rules.update({**before,**current_limits})
        raise
    return {"message":"Имя и ограничения устройства сохранены."}

def settings():
    return {**DEFAULTS,**read(SETTINGS,{})}

def queues(config):
    for iface,key,isolation in (("ppp0","upload","dual-srchost"),("wlan0","download","dual-dsthost")):
        if not Path("/sys/class/net",iface).exists():
            continue
        rate_kbit = config[key]*950
        current = json.loads(cmd("/usr/sbin/tc","-j","qdisc","show","dev",iface))
        expected = next((q.get("options",{}) for q in current if q.get("root") and q["kind"]=="cake"),{})
        if expected.get("bandwidth")==rate_kbit*125 and expected.get("flowmode")==isolation and expected.get("diffserv")=="besteffort":
            continue
        cmd("/usr/sbin/tc","qdisc","replace","dev",iface,"root","cake","bandwidth",f"{rate_kbit}kbit",
            "besteffort",isolation,"nat" if iface=="ppp0" else "nonat")

def integer(data, key, low, high):
    text = str(data.get(key,""))
    if not text.isdecimal() or len(text)>5 or not low<=int(text)<=high:
        raise ValueError(f"Значение должно быть в диапазоне {low}–{high}.")
    return int(text)

def configure(data):
    old=settings()
    cfg=old.copy()
    if data["action"]=="fair-save":
        for key in ("download","upload"):
            cfg[key]=integer(data,key,1,2500)
        try:
            queues(cfg)
            write(SETTINGS,cfg)
        except Exception:
            queues(old)
            raise
        return {"message":"Скорость тарифа и очереди устройств обновлены."}
    for key in ("start","end"):
        v=data.get(key,"")
        if not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d",v):
            raise ValueError("Введи время в формате ЧЧ:ММ.")
        cfg[key]=v
    if cfg["start"]==cfg["end"]:
        raise ValueError("Начало и конец окна должны различаться.")
    cfg["night"]=data.get("enabled")=="yes"
    cfg["idle_minutes"]=integer(data,"idle_minutes",3,60)
    cfg["idle_kib"]=integer(data,"idle_kib",1,4096)
    write(SETTINGS,cfg)
    SAMPLES.unlink(missing_ok=True)
    return {"message":"Расписание обслуживания сохранено."}

def idle_window(cfg, now):
    t=now.strftime("%H:%M")
    a,b=cfg["start"],cfg["end"]
    if a<b:
        return now.date().isoformat() if a<=t<b else None
    if t>=a:
        return now.date().isoformat()
    if t<b:
        from datetime import timedelta
        return (now.date()-timedelta(days=1)).isoformat()
    return None

def night_tick(cfg):
    now=datetime.now(MOSCOW)
    day=idle_window(cfg,now)
    up=time.monotonic()
    last=read(NIGHT,{})
    if not cfg["night"] or up<86400 or not day or last.get("day")==day:
        SAMPLES.unlink(missing_ok=True)
        return
    totals=[]
    for iface in ("ppp0","wlan0"):
        base=Path("/sys/class/net",iface,"statistics")
        if not base.is_dir():
            SAMPLES.unlink(missing_ok=True)
            return
        totals.append(sum(int((base/(direction+"_bytes")).read_text()) for direction in ("tx","rx")))
    prev=read(SAMPLES,{})
    delta=up-prev.get("at",up)
    old=prev.get("bytes",totals)
    quiet=(prev.get("day")==day and 10<=delta<=95 and
           all(0<=n-o<=cfg["idle_kib"]*1024*delta for n,o in zip(totals,old)))
    seconds=prev.get("seconds",0)+delta if quiet else 0
    write(SAMPLES,{"at":up,"day":day,"bytes":totals,"seconds":seconds})
    if seconds>=cfg["idle_minutes"]*60:
        write(NIGHT,{"day":day,"when":now.strftime("%d.%m.%Y %H:%M")})
        try:
            cmd("/usr/bin/systemctl","--no-block","reboot")
        except Exception:
            write(NIGHT,last)
            raise

def update(data):
    action=data["action"]
    if action=="device-list":
        return {"devices":inventory(),"settings":settings()}
    if action=="device-save":
        return save_client(data)
    if action=="night-state":
        return {"settings":settings(),"last":read(NIGHT,{}).get("when")}
    return configure(data)

if __name__=="__main__":
    from fcntl import flock, LOCK_EX
    with open("/run/pi-wan-profile.lock","a") as lock:
        flock(lock,LOCK_EX)
        inventory()
        cfg=settings()
        queues(cfg)
        night_tick(cfg)

