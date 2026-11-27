from datetime import date
from html import escape
from urllib.parse import urlencode, urlsplit

import calendar_export
import admin_theme
import schedule_theme
import sheets
import sync_service
import tstu_import
from parser import client
from semesters import COLORS, DAY, KINDS, WEEK, default_semester, monday, today, week_color
from settings import (
    PUBLIC_SCHEDULE, RADICALE_PASSWORD_FILE, RADICALE_PORT, RADICALE_PUBLIC_URL, RADICALE_URL, sync_api_key,
)

CSS = """
:root {
    color-scheme: light dark;
    --bg: #f3f5f8; --paper: #fff; --ink: #18263b; --muted: #506178; --line: #dbe2ec;
    --action: #1e4a8d; --button-text: #fff; --red: #a12542; --blue: #21519a;
    --red-bg: #fce8ee; --blue-bg: #e7effc;
}
@media (prefers-color-scheme: dark) {
    :root {
        --bg: #111923; --paper: #1a2533; --ink: #eaf0f8; --muted: #a9b7ca; --line: #354457;
        --action: #a8c9ff; --button-text: #142238; --red: #ffadc1; --blue: #b4d0ff;
        --red-bg: #432435; --blue-bg: #253752;
    }
}
* { box-sizing: border-box; }
body { margin: 0; background: var(--bg); color: var(--ink); font: 16px/1.5 system-ui, sans-serif; }
main { max-width: 1040px; padding: 32px 20px 60px; margin: auto; }
main.narrow { max-width: 720px; }
header, section { margin-bottom: 20px; }
h1 { margin: 0; font-size: clamp(26px, 4vw, 39px); letter-spacing: -.035em; }
h2 { margin: 0 0 8px; font-size: 20px; }
p { margin: 6px 0 12px; }
a { color: var(--action); }
.bar, .row { display: flex; flex-wrap: wrap; gap: 12px; align-items: center; }
.bar { justify-content: space-between; }
.card { padding: 20px; background: var(--paper); border: 1px solid var(--line); border-radius: 12px; }
.muted, small { color: var(--muted); }
.fields { display: grid; grid-template-columns: repeat(auto-fit, minmax(180px, 1fr)); gap: 12px; }
.field { display: grid; gap: 5px; margin-bottom: 12px; font-weight: 600; }
.field small { font-weight: 400; }
input:not([type=checkbox]), select { width: 100%; min-width: 0; padding: 8px; font: inherit; color: inherit;
    background: var(--paper); border: 1px solid var(--line); border-radius: 7px; }
details { margin: 14px 0; }
summary { cursor: pointer; color: var(--action); }
button, .button { display: inline-block; padding: 8px 13px; font: inherit; font-weight: 600; cursor: pointer;
    color: var(--button-text); background: var(--action); border: 1px solid transparent;
    border-radius: 7px; text-decoration: none; }
button:disabled { opacity: .55; cursor: default; }
.quiet { background: transparent; color: var(--action); border-color: var(--line); }
.chip, .notice { padding: 4px 9px; border-radius: 6px; background: var(--blue-bg); color: var(--blue); }
.red, .error { background: var(--red-bg); color: var(--red); }
.notice { padding: 10px 14px; }
code { overflow-wrap: anywhere; }
"""


def e(value) -> str:
    return escape(str(value), quote=True)


ADMIN_SECTIONS = {"import": "Импорт", "semesters": "Семестры", "integrations": "Интеграции"}


def site_navigation(active, signed_in, login_next):
    links = []
    if PUBLIC_SCHEDULE or signed_in:
        links.append(("schedule", "/schedule", "Расписание"))
    if signed_in:
        links.extend((key, f"/admin?section={key}", label) for key, label in ADMIN_SECTIONS.items())
        account = '<form action="/logout" method="post"><button class="quiet">Выйти</button></form>'
    elif active != "login":
        login_url = "/login?" + urlencode({"next": login_next})
        account = f'<a class="button quiet" href="{e(login_url)}">Войти</a>'
    else:
        account = ""
    navigation = "".join(
        f'<a href="{e(url)}" {"aria-current=page" if key == active else ""}>{label}</a>'
        for key, url, label in links
    )
    home = "/schedule" if PUBLIC_SCHEDULE or signed_in else "/login"
    return f"""<div class="site-top"><div class="site-top-inner">
<a class="site-brand" href="{home}"><img src="/favicon.png" width="34" height="34" alt="">Расписание ТвГТУ</a>
<nav class="site-nav" aria-label="Разделы сайта">{navigation}</nav>
{account}
</div></div>"""


