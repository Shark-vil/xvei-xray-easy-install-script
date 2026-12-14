# AmneziaWG, WireGuard и WireGuard через WSS

Включите нужные режимы в `xvei install` или в меню **VPN**. Каждый VPN работает
в своём контейнере и выпускает трафик через IPv4 сервера. Для всех режимов нужен
локальный Docker Engine с поддержкой BuildKit и доступный `/dev/net/tun`.
Серверные образы рассчитаны на Linux x86‑64 и ARM64.

```bash
xvei vpn enable amneziawg --host vpn.example.com --port 51820
xvei vpn enable wireguard --host vpn.example.com --port 51821
xvei vpn enable wireguard-wss --host vpn.example.com --port 8443
```

Для AmneziaWG и WireGuard по UDP можно указать публичный IPv4 вместо домена. Для WireGuard
через WSS нужна DNS-запись `A` и действительный сертификат Certbot в
`/etc/letsencrypt/live/<домен>/`. XVEI использует существующий сертификат
или получает новый через Let's Encrypt при свободном `80/tcp`. Если
`80/tcp` занят, выпустите сертификат через действующий веб-сервер или DNS.
`wstunnel` подхватывает продлённый сертификат из той же папки.

Режимы могут работать одновременно. `51820/udp`, `51821/udp` и `8443/tcp` — порты по
умолчанию. Можно выбрать свободный `443/tcp` для WSS или, например, `443/udp`
для AmneziaWG. XVEI проверяет конфликты по паре порт и протокол. Чтобы
освободить порт и сохранить клиентов, выполните `xvei vpn port <режим> <порт>`
и выдайте клиентам обновлённые настройки. Откройте выбранные порты в файрволе
провайдера. Опубликованные Docker порты могут обходить правила `ufw` на хосте.

## Клиенты и ссылки

При включении создаётся клиент `client1`. В командах ниже замените `amneziawg`
на `wireguard` или `wireguard-wss`, чтобы управлять этими режимами.

```bash
xvei vpn list amneziawg
xvei vpn add-client amneziawg phone
xvei vpn link amneziawg phone
xvei vpn config amneziawg phone > phone.conf
xvei vpn revoke-client amneziawg phone
```

Ссылка `vpn://`, QR-код и файл `.conf` содержат ключ доступа. Передавайте их
только владельцу профиля. `xvei vpn disable <режим>` останавливает выбранный
VPN и удаляет его профили. Команда `xvei remove --all` удаляет все режимы.

## AmneziaWG 3.1

Импортируйте ссылку `vpn://` или QR-код из `xvei qr amneziawg phone` в
AmneziaVPN с поддержкой 3.1. Файл `.conf` можно импортировать в нативный
AmneziaWG на Android, iOS, Windows и macOS, либо использовать с `awg-quick`
на Linux. Для роутера нужна поддержка именно AmneziaWG 3.1.
[Приложения AmneziaWG](https://docs.amnezia.org/documentation/amnezia-wg/#native-amneziawg-clients)
· [Инструкция для OpenWrt](https://docs.amnezia.org/documentation/instructions/openwrt-os-awg/)

## WireGuard по UDP

Экспортируйте `xvei vpn config wireguard client1 > client1.conf` и
импортируйте файл в обычный WireGuard. Если не передать `--port`, XVEI
выберет доступный UDP-порт начиная с 51821. Для него нужен входящий доступ
в файрволе провайдера. [Документация WireGuard](https://www.wireguard.com/quickstart/)

## WireGuard WSS

1. Получите `.conf` для выбранного клиента командой `xvei vpn config wireguard-wss <имя>`.
2. На клиентском устройстве запустите команду, которую выводит `xvei vpn command wireguard-wss`.
3. Импортируйте `.conf` в WireGuard и включите туннель. Для полного туннеля
   оставьте маршрут к публичному IP WSS-сервера через обычный шлюз, чтобы
   соединение `wstunnel` не завернулось в WireGuard.

Ссылка `wss://` указывает адрес транспорта. Готовая команда также содержит
путь WSS. Учётные данные конкретного клиента лежат в `.conf`, поэтому отзыв
клиента блокирует его WireGuard-ключ. `wstunnel` доступен для Linux, Windows и
macOS, на Android запускается через Termux. На Android можно исключить Termux
из WireGuard-туннеля. Для iOS используйте AmneziaWG. На роутерах WSS зависит
от наличия `wstunnel` для конкретной платформы.
[Релизы wstunnel](https://github.com/erebe/wstunnel/releases/latest)
· [Настройка маршрутов и клиентов](https://community.hetzner.com/tutorials/obfuscating-wireguard-using-wstunnel/)
