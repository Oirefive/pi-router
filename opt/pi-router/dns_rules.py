"""Local DNS overrides shared by the router panel and dnsmasq."""
import ipaddress
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import adfilter
from wifi_lan import WIFI_GATEWAY
from tempfile import NamedTemporaryFile

PATH = Path("/var/lib/pi-router-dns/zones.conf")
DNSMASQ = "/usr/sbin/dnsmasq"
PORT = 1053


def domain_name(value):
    raw = value.strip().removesuffix(".")
    try:
        name = raw.encode("idna").decode("ascii").lower()
    except UnicodeError:
        raise ValueError("Проверь написание домена.") from None
    labels = name.split(".")
    if (len(name) > 253 or labels[-1].isdigit() or
            any(not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", part) for part in labels)):
        raise ValueError("Укажи имя домена без https://, пути, порта и звёздочки.")
    return name


def records():
    values = {}
    with PATH.open() as f:
        for line in f:
            if line.startswith("# ads"):
                break
            if line.startswith("# rule "):
                _, _, name, target = line.split()
                values[name] = target
    return values


def write_rules(values):
    # Both dnsmasq processes read the same atomic snapshot. The front end uses
    # server= lines, and the local-only responder reads their metadata.
    with NamedTemporaryFile(mode="w",dir=PATH.parent,delete=False) as f:
        os.fchmod(f.fileno(),0o644)
        for name, target in sorted(values.items()):
            f.write(f"# rule {name} {target}\nserver=/{name}/127.0.0.1#{PORT}\n")
        f.write("# ads\n")
        adfilter.append_zones(f,values)
        f.flush()
        os.fsync(f.fileno())
    os.replace(f.name, PATH)


def reload_dns():
    subprocess.run(["systemctl","restart","pi-local-dns.service"],check=True,timeout=10,capture_output=True)
    for pid_file in Path("/run").glob("nm-dnsmasq-*.pid"):
        try:
            pid = int(pid_file.read_text().strip())
            fd = os.pidfd_open(pid)
        except (FileNotFoundError,ProcessLookupError):
            continue
        try:
            proc = Path(f"/proc/{pid}")
            if ((proc/"exe").resolve() == Path(DNSMASQ) and
                    b"--conf-dir=/etc/NetworkManager/dnsmasq-shared.d" in (proc/"cmdline").read_bytes().split(b"\0")):
                signal.pidfd_send_signal(fd,signal.SIGHUP)
        except (FileNotFoundError,ProcessLookupError):
            pass
        finally:
            os.close(fd)


def update(data):
    before = records()
    action = data.get("action")
    if action == "dns-list":
        return {"records":before,"ads":adfilter.status()}
    if action == "ads-toggle":
        return adfilter.toggle(data)
    values = before.copy()
    original = domain_name(data["original"]) if data.get("original") else ""
    if original:
        if original not in values or values[original] != data.get("previous"):
            raise ValueError("Правило изменилось. Открой раздел DNS заново.")
        del values[original]
    if action == "dns-delete":
        if not original:
            raise ValueError("Выбери правило для удаления.")
        message = f"Удалено правило для {original}."
    elif action == "dns-save":
        name = domain_name(data.get("domain",""))
        if name in values:
            raise ValueError("Для этого домена уже есть правило. Используй «Изменить».")
        if data.get("mode") == "picture":
            target = "!"
        elif data.get("mode") == "block":
            target = "-"
        elif data.get("mode") == "address":
            raw=data.get("address","").strip()
            if "%" in raw:
                raise ValueError("Введи IP без имени интерфейса.")
            try:
                target=str(ipaddress.ip_address(raw))
            except ValueError:
                raise ValueError("Введи один IPv4- или IPv6-адрес.") from None
        else:
            raise ValueError("Выбери действие.")
        values[name]=target
        message = f"Сохранено правило для {name}."
    else:
        raise ValueError("Неизвестное действие.")
    if len(values)>256:
        raise ValueError("Достигнут лимит в 256 правил.")
    if before != values:
        write_rules(values)
        try:
            reload_dns()
        except Exception:
            write_rules(before)
            reload_dns()
            raise ValueError("Не удалось применить правила DNS. Восстановлены прежние настройки.") from None
    return {"message":message}


if __name__ == "__main__":
    args=[DNSMASQ,"--keep-in-foreground","--conf-file=/dev/null","--no-resolv","--no-hosts","--cache-size=0",
          "--listen-address=127.0.0.1","--bind-interfaces",f"--port={PORT}","--pid-file=","--local=/#/"]
    for domain,target in records().items():
        args.append(f"--local=/{domain}/")
        if target=="!":
            args.append(f"--address=/{domain}/{WIFI_GATEWAY}")
        elif target!="-":
            args.append(f"--address=/{domain}/{target}")
    os.execv(DNSMASQ,args)