def page(title, body, *, active, signed_in=False, refresh=False, narrow=False, login_next="/schedule", styles=""):
    refresh_tag = '<meta http-equiv="refresh" content="4">' if refresh else ""
    width = ' class="narrow"' if narrow else ""
    navigation = site_navigation(active, signed_in, login_next)
    return f"""<!doctype html>
<html lang="ru">
<head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<link rel="icon" type="image/png" sizes="48x48" href="/favicon.png">
{refresh_tag}<title>{e(title)}</title><style>{CSS}{admin_theme.CSS}{styles}</style></head>
<body class="site">{navigation}<main{width}>{body}</main></body>
</html>"""


def setup_page():
    return page("Вход в панель", """
<header><h1>Вход в панель</h1></header>
<p id="setup-status">Открываем настройки…</p>
<p><a class="button quiet" href="/login?next=/admin">Войти с паролем</a></p>
<script>
const code = location.hash.slice(1);
history.replaceState(null, "", location.pathname);
const status = document.getElementById("setup-status");
if (code) {
    fetch("/setup", {method: "POST", body: new URLSearchParams({code})})
        .then(response => {
            if (!response.ok) throw new Error();
            location.replace("/admin");
        })
        .catch(() => status.textContent = "Ссылка истекла. Откройте новую ссылку из журнала или войдите с паролем.");
} else {
    status.textContent = "Откройте ссылку из журнала запуска или войдите с паролем.";
}
</script>
""", active="login", narrow=True)


def login_page(target: str, error=False):
    notice = '<p class="notice error" role="alert">Неверный логин или пароль.</p>' if error else ""
    return page("Вход", f"""
<header><h1>Вход</h1></header>
<section class="card">
    {notice}
    <form method="post" action="/login">
        <input type="hidden" name="next" value="{e(target)}">
        <label class="field">Логин<input name="username" autocomplete="username" required></label>
        <label class="field">Пароль<input name="password" type="password" autocomplete="current-password" required></label>
        <button>Войти</button>
    </form>
</section>
""", active="login", narrow=True)


def admin_import_state():
    state = sync_service.import_state.copy()
    queued = tstu_import.progress()
    if queued:
        return {**queued, "running": True, "queued": True,
                "detail": "" if queued["total"] or queued["waiting"] else queued["message"],
                "label": "Пауза перед повтором" if queued["waiting"] else "Загрузка идёт",
                "state": "waiting" if queued["waiting"] else "running"}
    if state["error"]:
        label, phase = "Ошибка", "error"
    elif state["running"]:
        label, phase = "Загрузка из Max", "running"
    elif state["message"]:
        label, phase = "Завершено", "done"
    else:
        label, phase = "Ожидание запуска", "idle"
    return {**state, "queued": False, "completed": 0, "total": 0, "label": label, "state": phase,
            "retry_at": "", "reason": "",
            "detail": state["message"] or "Выберите семестр или задайте даты, чтобы начать импорт."}


