# Способы подключения

XVEI настраивает серверную часть на Linux VPS. На телефон или компьютер
установите [клиентское приложение](clients.md), которое поддерживает
выбранный протокол. Один VPS может обслуживать несколько подключений.

[Все аргументы команды add-inbound](commands.md#add-inbound)

## Что выбрать { #choose }

| Тип в XVEI | Что подготовить | Порт по умолчанию | Тег |
|---|---|---|---|
| [`vless-tcp-reality`](#vless-tcp-reality) | Публичный IP | `443/tcp` или `8443/tcp` | `vless_vision` |
| [`vless-xhttp-reality`](#vless-xhttp-reality) | Публичный IP | `443/tcp` или `8443/tcp` | `vless_reality` |
| [`vless-tls`](#vless-tls) | Домен и сертификат | `443/tcp` | `vless_tls` |
| [`vless-xhttp-tls`](#vless-xhttp-tls) | Домен и сертификат | `443/tcp` | `vless_xhttp` |
| [`vless-ws`](#vless-ws) | Домен; TLS-вход создаётся автоматически | Общий `443/tcp` | `vless_ws` |
| [`trojan-tcp`](#trojan-tcp) | Домен; TLS-вход создаётся автоматически | Общий `443/tcp` | `trojan` |
| [`trojan-ws`](#trojan-ws) | Домен; TLS-вход создаётся автоматически | Общий `443/tcp` | `trojan_ws` |
| [`vmess-ws`](#vmess-ws) | Домен; TLS-вход создаётся автоматически | Общий `443/tcp` | `vmess_ws` |
| [`shadowsocks`](#shadowsocks) | Публичный IP | `5465/tcp` и `5465/udp` | `ss` |
| [`hysteria2`](#hysteria2) | Публичный IP, домен по желанию | `443/udp` | `hy2` |
| [`naive`](#naiveproxy) | Linux amd64, домен и доверенный сертификат | `443/tcp` либо свободный TCP-порт от `8443` | `naive` |
| [`turnable`](turnable.md) | Ссылка на публичный звонок | `56000/udp` | `turnable` |
| [`vless-xdns`](#xdns) | Публичный IPv4 и делегированный поддомен | `53/udp` | `xdns` |
| [`vaydns`](#vaydns) | Публичный IPv4, делегированный поддомен, работающий SSH | `53/udp` | `vaydns` |
| [`socks-local`](#authenticated-proxies) | SSH для доступа с другого компьютера | Свободный TCP от `1080`, только loopback | `socks_local` |
| [`https-proxy`](#authenticated-proxies) | Домен и сертификат Let's Encrypt | Свободный TCP от `8443` | `https_proxy` |
| [`masque`](#masque) | Домен, сертификат Let's Encrypt, Xray с MASQUE | Свободный TCP от `8443` | `masque` |

Для первого подключения без домена подойдёт **VLESS XHTTP + REALITY**.
Если вы хотите разместить на своём домене [сайт](site.md),
начните с **VLESS TLS**. Trojan и VMess пригодятся, если их требует клиент.

## Перед настройкой

1. На новом VPS запустите [мастер установки](getting-started.md).
   После установки добавляйте входы Xray через `xvei` → **Inbounds** → **Add inbound**,
   внешние службы — через **Services / VPN** → **Proxy / DNS services** → **Add service**
   или командами ниже. Серверные команды выполняйте от root.
2. Для обычных подключений с TLS создайте A-запись домена на публичный IPv4
   VPS. Разрешите `80/tcp` для получения и продления сертификата Let's
   Encrypt. Если используете DNS-прокси (например, Cloudflare), для первой
   настройки оставьте запись в режиме **DNS only**.
3. Откройте порт выбранного типа в файрволе VPS и в панели хостинга.
   `443/tcp` и `443/udp` могут работать одновременно. Для двух сервисов на
   одном протоколе и адресе выберите разные порты. Подключения с пометкой
   «общий» используют порт `vless-tls`.

При ручной настройке WebSocket-профиля на общем порту укажите
`http/1.1` в ALPN. В ссылке XVEI это поле уже заполнено.

В примерах указан тег по умолчанию. Если вы назначили свой через `--tag`,
используйте его в `xvei links`, `xvei qr` и `xvei remove-inbound`.
Храните ссылки, QR-коды и клиентские конфиги как пароли.

## DNSTT / VayDNS { #vaydns }

В зоне `example.org` создайте A-запись `ns1` на публичный IPv4 VPS
(в Cloudflare включите **DNS only**) и NS-запись `dns` на `ns1.example.org`.
Разрешите входящий UDP 53 в файрволе VPS и в группе безопасности провайдера.
XVEI проверит доступность локального SSH, DNS-ответ службы и делегирование.
Если XDNS или другая служба занимает нужный UDP 53, освободите его или
используйте другой сервер. Для установки нужны Linux x86_64/arm64 и systemd 247+.

```bash
xvei add-inbound vaydns --tunnel-domain dns.example.org --nameserver ns1.example.org --public-ip 203.0.113.25
xvei vaydns profile
xvei vaydns status
```

В клиенте выберите режим из вывода `profile`, введите домен и публичный ключ.
В качестве бэкенда выберите SSH и используйте учётные данные своего SSH-аккаунта.
По умолчанию используется режим DNSTT и локальный SSH на `127.0.0.1:22`.
Для VayDNS укажите `--dns-mode vaydns`, для нестандартного SSH — `--ssh-port`.
За NAT XVEI определит адрес интерфейса автоматически, если выбор однозначен.
Если у ВМ несколько адресов, укажите нужный IPv4 через `--listen`.
XVEI сохраняет ключ между перезапусками. Удаление службы удаляет её ключ.
[VayDNS](https://github.com/net2share/vaydns#readme) · [Настройки клиента Throne](https://throneproj.github.io/advanced/dns_tunnels/)

## SOCKS5 и HTTPS-прокси { #authenticated-proxies }

```bash
xvei add-inbound socks-local
xvei links socks_local
xvei add-inbound https-proxy --domain proxy.example.org
xvei links https_proxy
```

XVEI создаёт логин и случайный пароль. SOCKS5 слушает `127.0.0.1` VPS.
Чтобы использовать его с другого компьютера, пробросьте порт через SSH, например
`ssh -N -L 1080:127.0.0.1:1080 user@server`. Если XVEI выбрал другой порт,
используйте его справа от `127.0.0.1:`. Для HTTPS нужен подходящий домен
с A-записью на VPS и доступный TCP 80, если сертификат ещё предстоит выпустить.
Оба режима передают TCP. Чтобы задать порт вручную, используйте `--port`.

## MASQUE { #masque }

```bash
xvei add-inbound masque --domain proxy.example.org
xvei client-config masque > masque.json
```

Этот вариант использует CONNECT-IP по HTTP/2. Домен должен вести на VPS,
клиент должен поддерживать MASQUE CONNECT-IP с HTTP Basic и HTTP/2.
Параметры доступа и локальный SOCKS5 для Xray входят в `masque.json`.
Порт TCP может совпадать с портом Hysteria2 на UDP. Для двух TCP-служб
на одном адресе нужны разные порты. Конфигурация проверена с Xray 26.11.9.
[Протокол и аутентификация](https://xtls.github.io/en/config/inbounds/masque.html)
· [Транспорт и ALPN](https://xtls.github.io/en/config/transports/masque.html)

## Другие профили Throne

| Профиль | Что нужно на сервере |
|---|---|
| «Автовыбор», «Цепочка прокси», «Доп. ядро» | Настраиваются в клиенте. Автовыбор и цепочка используют уже существующие подключения. [Throne](https://throneproj.github.io/advanced/) |
| «Напрямую» | Сервер не требуется. Xray также поддерживает исходящий `freedom` для прямой маршрутизации. [Xray](https://xtls.github.io/en/config/outbounds/freedom.html) |
| SSH | Существующий SSH-сервер. Панель использует его для управления, DNSTT/VayDNS может использовать его как бэкенд. |
| Пользовательские профили Xray | В панели доступны редактор конфигурации Xray и добавление исходящего объекта из JSON. |
| TUIC, AnyTLS, ShadowTLS, пользовательские профили sing-box | Управляемая установка в XVEI пока отсутствует. TUIC слушает UDP, AnyTLS и ShadowTLS — TCP. ShadowTLS требует совместимой прокси-службы за TLS-транспортом. [sing-box](https://sing-box.sagernet.org/en/docs/configuration/inbound/) |
| TrustTunnel, Mieru, Snell | Нужен отдельный совместимый сервер. Установщики XVEI для них пока отсутствуют. [TrustTunnel](https://github.com/TrustTunnel/TrustTunnel) · [Mieru](https://github.com/enfein/mieru/blob/main/docs/server-install.md) · [Snell](https://kb.nssurge.com/surge-knowledge-base/release-notes/snell) |
| OpenVPN, OpenConnect, Tailscale | Нужны самостоятельные VPN-службы и настройки маршрутов. Управляемая установка в XVEI пока отсутствует. [OpenVPN](https://openvpn.net/community-docs/) · [ocserv](https://openconnect.gitlab.io/ocserv-web/) · [Tailscale Exit Node](https://tailscale.com/docs/features/exit-nodes/configure) |
| MasterDNS | Нужен MasterDnsVPN или StormDNS. Управляемая установка в XVEI пока отсутствует. Если серверу нужен тот же адрес UDP 53, возникнет конфликт с XDNS и DNSTT/VayDNS. [Throne](https://throneproj.github.io/advanced/dns_tunnels/#masterdns) |

## VLESS

### VLESS TCP + REALITY + Vision { #vless-tcp-reality }

Замените `site.example.org` на домен доступного с VPS сайта с TLS 1.3 и HTTP/2.
Домен задаёт [назначение REALITY](https://xtls.github.io/en/config/transports/reality.html)
и SNI. Клиент видит адрес VPS. XVEI создаёт UUID, ключи X25519 и Short ID.

```bash
xvei add-inbound vless-tcp-reality --port 443 --dest site.example.org
xvei client link vless_vision vless_vision
```

Имя первого пользователя совпадает с тегом входа. Импортируйте ссылку с
`type=tcp`, `security=reality` и `flow=xtls-rprx-vision`.

### VLESS XHTTP + REALITY { #vless-xhttp-reality }

На VPS выполните команду. Если `443/tcp` уже занят, укажите, например,
`--port 8443` вместо `--port 443`.

```bash
xvei add-inbound vless-xhttp-reality --port 443 --dest www.microsoft.com
xvei links vless_reality
```

`--dest` задаёт HTTPS-узел для REALITY. XVEI генерирует ключи, Short ID
и путь XHTTP. Импортируйте `vless://` в клиент с поддержкой **XHTTP и REALITY**
или отсканируйте `xvei qr vless_reality`.

### VLESS TLS (Vision) { #vless-tls }

После настройки домена и портов добавьте подключение. Если домен ещё не
задан в XVEI, мастер запросит его и e-mail для Let's Encrypt.

```bash
xvei add-inbound vless-tls
xvei links vless_tls
```

Импортируйте `vless://` в клиент с поддержкой Vision. Обычный HTTPS-запрос
к домену покажет [сайт XVEI](site.md). Этот вход также обслуживает
подключения, которые делят `443/tcp`.

### VLESS XHTTP + TLS { #vless-xhttp-tls }

Подготовьте домен и сертификат, как для [VLESS TLS](#vless-tls).
В мастере XVEI добавит `vless-tls` автоматически. При добавлении через CLI
XHTTP может занять свободный `443/tcp` самостоятельно или использовать
уже настроенный `vless-tls`.

```bash
xvei add-inbound vless-xhttp-tls
xvei links vless_xhttp
```

Импортируйте `vless://` в клиент с поддержкой XHTTP. XVEI уже добавил в
ссылку домен и путь. Если планируете CDN, сначала проверьте подключение
напрямую, затем проверьте поддержку XHTTP у своего CDN.

### VLESS WebSocket + TLS { #vless-ws }

XVEI создаст [VLESS TLS](#vless-tls), если его ещё нет. Добавьте WebSocket на тот же
домен и порт.

```bash
xvei add-inbound vless-ws
xvei links vless_ws
```

Импортируйте `vless://` с WebSocket и TLS. При ручном вводе скопируйте
путь WebSocket из ссылки целиком.

## Trojan и VMess

Для всех трёх вариантов XVEI создаёт [VLESS TLS](#vless-tls), если его ещё нет.
Мастер установки добавит его сам. Каждый вариант использует тот же домен,
сертификат и `443/tcp`.

### Trojan TCP { #trojan-tcp }

```bash
xvei add-inbound trojan-tcp
xvei links trojan
```

Импортируйте `trojan://`. При ручном вводе выберите TLS и укажите
`http/1.1` в ALPN. XVEI добавляет это значение в ссылку.

### Trojan WebSocket { #trojan-ws }

```bash
xvei add-inbound trojan-ws
xvei links trojan_ws
```

Импортируйте `trojan://` в клиент с поддержкой Trojan через WebSocket.
Для ручной настройки возьмите пароль, домен и путь из ссылки и включите TLS.

### VMess WebSocket { #vmess-ws }

```bash
xvei add-inbound vmess-ws
xvei links vmess_ws
```

Импортируйте `vmess://` в клиент с поддержкой VMess AEAD, WebSocket и TLS.
Проверьте синхронизацию часов сервера и клиента. На VPS её можно включить
командой `timedatectl set-ntp true`.

## Shadowsocks { #shadowsocks }

Выберите порт и откройте его для TCP и UDP. Домен и TLS-сертификат
не требуются.

```bash
xvei add-inbound shadowsocks --port 5465 --method 2022-blake3-aes-128-gcm
xvei links ss
```

Импортируйте `ss://` в клиент с поддержкой выбранного шифра. Если клиент
поддерживает только AEAD, выберите при добавлении `aes-256-gcm`.
Если опустить `--method`, XVEI предложит список шифров.

## Hysteria 2 { #hysteria2 }

Откройте `443/udp` или укажите свой UDP-порт. Для установки с доверенным
сертификатом задайте домен с A-записью на VPS и откройте `80/tcp`.
Без домена XVEI создаст самоподписанный сертификат, а ссылка будет
содержать `insecure=1`, который отключает проверку сертификата на клиенте.

```bash
xvei add-inbound hysteria2 --port 443 --mode native
xvei links hy2
```

В примере Hysteria 2 работает автономно. Для правил маршрутизации Xray
выберите `--mode xray`. Импортируйте `hysteria2://` в совместимое
приложение или используйте [клиент Hysteria 2](https://v2.hysteria.network/docs/getting-started/Client/).
Параметры `--up-mbps` и `--down-mbps` оставьте незаданными, если не нужно
задавать скорость вручную.

Для консольного клиента создайте на своём устройстве `hysteria-client.yaml`.
Вставьте полную ссылку из `xvei links hy2` в поле `server`:

```yaml
server: "hysteria2://..."
socks5:
  listen: 127.0.0.1:1080
```

Запустите `hysteria client -c hysteria-client.yaml` и укажите в приложении
SOCKS5 `127.0.0.1:1080`.

## NaïveProxy { #naiveproxy }

Нужен VPS **Linux amd64**, домен и доверенный сертификат. Откройте
`80/tcp` и внешний порт NaïveProxy. Если `443/tcp` уже занят Xray,
выберите свободный порт, например `8443/tcp`.

```bash
xvei add-inbound naive --port 8443 --mode native
xvei links naive
xvei qr naive
```

Импортируйте `naive+https://` в совместимое приложение. Для
[официального клиента NaïveProxy](https://github.com/klzgrad/naiveproxy/releases/latest)
сохраните JSON на VPS, перенесите его на клиентское устройство и запустите
там `naive naive-client.json`. Клиент откроет SOCKS5 на `127.0.0.1:1080`.

```bash
umask 077
xvei client-config naive > naive-client.json
```

Обычный HTTPS-запрос к адресу и порту NaïveProxy покажет [сайт XVEI](site.md).
Для маршрутизации через Xray используйте `--mode xray`. Для обновления
Caddy используйте `xvei check-updates`, для логов — `journalctl -u xvei-naive -n 50`.

## Turnable { #turnable }

На VPS откройте `56000/udp` и подготовьте ссылку на публичный звонок.
На клиентское устройство установите Turnable. Дальнейшие шаги зависят
от выбранного режима. [Установка и подключение Turnable](turnable.md)

## VLESS XDNS { #xdns }

На том же VPS можно запустить отдельный контейнер `xvei-xdns`.
Для него нужен внешний `53/udp` и делегированный поддомен. Например,
для туннеля `t.example.com` добавьте в зоне `example.com`:

| Запись | Имя | Значение |
|---|---|---|
| A | `xdns-ns.example.com` | Публичный IPv4 VPS |
| NS | `t.example.com` | `xdns-ns.example.com` |

В Cloudflare у записи A выберите **DNS only**. Откройте `53/udp`
в панели хостинга. Docker публикует порт своими правилами.

```bash
read -r -p 'Публичный IPv4 VPS: ' VPS_IPV4
xvei add-inbound vless-xdns --tunnel-domain t.example.com --public-ip "$VPS_IPV4"
xvei xdns status
```

Если VPS за NAT, передайте локальный IPv4 через `--listen` и
перенаправьте UDP 53 на этот адрес. Укажите `--nameserver`, если запись
NS ссылается на другое имя. В профиле по умолчанию указаны
`77.88.8.8` и `77.88.8.1`. Для своего списка повторите `--resolver` с
нужными IPv4.

Для запуска нужен стабильный релиз Xray с исправлением
[ded8443](https://github.com/XTLS/Xray-core/commit/ded8443).
Если совместимый релиз не найден, XVEI сохранит настройки. После выхода
релиза выполните `xvei apply` и снова проверьте `xvei xdns status`.

После запуска импортируйте `xvei links xdns` в
[Throne](https://throneproj.github.io/ru/advanced/dns_tunnels/#xdns)
или получите QR-код командой `xvei qr xdns`. Для Xray CLI сохраните
конфиг командой `xvei client-config xdns > xdns-client.json` в закрытом
каталоге. Перенесите файл на клиентское устройство и запустите
`xray run -config xdns-client.json`. Локальный SOCKS5 будет на
`127.0.0.1:10808`.

`xvei xdns status` проверяет контейнер, его локальный DNS-ответ и
делегирование. Весь путь проверьте запросом через профиль из клиентской сети.
Скорость и время подключения зависят от выбранного резолвера.
Для логов используйте `docker logs xvei-xdns`, для обновления — `xvei xdns update`
или `xvei check-updates`.

## Режимы работы и удаление { #service-modes }

Для Hysteria 2, NaïveProxy и Turnable режим `xray` направляет трафик через
правила основного Xray. Режим `native` подключается к адресам напрямую с
сервера. Если выбрать только автономные сервисы, XVEI может обойтись без
основной службы Xray.

```bash
xvei inbound-mode hy2 xray
xvei inbound-mode hy2 native
xvei remove-inbound hy2
```

В меню используйте **Services / VPN** → **Proxy / DNS services** → **Change service routing mode** или
**Remove inbound**. Перед переключением или удалением XVEI может попросить
убрать связанные правила маршрутизации. Для удаления `vless-tls` сначала
удалите подключения, которые делят его порт.
