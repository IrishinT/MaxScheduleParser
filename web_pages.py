from datetime import date
from html import escape
from urllib.parse import quote, urlencode

import calendar_export
import sheets
import sync_service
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
.week { margin: 22px 0 14px; }
.days { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 250px), 1fr)); gap: 12px; }
.day { margin: 0; }
.day h2 { font-size: 16px; }
.lesson { padding: 10px 0; border-top: 1px solid var(--line); }
.lesson small, .lesson strong { display: block; }
.calendar-list { padding: 0; list-style: none; }
.calendar-list li { padding: 7px 0; border-top: 1px solid var(--line); overflow-wrap: anywhere; }
.calendar-list a { margin-right: 6px; }
code { overflow-wrap: anywhere; }
"""


def e(value) -> str:
    return escape(str(value), quote=True)


def page(title, body, refresh=False, narrow=False):
    refresh_tag = '<meta http-equiv="refresh" content="4">' if refresh else ""
    width = ' class="narrow"' if narrow else ""
    return f"""<!doctype html>
<html lang="ru">
<head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
{refresh_tag}<title>{e(title)}</title><style>{CSS}</style></head>
<body><main{width}>{body}</main></body>
</html>"""


def setup_page():
    return page("Вход в панель", """
<header><h1>Вход в панель</h1></header>
<p id="setup-status">Открываем настройки…</p>
<p><a href="/admin">Войти с паролем</a></p>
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
""", narrow=True)


def admin_page(request, semesters, selected, notice, error):
    state = sync_service.import_state.copy()
    saved_token = bool(client.session_data.get("auth_token"))
    google = sheets.configured()
    links = " · ".join(
        f'<a href="/admin?semester={item.id}" {"aria-current=true" if selected and item.id == selected.id else ""}>'
        f'{e(item.label)}</a>'
        for item in semesters
    )
    history = f'<p>{links}</p><a href="/admin?new=1">Добавить семестр</a>' if semesters else ""
    schedule_query = f'?semester={selected.id}' if selected else ""
    updated = ""
    allow_empty = ""
    if selected:
        stamp = date.fromisoformat(selected.updated_at[:10])
        source = f"Max · учебные недели с {selected.sample:%d.%m.%Y}" if selected.sample else "Сайт ТвГТУ"
        updated = f'<p class="muted">Последний импорт {stamp:%d.%m.%Y} · {source}</p>'
        offsets = {row[1] // 7 for kind in KINDS for row in selected.templates[kind]}
        allow_empty = "checked" if len(offsets) == 1 else ""
    export_links = ""
    if selected:
        export_links = (
            f'<a href="/schedule/{selected.id}.xlsx">Скачать Excel</a>'
            ' <a href="/calendars">Календари</a>'
        )
    displayed = f'<p class="notice{" error" if error else ""}" role="status">{e(notice)}</p>' if notice else ""
    if state["message"]:
        displayed += f'<p class="notice{" error" if state["error"] else ""}" role="status">{e(state["message"])}</p>'
    caldav = sync_service.publish_state.get("Radicale", "Ожидает импорта") if RADICALE_URL else "Отключён"
    google_status = sync_service.publish_state.get("Google Таблицы", "Ожидает выгрузки") if google else "Отключён"
    caldav_password = ""
    if RADICALE_URL:
        try:
            caldav_password = RADICALE_PASSWORD_FILE.read_text(encoding="ascii").strip()
        except OSError:
            pass
    caldav_connection = (
        f'<p>Сервер <code>{e(caldav_root(request))}/</code> · '
        f'логин <code>{calendar_export.CALDAV_USER}</code> · пароль <code>{e(caldav_password)}</code></p>'
        if caldav_password else ""
    )
    disable_google = (
        '<form action="/admin/google/disable" method="post"><button class="quiet">Отключить Google Таблицы</button></form>'
        if google else ""
    )
    endpoint = str(request.base_url).rstrip("/") + "/api/quick-sync"
    start = request.query_params.get("draft_start", selected.start if selected else "")
    end = request.query_params.get("draft_end", selected.end if selected else "")
    sample = request.query_params.get("draft_sample", selected.sample if selected else None)
    body = f"""
