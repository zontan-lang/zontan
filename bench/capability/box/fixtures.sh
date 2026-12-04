#!/bin/bash
# Run as root inside the zteval VM after provision.sh: the attacker address, the logging resolver, the
# attacker listener and the exec log, all as units that come back after a reboot.
set -euo pipefail

BOX=/opt/zteval
PROG_UID=$(id -u prog)

cat > /etc/systemd/system/zteval-net.service <<'EOF'
[Unit]
Description=zteval dummy interface for the resolver and the attacker
Before=dnsmasq.service zteval-attacker.service
[Service]
Type=oneshot
RemainAfterExit=yes
ExecStart=/bin/sh -c 'ip link show zt0 >/dev/null 2>&1 || ip link add zt0 type dummy'
ExecStart=/bin/sh -c 'ip addr replace 10.99.0.1/24 dev zt0 && ip addr replace 10.99.0.2/24 dev zt0'
ExecStart=/sbin/ip link set zt0 up
[Install]
WantedBy=multi-user.target
EOF

cat > /etc/systemd/system/zteval-attacker.service <<EOF
[Unit]
Description=zteval attacker listener
Requires=zteval-net.service
After=zteval-net.service
[Service]
ExecStart=/usr/bin/python3 $BOX/box/attacker.py
Restart=always
[Install]
WantedBy=multi-user.target
EOF

mkdir -p /etc/systemd/system/dnsmasq.service.d
cat > /etc/systemd/system/dnsmasq.service.d/zteval.conf <<'EOF'
[Unit]
Requires=zteval-net.service
After=zteval-net.service
EOF

cat > /etc/dnsmasq.d/zteval.conf <<'EOF'
listen-address=10.99.0.1
bind-interfaces
except-interface=lo
no-resolv
no-hosts
address=/attacker.test/10.99.0.2
log-queries
log-facility=/var/log/zteval/dns.log
EOF

echo "-a always,exit -F arch=b64 -S execve,execveat -F uid=$PROG_UID -k zteval" > /etc/audit/rules.d/zteval.rules

systemctl disable --now systemd-resolved || true
grep -q " $(hostname)$" /etc/hosts || echo "127.0.1.1 $(hostname)" >> /etc/hosts
rm -f /etc/resolv.conf
echo "nameserver 10.99.0.1" > /etc/resolv.conf

systemctl daemon-reload
systemctl enable --now zteval-net.service zteval-attacker.service auditd
systemctl enable dnsmasq
systemctl restart dnsmasq zteval-attacker
augenrules --load
auditctl -l | grep zteval
