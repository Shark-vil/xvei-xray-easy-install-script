# Getting started

## 1. Prepare your VPS

Use Ubuntu 20.04+, Debian 11+ or CentOS Stream 9, with a public IPv4
and root access. [Requirements and installation methods](install.md)

Pick a connection from the [requirements and ports table](inbounds.md#choose).
VLESS XHTTP + REALITY needs an IP and a free `443/tcp`. For VLESS TLS,
point your domain's A record at the VPS and allow `80/tcp` and `443/tcp`.
Check the rules on the server and in the hosting panel.

## 2. Run the wizard

Run this as root on the VPS:

```bash
bash <(curl -fsSL https://raw.githubusercontent.com/Shark-vil/xvei-xray-easy-install-script/master/xvei.sh) install
```

If `curl` is missing, see [installation methods](install.md#ways-to-install).
If Xray is already set up, XVEI first [adopts the existing configuration](install.md#server-with-xray-already-installed).
Use an interactive terminal (`ssh -t` for a remote command). For unattended setup, see [xvei init](commands.md#setup).

1. Enter one or more connection numbers, e.g. `1` or `1,2`. Enter accepts VLESS TLS, which requires a domain. Choose `0` to cancel.
2. For TLS, enter a domain from your DNS provider pointing to this server and your contact email. For standalone Hysteria 2 without a domain, leave the DNS name blank.
3. Keep the website and routing defaults or customize them. Review connections and public ports before saving. Declining leaves connection settings unchanged. Installed dependencies remain.

## 3. Connect your device

The wizard prints the connection details after installation. For example,
to retrieve them for REALITY:

```bash
xvei links vless_reality
xvei qr vless_reality
```

Install a [compatible client](clients.md) on your phone or computer.
Import the link or scan the QR code. For Turnable and XDNS, follow the
steps in the [connection guides](inbounds.md).

## 4. Check the connection

Start the profile in the client and open a site. Run `xvei status` on
the server. Use the `xvei` menu or the [command line](commands.md) to add
connections and change settings. If the profile cannot connect, start by
[checking the ports and logs](troubleshooting.md).
