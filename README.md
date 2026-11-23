# Game Industry Platform

## Снимок рабочей версии от 24 ноября 2026 года

В этой ветке собраны исходники веб-приложения, MCP и синхронизации Moodle из работающей версии. Конфигурация Compose и Dockerfile используют исходники из этой ветки.

### Сборка и запуск

1. Создайте каталог `shared` и скопируйте `.env.example` в `shared/.env`. Заполните пароли, ключи и параметры используемых интеграций.
2. Для отдельной установки на Linux создайте сеть командой `docker network create --subnet 172.30.71.0/24 game-industry_default`.
3. Выполните `./compose.sh build db mcp web`, затем `./compose.sh up -d`.
4. Для MCP загрузите модель командой `./compose.sh exec ollama ollama pull gemma4:e2b`.

Веб-приложение доступно на `http://localhost:8080`. Файл `nginx.conf` содержит пример обратного прокси для веб-приложения, Grafana и отдельной установки Moodle.

Геймификация и ABAC/Moodle-интерфейс работают как одно веб-приложение: один
FastAPI-бэкенд, один React bundle и одна общая модель данных. MCP-сервер изолирован
в отдельном внутреннем контейнере и не содержит web-интерфейс или доступ к БД.

## Архитектура

- `web` — единый FastAPI + React: геймификация, ABAC, управление Moodle и чат;
- `mcp` — внутренний MCP/Ollama-сервис, доступный только контейнеру `web`;
- `db` — общий PostgreSQL;
- `grafana` — дашборды.

ABAC/Moodle API подключены к тому же объекту FastAPI, что и маршруты
геймификации. Исходники MCP-интерфейса находятся в `frontend/src/mcp` и входят в
ту же Vite-сборку. Отдельных `mcp-backend` и `mcp-frontend` больше нет.

## Запуск

1. Отредактируйте существующий `.env`. Если файла нет, создайте его из примера:

   ```powershell
   Copy-Item .env.example .env
   ```

2. Укажите в `.env` адрес Moodle и токен веб-сервиса:

   ```dotenv
   MOODLE_URL=https://your-moodle.example.com
   MOODLE_TOKEN=your-token
   ```

3. Соберите и запустите весь проект одной командой:

   ```powershell
   docker compose up --build -d
   ```

4. Проверьте контейнеры:

   ```powershell
   docker compose ps -a
   ```

Сервисы после запуска:

- единое веб-приложение — http://localhost:8000;
- MCP-ассистент — http://localhost:8000/assistant;
- общая Swagger-документация — http://localhost:8000/docs;
- Grafana — http://localhost:3000;
- PostgreSQL с хоста — `localhost:5433`.

Контейнер `mcp` не публикует порт на хост. Для внутренних вызовов задайте один и
тот же `MCP_INTERNAL_TOKEN` контейнерам через Compose (это делается автоматически
из `.env`).

Для просмотра логов используйте `docker compose logs -f`, для остановки — `docker compose down`.

## Общая база данных и авторизация

При старте контейнер `web` идемпотентно создаёт и обновляет схему. За основу взята схема платформы геймификации; в неё добавлены таблицы MCP:

- `policies`;
- `audit_logs`;
- `external_services`.

Таблица `users` едина для обоих сервисов. Она содержит данные платформы (`first_name`, `last_name`, `username`, `email`, `password_hash`) и поля MCP/ABAC (`name`, `role`, `department`, `clearance_level`, `location`, `is_active`), а также `moodle_id`.

При регистрации пользователь ищется в Moodle по email. Если его ещё нет, сервис
создаёт пользователя через `core_user_create_users` и сохраняет полученный
`moodle_id` в общей таблице. При инициализации БД также выполняется пакетная
синхронизация `moodle_id`, если задан `MOODLE_TOKEN`.

Инициализация идемпотентна и сохраняет существующие данные. `RESET_DB_ON_START=true` предназначен только для явного полного пересоздания данных при разработке.

## Тестовая учётная запись

После первой инициализации доступна запись администратора:

- email: `admin@admin.com`;
- пароль: `Moodle123!`.

Эта запись подходит для входа во все разделы единого веб-приложения.

## Локальный запуск платформы без Docker

```powershell
pip install -r requirements.txt
Set-Location frontend
npm install
npm run build
Set-Location ..
python start.py
```

MCP-сервис и PostgreSQL рекомендуется запускать через Docker Compose.

## Тесты

```powershell
python -m pytest
locust -f locust/locustfile.py --host=http://127.0.0.1:8000/
```
## Разработка фронтенда в Docker

При запуске через Docker Compose сервис `frontend` следит за файлами в
`frontend/src` и автоматически обновляет production-сборку в `frontend/dist`.
Backend раздаёт этот каталог на прежнем адресе `http://localhost:8000`.

После первого запуска контейнеров менять и пересобирать их не требуется:

```bash
docker compose up --build
```

Измените JSX или CSS в `frontend/src`, дождитесь сообщения `built in ...` в
логе сервиса `frontend` и обновите страницу браузера. Для просмотра лога
сборщика используйте:

```bash
docker compose logs -f frontend
```
