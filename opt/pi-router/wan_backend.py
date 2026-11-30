import json
import os
import sys
from pathlib import Path
from subprocess import run
from tempfile import NamedTemporaryFile
from gi.repository import GLib
from status import parse_profile

TARGET = Path("/etc/NetworkManager/system-connections/pi-router-wan.nmconnection")
UUID = "dcb95a56-4b01-4dce-9167-63e37b22a52b"
ROUTER_MODE = Path("/opt/pi-router/pppoe-router-mode")


def provision(data):
    p = parse_profile(data)
    iface = data.get("interface", "eth0")
    if iface not in [x.name for x in Path("/sys/class/net").iterdir()
                     if (x / "type").read_text().strip() == "1" and (x / "device").exists()
                     and not (x / "wireless").exists()]:
        raise ValueError("Выбери проводной WAN-интерфейс.")
    cfg = GLib.KeyFile()
    cfg.set_string("connection", "id", "pi-router-wan")
    cfg.set_string("connection", "uuid", UUID)
    connect = p["type"] == "pppoe" and ROUTER_MODE.is_file()
    cfg.set_boolean("connection", "autoconnect", connect)
    cfg.set_string("connection", "type", "pppoe" if p["type"] == "pppoe" else "ethernet")
    if p["type"] == "pppoe":
        if connect:
            cfg.set_string("connection", "interface-name", "ppp0")
            cfg.set_integer("ipv4", "route-metric", 40)
        secret = data.get("password", "")
        if not secret and TARGET.exists():
            previous = GLib.KeyFile()
            previous.load_from_file(str(TARGET), GLib.KeyFileFlags.NONE)
            if previous.has_group("pppoe") and previous.get_string("pppoe", "username") == p["login"]:
                secret = previous.get_string("pppoe", "password")
        if not secret or len(secret) > 256 or not secret.isprintable():
            raise ValueError("Введи пароль PPPoE от провайдера.")
        cfg.set_string("pppoe", "parent", iface)
        cfg.set_string("pppoe", "username", p["login"])
        cfg.set_string("pppoe", "password", secret)
        if p.get("service"):
            cfg.set_string("pppoe", "service", p["service"])
        if p.get("server"):
            raise ValueError("Выбор концентратора по имени в этом профиле недоступен.")
    else:
        cfg.set_string("connection", "interface-name", iface)
    if p.get("mtu"):
        cfg.set_integer("ppp" if p["type"] == "pppoe" else "ethernet", "mtu", p["mtu"])
    cfg.set_string("ipv4", "method", "manual" if p["type"] == "static" else "auto")
    if p["type"] == "static":
        cfg.set_string("ipv4", "address1", p["address"])
        cfg.set_string("ipv4", "gateway", p["gateway"])
        if p.get("dns"):
            cfg.set_string_list("ipv4", "dns", p["dns"].split(", "))
    cfg.set_string("ipv6", "method", "auto")
    content = cfg.to_data()[0].encode()
    checked = run(["nmcli", "--offline", "connection", "modify", "connection.autoconnect", "yes" if connect else "no"],
                  input=content, capture_output=True, timeout=5)
    if checked.returncode:
        raise ValueError("NetworkManager отклонил параметры профиля.")
    previous = TARGET.read_bytes() if TARGET.exists() else None
    def write(value):
        with NamedTemporaryFile(dir=TARGET.parent, delete=False) as f:
            f.write(value)
        os.replace(f.name, TARGET)
    write(checked.stdout)
    if run(["nmcli", "connection", "load", str(TARGET)], capture_output=True, timeout=8).returncode:
        if previous is None:
            TARGET.unlink()
        else:
            write(previous)
        raise ValueError("Не удалось загрузить профиль NetworkManager.")
    if connect:
        attempt = run(["nmcli", "--wait", "0", "connection", "up", "uuid", UUID], capture_output=True, timeout=6)
        if attempt.returncode:
            raise ValueError("Профиль сохранён. Не удалось начать соединение. Проверь кабель и повтори подключение.")
        return "Подключение PPPoE запрошено. Через несколько секунд обнови страницу, чтобы увидеть результат."
    return "Профиль сохранён в NetworkManager. Переключение кабеля выполняется отдельно."


if __name__ == "__main__":
    from fcntl import flock, LOCK_EX
    try:
        data = json.loads(sys.stdin.buffer.readline(10000))
        with open("/run/pi-wan-profile.lock", "a") as lock:
            flock(lock, LOCK_EX)
            from home_network import lan, change_pool, reserve, wifi, save_wifi
            from wifi_trial import trial_state, start_trial, cancel_trial
            action = data.get("action", "")
            if action in ("zapret-list","zapret-power","zapret-toggle","zapret-save","zapret-delete"):
                from zapret_settings import update
                response = update(data)
            elif action in ("device-list","device-save","fair-save","night-state","night-save"):
                from household import update
                response = update(data)
            elif action in ("dns-list","dns-save","dns-delete","ads-toggle"):
                from dns_rules import update
                response = update(data)
            elif action == "lan-state":
                response = lan()
            elif action == "wifi-state":
                response = wifi()
                from repeater_monitor import status as repeater_status
                response["repeater"] = repeater_status()
                trial = trial_state()
                response["trial_end"] = trial["end"] if trial else None
            elif action == "repeater-state":
                from repeater_monitor import status as repeater_status
                response = repeater_status()
            elif action == "test-wifi":
                response = start_trial()
            elif action == "restore-wifi":
                response = cancel_trial()
            elif action == "set-pool":
                response = change_pool(data)
            elif action == "reserve":
                response = reserve(data)
            elif action == "save-wifi":
                if trial_state():
                    raise ValueError("Дождись окончания пробного включения Wi-Fi.")
                response = save_wifi(data)
            elif action in ("list","access"):
                from access_rules import update
                response = update(data)
            else:
                response = {"message": provision(data)}
    except ValueError as exc:
        response = {"error": str(exc)}
    except Exception:
        response = {"error": "Системная служба WAN не смогла выполнить операцию."}
    print(json.dumps(response))





