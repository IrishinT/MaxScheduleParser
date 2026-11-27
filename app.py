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
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse, Response
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from pydantic import BaseModel, Field

import calendar_export
import sheets
import sync_service
import web_pages
from excel_export import build_workbook
from parser import client
from semesters import KINDS, default_semester, source_week, store, validate_period
from settings import ADMIN_USERNAME, PUBLIC_SCHEDULE, admin_password, persistent_secret, sync_api_key

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger(__name__)
COOKIE = "schedule_admin"
COOKIE_AGE = 7 * 24 * 60 * 60
USERSCRIPT = Path(__file__).with_name("Max Auto-Sync Schedule-2.0.user(1).js")


@asynccontextmanager
async def lifespan(app: FastAPI):
    store.initialize()
    admin_password()
    sync_api_key()
    persistent_secret("cookie-key")
    setup_url = os.getenv("SETUP_URL")
    app.state.setup_key = secrets.token_urlsafe(32)
    app.state.setup_expires = time.monotonic() + 3600
    if setup_url:
        log.info("Откройте панель настройки в браузере: %s/setup#%s", setup_url.rstrip("/"), app.state.setup_key)
    scheduler = sync_service.start_scheduler()
    try:
        yield
    finally:
        scheduler.shutdown(wait=False)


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
    origin = request.headers.get("Origin")
    try:
        origin_host = urlsplit(origin).netloc.lower() if origin is not None else None
    except ValueError:
        raise HTTPException(403, "Откройте форму с адреса приложения.") from None
    if request.headers.get("Sec-Fetch-Site") == "cross-site" or (
        origin_host is not None and origin_host != request.url.netloc.lower()
    ):
        raise HTTPException(403, "Откройте форму с адреса приложения.")


def verify_credentials(request: Request, credentials: HTTPBasicCredentials | None = Depends(security)):
    if request.method == "POST":
        same_origin(request)
    if _has_cookie(request) or (
        credentials and _equals(credentials.username, ADMIN_USERNAME) and _equals(credentials.password, admin_password())
    ):
        return
    raise HTTPException(401, "Требуется вход администратора.", headers={"WWW-Authenticate": "Basic"})


async def _schedule_access(request: Request, credentials: HTTPBasicCredentials | None = Depends(security)):
    if not PUBLIC_SCHEDULE:
        verify_credentials(request, credentials)


