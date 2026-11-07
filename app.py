import os
import secrets
from contextlib import asynccontextmanager
from dotenv import load_dotenv
from fastapi import BackgroundTasks, Depends, FastAPI, Form, Header, HTTPException, status
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from pydantic import BaseModel

from parser import client
import sync_service

load_dotenv()

ADMIN_USERNAME = os.getenv("ADMIN_USERNAME", "admin")
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "super_secret_password_123")
SYNC_API_KEY = os.getenv("SYNC_API_KEY", "my_super_secret_tampermonkey_key_999")
INSTITUTION_ID = int(os.getenv("INSTITUTION_ID", 84))
GOOGLE_SHEET_ID = os.getenv("GOOGLE_SHEET_ID", "")


@asynccontextmanager
async def lifespan(app: FastAPI):
    sync_service.start_scheduler()
    yield
    sync_service.scheduler.shutdown()


app = FastAPI(title="Max Schedule Sync", lifespan=lifespan)
security = HTTPBasic()


class QuickSyncRequest(BaseModel):
    link: str


def verify_credentials(credentials: HTTPBasicCredentials = Depends(security)):
    correct_user = secrets.compare_digest(credentials.username, ADMIN_USERNAME)
    correct_pass = secrets.compare_digest(credentials.password, ADMIN_PASSWORD)
    if not (correct_user and correct_pass):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Неверный логин или пароль",
            headers={"WWW-Authenticate": "Basic"},
        )
    return credentials.username


def verify_api_key(x_api_key: str = Header(..., alias="X-API-Key")):
    if not secrets.compare_digest(x_api_key, SYNC_API_KEY):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Неверный API-ключ")
    return x_api_key


@app.post("/api/quick-sync")
def quick_sync(data: QuickSyncRequest, _: str = Depends(verify_api_key)):
    """Обновление токена расширением Tampermonkey"""
    try:
        session = client.auth_by_init_data(data.link)
        return {"status": "success", "message": "Токены обновлены", "updated_at": session["updated_at"]}
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.get("/", response_class=HTMLResponse)
def admin_panel(_: str = Depends(verify_credentials)):
    session = client.session_data
    has_token = bool(session.get("auth_token"))
    status_badge = '<span style="color:#22c55e;">● Токен активен</span>' if has_token else '<span style="color:#ef4444;">● Нужен вход</span>'

    state = sync_service.sync_state
    job_color = "#38bdf8" if state["is_running"] else ("#ef4444" if state["last_status"] == "Ошибка" else "#22c55e")
    job_badge = f'<span style="color:{job_color}; font-weight:bold;">{state["last_status"]}</span>'

    sheet_url = f"https://docs.google.com/spreadsheets/d/{GOOGLE_SHEET_ID}"

    return f"""
    <!DOCTYPE html>
    <html lang="ru">
    <head>
        <meta charset="UTF-8">
        <title>Панель управления расписанием</title>
        <style>
            body {{ font-family: system-ui, sans-serif; background: #0f172a; color: #f8fafc; padding: 40px 20px; }}
            .container {{ max-width: 620px; margin: 0 auto; background: #1e293b; padding: 30px; border-radius: 12px; }}
            .card {{ background: #334155; padding: 16px; border-radius: 8px; margin-bottom: 20px; font-size: 14px; line-height: 1.6; }}
            input[type="text"] {{ width: 100%; padding: 10px; border-radius: 6px; border: 1px solid #475569; background: #0f172a; color: #fff; box-sizing: border-box; margin-bottom: 12px; }}
            button {{ background: #2563eb; color: #fff; border: none; padding: 12px; border-radius: 6px; cursor: pointer; font-weight: bold; width: 100%; }}
            button:hover {{ opacity: 0.9; }}
            .sync-btn {{ background: #0284c7; margin-top: 10px; }}
            .sheet-link {{ display: block; text-align: center; background: #10b981; color: #fff; text-decoration: none; padding: 12px; border-radius: 6px; font-weight: bold; margin-top: 10px; }}
        </style>
    </head>
    <body>
        <div class="container">
            <h2>⚙️ Панель управления расписанием</h2>

            <div class="card">
                <div>Статус токена: {status_badge}</div>
                <div>Обновление токена: <b>{session.get('updated_at', 'Никогда')}</b></div>
                <hr style="border: 0; border-top: 1px solid #475569; margin: 10px 0;">
                <div>Синхронизация Google Таблицы: {job_badge}</div>
                <div>Последняя синхронизация: <b>{state['last_sync']}</b></div>
                <div>Интервал джобы: <b>каждые {sync_service.SYNC_INTERVAL_HOURS} ч. ({sync_service.SYNC_WEEKS_AHEAD} нед.)</b></div>
                {f"<div style='color:#ef4444; margin-top:6px;'>Ошибка: {state['error_message']}</div>" if state['error_message'] else ""}
            </div>

            <form action="/update-link" method="post">
                <input type="text" name="link" placeholder="Вставьте ссылку WebAppData" required autocomplete="off">
                <button type="submit">💾 Сохранить токен</button>
            </form>

            <form action="/trigger-sync" method="post">
                <button type="submit" class="sync-btn" {"disabled style='opacity:0.6;'" if state["is_running"] else ""}>
                    🔄 Запустить синхронизацию с Google Таблицей сейчас
                </button>
            </form>

            <a href="{sheet_url}" target="_blank" class="sheet-link">
                🔗 Открыть Google Таблицу
            </a>
        </div>
    </body>
    </html>
    """


@app.post("/update-link")
def update_link(link: str = Form(...), _: str = Depends(verify_credentials)):
    try:
        client.auth_by_init_data(link)
        return RedirectResponse(url="/", status_code=303)
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/trigger-sync")
def trigger_sync(background_tasks: BackgroundTasks, _: str = Depends(verify_credentials)):
    """Кнопка ручного запуска синхронизации"""
    if sync_service.sync_state["is_running"]:
        return RedirectResponse(url="/?status=already_running", status_code=303)

    background_tasks.add_task(sync_service.execute_sync_job)
    return RedirectResponse(url="/?status=started", status_code=303)