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

## Доски и участники

Маршруты группы **Boards** доступны в [Swagger UI](http://127.0.0.1:8080/api/v1/docs). После входа создайте доску через `POST /api/v1/boards` с JSON `{"name":"Спринт","type":"personal"}` или типом `shared`. Для просмотра используйте `GET /api/v1/boards` и `GET /api/v1/boards/{id}`.

Владелец приглашает зарегистрированного пользователя через `POST /api/v1/boards/{id}/members` с полем `email`. Для преобразования личной доски в общую в том же запросе укажите `confirm_make_shared: true`. Список участников возвращает отдельно владельца и участников. Удаление участника и его самостоятельный выход используют `DELETE /api/v1/boards/{id}/members/{user_id}`. Для удаления доски передайте `confirm=true` в параметрах запроса.

Персональный Bearer-токен даёт доступ к двум маршрутам чтения досок в пределах актуальных прав его владельца. Для управления доской и просмотра или изменения её состава нужна веб-сессия. Изменяющие запросы через веб-сессию требуют заголовки CSRF, описанные выше.

## Колонки

Три маршрута группы **Columns** в [Swagger UI](http://127.0.0.1:8080/api/v1/docs) доступны владельцу и участникам через веб-сессию. Для изменяющих запросов действуют те же заголовки CSRF.

- `POST /api/v1/boards/{id}/columns` принимает `name` и необязательную целочисленную `position`. Без позиции колонка добавляется в конец. Для доски из `N` колонок диапазон вставки от `0` до `N`.
- `PATCH /api/v1/columns/{id}` принимает `name`, `position` или оба поля. Диапазон перемещения от `0` до `N - 1`. Если позиция выходит за границы актуального списка, API возвращает `409`.
- `DELETE /api/v1/columns/{id}?confirm=true` удаляет колонку и её размещения. Задача сохраняется, пока у неё есть хотя бы одно размещение.

Актуальный порядок колонок возвращает `GET /api/v1/boards/{id}`.

## Задачи и личные входящие

Маршруты группы **Tasks** доступны в [Swagger UI](http://127.0.0.1:8080/api/v1/docs).

- `POST /api/v1/tasks` принимает непустой `title`. Без `board_id` и `column_id` задача попадает в личные входящие. Передайте оба поля, чтобы создать задачу сразу в конце колонки доступной доски.
- `GET /api/v1/tasks` принимает `q`, `board_id`, `limit` и `offset`. Поиск ищет подстроку в названии и описании без учёта регистра. Размер страницы по умолчанию 50, максимум 100. Без фильтра в выдачу входят собственные входящие и доступные задачи на досках.
- `GET /api/v1/tasks/{id}` возвращает общие атрибуты задачи и доступные размещения. `PATCH /api/v1/tasks/{id}` изменяет только переданные поля. При изменении `assignee_id`, включая снятие назначения значением `null`, укажите `board_id` доступной общей доски с размещением задачи.
- `GET /api/v1/inbox` и `DELETE /api/v1/tasks/{id}?confirm=true` требуют веб-сессию. Распределённую задачу может удалить её автор с доступом ко всем размещениям.

Поиск, создание, чтение и редактирование задач также принимают персональный Bearer-токен. Для изменяющих запросов через веб-сессию действуют общие правила CSRF.

## Размещения задач

- `POST /api/v1/tasks/{id}/placements` принимает `board_id`, `column_id` и необязательную `position`. Автор может распределить свою входящую задачу или разместить её на другой доступной доске. Без позиции карточка добавляется в конец. Повторное размещение на той же доске возвращает `409`.
- `PATCH /api/v1/placements/{id}` принимает `column_id` той же доски и целочисленную `position` с нуля. Общие атрибуты задачи и карточки на других досках сохраняются.
- `DELETE /api/v1/placements/{id}?confirm=true` удаляет карточку. Задача удаляется полностью после удаления её последнего размещения.

Добавление и удаление требуют веб-сессию. Для перемещения также подходит персональный Bearer-токен. На изменяющих запросах через веб-сессию действуют общие правила CSRF.

## MCP

Локальный адрес Streamable HTTP — [http://127.0.0.1:8080/mcp](http://127.0.0.1:8080/mcp). MCP использует официальный Python SDK `mcp==1.30.0` в режиме stateless с JSON-ответами. На каждом запросе сервер проверяет `Authorization: Bearer`. Переданный `Origin` должен совпадать с `APP_ORIGIN`.

Войдите через [Swagger UI](http://127.0.0.1:8080/api/v1/docs) и выпустите персональный токен запросом `POST /api/v1/account/api-token`. Скопируйте поле `token` из ответа. Для локальной проверки в PowerShell 7 загрузите его в переменную окружения текущей оболочки.

```powershell
$env:TASKFLOW_MCP_TOKEN = Read-Host -MaskInput 'Персональный токен TaskFlow'
```

### Инструменты

| Инструмент | Параметры и результат |
| --- | --- |
| `list_boards` | Без параметров. Возвращает `boards` с доступными досками. |
| `list_columns` | `board_id`. Возвращает `columns` в порядке доски. |
| `search_tasks` | Необязательные `q`, `board_id`, `limit` и `offset`. Поиск подстроки без учёта регистра, по умолчанию 50 задач, максимум 100. Возвращает `items`, `limit`, `offset` и `has_more`. |
| `get_task` | `task_id`. Возвращает задачу и доступные размещения. |
| `create_task` | `title`, опционально `description`, `priority`, `due_date`, `assignee_email` или `assignee_id`. Укажите одновременно `board_id` и `column_id` для новой карточки или опустите оба поля для личных входящих. |
| `update_task` | `task_id` и изменяемые поля. Для назначения или снятия исполнителя передайте также `board_id` доступной общей доски с размещением задачи. |
| `move_task` | `placement_id` из результатов `get_task` или `search_tasks`, `column_id` той же доски и `position` с нуля. Возвращает обновлённое размещение. |

`priority` принимает `low`, `medium` или `high`, а `due_date` — дату `YYYY-MM-DD`. Для назначения используйте только один способ, email или ID владельца либо участника общей доски. Пропущенные поля при обновлении сохраняют старые значения. Явный `null` очищает описание, приоритет, дату или назначение в допустимом контексте.

### Пример рабочего сценария

Подготовьте общую доску «Спринт» с колонками «К выполнению» и «В работе». В подключённом клиенте попросите агента найти доску через `list_boards`, получить колонки через `list_columns` и создать задачу «Проверить интеграцию» в первой колонке. Затем найдите задачу через `search_tasks`, уточните её данные через `get_task`, обновите описание через `update_task` и переместите найденное размещение в «В работе» на позицию 0 через `move_task`. Для последнего вызова используйте `placement_id` карточки именно на этой доске.

### Codex CLI

```powershell
codex mcp add taskflow --url http://127.0.0.1:8080/mcp --bearer-token-env-var TASKFLOW_MCP_TOKEN
codex mcp list
codex
```

Эквивалентная запись в пользовательском `config.toml` Codex.

```toml
[mcp_servers.taskflow]
url = "http://127.0.0.1:8080/mcp"
bearer_token_env_var = "TASKFLOW_MCP_TOKEN"
```

В сессии попросите вызвать `list_boards` сервера `taskflow`, затем выполните рабочий сценарий выше. [Документация Codex CLI](https://developers.openai.com/codex/mcp)

### Claude Code

```powershell
'{"type":"http","url":"http://127.0.0.1:8080/mcp","headers":{"Authorization":"Bearer ${TASKFLOW_MCP_TOKEN}"}}' |
  claude mcp add-json --scope local taskflow -
claude mcp list
```

Действующий токен даёт статус `Connected`. Чтобы проверить вызов из диалога, войдите в Claude Code командой `claude auth login`, запустите `claude` и выполните рабочий сценарий выше. После перевыпуска токена обновите переменную и перезапустите клиент из той же оболочки. [Документация Claude Code](https://code.claude.com/docs/en/mcp)

### Результаты проверки

| Клиент | Проверка через локальный Caddy |
| --- | --- |
| MCP Python SDK 1.30.0 | Инициализация, обнаружение и вызов всех семи рабочих инструментов с персональным Bearer-токеном. |
| Codex CLI 0.180.0-alpha.5.1 | Встроенный `app-server` обнаружил и вызвал все семь инструментов с персональным Bearer-токеном. |
| Claude Code 2.1.358 | `claude mcp list` подтвердил подключение с действующим токеном и отказ после отзыва. Вызов из диалога остаётся непроверенным, поскольку в проверочном клиенте нет активного входа. |

Проверки выполнены на локальном HTTP. Публичный HTTPS остаётся непроверенным.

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
