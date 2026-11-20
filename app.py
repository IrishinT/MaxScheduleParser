# app.py
import html
import logging
import os
import secrets
from contextlib import asynccontextmanager
from typing import Literal, Optional
from urllib.parse import quote

from dotenv import load_dotenv
from fastapi import BackgroundTasks, Depends, FastAPI, Form, Header, HTTPException, Request, status
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from pydantic import BaseModel

import calendar_export
import sync_service
from parser import client

load_dotenv()

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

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

PAGE_CSS = """
:root {
    --bg: #fafafa; --card: #ffffff; --text: #18181b; --muted: #71717a;
    --line: #e4e4e7; --input: #ffffff;
    --btn: #18181b; --btn-text: #ffffff;
    --ok: #16a34a; --err: #dc2626; --run: #2563eb;
    --ok-bg: #f0fdf4; --err-bg: #fef2f2; --info-bg: #eff6ff;
}
@media (prefers-color-scheme: dark) {
    :root {
        --bg: #09090b; --card: #111113; --text: #fafafa; --muted: #a1a1aa;
        --line: #27272a; --input: #09090b;
        --btn: #fafafa; --btn-text: #09090b;
        --ok: #4ade80; --err: #f87171; --run: #60a5fa;
        --ok-bg: #0f1f15; --err-bg: #231212; --info-bg: #0f172a;
    }
}
* { box-sizing: border-box; }
body {
    margin: 0; min-height: 100vh; padding: 48px 16px;
    background: var(--bg); color: var(--text);
    font: 15px/1.5 -apple-system, BlinkMacSystemFont, "Inter", "Segoe UI", Roboto, sans-serif;
    -webkit-font-smoothing: antialiased;
}
main { max-width: 440px; margin: 0 auto; }
header { margin-bottom: 24px; }
h1 { margin: 0; font-size: 20px; font-weight: 600; letter-spacing: -0.01em; }
header p { margin: 2px 0 0; color: var(--muted); font-size: 14px; }

.notice {
    padding: 10px 14px; margin-bottom: 16px; border-radius: 10px;
    font-size: 14px; border: 1px solid var(--line); word-break: break-word;
}
.notice.ok   { background: var(--ok-bg);   border-color: transparent; color: var(--ok); }
.notice.err  { background: var(--err-bg);  border-color: transparent; color: var(--err); }
.notice.info { background: var(--info-bg); border-color: transparent; color: var(--run); }

.card {
    background: var(--card); border: 1px solid var(--line);
    border-radius: 14px; padding: 4px 20px;
}
section { padding: 16px 0; border-bottom: 1px solid var(--line); }
section:last-child { border-bottom: 0; }
.title {
    margin: 0 0 8px; font-size: 12px; font-weight: 500;
    text-transform: uppercase; letter-spacing: .06em; color: var(--muted);
}
.row { display: flex; justify-content: space-between; gap: 16px; padding: 4px 0; }
.row span:first-child { color: var(--muted); }
.row span:last-child { text-align: right; font-variant-numeric: tabular-nums; }

.status { display: inline-flex; align-items: center; gap: 8px; }
.dot { width: 8px; height: 8px; border-radius: 50%; background: var(--muted); }
.dot.ok  { background: var(--ok); }
.dot.err { background: var(--err); }
.dot.run { background: var(--run); animation: pulse 1.4s ease-in-out infinite; }
@keyframes pulse { 50% { opacity: .3; } }

.error-text { margin-top: 8px; font-size: 13px; color: var(--err); word-break: break-word; }

input[type=text] {
    width: 100%; padding: 10px 12px; margin-bottom: 10px;
    font: inherit; color: var(--text); background: var(--input);
    border: 1px solid var(--line); border-radius: 10px; outline: none;
    transition: border-color .15s, box-shadow .15s;
}
input[type=text]::placeholder { color: var(--muted); }
input[type=text]:focus { border-color: var(--muted); box-shadow: 0 0 0 3px color-mix(in srgb, var(--muted) 20%, transparent); }

.btn {
    display: block; width: 100%; padding: 10px 14px; text-align: center;
    font: inherit; font-weight: 500; text-decoration: none; cursor: pointer;
    border-radius: 10px; border: 1px solid transparent;
    background: var(--btn); color: var(--btn-text);
    transition: opacity .15s, background .15s;
}
.btn:hover { opacity: .88; }
.btn:disabled { opacity: .4; cursor: not-allowed; }
.btn.ghost { background: transparent; color: var(--text); border-color: var(--line); }
.btn.ghost:hover { background: var(--bg); opacity: 1; }

.actions { display: grid; gap: 8px; }

.list { list-style: none; margin: 0; padding: 0; max-height: 240px; overflow-y: auto; }
.list li { display: flex; align-items: center; gap: 14px; padding: 6px 0; }
.list li[hidden] { display: none; }
.list li span { flex: 1; }
.list a { color: var(--muted); font-size: 13px; text-decoration: none; }
.list a:hover { color: var(--text); }
"""