def admin_page(request, semesters, selected, notice, error):
    sections = ADMIN_SECTIONS
    section = request.query_params.get("section", "import")
    if section not in sections:
        section = "import"
    state = admin_import_state()
    saved_token = bool(client.session_data.get("auth_token"))
    links = "".join(
        f'<li class="bar"><strong>{e(item.label)}</strong>'
        f'<a class="button quiet" href="/admin?semester={item.id}">Обновить расписание</a></li>'
        for item in semesters
    )
    updated = ""
    if selected:
        stamp = date.fromisoformat(selected.updated_at[:10])
        source = "Max" if selected.sample else "Сайт ТвГТУ"
        sample_card = f'<div class="metric"><dt>Начало выборки Max</dt><dd>{selected.sample:%d.%m.%Y}</dd></div>' if selected.sample else ""
        updated = f"""<dl class="metrics">
          <div class="metric"><dt>Последний импорт</dt><dd>{stamp:%d.%m.%Y}</dd></div>
          <div class="metric"><dt>Источник</dt><dd>{source}</dd></div>{sample_card}
        </dl>"""
    displayed = f'<p class="notice{" error" if error else ""}" role="status">{e(notice)}</p>' if notice else ""
    endpoint = str(request.base_url).rstrip("/") + "/api/quick-sync"
    start = request.query_params.get("draft_start", selected.start if selected else "")
    end = request.query_params.get("draft_end", selected.end if selected else "")
    sample = request.query_params.get("draft_sample", selected.sample if selected else None)
    title = sections[section]
    explicit_semester = section == "import" and (
        "semester" in request.query_params or "new" in request.query_params or "draft_start" in request.query_params
    )
    if explicit_semester:
        title = "Обновление семестра" if selected else "Новый семестр"
        header_link = '<a class="button quiet" href="/admin?section=semesters">К списку семестров</a>'
    else:
        header_link = ""
    header = f"""
<header class="bar"><h1>{title}</h1>{header_link}</header>
{displayed}
"""
    if section == "semesters":
        body = f"""
<section class="card">
    <div class="bar"><h2>История семестров</h2><a class="button" href="/admin?new=1">Добавить семестр</a></div>
    <p class="muted">Новый период можно добавить, как только вуз опубликует его расписание. Даты разных семестров не должны пересекаться.</p>
    {f'<ul class="term-list">{links}</ul>' if links else '<p class="muted">Семестры появятся здесь после загрузки расписания.</p>'}
</section>"""
        return page(title, header + body, active=section, signed_in=True)
    if section == "import":
        amount = f'max="{state["total"]}" value="{state["completed"]}"' if state["total"] else ""
        percentage = f'{state["completed"] * 100 // state["total"]}%' if state["total"] else ""
        period_help = ("После загрузки первых занятий новый период появится в истории семестров."
                       if selected is None else "Импорт обновит расписание выбранного семестра.")
        primary_label = "Создать семестр и загрузить расписание" if selected is None else "Обновить с сайта ТвГТУ"
        choose_semester = '<a class="button quiet" href="/admin?section=semesters">Выбрать семестр</a>' if not explicit_semester else ""
        body = f"""
<section class="card" id="import-status" data-state="{state['state']}">
    <div class="bar"><h2>Ход загрузки</h2><span id="import-badge" class="state-pill" role="status">{e(state['label'])}</span></div>
    <progress id="import-progress" aria-label="Ход импорта" {amount} {'hidden' if not state['running'] else ''}></progress>
    <dl class="metrics" id="import-metrics" aria-live="polite" {'hidden' if not state['total'] else ''}>
        <div class="metric"><dt>Обработано групп</dt><dd><span id="import-groups">{state['completed']}</span><small id="import-total"> из {state['total']}</small></dd></div>
        <div class="metric"><dt>Выполнено</dt><dd id="import-count">{percentage}</dd></div>
    </dl>
    <dl id="import-retry" class="metric retry-card" role="status" {'hidden' if not state.get('retry_at') else ''}>
        <dt>Следующая попытка</dt><dd id="retry-time">{e(state.get('retry_at', ''))}</dd>
        <dd id="retry-reason" class="muted">{e(state.get('reason', ''))}</dd>
    </dl>
    <p id="import-message" class="muted" role="status" {'hidden' if not state['detail'] else ''}>{e(state['detail'])}</p>
    <form id="cancel-import" action="/admin/tstu/cancel" method="post" {'hidden' if not state['queued'] else ''}>
        <button class="danger">Остановить загрузку</button>
    </form>
</section>
<form action="/trigger-sync" method="post">
<section class="card">
    <div class="bar"><h2>Даты семестра</h2>{choose_semester}</div>
    {updated}
    <p class="muted">{period_help}</p>
        {f'<input type="hidden" name="semester_id" value="{selected.id}">' if selected else ""}
        <div class="fields">
            <label class="field">Начало семестра<input type="date" name="start" value="{e(start)}" required></label>
            <label class="field">Конец семестра<input type="date" name="end" value="{e(end)}" required></label>
        </div>
</section>
<div class="cards">
        <section class="card import-source">
            <div class="bar"><h2>Сайт ТвГТУ</h2><span class="state-pill">Основной источник</span></div>
            <p class="muted">Загружает расписание напрямую без токена. Выберите этот способ для обычного обновления.</p>
            <button name="source" value="tstu" data-import-action {'disabled' if state['running'] else ''}>{primary_label}</button>
        </section>
        <section class="card import-source">
            <div class="bar"><h2>Max</h2><span class="state-pill">Резервный источник</span></div>
            <p class="muted">Используйте, если сайт ТвГТУ недоступен.</p>
            <label class="field">Токен Max (WebAppData)
                <input type="password" name="link" id="max-token" autocomplete="off"
                    placeholder="{'Можно использовать сохранённый токен' if saved_token else 'Вставьте ссылку или WebAppData'}">
            </label>
            <label class="field">Понедельник первой недели
                <input type="date" name="sample" value="{e(sample or '')}">
                <small>Загрузим выбранную и следующую неделю. Оставьте поле пустым для автоматического выбора.</small>
            </label>
            <button class="quiet" name="source" value="max" data-import-action {'disabled' if state['running'] else ''}>Загрузить через Max</button>
        </section>
</div>
</form>
<section class="card">
    <div class="bar"><h2>Tampermonkey для Max</h2><a class="button quiet" href="/max-schedule.user.js">Установить скрипт</a></div>
    <div class="fields">
        <label class="field">Адрес API<input readonly value="{e(endpoint)}"></label>
        <div class="field">
            <label for="tampermonkey-key">API-ключ</label>
            <div class="key-field">
                <input id="tampermonkey-key" type="password" readonly value="{e(sync_api_key())}">
                <button class="quiet" type="button" id="toggle-key" aria-controls="tampermonkey-key" aria-pressed="false">Показать</button>
            </div>
        </div>
    </div>
</section>
<script>{admin_theme.POLL}</script>"""
        return page(title, header + body, active=section, signed_in=True)
    return page(title, header + integrations_cards(request), active=section, signed_in=True)


