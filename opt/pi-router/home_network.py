import ipaddress
import os
import re
import subprocess
import signal
from pathlib import Path
from tempfile import NamedTemporaryFile
from time import time

from gi.repository import GLib
from wifi_lan import ROUTER_MODE, WIFI_LAN


LAN_ID = "73cd0c0e-dd85-4f93-93b8-e3be4c8ceab7"
AP_ID = "81d15e38-db5b-45ce-bacd-36ce4ee7b22c"
AP_NAME = "pi-router-home-wifi"
AP_FILE = Path("/etc/NetworkManager/system-connections/pi-router-home-wifi.nmconnection")
CONFIG = Path("/etc/NetworkManager/dnsmasq-shared.d/90-pi-router-reservations.conf")
HOSTS = Path("/var/lib/pi-router-dhcp/hosts")
HOME_DEV = "wlan0" if ROUTER_MODE else "eth0"
HOME_PROFILE = AP_ID if ROUTER_MODE else LAN_ID
LEASES = Path(f"/var/lib/NetworkManager/dnsmasq-{HOME_DEV}.leases")
ADDRESS = WIFI_LAN.network if ROUTER_MODE else ipaddress.IPv4Network("192.168.50.0/24")
DEFAULT_POOL = (str(ADDRESS[10]), str(ADDRESS[254]))


def nm(*args, timeout=20):
    result = subprocess.run(["nmcli", *args], capture_output=True, text=True,
                            timeout=timeout, env={**os.environ, "LC_ALL": "C"})
    if result.returncode:
        raise ValueError("NetworkManager: " + result.stderr.strip()[:220])
    return result.stdout.strip()


def replace_file(path, content, mode):
    with NamedTemporaryFile(dir=path.parent, delete=False) as out:
        os.fchmod(out.fileno(), mode)
        out.write(content)
        out.flush()
        os.fsync(out.fileno())
    os.replace(out.name, path)


def clients():
    rows = []
    for lease in LEASES.read_text().splitlines() if LEASES.exists() else []:
        fields = lease.split()
        if len(fields) >= 4 and fields[0].isdigit():
            expires = int(fields[0])
            if not expires or expires > time():
                rows.append({"mac": fields[1], "ip": fields[2], "name": fields[3] if fields[3] != "*" else ""})
    return rows


def reservations():
    rows = {}
    for line in HOSTS.read_text().splitlines() if HOSTS.exists() else []:
        tag, mac, addr = line.split(",")
        if tag == f"tag:{HOME_DEV}":
            rows[mac] = addr
    return rows


def lan():
    settings = nm("-g", "ipv4.shared-dhcp-range,ipv4.shared-dhcp-lease-time", "con", "show", HOME_PROFILE).splitlines()
    # nmcli strips leading newlines in nm(). Read the fields independently if the pool is automatic.
    pool = settings[0].split(",") if len(settings) == 2 else DEFAULT_POOL
    return {"start": pool[0], "end": pool[1], "seconds": int(settings[-1]) or 3600,
            "reservations": reservations(), "leases": clients()}


def client_ip(value):
    try:
        addr = ipaddress.IPv4Address(value)
    except ValueError:
        raise ValueError("Введи корректный IPv4-адрес.") from None
    first = ADDRESS[3 if ROUTER_MODE else 2]
    if addr not in ADDRESS or addr < first or addr == ADDRESS.broadcast_address:
        raise ValueError(f"Выбери адрес в диапазоне {first}–{ADDRESS[-2]}.")
    return addr


def activate_lan():
    if nm("-g", "GENERAL.CON-UUID", "device", "show", HOME_DEV) == HOME_PROFILE:
        nm("-w","20","connection","up","uuid",HOME_PROFILE,"ifname",HOME_DEV)


def change_pool(data):
    start, end = client_ip(data.get("start")), client_ip(data.get("end"))
    if end < start:
        raise ValueError("Конец диапазона должен быть не меньше начала.")
    seconds = data.get("seconds", "")
    if not re.fullmatch(r"[0-9]{2,8}", seconds) or not 120 <= int(seconds) <= 31536000:
        raise ValueError("Время аренды должно быть от 120 секунд до одного года.")
    old_range = nm("-g","ipv4.shared-dhcp-range","con","show",HOME_PROFILE)
    old_seconds = nm("-g","ipv4.shared-dhcp-lease-time","con","show",HOME_PROFILE)
    nm("con","modify",HOME_PROFILE,"ipv4.shared-dhcp-range",f"{start},{end}","ipv4.shared-dhcp-lease-time",seconds)
    try:
        activate_lan()
    except Exception:
        nm("con","modify",HOME_PROFILE,"ipv4.shared-dhcp-range",old_range,"ipv4.shared-dhcp-lease-time",old_seconds)
        activate_lan()
        raise
    return {"message":"Пул DHCP сохранён. Клиенты получат параметры при обновлении аренды."}


