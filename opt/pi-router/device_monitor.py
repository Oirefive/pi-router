"""Local device readings for the router dashboard. Only this web service writes samples."""
from collections import deque
from contextlib import closing
import logging
import os
from pathlib import Path
import shutil
import sqlite3
from threading import Lock, Thread
import time

PERIODS = {"1h": (3600, 15), "24h": (86400, 300), "7d": (604800, 1800)}
RETENTION = 7 * 86400


def read_number(path, divisor=1):
    try:
        return round(float(Path(path).read_text().strip()) / divisor, 2)
    except (OSError, ValueError):
        return None


def cpu_ticks():
    with open("/proc/stat") as source:
        ticks = [int(v) for v in source.readline().split()[1:9]]
    return sum(ticks), ticks[3] + ticks[4]


def temperature_sensor():
    for folder in sorted(Path("/sys/class/thermal").glob("thermal_zone*")):
        try:
            if folder.joinpath("type").read_text().strip() in ("cpu-thermal", "cpu_thermal", "soc_thermal"):
                return folder / "temp"
        except OSError:
            continue
    return None


def reading(old, new, sensor):
    total, idle = (b - a for a, b in zip(old, new))
    cpu = round(max(0, min(100, 100 * (total - idle) / total)), 1) if total > 0 else None
    mem = {}
    for line in Path("/proc/meminfo").read_text().splitlines():
        key, value = line.split(":", 1)
        if key in ("MemTotal", "MemAvailable"):
            mem[key] = int(value.split()[0]) * 1024
    disk = shutil.disk_usage("/")
    used = mem["MemTotal"] - mem["MemAvailable"]
    return {"ts": int(time.time()), "cpu": cpu, "temp": read_number(sensor, 1000) if sensor else None,
            "ram": round(100 * used / mem["MemTotal"], 1), "memory_used": used, "memory_total": mem["MemTotal"],
            "disk_used": disk.used, "disk_total": disk.total, "cores": os.cpu_count(),
            "mhz": read_number("/sys/devices/system/cpu/cpu0/cpufreq/scaling_cur_freq", 1000),
            "uptime": int(float(Path("/proc/uptime").read_text().split()[0])),
            "wan": Path("/sys/class/net/ppp0").exists()}


class Monitor:
    def __init__(self, directory, event, prune_events):
        self.db = directory / "device-history.sqlite3"
        self.event = event
        self.prune_events = prune_events
        self.lock = Lock()
        self.live = None
        self.pending = deque(maxlen=720)

    def start(self):
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("CREATE TABLE IF NOT EXISTS samples (ts INTEGER PRIMARY KEY, cpu REAL, temp REAL, ram REAL)")
        Thread(target=self.collect, name="device-monitor", daemon=True).start()

    def flush(self):
        with self.lock, closing(sqlite3.connect(self.db)) as db, db:
            db.executemany("INSERT OR REPLACE INTO samples VALUES (?, ?, ?, ?)", self.pending)
            self.pending.clear()

    def collect(self):
        previous = cpu_ticks()
        sensor = temperature_sensor()
        last_write = last_clean = None
        hot = False
        wan = None
        while True:
            try:
                current = cpu_ticks()
                sample = reading(previous, current, sensor)
                previous = current
                now = time.monotonic()
                with self.lock:
                    self.live = sample
                    if sample["cpu"] is not None:
                        self.pending.append(tuple(sample[k] for k in ("ts", "cpu", "temp", "ram")))
                    clean = last_clean is None or now - last_clean >= 600
                    if last_write is None or now - last_write >= 60 or clean:
                        with closing(sqlite3.connect(self.db)) as db, db:
                            db.executemany("INSERT OR REPLACE INTO samples VALUES (?, ?, ?, ?)", self.pending)
                            if clean:
                                db.execute("DELETE FROM samples WHERE ts < ?", (sample["ts"] - RETENTION,))
                        self.pending.clear()
                        last_write = now
                if clean:
                    self.prune_events()
                    last_clean = now
                if wan is not None and sample["wan"] != wan:
                    self.event("Соединение", "Соединение PPPoE поднято." if sample["wan"] else "Соединение PPPoE прервано.")
                wan = sample["wan"]
                temp = sample["temp"]
                if temp is not None and ((not hot and temp >= 80) or (hot and temp < 75)):
                    hot = not hot
                    self.event("Температура", f"Температура процессора {temp:.1f} °C. " +
                               ("Достигнут порог 80 °C." if hot else "Температура опустилась ниже 75 °C."))
            except Exception:
                logging.exception("Device monitoring sample failed")
            time.sleep(5)

    def history(self, period):
        span, step = PERIODS[period]
        end = int(time.time())
        start = end - span
        with self.lock, closing(sqlite3.connect(self.db)) as db:
            buckets = {r[0]: list(r[1:]) for r in db.execute("""
                SELECT ts / ? AS bucket, min(ts), total(cpu), count(cpu),
                       total(temp), count(temp), total(ram), count(ram)
                FROM samples WHERE ts BETWEEN ? AND ? GROUP BY bucket""", (step, start, end))}
            pending = list(self.pending)
        for ts, cpu, temp, ram in pending:
            if not start <= ts <= end:
                continue
            key = ts // step
            bucket = buckets.setdefault(key, [ts, 0, 0, 0, 0, 0, 0])
            for pos, value in zip((1, 3, 5), (cpu, temp, ram)):
                if value is not None:
                    bucket[pos] += value
                    bucket[pos + 1] += 1
        points = [[bucket[0]] + [round(bucket[i] / bucket[i + 1], 1) if bucket[i + 1] else None for i in (1, 3, 5)]
                  for _, bucket in sorted(buckets.items())]
        return {"from": start, "to": end, "step": step, "points": points}
