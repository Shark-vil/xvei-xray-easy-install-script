# vk-turn-proxy

Both modes use Xray routing. VLESS requires a domain with a trusted TLS certificate. Omit `--port` to let XVEI pick a free UDP port for each mode.

```bash
xvei add-inbound vk-turn-vless --domain vpn.example.org --dest 'https://vk.com/call/join/example'
xvei add-inbound vk-turn-wireguard --dest 'https://vk.com/call/join/example'
xvei vk-turn-proxy profile vless     # Or wireguard
```

Download the [vk-turn-proxy client](https://github.com/cacggghp/vk-turn-proxy/releases) on the device and save it as `client` (`client.exe` on Windows). Run the command from the `command.txt` section, then run `xray run -c config.json`. SOCKS5 is available at `127.0.0.1:10808` for VLESS and `127.0.0.1:10809` for WireGuard. If you import `wireguard.conf` into a WireGuard app, exclude the vk-turn-proxy client from WireGuard routing.

```bash
xvei vk-turn-proxy call vless 'https://vk.com/call/join/another-example' # Exports the updated profile
xvei vk-turn-proxy status vless
xvei vk-turn-proxy update
```

Changing the link updates the profile. The previous link stays valid until its call ends.

Enable Long Poll and the `message_new` event in the community. Run `xvei vk-turn-vk init`, fill in the generated JSON, then start the bot with `xvei vk-turn-vk enable`.

```jsonc
{
  "group_id": 123456,          // VK community ID
  "user_id": 654321,           // Owner ID for bot commands
  "token": "<community token with messaging access>",
  "zip_password": "<archive password>"
}
```

Send `wireguard profile` to the bot to retrieve a password-protected archive. You can also send the mode name followed by `start`, `stop`, or a new call link.