FILTER_JS = """
const q = document.getElementById('q');
q.addEventListener('input', () => {
    const v = q.value.trim().toLowerCase();
    document.querySelectorAll('li[data-name]').forEach(li => li.hidden = !li.dataset.name.includes(v));
});
"""

NOTICES = {
    "saved": ("ok", "Токен сохранён"),
    "started": ("ok", "Синхронизация запущена"),
    "already_running": ("info", "Синхронизация уже выполняется"),
}


def _page(title: str, body: str, head: str = "") -> str:
    return f"""<!DOCTYPE html>
<html lang="ru">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    {head}
    <title>{title}</title>
    <style>{PAGE_CSS}</style>
</head>
<body>
{body}
</body>
</html>"""


def _row(label: str, value: str) -> str:
    return f'<div class="row"><span>{label}</span><span>{value}</span></div>'


def _status(kind: str, text: str) -> str:
    return f'<span class="status"><i class="dot {kind}"></i>{html.escape(str(text))}</span>'


def render_panel(status_key: Optional[str], msg: Optional[str]) -> str:
    session = client.session_data
    state = sync_service.sync_state
    has_token = bool(session.get("auth_token"))
    running = bool(state["is_running"])
    esc = lambda v: html.escape(str(v))

    notice = ""
    if status_key == "error":
        notice = f'<div class="notice err">{esc(msg or "Не удалось сохранить токен")}</div>'
    elif status_key in NOTICES:
        kind, text = NOTICES[status_key]
        notice = f'<div class="notice {kind}">{text}</div>'

    token_status = _status("ok", "Активен") if has_token else _status("err", "Требуется вход")

    if running:
        sync_status = _status("run", "Выполняется")
    elif state["last_status"] == "Ошибка":
        sync_status = _status("err", "Ошибка")
    else:
        sync_status = _status("ok", state["last_status"])

    error_block = (
        f'<div class="error-text">{esc(state["error_message"])}</div>'
        if state["error_message"] else ""
    )

    sheet_btn = (
        f'<a class="btn ghost" target="_blank" rel="noopener" '
        f'href="https://docs.google.com/spreadsheets/d/{esc(GOOGLE_SHEET_ID)}">Открыть таблицу ↗</a>'
        if GOOGLE_SHEET_ID else ""
    )

    refresh = '<meta http-equiv="refresh" content="5">' if running else ""
    sync_label = "Синхронизация идёт…" if running else "Синхронизировать сейчас"
    disabled = "disabled" if running else ""

    body = f"""<main>
    <header>
        <h1>Расписание</h1>
        <p>Синхронизация с Google Таблицей и календарями</p>
    </header>

    {notice}

    <div class="card">
        <section>
            <h2 class="title">Токен</h2>
            {_row("Статус", token_status)}
            {_row("Обновлён", esc(session.get("updated_at", "никогда")))}
        </section>

        <section>
            <h2 class="title">Синхронизация</h2>
            {_row("Статус", sync_status)}
            {_row("Последняя", esc(state["last_sync"]))}
            {_row("Расписание", f"каждые {sync_service.SYNC_INTERVAL_HOURS} ч · {sync_service.SYNC_WEEKS_AHEAD} нед.")}
            {error_block}
        </section>

        <section>
            <h2 class="title">Новый токен</h2>
            <form action="/update-link" method="post">
                <input type="text" name="link" placeholder="Ссылка WebAppData" required autocomplete="off">
                <button class="btn" type="submit">Сохранить</button>
            </form>
        </section>

        <section class="actions">
            <form action="/trigger-sync" method="post">
                <button class="btn" type="submit" {disabled}>{sync_label}</button>
            </form>
            <a class="btn ghost" href="/calendars">Календари</a>
            {sheet_btn}
        </section>
    </div>
</main>"""

    return _page("Расписание", body, refresh)


