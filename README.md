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

1. Создайте каталог `shared` и скопируйте `.env.example` в `shared/.env`. Заполните пароли, ключи (`SECRET_KEY`, `MCP_INTERNAL_TOKEN`, `GRAFANA_INFINITY_KEY`, `GRAFANA_ADMIN_PASSWORD`) и параметры используемых интеграций.
2. Для отдельной установки на Linux создайте внешнюю сеть:

   ```sh
   docker network create --subnet 172.30.71.0/24 game-industry_default
   ```

3. Соберите и запустите сервисы через `compose.sh` (использует `compose.production.yml` и `shared/.env`):

   ```sh
   ./compose.sh build db mcp web
   ./compose.sh up -d
   ```

4. Для MCP загрузите модель в контейнер `ollama`:

   ```sh
   ./compose.sh exec ollama ollama pull gemma4:e2b
   ```

Сервисы после запуска:

- веб-приложение — `http://localhost:8080` (MCP-ассистент — `/assistant`, Swagger — `/docs`);
- Grafana — `http://localhost:3001/grafana/`;
- `mcp`, `ollama`, `db` не публикуют порты на хост.

Файл `nginx.conf` содержит пример обратного прокси для веб-приложения, Grafana и отдельной установки Moodle. Для просмотра логов используйте `./compose.sh logs -f`, для остановки — `./compose.sh down`.

## Общая база данных и авторизация

При старте с `INIT_DB=true` контейнер `web` создаёт и обновляет схему. За основу взята схема платформы геймификации, дополненная таблицами ABAC/MCP (`policies`, `audit_logs`, `external_services`) и HR-аналитики.

Таблица `users` едина для всех модулей (`first_name`, `last_name`, `username`, `email`, `password_hash`, `name`, `role`, `department`, `clearance_level`, `location`, `is_active`, `moodle_id`).

При регистрации пользователь ищется в Moodle по email; при отсутствии создаётся через `core_user_create_users` и привязывается по `moodle_id`. `RESET_DB_ON_START=true` предназначен только для явного полного пересоздания данных при разработке.

### Тестовая учётная запись

После первой инициализации доступна запись администратора:

- email: `admin@admin.com`
- пароль: `Moodle123!`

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
