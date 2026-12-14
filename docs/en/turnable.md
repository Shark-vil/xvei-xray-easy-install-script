# Turnable

Experimental mode. Requires a public call link and reachable `56000/udp`. The VPS public IP is visible to network participants.

```bash
xvei add-inbound turnable --mode native --dest 'https://vk.com/call/join/CALL_ID'
xvei links turnable
```

Run the printed command using the [Turnable client](https://github.com/TheAirBlow/Turnable/releases/latest). The `mpath` transport requires 0.7.0+. For `native`, use SOCKS5 at `127.0.0.1:1080` (TCP). For `xray`, import the printed VLESS link. Logs: `journalctl -u turnable -n 50`.

## VK Bot (Optional)

The bot controls the Turnable service on the server: `start` starts it and enables automatic startup; `stop` stops it and disables automatic startup. A new call link updates the server configuration and returns `config.zip` containing the client configuration.

Bot Long Poll requires API 5.199, the `message_new` event, and a community token with message and document permissions.

```bash
xvei turnable-vk init
sudoedit /etc/turnable/vk-bot.json
xvei turnable-vk enable
xvei turnable-vk status
```

Example `/etc/turnable/vk-bot.json` (remove the comments: JSON does not support them):

```jsonc
{
  "group_id": 123456, // numeric VK community ID
  "user_id": 123456, // numeric ID of your VK account
  "token": "community_token", // token with message and document permissions
  "zip_password": "your_password" // set a password for config.zip
}
```

Send commands and links to the bot in private messages from the `user_id` account. Extract the archive with a ZIP AES-compatible tool and run `turnable client -l 127.0.0.1:1080 config.json`.
