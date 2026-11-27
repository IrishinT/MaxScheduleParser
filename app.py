import hashlib
import hmac
import logging
import os
import secrets
import time
from contextlib import asynccontextmanager
from datetime import date
from pathlib import Path
from typing import Literal
from urllib.parse import urlencode, urlsplit

from fastapi import BackgroundTasks, Depends, FastAPI, File, Form, Header, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from pydantic import BaseModel, Field

import sheets
import sync_service
import tstu_import
import web_pages
from backend_logging import backend_log_file
from parser import client
from semesters import default_semester, source_week, store, validate_period
from settings import ADMIN_USERNAME, DATA_DIR, PUBLIC_SCHEDULE, admin_password, persistent_secret, sync_api_key

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger(__name__)
COOKIE = "schedule_admin"
COOKIE_AGE = 7 * 24 * 60 * 60
USERSCRIPT = Path(__file__).with_name("Max Auto-Sync Schedule-2.0.user(1).js")


@asynccontextmanager
async def lifespan(app: FastAPI):
    with backend_log_file(DATA_DIR):
        log.info("Запуск приложения")
        try:
            store.initialize()
            admin_password()
            sync_api_key()
            persistent_secret("cookie-key")
            setup_url = os.getenv("SETUP_URL")
            app.state.setup_key = secrets.token_urlsafe(32)
            app.state.setup_expires = time.monotonic() + 3600
            if setup_url:
                log.info("Откройте панель настройки в браузере: %s/setup#%s", setup_url.rstrip("/"),
                         app.state.setup_key, extra={"console_only": True})
            tstu_import.enqueue_initial()
            if progress := tstu_import.status():
                log.info("%s", progress)
            scheduler = sync_service.start_scheduler()
            try:
                yield
            finally:
                scheduler.shutdown(wait=False)
                log.info("Приложение остановлено")
        except Exception:
            log.exception("Ошибка жизненного цикла приложения")
            raise


app = FastAPI(title="Max Schedule Sync", lifespan=lifespan)
security = HTTPBasic(auto_error=False)


class QuickSyncRequest(BaseModel):
    link: str = Field(min_length=1, max_length=20000)


def _equals(a: str, b: str) -> bool:
    return secrets.compare_digest(a.encode("utf-8"), b.encode("utf-8"))


def _signature(expires: str) -> str:
    return hmac.new(persistent_secret("cookie-key").encode(), expires.encode(), hashlib.sha256).hexdigest()


def _has_cookie(request: Request) -> bool:
    expires, _, signature = request.cookies.get(COOKIE, "").partition(".")
    return expires.isascii() and expires.isdecimal() and len(expires) <= 12 and (
        int(expires) > time.time() and _equals(signature, _signature(expires))
    )


def same_origin(request: Request):
    fetch_site = request.headers.get("Sec-Fetch-Site")
    if fetch_site == "same-origin":
        # The browser sees the public URL even when the proxy rewrites Host.
        return

    origin = request.headers.get("Origin")
    if fetch_site not in {"cross-site", "same-site"}:
        if origin is None:
            return
        try:
            source = urlsplit(origin)
            if source.scheme in {"http", "https"} and source.netloc:
                if source.netloc.lower() == request.url.netloc.lower():
                    return
                public_url = urlsplit(os.getenv("SETUP_URL") or "")
                if (source.scheme, source.netloc.lower()) == (public_url.scheme, public_url.netloc.lower()):
                    return
        except ValueError:
            pass
    raise HTTPException(403, "Откройте форму с адреса приложения.")


def _valid_admin(credentials):
    return credentials and _equals(credentials.username, ADMIN_USERNAME) and _equals(credentials.password, admin_password())


def verify_credentials(request: Request, credentials: HTTPBasicCredentials | None = Depends(security)):
    if request.method == "POST":
        same_origin(request)
    if _has_cookie(request) or _valid_admin(credentials):
        return
    raise HTTPException(401, "Требуется вход администратора.", headers={"WWW-Authenticate": "Basic"})


def _request_target(request: Request):
    return request.url.path + ("?" + request.url.query if request.url.query else "")


def _login_redirect(request: Request):
    return RedirectResponse("/login?" + urlencode({"next": _request_target(request)}), status_code=303)


def _login_target(target: str) -> str:
    try:
        parsed = urlsplit(target)
    except ValueError:
        return "/schedule"
    if not parsed.scheme and not parsed.netloc and parsed.path in {"/schedule", "/admin", "/admin/schedule", "/calendars"}:
        return parsed.path + ("?" + parsed.query if parsed.query else "")
    return "/schedule"


