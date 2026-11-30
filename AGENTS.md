# Правила для ИИ-ассистентов (и людей), которые меняют этот проект

Сначала прочитай [README.md](README.md) (что это и как запускать) и [backend/README.md](backend/README.md) (заказы и админка).
Проект трогает **деньги покупателей и физическую выдачу товара**: ошибка = двойная выдача, выдача без оплаты или
потерянный возврат. Правила ниже защищают от этого.

## Стек

- `backend/api` — Python 3.12, FastAPI, SQLAlchemy 2 (sync), PostgreSQL в проде / SQLite в тестах, httpx, Pillow.
  Без Alembic: схема — `app/models.py`, недостающие колонки добавляет `app/migrate.py` при старте.
- `backend/api/app/admin/index.html` — админка: **один файл**, чистый JS/CSS, без сборки, фреймворков и CDN.
- `app/` — Android, Kotlin 2.2, Jetpack Compose (Material 3), minSdk 24 (шкаф на Android 7.1.2). Сторонние библиотеки:
  только `android-serialport` и `zxing-core`. Сеть — `HttpURLConnection`, без Retrofit/OkHttp.
- `backend/kaspi` — обёртка над kaspi-pos-automation (Node), код сервиса не наш, меняем только Dockerfile/entrypoint.

## Команды

```sh
# тесты сервера — запускать после любого изменения в backend/api
cd backend/api && python -m pytest -q

# сервер локально без Docker (SQLite, без Kaspi)
cd backend/api && ADMIN_TOKEN=dev DISABLE_RECONCILER=1 uvicorn app.main:app --reload

# приложение (Windows)
$env:JAVA_HOME = "C:\Program Files\Android\Android Studio\jbr"
.\gradlew.bat assembleDebug testDebugUnitTest
```

## Карта: что где менять

| Задача | Файлы |
|---|---|
| Жизненный цикл заказа, оплата, выдача, возврат, сверка с Kaspi | `backend/api/app/orders.py` |
| API для автомата | `backend/api/app/routes_machine.py` |
| API админки | `backend/api/app/routes_admin.py` |
| Статистика, прибыль, налоги, CSV | `backend/api/app/stats.py` |
| Обмен с 1С (очередь событий, push/pull) | `backend/api/app/onec.py`, `routes_onec.py`, формат — `app/admin/1c_integration.md` |
| Клиент Kaspi | `backend/api/app/kaspi.py` |
| Таблицы и новые колонки | `backend/api/app/models.py` + `backend/api/app/migrate.py` |
| Логика автомата (экраны, покупка, выдача, журнал) | `app/src/main/java/kz/icgroup/vending/VendingController.kt` |
| Экраны покупателя / сервисные экраны | `ui/CustomerScreens.kt`, `ui/ServiceScreens.kt` |
| Тексты экрана покупателя (ҚАЗ/РУС/ENG) | `ui/Strings.kt` |
| Цвета, день/ночь | `ui/theme/Color.kt`, `ui/theme/Theme.kt` |
| Протокол платы моторов | `hw/Frames.kt`, `hw/SpringBoard.kt`, эталон — `docs/vend_protocol.py` |
| Настройки на устройстве (адрес, токен, журнал выдачи) | `data/Config.kt` |
| Клиент сервера в приложении | `data/Api.kt` |

## Инварианты — не ломать

1. **Разрешение на выдачу одноразовое.** `dispense_start` переводит `paid → dispensing` один раз и привязывает к
   `token` автомата; повтор с тем же токеном — «да», с другим — «нет». Не добавлять путей, которые выдают товар без этого.
2. **Журнал выдачи на автомате пишется до команды мотору** (`Config.saveJournal`, именно `commit()`), фазы
   `requested → motor_sent → ok|motor_error|no_reply`. После перезапуска `motor_sent` = результат неизвестен → `unknown`
   → `needs_review`. Не «досылать» мотор повторно.
3. **Статус заказа меняется только через `orders._transition`** (условный UPDATE `WHERE status IN (...)`): так два
   параллельных запроса не проведут заказ дважды. Исключение — ручное `resolve` в админке.
4. **Автоматический возврат никогда не трогает выданный (`done`) заказ.** `REFUNDABLE` — для автоматики,
   `REFUNDABLE_BY_ADMIN` (+`done`) — только ручной возврат из админки, и он требует пароль администратора каждый раз.
5. **Ошибка мотора → автовозврат; плата не ответила → `needs_review` без возврата** (датчика выпадения нет, товар мог выпасть).
6. **Вебхуку Kaspi верим только про успешную оплату**, «истёк/отклонён» перепроверяем запросом статуса.
   Сверка (`reconcile_once`) работает, даже если вебхуки не приходят.
7. **Один кассир Kaspi на все автоматы.** Сессия в таблице `kaspi_session` (id=1). Код −101001 = сессию вытеснили.
8. **Время в базе — UTC без tzinfo** (`db.utcnow()`); дни и часы для людей — UTC+5 (`stats.KZ`), в 1С — ISO с `+05:00`.
9. **Схема без Alembic:** новая колонка = nullable + запись в `migrate.NEW_COLUMNS`. Не переименовывать и не удалять
   колонки — на сервере живая база.
10. **Снимки в заказе:** `cost` (себестоимость) и `sku` (код 1С) копируются из ячейки при создании заказа; статистика и 1С
    берут их из заказа, а не из ячейки.
11. **1С:** `event_id` продажи и возврата детерминирован (`sale-<order_id>`, `refund-<order_id>`) — повтор не создаёт
    дубль; очередь отправляется строго по порядку. Событие `refund` — только если товар был выдан.
12. **Карта ячеек и полки:** наклейка → (ряд, колонка) — `1→(1,1) 2→(2,1) 3→(3,1) 4→(3,2) 5→(4,1) 6→(4,2) 7→(5,1) 8→(5,2)`;
    полки на экране `[[1],[2],[3,4],[5,6],[7,8]]`. Один оборот = одна штука.
13. **Цена 0 = бесплатно** (без Kaspi, сразу `paid`); ошибка мотора на бесплатном заказе → `cancelled`, без возврата.
14. **PIN сервисного режима** приходит с сервера только как соль + SHA-256(соль+PIN); сам PIN по сети не передавать.

## Стиль

- Интерфейс и комментарии — на русском, коротко и по делу; тексты покупателя — во всех трёх языках `Strings.kt` сразу.
- Брендовые цвета IC Group: зелёный `#8DC73F`, синий `#7684A7`, красный `#E3242C` (номера ячеек — красные кружки).
  Шрифт — системный Roboto. Новые цвета брать из палитры `Ic.colors`, чтобы работала ночная тема.
- Каждое изменение сервера — с тестом в `backend/api/tests` (FakeKaspi в `conftest.py`, хелперы покупки в `test_flow.py`).
- Не коммитить `backend/.env`, `build_log.txt`, `.idea/`, папки `build`.
- Контейнер `kaspi` не публиковать наружу; в его логах токены сессии.