def _caldav_field(field, label, value, is_password=False):
    input_id = f"caldav-{field}"
    return f"""
<div class="field">
    <label for="{input_id}">{label}</label>
    <div class="key-field">
        <input id="{input_id}" type="{'password' if is_password else 'text'}" readonly value="{e(value)}"
               autocomplete="off" spellcheck="false">
        <button class="quiet" type="button" data-copy="{input_id}" aria-label="Скопировать: {label.lower()}">Скопировать</button>
    </div>
</div>"""


def integration_statuses():
    return {
        "radicale": sync_service.publish_state.get("Radicale", "Ожидает выгрузки") if RADICALE_URL else "Отключён",
        "google": sync_service.publish_state.get("Google Таблицы", "Ожидает выгрузки") if sheets.configured() else "Отключены",
    }


def integrations_cards(request):
    statuses = integration_statuses()
    google = sheets.configured()
    saved_sheet = sheets.saved_sheet_id()
    saved_notice = '<p class="muted">Настройки сохранены. Для повторной выгрузки ключ загружать заново не нужно.</p>' if saved_sheet else ""
    connection = ""
    if RADICALE_URL:
        server = caldav_root(request)
        try:
            password = RADICALE_PASSWORD_FILE.read_text(encoding="ascii").strip()
        except OSError:
            password = ""
        connection = (
            _caldav_field("server", "Адрес сервера", f"{server}/")
            + _caldav_field("login", "Логин", calendar_export.CALDAV_USER)
            + (_caldav_field("password", "Пароль", password, is_password=True) if password else
               '<p class="muted">Пароль CalDAV пока недоступен.</p>')
        )
        if urlsplit(server).hostname in {"localhost", "127.0.0.1", "::1"}:
            connection += '<p class="muted">Этот адрес доступен только на компьютере, где запущен Radicale.</p>'
    disable = ('<form action="/admin/google/disable" method="post">'
               '<button class="danger">Отключить Google Таблицы</button></form>') if google else ""
    return f"""
<div class="cards integration-cards">
    <section class="card">
        <h2>Radicale</h2><p class="state-pill" id="radicale-status" role="status">{e(statuses["radicale"])}</p>
        <p class="muted">Используйте эти данные при добавлении аккаунта CalDAV в календарном приложении.</p>
        {connection}
        {'<p><a class="button quiet" href="/schedule#calendar">Календарь расписания</a></p>' if RADICALE_URL else ""}
        <p id="copy-feedback" class="copy-feedback" role="status"></p>
    </section>
    <section class="card">
        <h2>Google Таблицы</h2><p class="state-pill" id="google-status" role="status">{e(statuses["google"])}</p>
        {saved_notice}
        <p class="muted">Дайте сервисному аккаунту право редактировать таблицу, затем загрузите его JSON-ключ.</p>
        <form action="/admin/google" method="post" enctype="multipart/form-data">
            <label class="field">Ссылка на таблицу или ID<input name="sheet" value="{e(saved_sheet)}" required></label>
            <label class="field">JSON-ключ<input type="file" name="credentials" accept=".json,application/json" required></label>
            <button>Сохранить и выгрузить</button>
        </form>
        {disable}
    </section>
</div>
<form action="/admin/publish" method="post"><button class="quiet">Повторить выгрузку из базы</button></form>
<script>{admin_theme.COPY_FIELDS}{admin_theme.INTEGRATIONS_POLL}</script>
"""