def _start_session(request: Request, response: Response):
    expires = str(int(time.time()) + COOKIE_AGE)
    response.set_cookie(COOKIE, f"{expires}.{_signature(expires)}", max_age=COOKIE_AGE,
                        httponly=True, samesite="strict", secure=request.url.scheme == "https")
    return response


def _html(content: str, status_code=200):
    return HTMLResponse(content, status_code=status_code,
                        headers={"Cache-Control": "no-store", "Referrer-Policy": "same-origin"})


def _admin_redirect(semester_id=None, notice=None, error=False, draft=None, section=None):
    params = dict(draft or {})
    if section:
        params["section"] = section
    if semester_id:
        params["semester"] = semester_id
    if notice:
        params["notice"] = notice
    if error:
        params["error"] = "1"
        if not semester_id:
            params["new"] = "1"
    query = "?" + urlencode(params) if params else ""
    return RedirectResponse("/admin" + query, status_code=303)


@app.get("/setup", response_class=HTMLResponse)
def setup_page():
    return _html(web_pages.setup_page())


@app.post("/setup")
def setup_login(request: Request, code: str = Form(...)):
    same_origin(request)
    if time.monotonic() > app.state.setup_expires or not _equals(code, app.state.setup_key):
        raise HTTPException(403, "Ссылка настройки недействительна.")
    return _start_session(request, Response(status_code=204))


@app.get("/login", response_class=HTMLResponse)
def login_page(request: Request, next: str = "/schedule"):
    target = _login_target(next)
    if _has_cookie(request):
        return RedirectResponse(target, status_code=303)
    return _html(web_pages.login_page(target))


@app.post("/login")
def login(request: Request, username: str = Form(...), password: str = Form(...), next: str = Form("/schedule")):
    same_origin(request)
    target = _login_target(next)
    if not _valid_admin(HTTPBasicCredentials(username=username, password=password)):
        return _html(web_pages.login_page(target, error=True), status_code=401)
    return _start_session(request, RedirectResponse(target, status_code=303))


@app.post("/logout")
def logout(request: Request):
    same_origin(request)
    response = RedirectResponse("/schedule" if PUBLIC_SCHEDULE else "/login", status_code=303)
    response.delete_cookie(COOKIE)
    return response


@app.get("/", response_class=HTMLResponse)
def home():
    return RedirectResponse("/schedule", status_code=303)


@app.get("/admin", response_class=HTMLResponse)
def admin_panel(request: Request, semester: int | None = None, new: bool = False, notice: str = "",
                error: bool = False, credentials: HTTPBasicCredentials | None = Depends(security)):
    signed_in = _has_cookie(request)
    if not signed_in and not _valid_admin(credentials):
        return _login_redirect(request)
    semesters = store.list()
    draft = request.query_params
    if semester:
        selected = next((item for item in semesters if item.id == semester), None)
    elif "draft_start" in draft or "draft_end" in draft:
        selected = next((item for item in semesters if item.start.isoformat() == draft.get("draft_start")
                         and item.end.isoformat() == draft.get("draft_end")), None)
    else:
        selected = default_semester(semesters)
    page = web_pages.admin_page(request, semesters, None if new else selected, notice, error)
    response = _html(page)
    return response if signed_in else _start_session(request, response)


@app.get("/admin/import-status")
def admin_import_status(request: Request, credentials: HTTPBasicCredentials | None = Depends(security)):
    if not _has_cookie(request) and not _valid_admin(credentials):
        raise HTTPException(401, "Требуется вход администратора.")
    return JSONResponse(web_pages.admin_import_state(), headers={"Cache-Control": "no-store"})


@app.get("/admin/integrations-status", dependencies=[Depends(verify_credentials)])
def integrations_status():
    return JSONResponse(web_pages.integration_statuses(), headers={"Cache-Control": "no-store"})


@app.post("/update-link")
def update_link(link: str = Form(..., max_length=20000), _=Depends(verify_credentials)):
    try:
        client.auth_by_init_data(link)
        return _admin_redirect(notice="Токен Max сохранён.")
    except ValueError as exc:
        log.warning("Max отклонил авторизацию через панель")
        return _admin_redirect(notice=str(exc), error=True)
    except Exception:
        log.exception("Не удалось обновить токен Max")
        return _admin_redirect(notice="Не удалось связаться с Max. Повторите попытку позже.", error=True)