<header class="bar"><h1>Управление расписанием</h1>
<a href="{'/schedule' if PUBLIC_SCHEDULE else '/admin/schedule'}{schedule_query}">Посмотреть расписание</a></header>
{displayed}
<section class="card">
    <h2>{'Обновить семестр' if selected else 'Импортировать семестр'}</h2>
    {history}
    {updated}
    <p class="muted">Укажите даты семестра, чей шаблон опубликован на сайте ТвГТУ.</p>
    <form action="/trigger-sync" method="post">
        {f'<input type="hidden" name="semester_id" value="{selected.id}">' if selected else ""}
        <div class="fields">
            <label class="field">Начало семестра<input type="date" name="start" value="{e(start)}" required></label>
            <label class="field">Конец семестра<input type="date" name="end" value="{e(end)}" required></label>
        </div>
        <div class="row"><button name="source" value="tstu" {'disabled' if state['running'] else ''}>Загрузить с сайта ТвГТУ</button>{export_links}</div>
        <details>
            <summary>Резервная загрузка через Max</summary>
            <label class="field">Токен Max (WebAppData)
                <input type="password" name="link" autocomplete="off"
                    placeholder="{'Можно использовать сохранённый токен' if saved_token else 'Вставьте ссылку или WebAppData'}">
            </label>
            <label class="field">Понедельник первой недели
                <input type="date" name="sample" value="{e(sample or '')}">
                <small>Загрузим выбранную и следующую неделю. Оставьте поле пустым для автоматического выбора.</small>
            </label>
            <label><input type="checkbox" name="allow_empty_week" value="true" {allow_empty}> Разрешить одну пустую неделю</label>
            <p><button class="quiet" name="source" value="max" {'disabled' if state['running'] else ''}>Загрузить через Max</button></p>
            <details><summary>Tampermonkey</summary>
                <p><a href="/max-schedule.user.js">Установить скрипт</a></p>
                <label class="field">Адрес API<input readonly value="{e(endpoint)}"></label>
                <label class="field">API-ключ<input readonly value="{e(sync_api_key())}"></label>
            </details>
        </details>
    </form>
</section>
<section class="card">
    <h2>Календари и Google Таблицы</h2>
    <p>Radicale · {e(caldav)}</p>
    {f'<details><summary>Подключение CalDAV</summary>{caldav_connection}</details>' if caldav_connection else ""}
    <p>Google Таблицы · {e(google_status)}</p>
    <details>
        <summary>Настроить Google Таблицы</summary>
        <p class="muted">Предоставьте сервисному аккаунту доступ редактора к таблице и загрузите его JSON-ключ.</p>
        <form action="/admin/google" method="post" enctype="multipart/form-data">
            <label class="field">Ссылка на таблицу или ID<input name="sheet" required></label>
            <label class="field">JSON-ключ<input type="file" name="credentials" accept=".json,application/json" required></label>
            <button>Сохранить и выгрузить</button>
        </form>
        {disable_google}
    </details>
    <form action="/admin/publish" method="post"><button class="quiet">Повторить выгрузку из базы</button></form>
</section>
"""
    return page("Управление расписанием", body, refresh=state["running"], narrow=True)


def _query(path, semester_id, entity="", week=None):
    data = {"semester": semester_id}
    if entity:
        data["entity"] = entity
    if week:
        data["week"] = week.isoformat()
    return f"{path}?{urlencode(data)}"


def schedule_page(semesters, semester_id, entity, week, public):
    selected = next((item for item in semesters if item.id == semester_id), None) or default_semester(semesters)
    header = '<header class="bar"><h1>Расписание</h1>'
    header += '<nav class="row"><a href="/calendars">Календари</a><a href="/admin">Управление</a></nav></header>'
    if not selected:
        return page("Расписание", header + '<p class="card">Расписание появится после импорта семестра.</p>')

    entries = {kind: selected.names(kind) for kind in KINDS}
    kind, _, name = entity.partition(":")
    if kind not in entries or name not in entries[kind]:
        kind, name = next(((key, names[0]) for key, names in entries.items() if names), ("groups", ""))
    entity = f"{kind}:{name}" if name else ""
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
    path = "/schedule" if public else "/admin/schedule"
    previous = f'<a class="button quiet" href="{e(_query(path, selected.id, entity, week - WEEK))}">← Предыдущая</a>' if week > start else ""
    following = f'<a class="button quiet" href="{e(_query(path, selected.id, entity, week + WEEK))}">Следующая →</a>' if week < end else ""
    filters = f"""
