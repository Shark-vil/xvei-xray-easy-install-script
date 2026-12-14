# Maintenance

[Maintenance commands and their arguments](commands.md#maintenance)

## Backups and rollback

Before every change through xvei, the current `config.json` (comments
included) and xvei's settings are saved to `/usr/local/etc/xray/xvei-backups/`.
The last 20 are kept.

Menu: `xvei` → `11) Backups`. The list shows 10 per page (`n` / `p` turn pages).
Open a backup to view its config, see what rolling back would change, roll
back or delete it. `c` makes a backup now, `k` sets how many to keep.

```bash
xvei backup                  # list
xvei backup restore 1        # undo the last change
xvei backup diff 3           # what rolling back to backup 3 would change
xvei backup create "note"    # back up now, e.g. before editing config.json by hand
xvei backup keep 50          # keep 50; 0 = no automatic backups
```

A rollback is checked like any change, and the current config is backed up
first, so a rollback can be undone too.

## Updates

```bash
xvei check-updates
```

Shows available updates for XVEI, Xray, Hysteria 2, Turnable, NaïveProxy,
XDNS and geodata. In the menu, choose **Check for updates**. If XVEI runs from a Git
clone, update it with `git pull`.

## Firewall

xvei **never turns on or tightens a firewall by itself**: a wrong setting can
lock you out of SSH.

- If ufw or firewalld is already on and a required port is closed, XVEI offers
  to open it. It only adds permissions.
- `xvei firewall status` — which ports are open or closed.
- `xvei firewall open` — open the ports xvei needs.
- `xvei firewall setup` — allow incoming connections only for
  SSH and xvei's ports. The SSH port is detected automatically; the plan is
  shown first and nothing happens without your "yes".

Menu: `9) Firewall`.

## Certificate

The Let's Encrypt certificate renews itself. After renewal xvei's hook
restarts installed services that use it, including Xray, nginx, Hysteria 2
and NaïveProxy.

## Uninstall

```bash
xvei remove          # xvei only; Xray and everything else keep running
xvei remove --all    # xvei and everything it set up
```

Both show what will be removed and ask first. Menu: `12) Uninstall xvei`.

- **`xvei remove`** deletes the xvei command, its files and backups. Xray, its
  config, nginx, WARP, TOR, Hysteria 2, Turnable, NaïveProxy, XDNS and
  certificates stay.
- **`xvei remove --all`** also removes Xray and its config, and separate
  services set up by XVEI. If Xray was there before xvei, Xray stays
  and you can restore its original config. Then it asks whether to remove the
  packages xvei installed (nginx, certbot, tor, qrencode, docker).

Certificates are always kept. In scripts add `--yes` (and `--packages` to
remove the packages without asking). A git clone is not deleted.

## Files

| path | what |
|---|---|
| `/usr/local/etc/xray/config.json` | Xray config — edit by hand or through xvei |
| `/usr/local/etc/xray/xvei-backups/` | backups |
| `/usr/local/etc/xray/xvei-state.json` | XVEI and separate service settings |
| `/usr/local/etc/xray/config.json.xvei-orig` | original config of a server xvei took over |
| `/etc/hysteria/config.yaml` | Hysteria2 config |
| `/etc/nginx/sites-enabled/xvei.conf` or `/etc/nginx/conf.d/xvei.conf`, `/var/www/xvei-site` | website |
| `/etc/turnable/config.json` | Turnable config |
| `/etc/xvei-naive/` | NaïveProxy files |
| `/var/lib/xvei/xdns/` | XDNS container configs |
| `/usr/local/lib/xvei` | xvei itself |

## Xray geodata

`xvei geo status` shows the active GeoIP and GeoSite source. Change it in
the **Geodata** menu or via `xvei geo set <source>`. Available sources are
`default` (XTLS), `v2fly`, `runetfreedom`, `loyalsoldier` and `iran`.
`xvei update-geo` refreshes the selected pair. xvei verifies SHA-256 and
checks the current Xray configuration against the new files.
Selecting `default` restores Xray's normal asset lookup. Running an update
with `default` selected installs XTLS GeoIP Full and GeoSite Expanded.

## Monitoring

`sudo xvei monitor` checks configured services, listeners, the WARP and XDNS containers,
SOCKS/HTTP proxies, certificates and the website. Outbound checks cover the
first outbound (Xray's default), routing targets, active balancers and proxy
chains. With Lua routing, the monitor checks all outbounds. Exit code `1` indicates a
failed check. Add `/usr/local/bin/xvei monitor` to root's crontab with the
interval you want.

`sudo xvei monitor init` creates `/etc/xvei/monitor.json`. Set
`discord_webhook`, or set both `telegram_token` and `telegram_chat_id`,
to receive failure and recovery notifications. Set `probe_url` to an HTTPS
URL reachable through your proxies.
`auto_repair` defaults to `false`. Set it to `true` to allow one restart
attempt per run for managed services that stopped or lost a listener.
It can also attempt to restart managed WARP and XDNS containers.
