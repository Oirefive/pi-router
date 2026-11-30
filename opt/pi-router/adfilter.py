from datetime import datetime
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.request import urlopen
import json
import os
import re
import sys

ROOT=Path("/var/lib/pi-router-dns")
FEED=ROOT/"ad-domains.txt"
FLAG=ROOT/"ads-enabled"
SOURCE="https://raw.githubusercontent.com/hagezi/dns-blocklists/main/wildcard/light-onlydomains.txt"

def active():
    return FLAG.is_file()

def status():
    with FEED.open() as f:
        meta=json.loads(f.readline()[1:])
    return {"enabled":active(),**meta}

def append_zones(out, manual):
    if not active():
        return
    with FEED.open() as f:
        next(f)
        for line in f:
            domain=line.rstrip()
            parts=domain.split(".")
            if not any(".".join(parts[i:]) in manual for i in range(len(parts))):
                out.write(f"server=/{domain}/\n")

def install_feed(raw):
    if len(raw)>16*1024*1024:
        raise ValueError("Список превышает допустимый размер.")
    entries=set()
    pattern=r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z][a-z0-9-]{0,62}"
    for line in raw.decode("utf-8-sig").splitlines():
        name=line.strip().lower()
        if name and not name.startswith(("#","!")):
            if len(name)>253 or not re.fullmatch(pattern,name):
                raise ValueError("Некорректный формат списка рекламы.")
            entries.add(name)
    if not 10000<=len(entries)<=450000:
        raise ValueError("Файл списка неполный.")
    with NamedTemporaryFile(mode="w",dir=ROOT,delete=False) as out:
        os.fchmod(out.fileno(),0o644)
        out.write("#"+json.dumps({"count":len(entries),"updated":datetime.now().astimezone().strftime("%d.%m.%Y %H:%M")})+"\n")
        out.writelines(name+"\n" for name in sorted(entries))
        out.flush()
        os.fsync(out.fileno())
    os.replace(out.name,FEED)

def rebuild():
    import dns_rules
    dns_rules.write_rules(dns_rules.records())
    dns_rules.reload_dns()

def toggle(data):
    want=data.get("enabled")=="yes"
    if want!=active():
        status()
        if want:
            FLAG.touch()
        else:
            FLAG.unlink()
        try:
            rebuild()
        except Exception:
            if want:
                FLAG.unlink(missing_ok=True)
            else:
                FLAG.touch()
            rebuild()
            raise
    return {"message":"Сетевой фильтр рекламы включён." if want else "Сетевой фильтр рекламы выключен."}

if __name__=="__main__":
    from fcntl import flock, LOCK_EX
    if len(sys.argv)==2:
        raw=Path(sys.argv[1]).read_bytes()
    else:
        with urlopen(SOURCE,timeout=30) as response:
            raw=response.read(16*1024*1024+1)
    with open("/run/pi-wan-profile.lock","a") as lock:
        flock(lock,LOCK_EX)
        previous=ROOT/"ad-domains.previous"
        previous.unlink(missing_ok=True)
        if FEED.exists():
            os.link(FEED,previous)
        try:
            install_feed(raw)
            if active():
                rebuild()
        except Exception:
            if previous.exists():
                os.replace(previous,FEED)
                if active():
                    rebuild()
            raise
        finally:
            previous.unlink(missing_ok=True)