def _admin_redirect(semester_id=None, notice=None, error=False, draft=None):
    params = dict(draft or {})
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
    return HTMLResponse(web_pages.setup_page(), headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"})


@app.post("/setup")
def setup_login(request: Request, code: str = Form(...)):
    same_origin(request)
    if time.monotonic() > app.state.setup_expires or not _equals(code, app.state.setup_key):
        raise HTTPException(403, "Ссылка настройки недействительна.")
    expires = str(int(time.time()) + COOKIE_AGE)
    response = Response(status_code=204)
    response.set_cookie(COOKIE, f"{expires}.{_signature(expires)}", max_age=COOKIE_AGE,
                        httponly=True, samesite="strict", secure=request.url.scheme == "https")
    return response


@app.get("/", response_class=HTMLResponse)
def home():
    return RedirectResponse("/schedule" if PUBLIC_SCHEDULE else "/admin", status_code=303)


@app.get("/admin", response_class=HTMLResponse)
def admin_panel(request: Request, semester: int | None = None, new: bool = False, notice: str = "",
                error: bool = False, _=Depends(verify_credentials)):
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
    return HTMLResponse(page, headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"})


@app.post("/update-link")
def update_link(link: str = Form(..., max_length=20000), _=Depends(verify_credentials)):
    try:
        client.auth_by_init_data(link)
        return _admin_redirect(notice="Токен Max сохранён.")
    except ValueError as exc:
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
        raise HTTPException(400, str(exc)) from exc
    except Exception as exc:
        log.exception("Не удалось обновить токен Max")
        raise HTTPException(502, "Не удалось связаться с Max.") from exc


@app.post("/trigger-sync")
def trigger_sync(
    tasks: BackgroundTasks, semester_id: int | None = Form(None), start: date | None = Form(None),
    end: date | None = Form(None), sample: date | None = Form(None), link: str = Form("", max_length=20000),
    allow_empty_week: bool = Form(False), source: Literal["tstu", "max"] | None = Form(None),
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
    if sync_service.reserve_import():
        tasks.add_task(sync_service.import_semester, semester_id, start, end, sample, link, allow_empty_week)
    return _admin_redirect(semester_id, draft=draft)


@app.post("/admin/google")
def configure_google(tasks: BackgroundTasks, sheet: str = Form(...),
                     credentials: UploadFile = File(...), _=Depends(verify_credentials)):
    try:
        contents = credentials.file.read(64 * 1024 + 1)
        if len(contents) > 64 * 1024:
            raise ValueError("JSON-ключ должен быть меньше 64 КБ.")
        sheets.save_config(sheet, contents)
    except ValueError as exc:
        return _admin_redirect(notice=str(exc), error=True)
    tasks.add_task(sync_service.publish_saved)
    return _admin_redirect(notice="Настройки Google Таблиц сохранены.")


@app.post("/admin/google/disable")
def disable_google(_=Depends(verify_credentials)):
    sheets.disable()
    return _admin_redirect(notice="Экспорт в Google Таблицы отключён.")


@app.post("/admin/publish")
def retry_publication(tasks: BackgroundTasks, _=Depends(verify_credentials)):
    tasks.add_task(sync_service.publish_saved, True)
    return _admin_redirect(notice="Запрошено обновление из локальной базы.")


@app.get("/max-schedule.user.js")
def userscript():
    return FileResponse(USERSCRIPT, media_type="application/javascript; charset=utf-8")


@app.get("/schedule", response_class=HTMLResponse)
def public_schedule(semester: int | None = None, entity: str = "", week: date | None = None):
    if not PUBLIC_SCHEDULE:
        raise HTTPException(404, "Публичное расписание отключено.")
    return web_pages.schedule_page(store.list(), semester, entity, week, public=True)


@app.get("/admin/schedule", response_class=HTMLResponse)
def admin_schedule(semester: int | None = None, entity: str = "",
                   week: date | None = None, _=Depends(verify_credentials)):
    return web_pages.schedule_page(store.list(), semester, entity, week, public=False)


@app.get("/schedule/{semester_id}.xlsx", dependencies=[Depends(_schedule_access)])
def download_excel(semester_id: int):
    semester = store.get(semester_id)
    if not semester:
        raise HTTPException(404, "Семестр не найден.")
    return Response(build_workbook(semester).getvalue(),
                    media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="schedule-{semester.start}.xlsx"'})


@app.get("/calendars", response_class=HTMLResponse, dependencies=[Depends(_schedule_access)])
def calendars_page(request: Request):
    return web_pages.calendar_page(request, store.list())


@app.get("/calendar/{kind}/{name:path}.ics", dependencies=[Depends(_schedule_access)])
def calendar_feed(kind: str, name: str):
    if kind not in KINDS:
        raise HTTPException(404, "Календарь не найден.")
    semesters = store.list()
    names = {item for semester in semesters for item in semester.names(kind)}
    title = name if name in names else next(
        (item for item in sorted(names) if calendar_export.legacy_feed(kind, item).stem == name), None,
    )
    if title is not None:
        events = calendar_export.calendar_events(semesters, kind, title).get(title, [])
        return Response(calendar_export.as_ical(title, events), media_type="text/calendar; charset=utf-8")
    path = calendar_export.legacy_feed(kind, name)
    if path.is_file():
        return FileResponse(path, media_type="text/calendar; charset=utf-8")
    raise HTTPException(404, "Календарь не найден.")
