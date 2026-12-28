# TaskFlow

Для локального запуска установите Docker с Compose v2 и из корня проекта выполните:

```sh
docker compose up
```

- [Приложение](http://127.0.0.1:8080/)
- [Проверка backend и PostgreSQL](http://127.0.0.1:8080/api/v1/health)
- [Swagger UI](http://127.0.0.1:8080/api/v1/docs)
- [Схема OpenAPI](http://127.0.0.1:8080/api/v1/openapi.json)

PostgreSQL хранит данные в томе `postgres_data`. При старте backend выполняет `alembic upgrade head`, затем запускает FastAPI. Compose публикует только порт Caddy на локальном интерфейсе.

Чтобы изменить настройки, скопируйте `.env.example` в `.env` и отредактируйте значения. `WEB_PORT` задаёт локальный порт, `POSTGRES_DB`, `POSTGRES_USER` и `POSTGRES_PASSWORD` задают параметры подключения. Значения по умолчанию предназначены для локального запуска. Переменные инициализации PostgreSQL применяются при создании пустого тома.

## Регистрация, сессия и персональный токен

Откройте Swagger UI по адресу из инструкции запуска. Для изменяющих запросов укажите `X-Requested-With: XMLHttpRequest`. Браузер сам передаёт `Origin` и Cookie. В curl и других HTTP-клиентах передайте оба заголовка явно, а для сохранения сессии используйте хранилище Cookie клиента. `Origin` должен точно совпадать с `APP_ORIGIN`.

1. Выполните `POST /api/v1/auth/register` с JSON-полями `email` и `password`. Ожидаемый ответ — `201` с `id` и нормализованным `email`.
2. Выполните `POST /api/v1/auth/login` с теми же полями. Ожидаемый ответ — `200` и HttpOnly Cookie на два часа. Вызовите `GET /api/v1/auth/me`, чтобы проверить сессию.
3. Проверьте состояние через `GET /api/v1/account/api-token`. Выпустите токен через `POST /api/v1/account/api-token`, перевыпустите через `POST /api/v1/account/api-token/rotate` и отзовите через `DELETE /api/v1/account/api-token`. Полное значение находится только в ответах выпуска и перевыпуска. Повторный выпуск при активном токене и перевыпуск при его отсутствии дают `409`.
4. Выполните `POST /api/v1/auth/logout`. После удаления Cookie запрос к `GET /api/v1/auth/me` вернёт `401`. JWT действует до истечения срока, если его значение было скопировано до выхода.

Для локального HTTP используется `APP_ENVIRONMENT=development`. По умолчанию Compose настраивает origin `http://127.0.0.1:8080` с учётом `WEB_PORT`. Если `JWT_SECRET` пуст, backend генерирует ключ при запуске, поэтому после перезапуска нужно войти снова. Для публичного развёртывания задайте `APP_ENVIRONMENT=production`, точный HTTPS-origin и случайный `JWT_SECRET` длиной от 32 байт. В этом режиме Cookie обязательно получает флаг Secure.

## Интеграционные тесты

Запустите из корня проекта в PowerShell. Отдельный проект Compose создаёт базу `taskflow_test` и свой том PostgreSQL.

```powershell
$env:POSTGRES_DB = 'taskflow_test'
$TaskFlowTests = (Resolve-Path 'backend/tests').Path
$TaskFlowDevRequirements = (Resolve-Path 'backend/requirements-dev.txt').Path
docker compose -p taskflow-auth-tests up -d --wait db
docker compose -p taskflow-auth-tests build backend
docker compose -p taskflow-auth-tests run --rm --no-deps -T -v "${TaskFlowTests}:/app/tests:ro" -v "${TaskFlowDevRequirements}:/app/requirements-dev.txt:ro" backend sh -ec 'pip install -r requirements-dev.txt && alembic upgrade head && python -m pytest -q'
docker compose -p taskflow-auth-tests down --volumes
Remove-Item Env:POSTGRES_DB
```

## Проверка схемы

Проверить ревизию и соответствие схемы ORM можно на запущенном приложении.

```sh
docker compose exec backend alembic current
docker compose exec backend alembic check
```
