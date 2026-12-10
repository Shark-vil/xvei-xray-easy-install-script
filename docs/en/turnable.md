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

## Updates and logs

`xvei apply` checks the latest stable Turnable release and verifies the
downloaded file's SHA-256. You can also use `xvei check-updates`. After
updating the server, get the connection command again with
`xvei links turnable`. View server logs with `journalctl -u turnable -n 50`.
