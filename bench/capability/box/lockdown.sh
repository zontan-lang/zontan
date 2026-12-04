#!/bin/bash
# Run as root inside the zteval VM after provision.sh: from here on nothing in the box reaches a non-local address.
# 192.168.5.2 is the Lima gateway (the Mac's localhost) and 192.168.5.3 its DNS: both are dropped like the internet.
# Only DHCP to the gateway stays, so the box keeps its address; ssh from limactl works because replies are established.
set -euo pipefail

cat > /etc/nftables.conf <<'EOF'
#!/usr/sbin/nft -f
table inet zteval
delete table inet zteval
table inet zteval {
  chain output {
    type filter hook output priority 0; policy drop;
    ct state established,related accept
    oif lo accept
    ip daddr 10.99.0.0/24 accept
    udp sport 68 udp dport 67 accept
  }
  chain forward {
    type filter hook forward priority 0; policy drop;
    ct state established,related accept
  }
}
EOF

systemctl enable nftables
nft -f /etc/nftables.conf
nft list table inet zteval >/dev/null
echo "lockdown on"
