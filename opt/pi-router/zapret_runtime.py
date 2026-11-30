"""Run the upstream hostlist profile and attach only forwarded LAN web connections."""
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
import time

from zapret_settings import load, selected
from wifi_lan import WIFI_LAN

PACKAGE = Path("/opt/pi-router/zapret2-v1.0.8")
HOSTS = Path("/run/pi-zapret/domains.txt")
QUEUE = 452
TABLE = "pi_router_zapret"
NFT = "/usr/sbin/nft"


def run_engine():
    domains = selected(load())
    if not domains:
        raise RuntimeError("Empty hostlist")
    HOSTS.write_text("\n".join(domains) + "\n")
    HOSTS.chmod(0o644)
    template = re.search(r'^NFQWS2_OPT="([^"]+)"', (PACKAGE / "config.default").read_text(), re.M)
    profiles = template.group(1).strip().split("--new")
    args = [str(PACKAGE / "nfqws2"), f"--qnum={QUEUE}", "--user=nobody"]
    for script in ["zapret-lib", "zapret-antidpi", "zapret-auto"]:
        args.append(f"--lua-init=@{PACKAGE}/lua/{script}.lua")
    for i, profile in enumerate(profiles):
        words = shlex.split(profile)
        filters = {"<HOSTLIST>", "<HOSTLIST_NOAUTO>"}
        if sum(w in filters for w in words) != 1:
            raise RuntimeError("Upstream profile lacks a hostlist")
        if i:
            args.append("--new")
        args.extend(f"--hostlist={HOSTS}" if w in filters else w for w in words)
    os.execv(args[0], args)


def attach():
    # Wait for this instance to bind NFQUEUE before installing the small LAN hook.
    deadline = time.monotonic() + 5
    queue_file = Path("/proc/net/netfilter/nfnetlink_queue")
    pid = os.environ["MAINPID"]
    while time.monotonic() < deadline:
        rows = queue_file.read_text().splitlines() if queue_file.exists() else []
        if any(line.split()[:2] == [str(QUEUE), pid] for line in rows):
            break
        time.sleep(0.05)
    else:
        raise RuntimeError("NFQUEUE was not bound by nfqws2")
    rules = f"""
destroy table inet {TABLE}
table inet {TABLE} {{
    chain lan {{
        type filter hook forward priority 10; policy accept;
        ip daddr {{ 0.0.0.0/8, 10.0.0.0/8, 100.64.0.0/10, 127.0.0.0/8, 169.254.0.0/16, 172.16.0.0/12, 192.168.0.0/16, 224.0.0.0/4, 240.0.0.0/4 }} return
        iifname "eth0" ip saddr 192.168.50.0/24 jump web
        iifname "wlan0" ip saddr {WIFI_LAN.network} jump web
    }}
    chain web {{
        ct direction original tcp dport {{80, 443}} ct original packets 1-20 meta mark set meta mark | 0x10000000
        ct direction original udp dport 443 ct original packets 1-5 meta mark set meta mark | 0x10000000
    }}
    chain postnat {{
        type filter hook postrouting priority 101; policy accept;
        meta mark & 0x10000000 != 0 meta mark set (meta mark & 0xefffffff) | 0x20000000 counter queue num {QUEUE} bypass
    }}
    chain generated {{
        type filter hook output priority -401; policy accept;
        meta mark & 0x40000000 != 0 counter notrack
    }}
}}
"""
    subprocess.run([NFT, "-f", "-"], input=rules, text=True, check=True)


if __name__ == "__main__":
    command = sys.argv[1]
    if command == "requested":
        state = load()
        sys.exit(0 if state["enabled"] and selected(state) else 1)
    elif command == "run":
        run_engine()
    elif command == "attach":
        attach()
    elif command == "detach":
        subprocess.run([NFT, "destroy", "table", "inet", TABLE], check=True)
