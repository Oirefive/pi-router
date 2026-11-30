from ipaddress import IPv4Interface
from pathlib import Path

WIFI_LAN = IPv4Interface("192.168.0.1/24")
WIFI_GATEWAY = str(WIFI_LAN.ip)
PREVIOUS_WIFI_GATEWAY = "192.168.0.2"
ROUTER_MODE = Path("/opt/pi-router/pppoe-router-mode").is_file()
