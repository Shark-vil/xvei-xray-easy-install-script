# Команды и аргументы

Все команды для администратора XVEI, их аргументы, значения по умолчанию и примеры
собраны на этой странице. Выполняйте команды на VPS от root. Для первой настройки
сервера следуйте [руководству по установке](getting-started.md).

| Задача | Команды |
|---|---|
| Открыть меню, установить или применить настройки | [Запуск и настройка](#setup), [set-meta](#set-meta) |
| Добавить или убрать подключение | [add-inbound](#add-inbound), [inbound-mode](#inbound-mode), [remove-inbound](#remove-inbound) |
| Настроить подключение по DNS | [Аргументы XDNS](#xdns-options), [xdns](#xdns) |
| Получить данные для клиента | [links](#links), [qr](#qr), [client-config](#client-config) |
| Настроить выход трафика | [add-outbound](#add-outbound), [remove-outbound](#remove-outbound), [rule](#rule), [template](#template) |
| Настроить сайт на домене | [site](#site) |
| Проверить сервер и открыть порты | [status и show-config](#status), [firewall](#firewall), [monitor](#monitor) |
| Сделать копию или вернуться к старой настройке | [backup](#backup) |
| Обновить компоненты или списки адресов | [check-updates и self-update](#updates), [geo и update-geo](#geo) |
| Удалить XVEI | [remove](#remove) |

**Как читать команды.** `<значение>` нужно подставить, `[значение]` можно
опустить, `xray|native` означает выбор одного значения, а `...` допускает
повторение. Угловые и квадратные скобки в терминал вводить не нужно. Ссылки и
значения с пробелами берите в кавычки. В примерах замените тестовые домены,
IP и данные доступа своими.

## Запуск и настройка { #setup }

| Команда | Что делает |
|---|---|
| `xvei`, `xvei edit`, `xvei menu` | Открывает меню. Если XVEI ещё не настроен, предлагает установку или подключение к существующей конфигурации Xray. |
| `xvei install` | Запускает мастер. При первом запуске на сервере с подходящим конфигом Xray принимает его, после чего подключения можно добавить через меню или CLI. |
| `xvei apply` | Применяет сохранённые настройки, проверяет конфигурацию и запускает или перезапускает нужные службы. Используйте после исправления DNS или портов, если первый запуск не удался. |
| `xvei repair` | Восстанавливает доступ службы Xray к конфигу и сертификату Let's Encrypt, проверяет конфиг и перезапускает Xray. |
| `xvei help`, `xvei -h`, `xvei --help` | Показывает команды. Параметры подключения выводит `xvei add-inbound --help`. |

Если остались неприменённые изменения, проверьте их командой `xvei show-config /usr/local/etc/xray/.xvei-config.new.json` перед запуском `xvei apply`. Вывод может содержать пароли.

### `set-meta` { #set-meta }

`xvei set-meta [--domain D] [--email E] [--server-ip IP] [--cert-mode MODE] [--cert-fullchain FILE] [--cert-privkey FILE]`

Меняет общие данные и применяет изменения. Можно передать несколько флагов.
Если флаг опущен, соответствующее поле не меняется.

| Аргумент | Что задаёт |
|---|---|
| `--domain D` | Домен для подключений с TLS и сертификата. Пустое значение `--domain ''` очищает поле, если текущая настройка допускает работу без домена. |
| `--email E` | Контакт для выпуска сертификата Let's Encrypt. |
| `--server-ip IP` | IP для клиентских ссылок. XVEI определяет адрес автоматически, если поле пустое. |
| `--cert-mode MODE` | Записанный режим сертификата. XVEI использует `none`, `letsencrypt` и `selfsigned`. |
| `--cert-fullchain FILE` | Путь к PEM-файлу цепочки сертификатов. |
| `--cert-privkey FILE` | Путь к PEM-файлу закрытого ключа. |

Поля сертификата служат для состояния XVEI. При применении управляемых TLS-служб
XVEI может обновить их по результату выпуска или проверки сертификата.

```bash
xvei set-meta --domain proxy.example.com --email admin@example.com
```

## Подключения и клиентские профили { #connections }

### `add-inbound` { #add-inbound }

`xvei add-inbound <тип> [аргументы]`

Создаёт подключение и применяет настройки. Если нужное значение пропущено,
XVEI может запросить его в терминале. **Тег** — имя подключения, которое
используется в командах просмотра, переключения режима и удаления.

`xvei init` готовит зависимости без интерактивного мастера или принимает
существующий Xray под управление. Для TLS передайте `--domain` и `--email`
сразу в `add-inbound`. Необходимый VLESS TLS для fallback создаётся автоматически.
В меню **Connections & clients** выберите **Xray** или **Proxy and DNS**.

| Тип | Тег | Порт при стандартной настройке |
|---|---|---|
| `vless-tls` | `vless_tls` | `443/tcp` |
| `vless-ws` | `vless_ws` | Общий `443/tcp` через `vless-tls` |
| `vless-tcp-reality` | `vless_vision` | Vision, `443/tcp` или `8443/tcp` |
| `vless-xhttp-reality` | `vless_reality` | Предлагает `443/tcp`, если занят — `8443/tcp` |
| `vless-xhttp-tls` | `vless_xhttp` | `443/tcp` отдельно или через `vless-tls` |
| `trojan-tcp` | `trojan` | Общий `443/tcp` через `vless-tls` |
| `trojan-ws` | `trojan_ws` | Общий `443/tcp` через `vless-tls` |
| `vmess-ws` | `vmess_ws` | Общий `443/tcp` через `vless-tls` |
| `shadowsocks` | `ss` | `5465/tcp` и `5465/udp` |
| `hysteria2` | `hy2` | `443/udp` |
| `naive` | `naive` | `443/tcp` или свободный порт от `8443/tcp` |
| `turnable` | `turnable` | `56000/udp` |
| `vk-turn-vless`, `vk-turn-wireguard` | совпадает с типом | свободный UDP-порт начиная с 56000. [Примеры](vk-turn-proxy.md) |
| `vless-xdns` | `xdns` | `53/udp` |
| [`vaydns`](inbounds.md#vaydns) | `vaydns` | `53/udp` |
| [`socks-local`](inbounds.md#authenticated-proxies) | `socks_local` | TCP от `1080`, только loopback |
| [`https-proxy`](inbounds.md#authenticated-proxies) | `https_proxy` | TCP от `8443` |
| [`masque`](inbounds.md#authenticated-proxies) | `masque` | TCP от `8443` |

| Аргумент | Для каких типов | Эффект и значение по умолчанию |
|---|---|---|
| `--tag T` | Все | Задаёт уникальный тег. Без флага берётся тег из таблицы выше. |
| `--domain D`, `--email E` | TLS-подключения и NaïveProxy | Первоначальный домен и e-mail сертификата в одной операции. Для явной смены существующего домена используйте `set-meta`. |
| `--port N` | REALITY, Shadowsocks, Hysteria 2, NaïveProxy, Turnable, vk-turn-proxy, XDNS | Выбирает внешний порт. Для XDNS допустим только `53`. Для NaïveProxy нельзя использовать `80`, `8080` и `8081`. |
| `--port N` | `socks-local`, `https-proxy`, `masque` | Задаёт TCP-порт. Без флага XVEI подберёт свободный. |
| `--dest HOST[:PORT]` | `vless-tcp-reality`, `vless-xhttp-reality` | HTTPS-узел и имя для REALITY. По умолчанию предлагается `www.microsoft.com:443`. |
| `--dest URL` | `turnable` | Ссылка на публичный звонок или его идентификатор. Если опущена, XVEI запросит её. |
| `--dest URL` | `vk-turn-vless`, `vk-turn-wireguard` | Ссылка на звонок. |
| `--method CIPHER` | `shadowsocks` | Шифр. Без флага появится список с первым вариантом `2022-blake3-aes-128-gcm`. |
| `--mode xray\|native` | Hysteria 2, NaïveProxy, Turnable | `xray` использует маршрутизацию основного Xray и является значением по умолчанию в CLI. `native` подключается напрямую с VPS. |
| `--up-mbps N`, `--down-mbps N` | `hysteria2` | Скорость отправки и приёма в Мбит/с в конфиге сервера. По умолчанию `0` для каждого направления. Если оба значения нулевые, секция скорости не создаётся. |
| `--tunnel-domain`, `--nameserver`, `--public-ip`, `--listen` | `vless-xdns`, `vaydns` | [XDNS](#xdns-options) и [DNSTT/VayDNS](inbounds.md#vaydns). |
| `--resolver` | `vless-xdns` | IPv4 резолвера. Можно повторить. |
| `--dns-mode dnstt\|vaydns`, `--ssh-port N` | `vaydns` | Режим и локальный порт SSH. По умолчанию `dnstt` и `22`. |

Шифры в меню Shadowsocks: `2022-blake3-aes-128-gcm`, `2022-blake3-aes-256-gcm`,
`2022-blake3-chacha20-poly1305`, `aes-128-gcm`, `aes-256-gcm`,
`chacha20-ietf-poly1305`. Выберите шифр, который поддерживает клиент.

```bash
xvei add-inbound vless-xhttp-reality --port 8443 --dest www.microsoft.com --tag work
xvei add-inbound shadowsocks --port 5465 --method aes-256-gcm
xvei add-inbound hysteria2 --port 443 --mode native --up-mbps 50 --down-mbps 100
```

Домены, сертификаты и действия на клиенте описаны в
[инструкциях для каждого типа](inbounds.md).

#### Аргументы XDNS { #xdns-options }

| Аргумент | Значение и поведение |
|---|---|
| `--tunnel-domain NAME` | Делегированный поддомен, например `t.example.com`. Если не задать, XVEI спросит. |
| `--nameserver NAME` | Имя в записи NS. Для `t.example.com` по умолчанию `xdns-ns.example.com`. Имя должно находиться вне делегированного поддомена. |
| `--public-ip IPv4` | Публичный IPv4 для A-записи имени из `--nameserver`. Без флага XVEI запросит адрес и предложит сохранённый IP, если он известен. |
| `--listen IPv4` | Локальный IPv4 для `53/udp`. По умолчанию совпадает с публичным IP. Для VPS за NAT укажите внутренний адрес и настройте перенаправление порта. |
| `--resolver IPv4` | Резолвер в клиентском профиле. Укажите флаг несколько раз для своего списка. Без флага используются `77.88.8.8` и `77.88.8.1`. |

```bash
read -r -p 'Публичный IPv4 VPS: ' VPS_IPV4
xvei add-inbound vless-xdns --tunnel-domain t.example.com --public-ip "$VPS_IPV4" \
  --nameserver ns.example.com --listen 192.168.10.3 --resolver 1.1.1.1 --resolver 8.8.8.8
```

В примере VPS находится за NAT. Для VPS с публичным адресом на интерфейсе
обычно достаточно опустить `--listen`. [Пример записей DNS и настройки клиента](inbounds.md#xdns)

### `inbound-mode` { #inbound-mode }

`xvei inbound-mode <тег> <xray|native>` меняет режим существующего Hysteria 2,
NaïveProxy или Turnable. `xray` использует основной Xray, `native` — прямой выход
с VPS. Если правила Xray ссылаются на тег, их потребуется убрать перед
переключением в `native`.

```bash
xvei inbound-mode hy2 xray
```

### `remove-inbound` { #remove-inbound }

`xvei remove-inbound <тег>` удаляет выбранное подключение. Если другие
подключения используют его порт через fallbacks или на него ссылаются правила
маршрутизации, сначала уберите эти зависимости.

```bash
xvei remove-inbound ss
```

### `links` { #links }

`xvei client link <тег> <имя>` выводит только ссылку указанного пользователя VLESS, VMess или Trojan.

`xvei links [тег]` выводит все профили или профили одного подключения.
Для Turnable дополнительно выводятся команда запуска и параметры для выбранного режима.

```bash
xvei links
xvei links vless_reality
```

### `qr` { #qr }

`xvei qr <тег> [клиент]` выводит QR-код и ссылку. `клиент` — имя или номер
от 1. Если у подключения несколько профилей, XVEI предложит выбрать один.
Если `qrencode` недоступен, команда выводит ссылку.

```bash
xvei qr vless_tls 2
```

### `client-config` { #client-config }

`xvei client-config <тег>` печатает JSON для Xray CLI или для NaïveProxy.
Если профилей несколько, берётся первый подходящий. Для Hysteria 2 и
Turnable используйте `xvei links <тег>`. JSON содержит данные доступа.

```bash
umask 077
xvei client-config vless_reality > client.json
```

### DNSTT / VayDNS

`sudo xvei vaydns profile` показывает параметры и ссылку `dnst://` для Throne. После импорта укажите DNS-резолвер и учётные данные службы за туннелем.

Чтобы передавать соединения DNSTT во вход Xray, добавьте локальный SOCKS5 inbound Xray с логином и паролем, затем выберите **Connections & clients → Proxy and DNS → Change DNSTT / VayDNS backend → Xray SOCKS5** и укажите его локальный порт (по умолчанию `10808`). В клиенте DNSTT укажите те же логин и пароль. CLI эквивалент: `sudo xvei vaydns route socks 10808`. Для возврата к SSH выберите backend SSH или выполните `sudo xvei vaydns route ssh 22`.

### `tunnel` { #tunnel }

Запускает AnyTLS, TrustTunnel (HTTP/2), ShadowTLS v3 или TUIC отдельной службой. Требуется Linux amd64 или arm64 с systemd 247 или новее. Используйте DNS-имя с A-записью на сервер. По умолчанию XVEI берёт домен из своих настроек.

Для AnyTLS, TrustTunnel и TUIC нужен действующий сертификат и ключ в `/etc/letsencrypt/live/<домен>/`. Для ShadowTLS нужен собственный HTTPS-сервер с TLS 1.3 на TCP 443. Если его DNS-имя отличается от домена туннеля, передайте его через `--handshake`.

```bash
sudo xvei tunnel enable anytls --host vpn.example.com
sudo xvei tunnel enable trusttunnel --host vpn.example.com
sudo xvei tunnel enable shadowtls --host vpn.example.com --handshake web.example.com
sudo xvei tunnel enable tuic --host vpn.example.com
sudo xvei firewall open
sudo xvei tunnel list
```

Порты по умолчанию: AnyTLS — 18443/TCP, TrustTunnel — 28443/TCP, ShadowTLS — 38443/TCP, TUIC — 4433/UDP. Выбрать другой можно через `--port`. Если домен XVEI ещё не настроен, укажите `--host` при каждом первом запуске.

При первом запуске создаётся клиент `default`. Экспорт TrustTunnel выдаёт ссылку для импорта в клиент. Для остальных протоколов сохраните вывод как JSON и запустите `sing-box run -c client.json`. Клиентский прокси будет доступен на `127.0.0.1:1080`.

```bash
sudo xvei tunnel config trusttunnel default
sudo xvei tunnel add-client anytls phone
umask 077
sudo xvei tunnel config anytls phone > client.json
sudo xvei tunnel revoke-client anytls phone
sudo xvei tunnel disable anytls
```

Для маршрута через локальный SOCKS5 без аутентификации добавьте к команде `enable` параметр `--socks-port 10808`. Значение `0` возвращает прямой маршрут. `sudo xvei tunnel config trusttunnel default --parameters` выводит TOML.

Остановка сохраняет профили. Повторный запуск через `enable` использует сохранённые настройки.

## Маршрутизация { #routing }

### `add-outbound` { #add-outbound }

`xvei add-outbound <warp|tor|ССЫЛКА> [...] [--tag T]`

Добавляет выход через встроенный вариант `warp` или `tor` либо через сервер
из ссылки. Можно передать сразу несколько значений. `--tag T` задаёт имя
**одному** подключению по ссылке. Встроенные варианты получают теги
`warp_proxy` и `tor_proxy`, а для ссылок без тега XVEI выбирает свободное
имя наподобие `vless1` или `socks1`. Для собственного тега используйте
от 1 до 32 латинских букв, цифр, символов `_` или `-`.

Поддерживаются ссылки `vless://`, `vmess://`, `trojan://`, `ss://`,
`socks://`, `socks5://`, `socks5h://`, `http://` и `https://`.
Для VLESS, VMess и Trojan доступны TCP, WebSocket, gRPC, XHTTP и HTTPUpgrade.
VLESS также поддерживает XDNS с VLESS Encryption. Ссылки `hysteria2://`,
старые шифры и плагины Shadowsocks, VMess с `alterId > 0` и
`allowInsecure=1` в TLS-ссылках не импортируются.

```bash
xvei add-outbound warp tor
xvei add-outbound 'socks5://user:password@proxy.example.com:1080' --tag office
```

### `remove-outbound` { #remove-outbound }

`xvei remove-outbound <warp|tor|тег>` удаляет выход. Сначала уберите
правила и шаблоны, которые используют этот выход.

```bash
xvei remove-outbound office
```

### `rule` { #rule }

| Синтаксис | Что делает |
|---|---|
| `xvei rule add <выход> <условие> [...]` | Добавляет правила для указанных доменов, IP или сетей. `warp` и `tor` можно указать до добавления выхода, XVEI настроит его при необходимости. |
| `xvei rule remove <выход> <условие> [...]` | Убирает указанные условия из простых правил этого выхода. |
| `xvei rule list [выход]` | Выводит все правила с номерами, либо условия простых правил указанного выхода. |
| `xvei rule delete <N>` | Удаляет правило целиком по номеру из `xvei rule list`. Номера начинаются с 1 и меняются после удаления. |

**Выход** — `direct` (напрямую), `block` (отбросить трафик), `warp`,
`tor` или тег существующего outbound. **Условие** — `domain:example.com`,
`full:example.com`, `keyword:example`, `regexp:...`, `geosite:youtube`,
`geoip:de`, IP или сеть в CIDR. Имя без префикса, например `example.com`,
трактуется как `domain:example.com`.

```bash
xvei rule add office domain:example.com geoip:de
xvei rule list office
xvei rule remove office geoip:de
xvei rule list
```

### `template` { #template }

`xvei template <russia|iran|china|popular|none> [--exit ВЫХОД] [--tunnel ВЫХОД | --direct | --keep]`

| Шаблон | Настройка |
|---|---|
| `russia`, `iran`, `china` | Для сайтов выбранной страны обязателен `--exit`. Значения: `block`, `warp`, `tor` или тег другого прокси. |
| `popular` | Популярные сайты идут напрямую. Для остального обязателен `--tunnel` с прокси. |
| `none` | Убирает шаблонные правила. Пользовательские правила сохраняются. |

Для `russia`, `iran`, `china` и `none` выбирайте выход для трафика, который
не попал в правила выше: `--tunnel` отправляет его в прокси, `--direct`
напрямую, `--keep` оставляет прежний выход (по умолчанию). В качестве прокси
укажите `warp`, `tor` или тег другого прокси. Используйте один из этих флагов.

```bash
xvei template russia --exit warp --direct
xvei template popular --tunnel office
xvei template none --keep
```

## Сайт { #website }

### `site` { #site }

`xvei site [list|auth|blank|404|ПРЕСЕТ|proxy [URL|ПРЕСЕТ]]`

| Аргумент | Что делает |
|---|---|
| `list` или без аргументов | Показывает текущий вариант и список доступных. |
| `auth` | Окно входа (по умолчанию при новой установке). |
| `blank`, `404` | Страница «It works» или ответ 404. |
| `nebula`, `critters`, `game2048`, `snake`, `notes` | Готовый локальный сайт. |
| `proxy URL` | Показывает сайт по указанному HTTP(S)-адресу через nginx. |
| `proxy ПРЕСЕТ` | Использует готовый адрес: `example`, `rfc`, `cern`, `gnu`, `iana`. Если аргумент после `proxy` опущен, XVEI спросит адрес. |

```bash
xvei site game2048
xvei site proxy example
```

## Диагностика, обслуживание и обновления { #maintenance }

### `status` и `show-config` { #status }

`xvei status` показывает подключения, службы и текущий шаблон. Если systemd или установленный Docker недоступен, команда выводит неполный отчёт и возвращает ошибку.
`xvei show-config [файл]` выводит JSON/JSON5 с комментариями. По умолчанию
читает `/usr/local/etc/xray/config.json`. Вывод может содержать ключи и пароли.

```bash
xvei status
xvei show-config /usr/local/etc/xray/config.json
```

### `firewall` { #firewall }

| Команда | Что делает |
|---|---|
| `xvei firewall [status]` | Показывает состояние локального файрвола и нужные XVEI порты. Действие по умолчанию. |
| `xvei firewall open` | Добавляет разрешения для портов XVEI в активный ufw или firewalld. |
| `xvei firewall setup` | Предлагает конфигурацию входящих соединений для SSH, XVEI и портов, которые вы укажете. Перед применением показывает план. |

В `setup` вводите дополнительные порты через пробел. `2222/tcp` и
`27015/udp` задают конкретный протокол, а `8080` — оба. Проверьте
фактический порт SSH перед подтверждением. Правила в панели хостинга
настраиваются отдельно.

### `xdns` { #xdns }

`xvei xdns [status|update]`. По умолчанию `status` проверяет контейнер,
локальный ответ и DNS-делегирование. `update` обновляет контейнер, если
доступен совместимый стабильный релиз Xray.

```bash
xvei xdns status
xvei xdns update
```

### Исходящий маршрут VPN

AmneziaWG и WireGuard over WSS по умолчанию выходят в интернет напрямую.
Маршрут можно сменить в меню **VPN → VPN egress** или командой. Адрес
сервера и клиентские профили сохраняются. При замене контейнера соединения
кратковременно прерываются.

```bash
xvei vpn route amneziawg xray --socks-port 10808
xvei vpn route wireguard-wss warp
xvei vpn route amneziawg tor
xvei vpn route amneziawg direct
```

Прокси должен принимать SOCKS5 без аутентификации на локальном интерфейсе
сервера. Порты по умолчанию — 10808 для Xray, 1080 для WARP и 9050 для Tor.
DNS-запросы адресов передаются по HTTPS через выбранный прокси. Для остального
UDP SOCKS5-сервер должен поддерживать UDP. В режиме Tor такой трафик блокируется.
Если прокси недоступен, исходящий трафик VPN останавливается.

### `monitor` { #monitor }

`xvei monitor [run|init]`. Без аргументов выполняет `run`: проверяет
настроенные службы, порты и доступность ресурсов, при необходимости
отправляет уведомления. Код `1` означает сбой проверки.
`init` создаёт `/etc/xvei/monitor.json`, если файла ещё нет.

```bash
xvei monitor init
xvei monitor run
```

Для регулярных запусков добавьте `/usr/local/bin/xvei monitor` в crontab root.
Параметры уведомлений и автоматического восстановления описаны в
[настройках мониторинга](maintenance.md#мониторинг).

### `backup` { #backup }

| Команда | Что делает |
|---|---|
| `xvei backup [list [страница]]` | Список копий по 10 на странице. По умолчанию первая страница. |
| `xvei backup create [заметка]` | Создаёт копию текущего конфига и состояния с необязательной меткой. Если такая копия уже последняя в списке, повторная не создаётся. |
| `xvei backup show <копия>` | Показывает конфиг Xray в выбранной копии. |
| `xvei backup diff <копия>` | Показывает разницу между текущим конфигом Xray и копией. |
| `xvei backup restore <копия> [--yes]` | Восстанавливает конфиг и состояние, сохраняя текущие перед откатом. `--yes` пропускает вопрос. |
| `xvei backup delete <копия>` | Удаляет выбранную копию. |
| `xvei backup keep [N]` | Показывает или меняет число хранимых копий. По умолчанию 20. `0` отключает автоматическое создание копий. |

`<копия>` — номер из списка (`1` — новейшая) или её точный ID.

```bash
xvei backup create "before changing routes"
xvei backup list 1
xvei backup diff 1
xvei backup restore 1
```

### `check-updates` и `self-update` { #updates }

`xvei update-proxy warp` обновляет контейнер WARP, установленный XVEI, с
сохранением данных. `xvei update-proxy tor` обновляет установленный пакет Tor
из репозиториев дистрибутива.

`xvei check-updates` показывает доступные обновления. Enter пропускает установку. Если их несколько, ответьте
`all`, `none` или перечислите компоненты из списка через пробел или запятую.
Без терминала команда выводит доступные обновления. `xvei self-update`
отдельно обновляет XVEI, установленный через загрузчик. Для Git-клона
используйте `git pull`.

### `geo` и `update-geo` { #geo }

| Команда | Что делает |
|---|---|
| `xvei geo [status]` | Показывает выбранный источник. |
| `xvei geo set <источник>` | Выбирает `default`, `v2fly`, `runetfreedom`, `loyalsoldier` или `iran`. Для стороннего источника загружает файлы и проверяет, подходит ли текущий конфиг. `default` возвращает штатный поиск файлов Xray. |
| `xvei update-geo` | Обновляет файлы выбранного источника. Для `default` устанавливает XTLS GeoIP Full и GeoSite Expanded. |

```bash
xvei geo set v2fly
xvei geo status
xvei update-geo
```

### `remove` { #remove }

`xvei remove [--all [--packages]] [--yes]`. Синоним команды — `xvei uninstall`.

| Аргумент | Что делает |
|---|---|
| Без флагов | Удаляет XVEI и его резервные копии. Настроенные службы продолжают работать. |
| `--all` | Требует доступного файла состояния XVEI. Удаляет также службы и конфигурацию, которыми управлял XVEI. Если Xray был принят как существующая установка, сам Xray сохраняется. |
| `--packages` | Вместе с `--all` удаляет пакеты XVEI, доступные для удаления, без отдельного вопроса о пакетах. |
| `--yes`, `-y` | Пропускает подтверждение. Для запуска без терминала этот флаг обязателен. |

```bash
xvei remove
xvei remove --all
xvei uninstall --all --packages --yes
```

Это три альтернативных сценария удаления. Выполните один из них.
