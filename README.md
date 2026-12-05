# Survey Tool — платформа опросов и голосований

Сквозной проект по дисциплине «Разработка серверных приложений», вариант 13.
Пользователь регистрируется, входит, создаёт опрос с вопросами и вариантами,
читает свой опрос и публикует его. Администратор управляет пользователями.
Текущая версия завершает программную часть ЛР 1–10.

## Стек и архитектура

Python 3.12, FastAPI, Pydantic, psycopg 3, PostgreSQL 16, Docker Compose,
golang-migrate, Argon2id и JWT HS256. Тесты: pytest, TestClient, httpx,
openapi-spec-validator. Контракт: OpenAPI 3.1.

Поток запроса: middleware → контроллер/DTO → сервис → репозиторий → PostgreSQL.
Проверки роли и владельца выполняются в сервисах. Создание опроса с вопросами
и публикация выполняются в транзакции. [Архитектура и теория](docs/ARCHITECTURE.md),
[C4](docs/diagrams/c4-container.mmd), [ER](docs/diagrams/erd.mmd).
Схема: users → surveys → questions → answer_options; survey_attempts и answers
подготовлены для будущего прохождения опросов. Миграция 1 создаёт шесть таблиц,
миграция 2 добавляет users.role; schema_migrations — служебная таблица.

## Запуск

Нужны Docker Desktop с Linux containers и Docker Compose v2.
В CMD из корня репозитория:

```bat
if not exist .env copy .env.example .env
```

Заполни DB_PASSWORD и JWT_SECRET в `.env`. JWT_SECRET — случайная строка
от 32 байт. При установленном Python строку можно получить командой
`python -c "import secrets; print(secrets.token_urlsafe(48))"`.
Существующий рабочий `.env` сохраняй: смена POSTGRES_PASSWORD в Compose
не меняет пароль внутри уже созданной БД.

Новое окружение: `docker compose up --build -d --wait`.
Для прежней общей базы ЛР 5–10:

```bat
set "HTTP_PORT=8080"
docker compose -p rsp-lab6-demo up --build -d --wait
```

