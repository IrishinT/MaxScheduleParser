import json
import os
import time
import urllib.parse
from datetime import date, datetime
from pathlib import Path
from threading import RLock

import requests

from semesters import CYCLE, DAY, monday, sort_templates
from settings import DATA_DIR, TZ, write_private_file

API_BASE = "https://schedule.vk-apps.com"
SESSION_FILE = Path(os.getenv("SESSION_FILE") or DATA_DIR / "session.json")


class ScheduleClient:
    """Универсальный клиент API с автоматическим обновлением токена."""

    def __init__(self):
        self.lock = RLock()
        self.session = requests.Session()
        self.session.headers.update({"User-Agent": "Mozilla/5.0"})
        self.session_data = self._load_session()

    def _load_session(self) -> dict:
        for path in (SESSION_FILE, Path("session.json")):
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
                if isinstance(data, dict):
                    return data
            except (OSError, ValueError):
                continue
        return {}

    def _save_session(self):
        write_private_file(SESSION_FILE, json.dumps(self.session_data, ensure_ascii=False))

    def auth_by_init_data(self, raw_link: str) -> dict:
        """Авторизация по ссылке / WebAppData из браузера."""
        text = raw_link.strip()
        if "WebAppData=" in text:
            text = urllib.parse.unquote(text.split("WebAppData=", 1)[1].split("&", 1)[0])
        elif "=" not in text:
            text = urllib.parse.unquote(text)
        with self.lock:
            resp = self.session.post(
                f"{API_BASE}/v1/auth",
                json={"init_data": text, "timezone": "Europe/Moscow"},
                timeout=10,
            )
            if resp.status_code != 200:
                raise ValueError(f"Max отклонил WebAppData ({resp.status_code}). Откройте мини-приложение заново.")
            data = resp.json()
            token = data.get("auth_token") or data.get("token")
            if not token:
                raise ValueError("Max не вернул токен. Проверьте WebAppData.")
            self.session_data = {
                "auth_token": token,
                "refresh_token": data.get("refresh_token"),
                "updated_at": datetime.now(TZ).strftime("%Y-%m-%d %H:%M:%S"),
            }
            self._save_session()
            return self.session_data

    def _refresh_token(self) -> str:
        ref_token = self.session_data.get("refresh_token")
        if not ref_token:
            raise Exception("Нет refresh-токена. Требуется вставить новую ссылку.")

        resp = self.session.post(
            f"{API_BASE}/v1/auth/refresh",
            json={"refresh_token": ref_token},
            timeout=10
        )
        if resp.status_code != 200:
            raise Exception("Токен устарел. Требуется повторный вход через ссылку.")

        data = resp.json()
        new_token = data.get("auth_token") or data.get("token")
        if not new_token:
            raise ValueError("Max не вернул новый токен. Вставьте свежие WebAppData.")
        self.session_data.update({
            "auth_token": new_token,
            "refresh_token": data.get("refresh_token", ref_token),
            "updated_at": datetime.now(TZ).strftime("%Y-%m-%d %H:%M:%S"),
        })
        self._save_session()
        return new_token

    def request(self, method: str, endpoint: str, **kwargs) -> requests.Response:
        """Централизованный вызов API с авто-рефрешем при истечении токена (401)."""
        with self.lock:
            return self._request(method, endpoint, **kwargs)

    def _request(self, method: str, endpoint: str, **kwargs) -> requests.Response:
        token = self.session_data.get("auth_token")
        if not token:
            raise Exception("Токен отсутствует! Выполните вход через админку.")

        headers = kwargs.pop("headers", {})
        headers["Authorization"] = f"Bearer {token}"

        url = f"{API_BASE}{endpoint}"
        resp = self.session.request(method, url, headers=headers, **kwargs)

        if resp.status_code == 401:
            headers["Authorization"] = f"Bearer {self._refresh_token()}"
            resp = self.session.request(method, url, headers=headers, **kwargs)

        if resp.status_code != 200:
            raise ValueError(f"Max не вернул расписание ({resp.status_code}). Проверьте токен и ID заведения.")
        return resp

    def get_all_entities(self, institution_id: int, entity_name: str) -> list:
        """Пагинация списка: 'groups' или 'teachers'."""
        entities, limit, offset = [], 100, 0
        while True:
            resp = self.request("GET", f"/v1/institutions/{institution_id}/{entity_name}",
                                params={"limit": limit, "offset": offset}, timeout=10)
            batch = resp.json()
            if not isinstance(batch, list):
                raise ValueError("Max вернул список групп или преподавателей в неизвестном формате.")
            if not batch:
                break
            entities.extend(batch)
            if len(batch) < limit:
                break
            offset += limit
            time.sleep(0.12)
        return entities

    def get_schedule(self, entity_type: str, entity_id: int, date_from: str, date_to: str) -> list:
        """Получение расписания для группы ('group') или преподавателя ('teacher')."""
        resp = self.request("GET", "/v1/schedules", params={
            "entity_type": entity_type,
            "entity_id": entity_id,
            "date_from": date_from,
            "date_to": date_to
        }, timeout=10)
        days = resp.json()
        if not isinstance(days, list):
            raise ValueError("Max вернул расписание в неизвестном формате.")
        return days


client = ScheduleClient()


def _parse_schedule_days(raw_days, entity_type, target_name, anchor, sample):
    for day in raw_days:
        when = date.fromisoformat(day["date"])
        if not sample <= when < sample + CYCLE:
            continue

        for slot in (day.get("slots") or []):
            slot_num = slot.get("slot_number", "")
            t = slot.get("time") or {}
            time_str = f"{t.get('start', '')} - {t.get('end', '')}" if t.get("start") else ""

            for ev in (slot.get("events") or []):
                ev_type = (ev.get("type") or {}).get("name") or ""
                rooms = [
                    f"{r.get('name', '')} ({r.get('building', {}).get('name', '')})"
                    if (r.get("building") or {}).get("name") else r.get("name", "")
                    for r in (ev.get("rooms") or [])
                ]
                teachers = [t.get("name", "") for t in (ev.get("teachers") or [])]
                groups = [g.get("name", "") for g in ((ev.get("groups") or []) + (ev.get("sub_groups") or []))]

                yield [
                    target_name,
                    (when - anchor).days % 14,
                    slot_num,
                    time_str,
                    ev.get("name") or "",
                    ev_type,
                    ", ".join(filter(None, teachers if entity_type == "group" else groups)),
                    ", ".join(filter(None, rooms))
                ]


def collect_templates(institution_id: int, start: date, sample: date, allow_empty_week: bool = False):
    anchor = monday(start)
    last = sample + CYCLE - DAY
    results = {"groups": [], "teachers": []}
    for kind, entity_type in (("groups", "group"), ("teachers", "teacher")):
        for item in client.get_all_entities(institution_id, kind):
            raw = client.get_schedule(entity_type, item["id"], sample.isoformat(), last.isoformat())
            results[kind].extend(_parse_schedule_days(raw, entity_type, item["name"], anchor, sample))
            time.sleep(0.08)
    colors = {row[1] // 7 for rows in results.values() for row in rows}
    if not colors:
        raise ValueError("За эти даты Max не вернул занятий. Выберите две учебные недели.")
    if len(colors) < 2 and not allow_empty_week:
        raise ValueError("Одна из недель пуста. Проверьте даты или разрешите импорт пустой недели.")
    return sort_templates(results)
