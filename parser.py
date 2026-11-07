import json
import os
import time
import urllib.parse
from datetime import datetime, timedelta
import requests

API_BASE = "https://schedule.vk-apps.com"
SESSION_FILE = "session.json"


class ScheduleClient:
    """Универсальный клиент API с автоматическим обновлением токена."""

    def __init__(self):
        self.session = requests.Session()
        self.session.headers.update({"User-Agent": "Mozilla/5.0"})
        self.session_data = self._load_session()

    def _load_session(self) -> dict:
        if os.path.exists(SESSION_FILE):
            try:
                with open(SESSION_FILE, "r", encoding="utf-8") as f:
                    return json.load(f)
            except Exception:
                return {}
        return {}

    def _save_session(self):
        with open(SESSION_FILE, "w", encoding="utf-8") as f:
            json.dump(self.session_data, f, indent=2, ensure_ascii=False)

    def auth_by_init_data(self, raw_link: str) -> dict:
        """Авторизация по ссылке / WebAppData из браузера."""
        text = raw_link.strip()
        for marker in ("#WebAppData=", "WebAppData="):
            if marker in text:
                text = text.split(marker)[1].split("&")[0]
                break
        init_data = urllib.parse.unquote(text) if "%" in text else text

        resp = self.session.post(
            f"{API_BASE}/v1/auth",
            json={"init_data": init_data, "timezone": "Europe/Moscow"},
            timeout=10
        )
        if resp.status_code != 200:
            raise Exception(f"Ошибка авторизации ({resp.status_code}): {resp.text}")

        data = resp.json()
        self.session_data = {
            "auth_token": data.get("auth_token") or data.get("token"),
            "refresh_token": data.get("refresh_token"),
            "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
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
        self.session_data.update({
            "auth_token": new_token,
            "refresh_token": data.get("refresh_token", ref_token),
            "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        })
        self._save_session()
        return new_token

    def request(self, method: str, endpoint: str, **kwargs) -> requests.Response:
        """Централизованный вызов API с авто-рефрешем при истечении токена (401)."""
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

        return resp

    def get_all_entities(self, institution_id: int, entity_name: str) -> list:
        """Пагинация списка: 'groups' или 'teachers'."""
        entities, limit, offset = [], 100, 0
        while True:
            resp = self.request("GET", f"/v1/institutions/{institution_id}/{entity_name}",
                                params={"limit": limit, "offset": offset}, timeout=10)
            if resp.status_code != 200:
                break
            batch = resp.json()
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
        return resp.json() if resp.status_code == 200 else []


client = ScheduleClient()


def _parse_schedule_days(raw_days: list, entity_type_label: str, target_name: str) -> list:
    """Разбор расписания в плоские строки для записи."""
    days_map = {0: "Пн", 1: "Вт", 2: "Ср", 3: "Чт", 4: "Пт", 5: "Сб", 6: "Вс"}
    rows = []

    for day in (raw_days or []):
        date_str = day.get("date", "")
        try:
            day_name = days_map.get(datetime.strptime(date_str, "%Y-%m-%d").weekday(), "")
        except Exception:
            day_name = ""

        for slot in (day.get("slots") or []):
            slot_num = slot.get("slot_number", "")
            t = slot.get("time") or {}
            time_str = f"{t.get('start', '')} - {t.get('end', '')}" if t.get("start") else ""

            for ev in (slot.get("events") or []):
                ev_type = (ev.get("type") or {}).get("name", "")
                rooms = [
                    f"{r.get('name', '')} ({r.get('building', {}).get('name', '')})"
                    if (r.get("building") or {}).get("name") else r.get("name", "")
                    for r in (ev.get("rooms") or [])
                ]
                teachers = [t.get("name", "") for t in (ev.get("teachers") or [])]
                groups = [g.get("name", "") for g in ((ev.get("groups") or []) + (ev.get("sub_groups") or []))]

                rows.append([
                    target_name,
                    date_str,
                    day_name,
                    slot_num,
                    time_str,
                    ev.get("name", ""),
                    ev_type,
                    ", ".join(filter(None, teachers if entity_type_label == "group" else groups)),
                    ", ".join(filter(None, rooms))
                ])
    return rows


def collect_schedule_data(institution_id: int, weeks_count: int = 2):
    """Сбор расписания всех групп и преподавателей на N недель вперед."""
    today = datetime.now()
    start_week = today - timedelta(days=today.weekday())
    date_from = start_week.strftime("%Y-%m-%d")
    date_to = (start_week + timedelta(days=(weeks_count * 7) - 1)).strftime("%Y-%m-%d")

    cur = start_week
    updated_dates = set()
    while cur <= (start_week + timedelta(days=(weeks_count * 7) - 1)):
        updated_dates.add(cur.strftime("%Y-%m-%d"))
        cur += timedelta(days=1)

    results = {"groups": [], "teachers": []}
    tasks = [
        ("groups", "group", "Преподаватель"),
        ("teachers", "teacher", "Группа")
    ]

    for api_type, entity_type, _ in tasks:
        items = client.get_all_entities(institution_id, api_type)
        all_rows = []

        for item in items:
            try:
                raw = client.get_schedule(entity_type, item["id"], date_from, date_to)
                rows = _parse_schedule_days(raw, entity_type, item["name"])

                for r in rows:
                    row_dt = datetime.strptime(r[1], "%Y-%m-%d")
                    w_start = row_dt - timedelta(days=row_dt.weekday())
                    w_end = w_start + timedelta(days=6)
                    week_label = f"{w_start.strftime('%d.%m')} — {w_end.strftime('%d.%m')}"

                    all_rows.append([week_label] + r)
            except Exception as e:
                print(f"Ошибка выгрузки {item.get('name')}: {e}")
            time.sleep(0.08)

        results[api_type] = all_rows

    return results["groups"], results["teachers"], updated_dates