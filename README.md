# Game Industry Platform

Геймификация и ABAC/Moodle-интерфейс работают как одно веб-приложение: один FastAPI-бэкенд, один React bundle и одна общая модель данных. MCP-сервер изолирован в отдельном внутреннем контейнере и не содержит web-интерфейс или доступ к БД.

## Архитектура

- `web` — единый FastAPI + React: геймификация, ABAC, управление Moodle, HR-аналитика и чат;
- `mcp` — внутренний MCP/Ollama-сервис, доступный только контейнеру `web` по `MCP_INTERNAL_TOKEN`;
- `ollama` — локальный inference-сервер LLM для MCP;
- `moodle-sync` — фоновый воркер синхронизации прогресса Moodle для HR-аналитики;
- `db` — общий PostgreSQL 16 с `pg_cron`;
- `grafana` — дашборды (Infinity datasource).

ABAC/Moodle API (`backend/app`) подключены к тому же объекту FastAPI (`main.py`), что и маршруты геймификации. Исходники MCP-интерфейса находятся в `frontend/src/mcp` и входят в ту же Vite-сборку.

## Сборка и запуск в Docker

При первом запуске создайте каталог `shared`, скопируйте `.env.example` в `shared/.env` и задайте `POSTGRES_PASSWORD`, `SECRET_KEY`, `MCP_INTERNAL_TOKEN`, `GRAFANA_INFINITY_KEY`, `GRAFANA_ADMIN_PASSWORD` и параметры используемых интеграций.

Запустите Docker Desktop и выполните из корня репозитория

```powershell
docker compose up -d --build
```

Compose прочитает `shared/.env` и создаст локальную сеть автоматически. Для просмотра логов используйте `docker compose logs -f`, для остановки – `docker compose down`.

Сервисы после запуска

- веб-приложение – `http://localhost:8080` (MCP-ассистент – `/assistant`, Swagger – `/docs`);
- Grafana – `http://localhost:3001/grafana/`;
- `mcp`, `ollama`, `db` доступны внутри сети Compose.

Для работы MCP-ассистента один раз загрузите модель

```powershell
docker compose exec ollama ollama pull gemma4:e2b
```

### Запуск на сервере Linux

1. Создайте внешнюю сеть:

   ```sh
   docker network create --subnet 172.30.71.0/24 game-industry_default
   ```

2. Соберите и запустите сервисы через `compose.sh` (использует `compose.production.yml` и `shared/.env`):

   ```sh
   ./compose.sh build db mcp web
   ./compose.sh up -d
   ```

3. Для MCP загрузите модель в контейнер `ollama`:

   ```sh
   ./compose.sh exec ollama ollama pull gemma4:e2b
   ```

Файл `nginx.conf` содержит пример обратного прокси для веб-приложения, Grafana и отдельной установки Moodle. Для просмотра логов используйте `./compose.sh logs -f`, для остановки – `./compose.sh down`.

## Разработка в Docker с автоматическим обновлением

Для уже запущенного проекта используйте Docker Compose 2.24.4+ и выполните в PowerShell из корня репозитория

```powershell
docker compose -p game-industry --env-file shared/.env -f compose.production.yml -f compose.local.yml -f compose.dev.yml up -d --build --no-deps web frontend-dev
```

Откройте [localhost:8080](http://localhost:8080/hr/staffing). Если вкладка уже открыта, один раз обновите её. Vite применяет изменения в `frontend/src` в браузере и передаёт запросы API в `web`. Uvicorn перезапускает приложение при сохранении подключённых Python-файлов. После перезапуска повторите запрос или обновите страницу, чтобы получить новые данные.

Каталоги `frontend/src`, `frontend/public` и `backend/app` подключены целиком. Новый Python-модуль в корне добавьте в `web.volumes` файла `compose.dev.yml`. После изменения зависимостей или списка подключённых файлов повторите команду запуска. При обычном редактировании исходников пересборка не нужна. Контейнеры используют текущую базу данных проекта.

Чтобы вернуть обычную сборку на тот же порт, остановите Vite и пересоздайте только веб-сервис

```powershell
docker compose -p game-industry --env-file shared/.env -f compose.production.yml -f compose.local.yml -f compose.dev.yml stop frontend-dev
docker compose up -d --build --no-deps web
```

## Общая база данных и авторизация

При старте с `INIT_DB=true` контейнер `web` создаёт и обновляет схему. За основу взята схема платформы геймификации, дополненная таблицами ABAC/MCP (`policies`, `audit_logs`, `external_services`) и HR-аналитики.

Таблица `users` едина для всех модулей (`first_name`, `last_name`, `username`, `email`, `password_hash`, `name`, `role`, `department`, `clearance_level`, `location`, `is_active`, `moodle_id`).

При регистрации пользователь ищется в Moodle по email; при отсутствии создаётся через `core_user_create_users` и привязывается по `moodle_id`. `RESET_DB_ON_START=true` предназначен только для явного полного пересоздания данных при разработке.

### Тестовая учётная запись

После первой инициализации доступна запись администратора:

- email: `admin@admin.com`
- пароль: `Moodle123!`

## Демоснимок для тестирования на другом компьютере

Из корня репозитория запустите отдельный демостенд. Для него достаточно Docker Compose.

```powershell
docker compose -f compose.demo.yml up -d --build
```

Откройте [демостенд](http://localhost:8081) и войдите как `admin@admin.com` с паролем `Moodle123!`. Тот же пароль подходит остальным встроенным тестовым пользователям. Если порт занят, задайте `DEMO_PORT` перед запуском.

Снимок от 13 декабря 2026 года восстанавливается при первом запуске пустой демобазы. В нём есть штатное расписание, компетенции и подтверждения сотрудников, документы со статусами, карты развития, сохранённый прогресс Moodle, соревнования и история задач. Имена учётных записей взяты из встроенных тестовых данных. Произвольный текст и внешние идентификаторы заменены тестовыми значениями.

Перезапуск сохраняет изменения в отдельном томе `demo_pgdata`. Демостенд использует собственную базу и работает с сохранённым прогрессом Moodle. Подключения к внешним сервисам, оригинальные файлы документов, пароли и журнал аудита исходной базы в снимок не входят.

Чтобы заново получить исходный снимок, запустите демостенд с другим именем проекта через `docker compose -p` и свободным `DEMO_PORT`. Compose создаст для него отдельную базу.

## Локальный запуск без Docker

1. Скопируйте `.env.example` в `.env` и заполните параметры подключения к PostgreSQL (`DB_HOST`, `DB_PORT`, `DB_USER`, `DB_PASSWORD`, `DB_NAME`) и `SECRET_KEY`.
2. Установите зависимости и соберите фронтенд:

   ```powershell
   pip install -r requirements.txt
   Set-Location frontend
   npm install
   npm run build
   Set-Location ..
   python start.py
   ```

## Тесты

```powershell
# Бэкенд и MCP (offline unit/API тесты)
python -m pytest

# Фронтенд (требуется Node >= 22.6)
Set-Location frontend
npm test
npm run build
```
