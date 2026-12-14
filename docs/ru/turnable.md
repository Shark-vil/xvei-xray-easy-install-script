# Turnable

Экспериментальный режим. Нужны ссылка на публичный звонок и доступный `56000/udp`. Публичный IP VPS виден участникам сетевого обмена.

```bash
xvei add-inbound turnable --mode native --dest 'https://vk.com/call/join/CALL_ID'
xvei links turnable
```

Запустите выведенную команду в [клиенте Turnable](https://github.com/TheAirBlow/Turnable/releases/latest). Для `mpath` нужна версия 0.7.0+. В режиме `native` используйте SOCKS5 `127.0.0.1:1080` (TCP). В режиме `xray` импортируйте выведенную ссылку VLESS. Логи: `journalctl -u turnable -n 50`.

## Бот

Для Bot Long Poll нужны API 5.199, событие `message_new` и ключ сообщества с доступом к сообщениям и документам.

```bash
xvei turnable-vk init
sudoedit /etc/turnable/vk-bot.json
xvei turnable-vk enable
xvei turnable-vk status
```

Заполните `group_id`, `user_id`, `token` и `zip_password`. Аккаунт `user_id` может отправить боту `start`, `stop` или ссылку на звонок. Новая ссылка возвращает `config.zip`. После распаковки архива с ZIP AES запустите `turnable client -l 127.0.0.1:1080 config.json`.