def _query(path, semester_id, entity="", week=None):
    data = {"semester": semester_id}
    if entity:
        data["entity"] = entity
    if week:
        data["week"] = week.isoformat()
    return f"{path}?{urlencode(data)}"


WEEKDAYS = ("Понедельник", "Вторник", "Среда", "Четверг", "Пятница", "Суббота", "Воскресенье")
LESSON_KINDS = {"лекц": "lecture", "практи": "practice", "лаборатор": "lab", "экзам": "exam",
                "зачёт": "exam", "зачет": "exam", "семинар": "seminar"}


def _lesson_card(row, kind):
    _, _, _, _, slot, span, subject, lesson_type, other, room, _ = row
    badge_kind = next((style for key, style in LESSON_KINDS.items() if key in (lesson_type or "").casefold()), "other")
    badge = f'<span class="lesson-tag" data-kind="{badge_kind}">{e(lesson_type)}</span>' if lesson_type else ""
    number = f'<small>{e(slot)} пара</small>' if slot else ""
    fields = "".join(
        f'<div><dt>{label}</dt><dd>{e(value)}</dd></div>'
        for label, value in (("Преподаватель" if kind == "groups" else "Группа", other), ("Аудитория", room)) if value
    )
    metadata = f'<dl class="lesson-meta">{fields}</dl>' if fields else ""
    return f"""<article class="card schedule-lesson">
<div><strong class="lesson-time">{e(span or 'Время не указано')}</strong>{number}</div>
<div>{badge}<h3 class="lesson-subject">{e(subject or 'Занятие')}</h3></div>{metadata}
</article>"""


def _calendar_dialog(request, kind, name, signed_in):
    collection = calendar_export.calendar_id(kind, name)
    url = f"{caldav_root(request)}/{calendar_export.CALDAV_USER}/{collection}/"
    credentials = '<p><a href="/admin?section=integrations">Логин и пароль CalDAV</a></p>' if signed_in else ""
    return f"""
<dialog id="schedule-calendar" class="card schedule-dialog" aria-labelledby="calendar-title">
    <form method="dialog" class="bar"><h2 id="calendar-title">Подключить календарь</h2><button class="quiet">Закрыть</button></form>
    <p><strong>{e(name)}</strong></p>
    <p class="muted">Добавьте этот адрес в календарном приложении как календарь CalDAV.</p>
    {_caldav_field("collection", "Адрес календаря", url)}
    {credentials}
    <p id="copy-feedback" class="copy-feedback" role="status"></p>
</dialog>
<script>{admin_theme.COPY_FIELDS}{schedule_theme.CALENDAR}</script>"""


