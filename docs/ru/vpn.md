# AmneziaWG, WireGuard и WireGuard через WSS

Нужны Docker с BuildKit, `/dev/net/tun` и Linux x86_64 или arm64. Режимы могут работать одновременно. Откройте выбранные порты в файрволе провайдера. Для опубликованных Docker портов правила `ufw` могут не применяться.

```bash
xvei vpn enable amneziawg --host vpn.example.org --port 51820
xvei vpn enable wireguard --host vpn.example.org --port 51821
xvei vpn enable wireguard-wss --host vpn.example.org --port 8443
```

| Режим | Порт | Что нужно клиенту |
|---|---|---|
| AmneziaWG | `51820/udp` | AmneziaWG 3.1, файл `.conf` или ссылка из `xvei vpn link amneziawg client1` |
| WireGuard | `51821/udp` | WireGuard и файл `.conf` |
| WireGuard через WSS | `8443/tcp` | WireGuard, файл `.conf` и команда из `xvei vpn command wireguard-wss` |

## WireGuard WSS

Для WSS нужен домен с A-записью на VPS и доверенный сертификат. Для выпуска сертификата через XVEI нужен `80/tcp`. При полном туннеле оставьте маршрут к публичному IP WSS-сервера через обычный шлюз.

## Настройки клиента

```bash
xvei vpn config wireguard client1 > client1.conf
xvei vpn add-client wireguard phone
xvei vpn revoke-client wireguard phone
```

При включении создаётся `client1`. Храните конфиги и ссылки как пароли. `xvei vpn disable <режим>` удаляет профили этого режима.
