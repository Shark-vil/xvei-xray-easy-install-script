# Turnable

Experimental mode. Requires a public call link and reachable `56000/udp`. The VPS public IP is visible to network participants.

```bash
xvei add-inbound turnable --mode native --dest 'https://vk.com/call/join/CALL_ID'
xvei links turnable
```

Run the printed command using the [Turnable client](https://github.com/TheAirBlow/Turnable/releases/latest). The `mpath` transport requires 0.7.0+. For `native`, use SOCKS5 at `127.0.0.1:1080` (TCP). For `xray`, import the printed VLESS link. Logs: `journalctl -u turnable -n 50`.

## Bot

Bot Long Poll requires API 5.199, the `message_new` event, and a community token with message and document permissions.

```bash
xvei turnable-vk init
sudoedit /etc/turnable/vk-bot.json
xvei turnable-vk enable
xvei turnable-vk status
```

Fill in `group_id`, `user_id`, `token`, and `zip_password`. The configured `user_id` can send `start`, `stop`, or a call link. A new link returns `config.zip`. Extract it with a ZIP AES-compatible tool and run `turnable client -l 127.0.0.1:1080 config.json`.
