# Turnable

Экспериментальный режим. Нужны ссылка на публичный звонок и доступный `56000/udp`. Публичный IP VPS виден участникам сетевого обмена.

```bash
xvei add-inbound turnable --mode native --dest 'https://vk.com/call/join/CALL_ID'
xvei links turnable
```

Запустите выведенную команду в [клиенте Turnable](https://github.com/TheAirBlow/Turnable/releases/latest). Для `mpath` нужна версия 0.7.0+. В режиме `native` используйте SOCKS5 `127.0.0.1:1080` (TCP). В режиме `xray` импортируйте выведенную ссылку VLESS. Логи: `journalctl -u turnable -n 50`.

## VK-Бот (Опционально)

Бот управляет сервисом Turnable на сервере: `start` запускает его и включает автозапуск, `stop` останавливает и отключает автозапуск. Новая ссылка на звонок обновляет конфигурацию сервера и возвращает `config.zip` с конфигурацией клиента.

Для Bot Long Poll нужны API 5.199, событие `message_new` и ключ сообщества с доступом к сообщениям и документам.

```bash
xvei turnable-vk init
sudoedit /etc/turnable/vk-bot.json
xvei turnable-vk enable
xvei turnable-vk status
```

Пример `/etc/turnable/vk-bot.json` (комментарии удалите: JSON их не поддерживает):

```jsonc
{
  "group_id": 123456, // числовой ID сообщества VK
  "user_id": 123456, // числовой ID вашего аккаунта VK
  "token": "ключ_сообщества", // ключ с доступом к сообщениям и документам
  "zip_password": "ваш_пароль" // задайте пароль для config.zip
}
```

Команды и ссылку отправляйте боту с аккаунта `user_id` в личных сообщениях. После распаковки архива с поддержкой ZIP AES запустите `turnable client -l 127.0.0.1:1080 config.json`.
