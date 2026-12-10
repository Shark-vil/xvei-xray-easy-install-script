# Turnable

[Turnable](https://github.com/TheAirBlow/Turnable) is experimental. Availability and speed can vary. The VPS public IP
is visible to network participants.

## On the server

Prepare a public call link and allow `56000/udp` in the VPS firewall and
hosting panel. Choose **Turnable** in the wizard or in **Inbounds**.
From the command line, replace `CALL_ID` with the ID from your link.

```bash
xvei add-inbound turnable --port 56000 --mode native \
  --dest 'https://vk.com/call/join/CALL_ID'
xvei links turnable
```

Set `--mode xray` to use the main Xray routing rules. To switch an existing
connection, run `xvei inbound-mode turnable xray` or
`xvei inbound-mode turnable native`. Then get the new client instructions
from `xvei links turnable`.

## On the client device

1. Install the [Turnable client](https://github.com/TheAirBlow/Turnable/releases/latest).
   Links using the `mpath` transport require version 0.7.0 or later.
2. Run the command printed by `xvei links turnable` and keep Turnable
   running. The command looks like this:

    ```bash
    turnable client -l 127.0.0.1:1080 'turnable://...'
    ```

3. Finish the setup for your routing mode:

    | Mode | Client setup |
    |---|---|
    | `native` | Configure your app to use SOCKS5 at `127.0.0.1:1080`. This mode supports TCP CONNECT. |
    | `xray` | Import the second `vless://` link from `xvei links turnable` into your VLESS client. It points to the local Turnable client. |

If Turnable prints a local CAPTCHA address, open it in a browser on the
client device and complete the check.

## Optional VK bot

1. Enable community messages, **Bots Long Poll API**, and the `message_new`
   event in VK. Select API version `5.199` and create a community access token
   with messaging and document access.
2. Run `sudo xvei turnable-vk init` on the server. In
   `/etc/turnable/vk-bot.json`, set numeric `group_id` and `user_id`, the
   community `token`, and `zip_password`. Only the configured user can send
   commands in a direct conversation with the community.
3. Run `sudo xvei turnable-vk enable`. Run it again to reload edited settings.
   Check or disable the bot with `sudo xvei turnable-vk status` or
   `sudo xvei turnable-vk disable`.

Send `start`, `stop`, or a single public VK call link. `stop` stops Turnable
and disables startup across reboots and `xvei apply`. A new link updates the
configuration and sends the archive even while stopped. Send `start` to
bring the tunnel back up.

The bot replies with `✓` or `×`. After a call link changes, it sends
`config.zip` as an attachment without text. The AES-256 ZIP contains only
the Turnable client file `config.json`. Extract it with a ZIP AES-compatible
archiver and run `turnable client -l 127.0.0.1:1080 config.json`. In `xray`
mode, keep using your existing VLESS client settings. If VK cannot deliver
the archive, use `xvei links turnable` on the server to get the client link.

## Updates and logs

`xvei apply` checks the latest stable Turnable release and verifies the
downloaded file's SHA-256. You can also use `xvei check-updates`. After
updating the server, get the connection command again with
`xvei links turnable`. View server logs with `journalctl -u turnable -n 50`.