def reserve(data):
    mac = data.get("mac","").strip().lower()
    if not re.fullmatch(r"(?:[0-9a-f]{2}:){5}[0-9a-f]{2}", mac) or int(mac[:2],16) & 1:
        raise ValueError("Укажи индивидуальный MAC-адрес.")
    rows = reservations()
    address = data.get("ip", "").strip()
    if address:
        address = str(client_ip(address))
        if any(r["mac"].lower()!=mac and r["ip"]==address for r in clients()):
            raise ValueError("Адрес уже выдан другому клиенту.")
        if any(other!=mac and value==address for other,value in rows.items()):
            raise ValueError("Адрес уже закреплён за другим устройством.")
        rows[mac] = address
    else:
        rows.pop(mac,None)
    if len(rows) > 253:
        raise ValueError("Список привязок заполнен.")
    if not CONFIG.exists():
        raise ValueError("Не подключена конфигурация DHCP.")
    previous = HOSTS.read_bytes() if HOSTS.exists() else b""
    others = [line for line in previous.splitlines(keepends=True) if not line.startswith(f"tag:{HOME_DEV},".encode())]
    replace_file(HOSTS,b"".join(others)+"".join(f"tag:{HOME_DEV},{k},{v}\n" for k,v in sorted(rows.items())).encode(),0o644)
    try:
        if nm("-g","GENERAL.CON-UUID","dev","show",HOME_DEV) == HOME_PROFILE:
            pidfile = Path(f"/run/nm-dnsmasq-{HOME_DEV}.pid")
            pid = int(pidfile.read_text())
            fd = os.pidfd_open(pid)
            try:
                proc = Path(f"/proc/{pid}")
                if (proc / "exe").resolve() != Path("/usr/sbin/dnsmasq") or f"--pid-file={pidfile}".encode() not in (proc/"cmdline").read_bytes().split(b"\x00"):
                    raise ValueError("Не удалось подтвердить DHCP-службу LAN.")
                signal.pidfd_send_signal(fd, signal.SIGHUP)
            finally:
                os.close(fd)
    except Exception:
        replace_file(HOSTS,previous,0o644)
        raise
    return {"message":"Привязки сохранены. Для получения нового IP обнови аренду на устройстве."}


def wifi():
    if not AP_FILE.exists():
        return {"ssid":"", "band":"bg", "channel":0, "hidden":False}
    cfg=GLib.KeyFile()
    cfg.load_from_file(str(AP_FILE),GLib.KeyFileFlags.NONE)
    return {"ssid":nm("-g","802-11-wireless.ssid","con","show",AP_ID),
            "band":cfg.get_string("wifi","band"), "channel":int(nm("-g","802-11-wireless.channel","con","show",AP_ID)),
            "hidden":nm("-g","802-11-wireless.hidden","con","show",AP_ID)=="yes"}


def save_wifi(data):
    name = data.get("ssid","")
    if not 1 <= len(name.encode()) <= 32 or not name.isprintable():
        raise ValueError("Имя Wi-Fi должно занимать от 1 до 32 байт.")
    band = data.get("band")
    channels = {"bg":{0,1,6,11}, "a":{0,36,40,44,48}}
    channel = data.get("channel","")
    if band not in channels or not channel.isdecimal() or int(channel) not in channels[band]:
        raise ValueError("Выбери канал своего диапазона или автоматический канал.")
    key = data.get("psk","")
    if not key and AP_FILE.exists():
        old = GLib.KeyFile()
        old.load_from_file(str(AP_FILE),GLib.KeyFileFlags.NONE)
        key=old.get_string("wifi-security","psk")
    if not 8 <= len(key) <= 63 or not key.isascii() or not key.isprintable():
        raise ValueError("Для WPA2 введи 8–63 печатных символа ASCII.")
    cfg=GLib.KeyFile()
    for group,values in {
        "connection":{"id":AP_NAME,"uuid":AP_ID,"type":"wifi","interface-name":"wlan0","autoconnect":"false"},
        "wifi":{"mode":"ap","band":band,"channel":channel,"hidden":"true" if data.get("hidden")=="yes" else "false"},
        "wifi-security":{"key-mgmt":"wpa-psk","proto":"rsn;","psk":key},
        "ipv4":{"method":"shared","address1":str(WIFI_LAN),"never-default":"true"},
        "ipv6":{"method":"disabled"}
    }.items():
        for prop,value in values.items():
            cfg.set_string(group,prop,value)
    cfg.set_integer_list("wifi","ssid",list(name.encode()))
    if ROUTER_MODE:
        pool = nm("-g","ipv4.shared-dhcp-range","con","show",AP_ID) if AP_FILE.exists() else ""
        seconds = nm("-g","ipv4.shared-dhcp-lease-time","con","show",AP_ID) if AP_FILE.exists() else "0"
        cfg.set_string("ipv4","shared-dhcp-range",pool or ",".join(DEFAULT_POOL))
        cfg.set_integer("ipv4","shared-dhcp-lease-time",int(seconds))
    router_mode = Path("/opt/pi-router/pppoe-router-mode").is_file()
    checked=subprocess.run(["nmcli","--offline","con","modify","connection.autoconnect","yes" if router_mode else "no",
                            "connection.autoconnect-priority","99" if router_mode else "0"],
        input=cfg.to_data()[0].encode(),capture_output=True,timeout=5)
    if checked.returncode:
        raise ValueError("NetworkManager отклонил параметры Wi-Fi.")
    old=AP_FILE.read_bytes() if AP_FILE.exists() else None
    replace_file(AP_FILE, checked.stdout, 0o600)
    try:
        nm("con","load",str(AP_FILE))
    except Exception:
        if old is None:
            AP_FILE.unlink(missing_ok=True)
        else:
            replace_file(AP_FILE,old,0o600)
            nm("con","load",str(AP_FILE))
        raise
    return {"message":"Профиль домашней точки доступа сохранён." if router_mode else "Профиль домашней точки доступа сохранён. Wi-Fi с Tenda продолжает работать."}

