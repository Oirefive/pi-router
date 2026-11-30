"""Persistent domain selections and the privileged panel actions."""
from copy import deepcopy
import json
from pathlib import Path
import subprocess
from uuid import uuid4

from dns_rules import domain_name
from home_network import replace_file

STATE = Path("/var/lib/pi-router-zapret/settings.json")
UNIT = "pi-zapret.service"
MAX_GROUP_DOMAINS = 256
DEFAULTS = {
    "youtube": ("YouTube", "youtube.com youtu.be youtube-nocookie.com googlevideo.com ytimg.com youtubei.googleapis.com youtube.googleapis.com yt3.ggpht.com"),
    "tiktok": ("TikTok", "tiktok.com tiktokv.com tiktokcdn.com tiktokcdn-us.com tiktokv.us tiktokcdn-eu.com"),
    "instagram": ("Instagram", "instagram.com cdninstagram.com instagr.am"),
    "anixart": ("Anixart", "anixart-app.com api-s.anixsekai.com"),
    "telegram": ("Telegram", "telegram.org t.me telegram.me telegra.ph telegram-cdn.org"),
}


def load():
    if STATE.exists():
        return json.loads(STATE.read_text())
    groups = {key: {"name": name, "domains": domains.split(), "active": True}
              for key, (name, domains) in DEFAULTS.items()}
    return {"enabled": False, "revision": "initial", "groups": groups}


def selected(state):
    return sorted({name for group in state["groups"].values() if group["active"]
                   for name in group["domains"]})


def write(state):
    replace_file(STATE, json.dumps(state, ensure_ascii=False).encode(), 0o600)


def service_state():
    return subprocess.run(["systemctl", "is-active", UNIT], text=True,
                          capture_output=True, timeout=5).stdout.strip()


def activate(state):
    command = "restart" if state["enabled"] and selected(state) else "stop"
    subprocess.run(["systemctl", command, UNIT], check=True, timeout=12,
                   capture_output=True)


def updated(data, state):
    action = data["action"]
    if action in ("zapret-power", "zapret-toggle") and data.get("on") not in ("0", "1"):
        raise ValueError("Выбери состояние переключателя.")
    if action == "zapret-power":
        state["enabled"] = data["on"] == "1"
        return
    groups = state["groups"]
    key = data.get("key", "")
    if key not in groups and (key or action != "zapret-save"):
        raise ValueError("Список изменился. Обнови страницу.")
    if action == "zapret-toggle":
        groups[key]["active"] = data["on"] == "1"
    elif action == "zapret-delete":
        del groups[key]
    elif action == "zapret-save":
        name = data.get("name", "").strip()
        domains = sorted({domain_name(s) for s in data.get("domains", "").split()})
        if not 1 <= len(name) <= 64 or any(ord(ch) < 32 for ch in name):
            raise ValueError("Укажи название длиной до 64 символов.")
        if not 1 <= len(domains) <= MAX_GROUP_DOMAINS or any("." not in d for d in domains):
            raise ValueError(f"Укажи от 1 до {MAX_GROUP_DOMAINS} доменов, по одному на строке.")
        if not key and len(groups) >= 32:
            raise ValueError("Уже создано 32 сервиса.")
        for other_key, group in groups.items():
            if other_key == key:
                continue
            if name.casefold() == group["name"].casefold():
                raise ValueError("Сервис с таким названием уже есть.")
            for d in domains:
                if any(d == v or d.endswith("." + v) or v.endswith("." + d) for v in group["domains"]):
                    raise ValueError(f"Домен {d} пересекается со списком «{group['name']}».")
        active = groups[key]["active"] if key else True
        groups[key or uuid4().hex] = {"name": name, "domains": domains, "active": active}
    else:
        raise ValueError("Неизвестное действие.")


def update(data):
    previous = load()
    if data["action"] == "zapret-list":
        return {**previous, "service": service_state()}
    if data.get("revision") != previous["revision"]:
        raise ValueError("Настройки уже изменились. Обнови страницу.")
    state = deepcopy(previous)
    updated(data, state)
    state["revision"] = uuid4().hex
    write(state)
    try:
        if (state["enabled"] != previous["enabled"] or data["action"] == "zapret-power"
                or state["enabled"] and selected(state) != selected(previous)):
            activate(state)
    except (OSError, subprocess.SubprocessError):
        write(previous)
        try:
            activate(previous)
        except (OSError, subprocess.SubprocessError):
            raise ValueError("Сбой службы zapret. Настройки восстановлены. Проверь состояние службы.") from None
        raise ValueError("Служба zapret отклонила изменение. Восстановлены прежние настройки.") from None
    return {"message": {"zapret-power": "Изменён режим zapret.", "zapret-save": "Список доменов сохранён.",
                        "zapret-delete": "Сервис удалён.", "zapret-toggle": "Изменён выбор сервиса."}[data["action"]]}
