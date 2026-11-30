import json
import subprocess
import sys
from pathlib import Path
from time import time
from uuid import UUID

from home_network import AP_FILE, AP_ID, LAN_ID, nm, replace_file

MARK = Path("/run/pi-router-wifi-trial.json")
TIMER = "pi-router-wifi-return.timer"


def system(*args):
    subprocess.run(["systemctl", *args], check=True, timeout=8, capture_output=True)


def trial_state():
    if not MARK.exists():
        return None
    return json.loads(MARK.read_text())


def start_trial(verified_uplink=False):
    if not AP_FILE.exists():
        raise ValueError("Сначала сохрани имя и пароль Wi-Fi.")
    if trial_state():
        raise ValueError("Пробное включение уже запущено.")
    if not verified_uplink and nm("-g","GENERAL.CON-UUID","dev","show","eth0") != LAN_ID:
        raise ValueError("Для пробного запуска подключи ноутбук к LAN по Ethernet.")
    previous = nm("-g","GENERAL.CON-UUID","dev","show","wlan0")
    try:
        previous = str(UUID(previous))
    except ValueError:
        raise ValueError("Не удалось определить Wi-Fi-профиль для возврата.") from None
    if previous == AP_ID:
        raise ValueError("Точка доступа уже работает.")
    replace_file(MARK,json.dumps({"previous":previous,"end":int(time())+120}).encode(),0o600)
    try:
        system("restart",TIMER)
        system("start","--no-block","pi-router-wifi-trial.service")
    except Exception:
        system("start","--no-block","pi-router-wifi-return.service")
        raise
    return {"message":"Пробный запуск начат. Через две минуты Raspberry Pi вернётся в предыдущую Wi-Fi-сеть."}


def restore():
    state = trial_state()
    if state is None:
        return
    nm("-w","22","con","up","uuid",str(UUID(state["previous"])),"ifname","wlan0",timeout=26)
    MARK.unlink(missing_ok=True)


def cancel_trial():
    if trial_state():
        system("start","--no-block","pi-router-wifi-return.service")
    return {"message":"Запрошен возврат к исходной сети."}


if __name__ == "__main__":
    if sys.argv[1] == "start" and trial_state():
        try:
            nm("-w","18","con","up","uuid",AP_ID,"ifname","wlan0",timeout=22)
        except Exception:
            system("start","--no-block","pi-router-wifi-return.service")
            raise
    elif sys.argv[1] == "restore":
        restore()