Compose ждёт db, применяет миграции и запускает app. В ЛР 10 схема остаётся
версии 2. [Swagger](http://127.0.0.1:8080/docs),
[health](http://127.0.0.1:8080/api/v1/health), [контракт](openapi.yaml).

## Переменные окружения

| Переменная | Назначение | Шаблон/по умолчанию |
|---|---|---|
| APP_NAME | Имя сервиса | Survey Tool API |
| APP_VERSION | Версия приложения | 1.0.0 |
| APP_ENV | Окружение | development |
| APP_HOST | Адрес сервера | 0.0.0.0 в Docker |
| HTTP_PORT | Порт API снаружи и внутри app | 8080 |
| DB_HOST, DB_PORT | Адрес PostgreSQL | db:5432 в Compose |
| DB_USER, DB_NAME | Пользователь и база | survey_tool |
| DB_PASSWORD | Пароль БД | Заполнить локально |
| DB_MAX_CONNS | Размер пула | 5 |
| JWT_SECRET | Секрет подписи JWT | Заполнить, минимум 32 байта |
| JWT_TTL | Время жизни JWT, секунды | 3600, допустимо 1–86400 |
| APP_ENV_FILE | env_file приложения | .env; check-all задаёт временный файл |

RUN_POSTGRES_TESTS=1 и RUN_E2E_TESTS=1 включают SQL/E2E-проверки,
TEST_API_BASE задаёт адрес реального API. check-all настраивает их автоматически;
для обычной работы приложения они не нужны.

## API и роли

| Метод | Доступ |
|---|---|
| GET /api/v1/health | Публичный |
| POST /api/v1/auth/register, /login | Публичный |
| GET /api/v1/users, POST /api/v1/users | admin |
| GET, PUT, DELETE /api/v1/users/{id} | Владелец или admin |
| POST /api/v1/surveys | user для себя, admin также для другого автора |
| GET /api/v1/surveys/{id}, POST /api/v1/surveys/{id}/publish | Владелец или admin |
| DELETE /api/v1/surveys/{id} | Владелец или admin, только черновик |

Регистрация всегда создаёт user, роль из JSON не принимается. Администратор
назначается доверенным оператором БД, например UPDATE users SET role='admin'
WHERE email='admin@example.test'; затем требуется повторный login.
Проверяются подпись, срок JWT, наличие аккаунта и его актуальная роль.
В Swagger Authorize вставляй accessToken без слова Bearer.
[Пошаговая демонстрация ролей](docs/LAB9.md).

Примеры curl для CMD:

```bat
curl.exe -i http://127.0.0.1:8080/api/v1/health
curl.exe -i -X POST http://127.0.0.1:8080/api/v1/auth/register -H "Content-Type: application/json" -d "{\"email\":\"student@example.test\",\"password\":\"DemoPassword123\",\"displayName\":\"Student\"}"
curl.exe -X POST http://127.0.0.1:8080/api/v1/auth/login -H "Content-Type: application/json" -d "{\"email\":\"student@example.test\",\"password\":\"DemoPassword123\"}"
set "TOKEN=ВСТАВЬ_ACCESS_TOKEN_ИЗ_LOGIN"
curl.exe -i -X POST http://127.0.0.1:8080/api/v1/surveys -H "Content-Type: application/json" -H "Authorization: Bearer %TOKEN%" -d "{\"title\":\"My first survey\"}"
```

Ошибки: 400 — валидация, 401 — недействительная аутентификация, 403 — нет права,
404 — нет ресурса, 409 — бизнес-конфликт/дубликат, 500 — неожиданная ошибка.
Конверт: error.code, message, details, requestId, timestamp.

## Все проверки одной командой

```bat
check-all.cmd
```

Команда создаёт уникальный временный Compose-проект, отдельный том, случайные
секреты и свободный порт. Проверяет сборку и старт на пустой БД с автоматическими
миграциями, Unit/HTTP/SQL/E2E, валидность и актуальность OpenAPI, JSON-логи,
health после остановки тестовой db и после восстановления. Затем удаляет
свои контейнеры, сеть, том и временный env. Основной rsp-lab6-demo сохраняется.
Код выхода 0 означает успех; глобальный docker prune не используется.

Быстрые тесты без БД: `docker compose -p rsp-lab6-demo run --build --rm unit`.
Локально: `pip install -r requirements-dev.txt`, затем `python -P tests/run_unit.py`.
Сквозной сценарий: регистрация → вход → создание опроса с вопросом → чтение →
409 при удалении связанного автора → удаление черновика → 404 при чтении.

## Диагностика, остановка и данные

Health выполняет реальный SELECT 1: HTTP 200 и status=UP, db=UP либо HTTP 503
и status=DOWN, db=DOWN с конвертом error. Ранний status=pass заменён по ЛР 10.
При потере базы сам процесс FastAPI продолжает работать.

Access log — одна JSON-строка с timestamp, level, requestId, method, path,
status, duration_ms, userId (null для анонимного). Тело, query string,
Authorization, пароль и JWT в access log не включаются.
Просмотр: `docker compose -p rsp-lab6-demo logs --tail 30 app`.
[Наглядная демонстрация ЛР 10](docs/LAB10.md).

Штатная остановка: `docker compose -p rsp-lab6-demo down`; данные тома остаются.
**Не используй down -v на общей базе.** Для чистого старта есть check-all.
Откат миграции 1 удаляет предметные таблицы с данными, показывай его на копии.
Резервная копия: `backup-db.cmd`. Восстановление заранее выбранной копии:
`restore-db.cmd backups\ИМЯ_КОПИИ.dump` (заменяет текущую БД данными архива).
В backups хранятся полный pg_dump и SHA256; папка игнорируется Git.

Прежнее подключение DBeaver: 127.0.0.1:15432, user/database survey_tool,
пароль из .env. Оно работает с локальным docker-compose.override.yml,
публикующим 127.0.0.1:15432:5432; внутри Docker адрес БД — db:5432.

## Структура и воспроизводимость

cmd/app — точка входа; internal/controller — HTTP/DTO/ошибки/middleware;
internal/service — бизнес-правила; internal/repository — SQL;
internal/security — пароли/JWT; internal/database, config, domain — пул,
конфигурация и модели. migrations содержит up/down, tests — все проверки,
scripts — утилиты, docs — теорию и диаграммы.

Версии зависимостей закреплены в requirements.txt и requirements-dev.txt,
образы Python, PostgreSQL и мигратора — digest. Обновляй их совместно с тестами.
Это фиксирует зависимости и образы, но не гарантирует побайтово одинаковые
сборки для разных платформ и времени сборки.

Материалы: [теория ЛР 1–10](docs/ARCHITECTURE.md), [ЛР 7](docs/LAB7.md),
[ЛР 8](docs/LAB8.md), [ЛР 9](docs/LAB9.md), [ЛР 10](docs/LAB10.md).
Ранние инструкции описывают соответствующий этап; текущий запуск приведён здесь.
Word-конспекты остаются локально в игнорируемой папке Документы.

Ограничения учебного продукта: нет прохождения опросов через API, каталога
опросов, refresh/revoke токенов, восстановления пароля, MFA, rate limiting,
TLS-терминации, метрик и распределённой трассировки. Текущие проверки не заменяют
аудит безопасности и нагрузочное тестирование.