def schedule_page(request, semesters, semester_id, entity, week, signed_in, login_next="/schedule"):
    selected = next((item for item in semesters if item.id == semester_id), None) or default_semester(semesters)
    header = '<header><h1>Расписание</h1></header>'
    if not selected:
        loading = bool(tstu_import.status())
        message = ("Расписание загружается с сайта ТвГТУ. Первые группы появятся здесь по мере загрузки."
                   if loading else "Расписание появится после импорта семестра.")
        return page("Расписание", header + f'<p class="card">{message}</p>', active="schedule",
                    signed_in=signed_in, refresh=loading, login_next=login_next)
    progress = ('<p class="notice">Импорт продолжается. Здесь уже доступны загруженные группы.</p>'
                if tstu_import.status(selected.id) else "")

    entries = {kind: selected.names(kind) for kind in KINDS}
    kind, _, name = entity.partition(":")
    if kind not in entries or name not in entries[kind]:
        kind, name = next(((key, names[0]) for key, names in entries.items() if names), ("groups", ""))
    entity = f"{kind}:{name}" if name else ""
    calendar_button = ""
    calendar_dialog = ""
    if name and RADICALE_URL:
        calendar_button = '<button class="quiet" type="button" id="open-calendar">Подключить календарь</button>'
        calendar_dialog = _calendar_dialog(request, kind, name, signed_in)
    header = f'<header class="bar"><h1>Расписание</h1>{calendar_button}</header>{progress}'
    options = "".join(
        f'<optgroup label="{label}">' + "".join(
            f'<option value="{e(key + ":" + item)}" {"selected" if key == kind and item == name else ""}>'
            f'{e(item)}</option>' for item in entries[key]
        ) + '</optgroup>'
        for key, label in (("groups", "Группы"), ("teachers", "Преподаватели")) if entries[key]
    )
    term_options = "".join(
        f'<option value="{item.id}" {"selected" if item.id == selected.id else ""}>{e(item.label)}</option>'
        for item in semesters
    )
    week = monday(min(selected.end, max(selected.start, week or today())))
    start, end = monday(selected.start), monday(selected.end)
    path = "/schedule"
    previous = f'<a class="button quiet" href="{e(_query(path, selected.id, entity, week - WEEK))}">← Предыдущая</a>' if week > start else ""
    following = f'<a class="button quiet" href="{e(_query(path, selected.id, entity, week + WEEK))}">Следующая →</a>' if week < end else ""
    filters = f"""
<form class="card schedule-filter" id="schedule-filters" action="{path}">
<div class="fields schedule-filter-fields">
    <label class="field">Семестр<select name="semester">{term_options}</select></label>
    <label class="field" id="entity-fallback">Группа или преподаватель<select name="entity">{options}</select></label>
    <div class="field schedule-search" id="entity-search" hidden>
        <label for="entity-query">Поиск группы или преподавателя</label>
        <input type="search" id="entity-query" placeholder="Введите группу или фамилию" autocomplete="off"
               role="combobox" aria-expanded="false" aria-controls="entity-results" aria-autocomplete="list">
        <ul id="entity-results" class="schedule-results" role="listbox" aria-label="Результаты поиска" hidden></ul>
    </div>
</div>
<div class="row"><button>Показать</button></div>
</form>
"""
    color = week_color(selected.start, week)
    visible_end = min(selected.end, week + 6 * DAY)
    days = {}
    for row in selected.rows(kind, week, visible_end, name):
        days.setdefault(row[2], []).append(row)
    sections = []
    for index, label in enumerate(WEEKDAYS):
        day = week + index * DAY
        lessons = "".join(_lesson_card(row, kind) for row in days.get(day.isoformat(), []))
        empty_label = "Занятий нет" if selected.start <= day <= selected.end else "Вне семестра"
        content = f'<div class="schedule-lessons">{lessons}</div>' if lessons else (
            f'<div class="schedule-day-empty"><p class="muted">{empty_label}</p></div>')
        sections.append(f'''<section class="schedule-day">
<div class="schedule-day-head"><h2>{label}</h2><time datetime="{day}">{day:%d.%m}</time></div>{content}</section>''')
    palette = "red" if color == COLORS[0] else "blue"
    return page("Расписание", header + filters + f"""
<section class="schedule-board" data-week="{palette}" aria-label="{color.capitalize()} неделя">
<div class="bar schedule-week">
    <h2>С {max(week, selected.start):%d.%m} по {visible_end:%d.%m.%Y}</h2>
    <nav class="row" aria-label="Недели">{previous}{following}</nav>
</div><div class="schedule-days">{''.join(sections)}</div>
</section>
<script>{schedule_theme.FILTERS}</script>{calendar_dialog}""", active="schedule", signed_in=signed_in,
                login_next=login_next, styles=schedule_theme.CSS)


def caldav_root(request):
    if RADICALE_PUBLIC_URL:
        return RADICALE_PUBLIC_URL
    host = request.url.hostname or "localhost"
    if ":" in host:
        host = f"[{host}]"
    return f"http://{host}:{RADICALE_PORT}"
