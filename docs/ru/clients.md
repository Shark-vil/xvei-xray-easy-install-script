# Клиенты

Клиент ставится на телефон или компьютер. Выбирайте приложение по типу
подключения, указанному в [настройках сервера](inbounds.md).

| Подключение | Что установить | Что импортировать |
|---|---|---|
| VLESS, Trojan, VMess или Shadowsocks | [v2rayNG для Android](https://github.com/2dust/v2rayNG/releases/latest) или [Throne](https://throneproj.github.io/get_started/). Проверьте поддержку транспорта (XHTTP, WebSocket, Vision) и шифра | Ссылку или QR-код |
| Hysteria 2 | Приложение с поддержкой Hysteria 2 или [клиент Hysteria 2](https://v2.hysteria.network/docs/getting-started/Client/) | `hysteria2://` или настройки для CLI |
| NaïveProxy | Совместимое приложение или [клиент NaïveProxy](https://github.com/klzgrad/naiveproxy/releases/latest) | `naive+https://` или [JSON](inbounds.md#naiveproxy) |
| Turnable | [Клиент Turnable](https://github.com/TheAirBlow/Turnable/releases/latest) и приложение с SOCKS5 либо VLESS по выбранному режиму | [Команду запуска и настройки для вашего режима](turnable.md) |
| XDNS | [Throne](https://throneproj.github.io/ru/advanced/dns_tunnels/#xdns) или совместимый Xray CLI | `vless://` с XDNS или [JSON](inbounds.md#xdns) |
| AmneziaWG 3.1 | AmneziaVPN или другой клиент с поддержкой 3.1 | [Ссылку `vpn://`, QR-код или `.conf`](vpn.md#amneziawg-31) |
| WireGuard через WSS | WireGuard и `wstunnel` | [Файл `.conf` и команду запуска `wstunnel`](vpn.md#wireguard-wss) |

Устанавливайте клиенты с официальных страниц. Ссылки, QR-коды и JSON
содержат данные доступа к серверу.

## Как импортировать профиль

Для отдельных пользователей VLESS, VMess и Trojan доступны команды:

```bash
xvei client list vless_tls
xvei client add vless_tls phone@example.org
xvei links vless_tls
xvei client remove vless_tls phone@example.org
```

Добавление генерирует отдельный UUID или пароль и применяет конфигурацию.
Удаление отзывает доступ только выбранного пользователя. Если на него ссылается
правило маршрутизации, сначала удалите это правило. Эти команды не изменяют
единственные учётные данные внешних Hysteria 2, NaïveProxy и Turnable;
для VPN используйте `xvei vpn add-client` и `xvei vpn revoke-client`.

1. На VPS получите ссылку через `xvei links <тег>` или код через
   `xvei qr <тег>`. Если у подключения несколько пользователей, передайте
   в `xvei qr` имя или номер пользователя вторым аргументом.
2. На клиенте выберите импорт из буфера обмена или сканирование QR-кода.
   Если приложению требуется файл, на VPS вызовите
   `xvei client-config <тег>`. Для Hysteria 2 и Turnable используйте
   специальные инструкции из таблицы.
3. Выберите профиль и запустите соединение. Если приложение поднимает
   локальный прокси, укажите его адрес в браузере или другом приложении.

В меню XVEI ссылки и QR-коды находятся в **Links / QR codes**.

## Прямой доступ к местным сайтам

Часть сайтов можно открывать напрямую с устройства, например банки
и госуслуги. Для обычных профилей Xray команда `xvei client-config` включает
клиентские правила по выбранному шаблону. Если импортируете только ссылку,
добавьте нужные правила в приложении. Пример для России:

- IP: `geoip:private`, `geoip:ru`
- Домены: `geosite:private`, `geosite:category-ru`, `geosite:category-gov-ru`

Наличие списков зависит от геоданных клиента. В экспортированном профиле
XDNS весь трафик локальных прокси идёт через XDNS.
