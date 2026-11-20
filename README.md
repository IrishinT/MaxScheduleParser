# Max Schedule Sync

Сервис парсинга расписания учебного заведения из VK Mini App и его автоматической синхронизации с Google Таблицами. Включает веб-панель управления и планировщик фоновых задач.

## Стек технологий

- Python 3.10+
- FastAPI + Uvicorn
- APScheduler
- gspread (Google Sheets API v4)
- Docker / Docker Compose

---

## Предварительные требования

1. **Файл сервисного аккаунта Google (`google_credentials.json`)**:
   - Создайте проект в Google Cloud Console и включите Google Sheets API и Google Drive API.
   - Сгенерируйте сервисный аккаунт и скачайте JSON-ключ.
   - Переименуйте файл в `google_credentials.json` и положите в корень проекта.
   - Предоставьте доступ к целевой Google Таблице на почту сервисного аккаунта (права редактора).

2. **Файл конфигурации (`.env`)**:
   Создайте файл на основе примера:
   ```bash
   cp .env.example .env
   ```
   Укажите актуальные `GOOGLE_SHEET_ID`, `INSTITUTION_ID`, логин/пароль администратора и ключ `SYNC_API_KEY`.

---

## Запуск через Docker (рекомендуемый способ)

Перед первым запуском обязательно создайте пустой файл `session.json` в корне проекта на хосте. Если этого не сделать, Docker создаст директорию с таким именем вместо файла:

```bash
touch session.json
```

Запуск контейнера в фоновом режиме:

```bash
docker compose up -d --build
```

Просмотр логов:

```bash
docker compose logs -f schedule-sync
```

Остановка:

```bash
docker compose down
```

Сервис будет доступен по адресу: `http://localhost:8000`

---

## Локальный запуск (без Docker)

1. Создайте и активируйте виртуальное окружение:
   ```bash
   python -m venv venv
   source venv/bin/activate  # Linux/macOS
   # venv\Scripts\activate   # Windows
   ```

2. Установите зависимости:
   ```bash
   pip install -r requirements.txt
   ```

3. Запустите сервер:
   ```bash
   uvicorn app:app --host 0.0.0.0 --port 8000 --reload
   ```

---

## Первичная авторизация (получение токена)

API расписания требует авторизацию через `init_data` (WebAppData) мини-приложения VK:

1. Откройте мини-приложение расписания в браузере.
2. В панели разработчика (F12 -> вкладка Network) найдите запрос к API и скопируйте URL с параметром `#WebAppData=...` или саму строку данных.
3. Откройте панель управления `http://localhost:8000/` (логин и пароль берутся из `.env`).
4. Вставьте строку в поле «Новый токен» и сохраните.
5. Сессия запишется в `session.json`. Дальнейшее обновление истекших токенов сервис производит автоматически через `refresh_token`.

Если используется Tampermonkey, можно слать POST-запрос с ссылкой на `/api/quick-sync` с заголовком `X-API-Key: <SYNC_API_KEY>`.

---

## Маршруты API

| Метод | Путь | Описание | Авторизация |
|---|---|---|---|
| GET | `/` | Панель управления и мониторинг состояния | Basic Auth |
| POST | `/trigger-sync` | Ручной запуск фоновой синхронизации | Basic Auth |
| POST | `/update-link` | Сохранение ссылки WebAppData через форму | Basic Auth |
| POST | `/api/quick-sync` | Автообновление токена из расширений | Header `X-API-Key` |

---

## Структура проекта

```text
.
├── app.py                  # Маршруты FastAPI, админка и авторизация
├── parser.py               # Клиент API расписания, авторизация и парсер
├── sheets.py               # Обновление данных в Google Sheets
├── sync_service.py         # Планировщик APScheduler и оркестрация выгрузки
├── docker-compose.yml      # Конфигурация контейнера
├── Dockerfile              # Сборка образа
├── .env.example            # Шаблон переменных окружения
├── session.json            # Файл текущей сессии (монтируется в контейнер)
└── google_credentials.json # Ключ Google API (монтируется в контейнер :ro)
```