# Pi Router

Локальная панель управления домашним роутером на Raspberry Pi 5 с Raspberry Pi OS. Панель открывается по HTTPS на `192.168.0.1`. За подключение к провайдеру и домашний Wi-Fi отвечает NetworkManager. Службы systemd поднимают панель, правила сети и сбор статистики после включения питания.

**Автор проекта**

<a href="https://github.com/Oirefive"><img src="opt/pi-router/author-avatar.jpg" width="40" height="40" align="middle" alt="Аватар Oirefive"></a> &nbsp;[**@Oirefive**](https://github.com/Oirefive) · [Обсуждение ошибок и предложений](https://github.com/Oirefive/pi-router/issues)

## Скриншоты панели

На скриншотах — показания Raspberry Pi 5 и история за час. На компьютере выбран график загрузки процессора, на телефоне — температуры.

![Обзор на компьютере. Показатели Raspberry Pi 5, график загрузки процессора и состояние PPPoE](docs/screenshots/dashboard-desktop.png)

<details>
<summary>Посмотреть обзор на телефоне</summary>

<img src="docs/screenshots/dashboard-mobile.png" width="320" alt="Обзор на телефоне с подписью автора в шапке, графиком температуры процессора и состоянием PPPoE">

</details>

## Возможности

- Настройка WAN, включая PPPoE, домашней Wi-Fi сети, DHCP и постоянных адресов устройств.
- Имена клиентов, ограничения скорости и доступа, графики нагрузки и температуры, журнал событий.
- Локальные DNS-записи, блокировка доменов и рекламы, группы доменов для Zapret.
- Мониторинг повторителя, опциональная ночная перезагрузка и локальное восстановление доступа к панели.

## Состав проекта

Пути в репозитории повторяют размещение компонентов на Pi.

| Путь | Назначение |
| --- | --- |
| `opt/pi-router/` | Веб-панель, сетевые операции, фоновые задачи, интерфейс и правила nftables |
| `etc/systemd/system/` | Службы, таймеры, сокет панели и дополнения к ним |
| `etc/NetworkManager/` | Конфигурация dnsmasq и обработчик смены сетевого профиля |
| `usr/local/sbin/pi-router-recover` | Восстановление пароля панели на самом Pi |
| `examples/zapret-settings.json` | Преднастроенные группы доменов в формате хранилища Zapret |

## Среда запуска

Снимок исходников действующей установки. При переносе на другую Raspberry Pi отдельно готовятся профили NetworkManager, учётные данные PPPoE, ключ Wi-Fi, TLS-сертификаты, начальный пароль панели, системные группы и каталоги состояния. Имена файлов с учётными данными перечислены в директивах `LoadCredential` службы `pi-router-status`. Примеры доменных групп можно использовать для первоначальной настройки. Действующие настройки хранятся в `/var/lib/pi-router-zapret/settings.json`.

Монитор повторителя получает два адреса из локального файла `/etc/default/pi-router-repeater`. Переменная `PI_REPEATER_STATION_MAC` задаёт MAC Wi-Fi интерфейса повторителя со стороны Pi, `PI_REPEATER_DHCP_MAC` — MAC его DHCP-клиента. У одной точки эти адреса могут различаться.

Сетевым модулям требуются системный Python 3 с PyGObject, NetworkManager, dnsmasq, nftables, iproute2 и iw. Список рекламы загружается из HaGeZi Light. Для интеграции Zapret используется Linux ARM64-сборка `nfqws2` версии 1.0.8. Модуль `zapret_runtime.py` ожидает в `/opt/pi-router/zapret2-v1.0.8/` исполняемый файл `nfqws2`, `config.default` и сценарии `lua/zapret-lib.lua`, `lua/zapret-antidpi.lua`, `lua/zapret-auto.lua`. [Релиз zapret2](https://github.com/bol-van/zapret2/releases/tag/v1.0.8)