@app.post("/api/quick-sync")
def quick_sync(data: QuickSyncRequest, x_api_key: str = Header(default="")):
    if not _equals(x_api_key, sync_api_key()):
        raise HTTPException(403, "Неверный API-ключ.")
    try:
        session = client.auth_by_init_data(data.link)
        return {"status": "success", "message": "Токены обновлены", "updated_at": session["updated_at"]}
    except ValueError as exc:
        log.warning("Max отклонил авторизацию через API")
        raise HTTPException(400, str(exc)) from exc
    except Exception as exc:
        log.exception("Не удалось обновить токен Max")
        raise HTTPException(502, "Не удалось связаться с Max.") from exc


@app.post("/trigger-sync")
def trigger_sync(
    tasks: BackgroundTasks, semester_id: int | None = Form(None), start: date | None = Form(None),
    end: date | None = Form(None), sample: date | None = Form(None), link: str = Form("", max_length=20000),
    source: Literal["tstu", "max"] | None = Form(None),
    _=Depends(verify_credentials),
):
    link = link.strip()
    use_max = source == "max" or (source is None and bool(link))
    if start is None and end is None:
        selected = store.get(semester_id) if semester_id is not None else default_semester(store.list())
        if selected:
            semester_id, start, end = selected.id, selected.start, selected.end
            if sample is None:
                sample = selected.sample
    draft = {f"draft_{field}": value.isoformat() for field, value in (
        ("start", start), ("end", end), ("sample", sample),
    ) if value is not None}
    try:
        if start is None or end is None:
            raise ValueError("Укажите начало и конец семестра.")
        validate_period(start, end)
        store.check_period(semester_id, start, end)
        if use_max:
            sample = source_week(start, end, sample)
            if not link and not client.session_data.get("auth_token"):
                raise ValueError("Вставьте свежие WebAppData из Max или передайте токен через Tampermonkey.")
        else:
            sample = None
    except ValueError as exc:
        return _admin_redirect(semester_id, str(exc), error=True, draft=draft)
    if not use_max:
        if not sync_service.queue_tstu_import(semester_id, start, end):
            return _admin_redirect(semester_id, "Импорт уже выполняется или ожидает повтора.", draft=draft)
    elif sync_service.reserve_import():
        tasks.add_task(sync_service.import_semester, semester_id, start, end, sample, link)
    return _admin_redirect(semester_id, draft=draft)


@app.post("/admin/tstu/cancel")
def cancel_tstu_import(_=Depends(verify_credentials)):
    tstu_import.cancel()
    return _admin_redirect(notice="Импорт остановлен. Уже загруженное расписание сохранено.")


@app.post("/admin/google")
def configure_google(tasks: BackgroundTasks, sheet: str = Form(...),
                     credentials: UploadFile = File(...), _=Depends(verify_credentials)):
    try:
        contents = credentials.file.read(64 * 1024 + 1)
        if len(contents) > 64 * 1024:
            raise ValueError("JSON-ключ должен быть меньше 64 КБ.")
        sheets.save_config(sheet, contents)
    except ValueError as exc:
        return _admin_redirect(notice=str(exc), error=True, section="integrations")
    tasks.add_task(sync_service.publish_saved, target="Google Таблицы")
    return _admin_redirect(notice="Настройки Google Таблиц сохранены. Выгрузка выполняется отдельно.", section="integrations")


@app.post("/admin/google/disable")
def disable_google(_=Depends(verify_credentials)):
    sheets.disable()
    return _admin_redirect(notice="Экспорт в Google Таблицы отключён.", section="integrations")


@app.post("/admin/publish")
def retry_publication(tasks: BackgroundTasks, _=Depends(verify_credentials)):
    tasks.add_task(sync_service.publish_saved, True)
    return _admin_redirect(notice="Запрошено обновление из локальной базы.", section="integrations")


@app.get("/max-schedule.user.js")
def userscript():
    return FileResponse(USERSCRIPT, media_type="application/javascript; charset=utf-8")


@app.get("/favicon.png", include_in_schema=False)
@app.get("/favicon.ico", include_in_schema=False)
def favicon():
    return FileResponse(Path(__file__).with_name("favicon.png"), media_type="image/png")


@app.get("/schedule", response_class=HTMLResponse)
def public_schedule(request: Request, semester: int | None = None, entity: str = "", week: date | None = None):
    signed_in = _has_cookie(request)
    if not PUBLIC_SCHEDULE and not signed_in:
        return _login_redirect(request)
    return _html(web_pages.schedule_page(request, store.list(), semester, entity, week, signed_in, _request_target(request)))


@app.get("/admin/schedule", response_class=HTMLResponse)
def admin_schedule(request: Request):
    return RedirectResponse("/schedule" + ("?" + request.url.query if request.url.query else ""), status_code=303)


@app.get("/calendars", response_class=HTMLResponse)
def calendars_page():
    return RedirectResponse("/schedule#calendar", status_code=303)
