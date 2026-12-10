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
Then open `xvei` → **Inbounds** or use the commands in the
[connection guides](inbounds.md).

On a new server the wizard asks a few questions:

1. Which types to enable. Start with one. Press Enter to accept a default.
   If you have no domain, answer “no” when offered VLESS TLS.
2. Which ports to use and whether you need a domain. To issue a certificate,
   enter the domain and your Let's Encrypt email. For a Hysteria 2 setup
   without a domain, leave both fields blank.
3. How to run Hysteria 2, NaïveProxy or Turnable. Standalone mode connects
   directly. Xray mode uses the main Xray routing rules.
4. Which site to show on your domain and which routing rules to use, if
   prompted. For a new setup with the usual VPS egress, choose template
   `None` and keep the suggested default route.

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