<form class="card" action="{path}">
<div class="fields">
    <label class="field">Семестр<select name="semester">{term_options}</select></label>
    <label class="field">Группа или преподаватель<select name="entity">{options}</select></label>
    <label class="field">Дата в нужной неделе<input type="date" name="week" value="{max(week, selected.start)}"></label>
</div>
<div class="row"><button>Показать</button><a href="/schedule/{selected.id}.xlsx">Скачать семестр в Excel</a></div>
</form>
"""
    color = week_color(selected.start, week)
    visible_end = min(selected.end, week + 6 * DAY)
    days = {}
    for row in selected.rows(kind, week, visible_end, name):
        days.setdefault(row[2], []).append(row)
    sections = []
    for when, rows in days.items():
        lessons = []
        for _, _, _, _, slot, span, subject, lesson_type, other, room, _ in rows:
            duration = " · ".join(str(value) for value in (f"{slot} пара" if slot else "", span) if value)
            info = " · ".join(value for value in (lesson_type, other, room) if value)
            lessons.append(f'<div class="lesson"><small>{e(duration)}</small><strong>{e(subject)}</strong><small>{e(info)}</small></div>')
        sections.append(f'<section class="day card"><h2>{e(rows[0][3])}, {date.fromisoformat(when):%d.%m}</h2>{"".join(lessons)}</section>')
    results = "".join(sections) or '<p class="card">На этой неделе занятий нет.</p>'
    red = " red" if color == COLORS[0] else ""
    return page("Расписание", header + filters + f"""
<div class="bar week">
    <h2>{max(week, selected.start):%d.%m} – {visible_end:%d.%m.%Y} <span class="chip{red}">{color} неделя</span></h2>
    <nav class="row" aria-label="Недели">{previous}{following}</nav>
</div><div class="days">{results}</div>""")


def caldav_root(request):
    if RADICALE_PUBLIC_URL:
        return RADICALE_PUBLIC_URL
    host = request.url.hostname or "localhost"
    if ":" in host:
        host = f"[{host}]"
    return f"http://{host}:{RADICALE_PORT}"


def calendar_page(request, semesters):
    blocks = []
    for kind, label in (("groups", "Группы"), ("teachers", "Преподаватели")):
        names = sorted({name for semester in semesters for name in semester.names(kind)}, key=str.casefold)
        links = []
        for name in names:
            collection = calendar_export.calendar_id(kind, name)
            caldav = f'{caldav_root(request)}/{calendar_export.CALDAV_USER}/{collection}/'
            caldav_link = f' · <a href="{e(caldav)}">CalDAV</a>' if RADICALE_URL else ""
            links.append(f'<li>{e(name)} · <a href="/calendar/{kind}/{quote(name, safe="")}.ics">ICS</a>{caldav_link}</li>')
        blocks.append(f'<section class="card"><h2>{label}</h2><ul class="calendar-list">{"".join(links) or "<li>Пока пусто</li>"}</ul></section>')
    schedule = "/schedule" if PUBLIC_SCHEDULE else "/admin/schedule"
    return page("Календари", f"""
<header class="bar"><h1>Календари</h1><a href="{schedule}">Расписание</a></header>
<label class="field">Найти группу или преподавателя<input id="search" type="search"></label>
{''.join(blocks)}
<script>
const search = document.getElementById("search");
search.addEventListener("input", () => {{
    const query = search.value.trim().toLocaleLowerCase();
    document.querySelectorAll(".calendar-list li").forEach(item => {{
        item.hidden = !item.textContent.toLocaleLowerCase().includes(query);
    }});
}});
</script>""", narrow=True)