def render_calendars(host: str) -> str:
    host = html.escape(host)

    def block(kind: str, title: str) -> str:
        items = "".join(
            f'<li data-name="{html.escape(n.lower())}"><span>{html.escape(n)}</span>'
            f'<a href="webcal://{host}/calendar/{kind}/{quote(n)}.ics">Подписаться</a>'
            f'<a href="/calendar/{kind}/{quote(n)}.ics">.ics</a></li>'
            for n in calendar_export.list_names(kind)
        ) or "<li>Пока пусто</li>"
        return f'<section><h2 class="title">{title}</h2><ul class="list">{items}</ul></section>'

    body = f"""<main>
    <header>
        <h1>Календари</h1>
        <p>Подпишитесь, и расписание будет обновляться само</p>
    </header>
    <input type="text" id="q" placeholder="Группа или преподаватель" autocomplete="off">
    <div class="card">
        {block("groups", "Группы")}
        {block("teachers", "Преподаватели")}
    </div>
</main>
<script>{FILTER_JS}</script>"""

    return _page("Календари", body)

@app.post("/api/quick-sync")
def quick_sync(data: QuickSyncRequest, _: str = Depends(verify_api_key)):
    """Обновление токена расширением Tampermonkey"""
    try:
        session = client.auth_by_init_data(data.link)
        return {"status": "success", "message": "Токены обновлены", "updated_at": session["updated_at"]}
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.get("/", response_class=HTMLResponse)
def admin_panel(
    status: Optional[str] = None,
    msg: Optional[str] = None,
    _: str = Depends(verify_credentials),
):
    return render_panel(status, msg)


@app.post("/update-link")
def update_link(link: str = Form(...), _: str = Depends(verify_credentials)):
    try:
        client.auth_by_init_data(link)
        return RedirectResponse(url="/?status=saved", status_code=303)
    except Exception as e:
        return RedirectResponse(url=f"/?status=error&msg={quote(str(e)[:200])}", status_code=303)


@app.post("/trigger-sync")
def trigger_sync(background_tasks: BackgroundTasks, _: str = Depends(verify_credentials)):
    """Кнопка ручного запуска синхронизации"""
    if sync_service.sync_state["is_running"]:
        return RedirectResponse(url="/?status=already_running", status_code=303)

    background_tasks.add_task(sync_service.execute_sync_job)
    return RedirectResponse(url="/?status=started", status_code=303)


@app.get("/calendars", response_class=HTMLResponse)
def calendars_page(request: Request):
    return render_calendars(request.url.netloc)


@app.get("/calendar/{kind}/{name}.ics")
def calendar_feed(kind: Literal["groups", "teachers"], name: str):
    path = calendar_export.path_for(kind, name)
    if not path.is_file():
        raise HTTPException(status_code=404, detail="Календарь не найден")
    return FileResponse(path, media_type="text/calendar; charset=utf-8")