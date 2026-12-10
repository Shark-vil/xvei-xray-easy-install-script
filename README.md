# XVEI — a simple Xray server setup manager

Set up [Xray](https://github.com/XTLS/Xray-core) and standalone connection
services on a Linux VPS. Use the menu or CLI to manage connections, routing,
the website on your domain, backups and updates.

[XVEI Panel SSH](https://github.com/Shark-vil/xvei-panel-ssh) is a desktop app for managing installed proxy/VPN services over SSH, including connections configured with XVEI.

📖 **Documentation:** <https://shark-vil.github.io/xvei-xray-easy-install-script/>

Connection guides: [English](docs/en/inbounds.md) · [Русский](docs/ru/inbounds.md)

Command reference: [English](https://shark-vil.github.io/xvei-xray-easy-install-script/commands/) · [Русский](https://shark-vil.github.io/xvei-xray-easy-install-script/ru/commands/)

```bash
bash <(curl -fsSL https://raw.githubusercontent.com/Shark-vil/xvei-xray-easy-install-script/master/xvei.sh) install
```

Ubuntu 20.04+, Debian 11+, CentOS Stream 9; run as root.
