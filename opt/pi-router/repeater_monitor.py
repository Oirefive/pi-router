"""Availability of the household's Tenda repeater as observed from the Pi."""
from contextlib import closing
from ipaddress import IPv4Address
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import time

from home_network import clients
from wifi_lan import WIFI_LAN

# The wireless station and the DHCP client are different interfaces on this Tenda.
STATION = os.environ.get("PI_REPEATER_STATION_MAC", "").strip().lower()
DHCP_MAC = os.environ.get("PI_REPEATER_DHCP_MAC", "").strip().lower()
DB = Path("/var/lib/pi-router-policy/repeater.sqlite3")
WEEK = 7 * 86400
GAP = 150
FIELDS = ("ts","state","address","sent","received","rtt","connected","tx","rx","boot")

def run(args, timeout):
    return subprocess.run(args, capture_output=True, text=True, timeout=timeout,
                          env={**os.environ, "LC_ALL":"C"})

def measure():
    s = dict.fromkeys(FIELDS)
    s.update(ts=int(time.time()), state="unknown", sent=0, received=0,
             boot=Path("/proc/sys/kernel/random/boot_id").read_text().strip())
    iw = run(["/usr/sbin/iw","dev","wlan0","station","dump"], 3)
    if iw.returncode:
        return s
    for chunk in re.split(r"(?m)^Station ",iw.stdout)[1:]:
        if chunk.startswith(STATION+" "):
            break
    else:
        s["state"]="offline"
        return s
    for key, pattern in (("connected",r"connected time:\s*(\d+) seconds"),
                         ("tx",r"tx bitrate:\s*([\d.]+) MBit/s"),
                         ("rx",r"rx bitrate:\s*([\d.]+) MBit/s")):
        match=re.search(pattern,chunk)
        if match:
            s[key]=int(match[1]) if key=="connected" else float(match[1])
    if re.search(r"(?m)^\s*associated:\s*no\s*$",chunk):
        s["state"]="offline"
        return s
    s["state"]="no_address"
    for lease in clients():
        if lease["mac"].lower()==DHCP_MAC:
            addr=IPv4Address(lease["ip"])
            if addr in WIFI_LAN.network and addr not in (WIFI_LAN.ip,WIFI_LAN.network.network_address,WIFI_LAN.network.broadcast_address):
                s["address"]=str(addr)
                break
    if not s["address"]:
        return s
    result=run(["/usr/bin/ping","-n","-q","-I","wlan0","-c","2","-i","0.3","-W","1","-w","3",s["address"]],5)
    counts=re.search(r"(\d+) packets transmitted, (\d+) received",result.stdout)
    delay=re.search(r"= [\d.]+/([\d.]+)/",result.stdout)
    if not counts or result.returncode not in (0,1):
        s["state"]="probe_error"
        return s
    s["sent"],s["received"]=map(int,counts.groups())
    s["rtt"]=float(delay[1]) if delay else None
    s["state"]="ok" if s["received"]==s["sent"] and s["sent"] else "partial" if s["received"] else "no_reply"
    return s

def transition(old, s):
    if old is None:
        return "Начались наблюдения"
    if s["boot"]!=old["boot"] or not 0 <= s["ts"]-old["ts"] <= GAP:
        return "Наблюдение возобновилось после перерыва"
    if s["state"]!=old["state"]:
        if s["state"]=="ok":
            return "Tenda снова отвечает на все запросы"
        return {"partial":"Часть запросов осталась без ответа","no_reply":"Нет ответов на ping при подключённом Wi-Fi",
                "offline":"Tenda отсутствует среди станций Wi-Fi","no_address":"Нет действующей DHCP-аренды Tenda",
                "unknown":"Не удалось проверить радиолинию","probe_error":"Не удалось выполнить ping"}[s["state"]]
    if s["connected"] is not None and old["connected"] is not None:
        expected=old["connected"]+s["ts"]-old["ts"]
        if s["connected"]+5<expected:
            return "Радиолиния подключилась заново между проверками"
    return None

def record(s, path=DB):
    with closing(sqlite3.connect(path)) as db, db:
        db.row_factory=sqlite3.Row
        db.execute("""CREATE TABLE IF NOT EXISTS samples(ts INTEGER PRIMARY KEY,state TEXT,address TEXT,sent INTEGER,
                   received INTEGER,rtt REAL,connected INTEGER,tx REAL,rx REAL,boot TEXT)""")
        db.execute("CREATE TABLE IF NOT EXISTS events(ts INTEGER PRIMARY KEY,message TEXT)")
        old=db.execute("SELECT * FROM samples ORDER BY ts DESC LIMIT 1").fetchone()
        message=transition(old,s)
        db.execute("INSERT OR REPLACE INTO samples VALUES (?,?,?,?,?,?,?,?,?,?)",tuple(s[k] for k in FIELDS))
        if message:
            db.execute("INSERT OR REPLACE INTO events VALUES (?,?)",(s["ts"],message))
        for table in ("samples","events"):
            db.execute(f"DELETE FROM {table} WHERE ts < ?",(s["ts"]-WEEK,))

def tick():
    try:
        sample=measure()
    except (OSError,ValueError,subprocess.SubprocessError):
        sample=dict.fromkeys(FIELDS)
        sample.update(ts=int(time.time()),state="unknown",sent=0,received=0,boot=Path("/proc/sys/kernel/random/boot_id").read_text().strip())
    record(sample)

def snapshot(path=DB, now=None):
    now=int(time.time()) if now is None else now
    if not path.exists():
        return {"last":None,"events":[],"stats":{}}
    with closing(sqlite3.connect(path.as_uri()+"?mode=ro",uri=True)) as db:
        db.row_factory=sqlite3.Row
        row=db.execute("SELECT * FROM samples WHERE ts>=? ORDER BY ts DESC LIMIT 1",(now-WEEK,)).fetchone()
        stats=db.execute("""SELECT count(*) n, sum(sent) sent, sum(received) received,
            sum(state='offline') offline, sum(state!='unknown') known
            FROM samples WHERE ts BETWEEN ? AND ?""",(now-86400,now)).fetchone()
        events=db.execute("SELECT ts,message FROM events WHERE ts>=? ORDER BY ts DESC LIMIT 8",(now-WEEK,)).fetchall()
    return {"last":dict(row) if row else None,"stats":dict(stats),"events":[dict(e) for e in events],
            "stale":row is None or now-row["ts"]>GAP}

def status():
    try:
        return snapshot()
    except sqlite3.Error:
        return {"last":None,"error":True}

if __name__=="__main__":
    tick()
