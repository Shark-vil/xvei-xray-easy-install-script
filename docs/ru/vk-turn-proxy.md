# vk-turn-proxy

Оба режима используют маршрутизацию Xray. Для VLESS нужен домен с доверенным TLS-сертификатом. XVEI подберёт свободный UDP-порт для каждого режима, если опустить `--port`.

```bash
xvei add-inbound vk-turn-vless --domain vpn.example.org --dest 'https://vk.com/call/join/example'
xvei add-inbound vk-turn-wireguard --dest 'https://vk.com/call/join/example'
xvei vk-turn-proxy profile vless     # Или wireguard
```

На устройстве скачайте [клиент vk-turn-proxy](https://github.com/cacggghp/vk-turn-proxy/releases) и сохраните его как `client` (`client.exe` в Windows). Выполните команду из блока `command.txt`, затем запустите `xray run -c config.json`. SOCKS5 доступен на `127.0.0.1:10808` для VLESS и `127.0.0.1:10809` для WireGuard. При импорте `wireguard.conf` в приложение WireGuard исключите клиент vk-turn-proxy из маршрутизации туннеля.

```bash
xvei vk-turn-proxy call vless 'https://vk.com/call/join/another-example' # Выдаёт обновлённый профиль
xvei vk-turn-proxy status vless
xvei vk-turn-proxy update
```

Смена ссылки обновляет профиль. Старая ссылка действует до завершения соответствующего звонка.

В сообществе включите Long Poll и событие `message_new`. Выполните `xvei vk-turn-vk init`, заполните созданный JSON и запустите бота командой `xvei vk-turn-vk enable`.

```jsonc
{
  "group_id": 123456,          // ID сообщества VK
  "user_id": 654321,           // ID владельца, который отправляет команды
  "token": "<ключ сообщества с доступом к сообщениям>",
  "zip_password": "<пароль архива>"
}
```

Пример сообщения боту: `wireguard profile`. После имени режима можно также отправить `start`, `stop` или новую ссылку на звонок. Профиль приходит в архиве с паролем.
