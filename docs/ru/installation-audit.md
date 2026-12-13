# Проверка установочных сценариев

Сверено 13 декабря 2026 года. Это запись проверки реализации, а не
дополнительные шаги для установки. Штатный сценарий: выбрать протокол,
заполнить его параметры и подтвердить установку в меню или панели.

| Модуль | Источник и установочный сценарий XVEI | Что проверено / ограничение |
|---|---|---|
| Xray: VLESS, Trojan, VMess, Shadowsocks | [XTLS/Xray-install](https://github.com/XTLS/Xray-install): официальный установщик → конфигурация → `xray -test` → systemd | Общий TLS-вход для WebSocket и Trojan создаётся автоматически. REALITY генерирует ключи; чужие теги и маршруты сохраняются. |
| Hysteria 2 | [Официальный установщик](https://hysteria.network/docs/getting-started/Server-Installation-Script/): `get.hy2.sh` → YAML → сертификат → `hysteria-server` | Это отдельный процесс. Режим `xray` подключается к локальному SOCKS5, `native` выходит напрямую. |
| NaïveProxy | [Инструкция сервера](https://github.com/klzgrad/naiveproxy#server-setup): Caddy из `klzgrad/forwardproxy` → проверка SHA-256 → Caddyfile → доверенный сертификат → systemd | Настоящий Caddy `v2.11.7-naive2` проверил конфиги обоих режимов. Домен и e-mail вводятся в форме установки. Готовый серверный архив upstream доступен для Linux amd64. |
| Сайт / сертификаты | [nginx listen](https://nginx.org/en/docs/http/ngx_http_core_module.html#listen), Certbot standalone → nginx на loopback → Xray/Caddy | Настоящий nginx проверил сосуществование с прежними `default_server` на 8080/8081. Неудачная проверка или перезапуск откатывают vhost. Старые виртуальные хосты сохраняются. |
| Turnable | [Настройка сервера](https://github.com/TheAirBlow/Turnable/blob/main/docs/server/SETUP.md): релиз с SHA-256 → JSON с провайдером и маршрутами → systemd → клиентская ссылка | Нужен ID публичного звонка. Это отдельный туннель; native использует отдельный локальный backend, xray — основной Xray. Проверена генерация, живой VK-звонок не запускался. |
| XDNS | [Xray FinalMask](https://xtls.github.io/en/config/transports/finalmask.html): отдельный Xray-контейнер → проверка версии и конфига → UDP 53 → DNS-проверка | Нужны A/NS-записи у DNS-провайдера; без доступа к его API XVEI не может создать делегацию. Клиенту нужен совместимый Xray. |
| AmneziaWG | [AmneziaWG-Go](https://docs.amnezia.org/documentation/instructions/install-amneziawg-go/): Docker → сборка закреплённых awg-go/tools → конфиг и NAT → контейнер → профиль клиента | Docker подготавливается автоматически; первый клиент создаётся сразу. Модель конфигурации и смена маршрута покрыты тестами; внешний VPN-клиент не подключался. |
| WireGuard over WSS | [wstunnel](https://github.com/erebe/wstunnel): Docker → WireGuard + wstunnel → сертификат → контейнер → профиль и команда клиента | При выдаче сертификата nginx на TCP 80 временно останавливается и восстанавливается также при ошибке. wstunnel поддерживает перечитывание сертификата. На клиенте нужен wstunnel — обычное приложение WireGuard само не создаёт WSS-транспорт. |
| WARP | [warp-docker](https://github.com/cmj2002/warp-docker): Docker → `caomingjun/warp` → SOCKS5 на `127.0.0.1:1080` → outbound Xray | NET_ADMIN, volume и sysctl соответствуют сценарию образа. Проверка выхода выполняется монитором; живой WARP в этой проверке не разворачивался. |
| Tor | [Установка Tor](https://support.torproject.org/little-t-tor/getting-started/installing/): пакет `tor` → systemd → SOCKS5 на `127.0.0.1:9050` → outbound Xray | XVEI использует репозитории ОС. Upstream рекомендует собственный репозиторий Tor и предостерегает от Ubuntu universe; автоматическая настройка репозитория Tor пока не реализована. |

Панель передаёт `--domain` и `--email` одной командой `add-inbound`.
Флажок открытия портов передаёт `XVEI_OPEN_FIREWALL=1`: добавляются только
разрешающие правила активного файрвола с учётом исключений, изменение SSH
требует отдельного подтверждения. Файрвол хостинга и DNS-зона остаются
внешними системами.

Проверки: Python unit tests, shell-тесты отката nginx и выдачи VPN-сертификата,
валидация настоящими nginx/Caddy, тесты панели и проверка интерфейса в Electron
на имитированном SSH-профиле. Выдача Let's Encrypt на реальном домене и передача
трафика настоящими VPN-клиентами в эту проверку не входят.
