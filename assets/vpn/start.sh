#!/bin/sh
set -eu

case "$1" in
    amneziawg) daemon=amneziawg-go; ctl=awg ;;
    wireguard|wireguard-wss) daemon=wireguard-go; ctl=wg ;;
    *) exit 1 ;;
esac

ifname=xvei0
"$daemon" "$ifname"
"$ctl" setconf "$ifname" /vpn/server.conf
ip address add "$2" dev "$ifname"

# Restrict transit and access to local services inside the container namespace.
iptables -A FORWARD -i "$ifname" -o "$ifname" -j DROP
for net in 0.0.0.0/8 10.0.0.0/8 100.64.0.0/10 127.0.0.0/8 169.254.0.0/16 \
    172.16.0.0/12 192.0.0.0/24 192.168.0.0/16 198.18.0.0/15 224.0.0.0/3; do
    iptables -A FORWARD -i "$ifname" -d "$net" -j DROP
done
if [ "${4:-direct}" = direct ]; then
    iptables -A FORWARD -i "$ifname" -s "$2" -o eth0 -j ACCEPT
    iptables -A FORWARD -i eth0 -o "$ifname" -m conntrack --ctstate ESTABLISHED,RELATED -j ACCEPT
    iptables -t nat -A POSTROUTING -s "$2" -o eth0 -j MASQUERADE
else
    socat TCP4-LISTEN:12346,bind=127.0.0.1,reuseaddr,fork UNIX-CONNECT:/egress/relay.sock &
    socat_pid=$!
    xray run -c /egress/client.json &
    xray_pid=$!
    for attempt in 1 2 3 4 5; do
        if ip link show xvei-egress >/dev/null 2>&1 && ss -Hltn 'sport = :12346' | grep -q :12346; then
            break
        fi
        if [ "$attempt" -eq 5 ]; then exit 1; fi
        sleep 1
    done
    ip route add default dev xvei-egress table 100
    ip rule add iif "$ifname" lookup 100
    iptables -A FORWARD -i "$ifname" -s "$2" -o xvei-egress -j ACCEPT
    iptables -A FORWARD -i xvei-egress -o "$ifname" -j ACCEPT
fi
iptables -A INPUT -i "$ifname" -j DROP
iptables -A FORWARD -i "$ifname" -j DROP
iptables -A FORWARD -o "$ifname" -j DROP
ip link set "$ifname" mtu 1280 up
touch /run/xvei-vpn-ready

if [ "$1" = wireguard-wss ]; then
    cert="/etc/letsencrypt/live/$3"
    iptables -A INPUT ! -i lo -p udp --dport 51820 -j DROP
    wstunnel server --log-lvl WARN --tls-certificate "$cert/fullchain.pem" \
        --tls-private-key "$cert/privkey.pem" --restrict-config /vpn/restrictions.yaml wss://0.0.0.0:8443 &
    wss_pid=$!
fi

# The userspace tunnel daemon runs in the background. Restart the container if it dies.
while "$ctl" show "$ifname" >/dev/null 2>&1; do
    if [ -n "${wss_pid:-}" ] && ! kill -0 "$wss_pid" 2>/dev/null; then exit 1; fi
    if [ -n "${xray_pid:-}" ] && ! kill -0 "$xray_pid" "$socat_pid" 2>/dev/null; then exit 1; fi
    sleep 2
done
exit 1
