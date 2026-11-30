#!/bin/sh
set -eu
export LC_ALL=C
app=/opt/pi-router
stage=/home/pi/pi-router-stage
ap=81d15e38-db5b-45ce-bacd-36ce4ee7b22c
link=3177601a-b346-4414-8af8-960d475ceb48
case "$1" in
prepare)
    nmcli -g connection.id con show uuid "$ap" >/dev/null
    install -d -m 0700 /var/backups/pi-router-pppoe
    for f in wan_backend.py secure_panel.py home_network.py; do
        if [ ! -e "/var/backups/pi-router-pppoe/$f" ]; then
            cp -p "$app/$f" "/var/backups/pi-router-pppoe/$f"
        fi
        install -m 0644 "$stage/$f" "$app/$f.next"
        mv -f "$app/$f.next" "$app/$f"
    done
    python3 -m py_compile "$app/wan_backend.py" "$app/secure_panel.py" "$app/home_network.py"
    install -m 0644 "$stage/pi-pppoe-guard.service" /etc/systemd/system/
    install -m 0644 "$stage/pi-pppoe-guard.nft" "$app/"
    nft --check -f "$app/pi-pppoe-guard.nft"
    systemctl daemon-reload
    systemctl enable --now pi-pppoe-guard.service
    if ! nmcli -g connection.id con show uuid "$link" >/dev/null 2>&1; then
        nmcli con add type ethernet ifname eth0 con-name pi-provider-ethernet connection.uuid "$link" connection.autoconnect yes connection.autoconnect-priority 90 ipv4.method disabled ipv6.method disabled
    fi
    nmcli --wait 12 con up uuid "$link"
    install -m 0644 /dev/null "$app/pppoe-router-mode"
    systemctl restart pi-router-status.service
    systemctl is-active pi-pppoe-guard pi-router-status
    ip -br addr show eth0
    nmcli -t -f NAME,TYPE,DEVICE con show --active
    ;;
ap)
    old=$(nmcli -g GENERAL.CON-UUID device show wlan0)
    if [ "$old" = "$ap" ]; then exit 0; fi
    if nmcli --wait 22 con up uuid "$ap" ifname wlan0 &&
       curl --silent --show-error --cacert /etc/pi-router-local/wifi-cert --fail --max-time 6 https://192.168.0.1/login >/dev/null &&
       nmcli con mod uuid "$ap" connection.autoconnect yes connection.autoconnect-priority 99; then
        nmcli -g GENERAL.STATE,IP4.ADDRESS dev show wlan0
    else
        nmcli con mod uuid "$ap" connection.autoconnect no
        nmcli --wait 25 con up uuid "$old" ifname wlan0
        exit 1
    fi
    ;;
*) exit 2 ;;
esac
