// ==UserScript==
// @name         Max Auto-Sync Schedule
// @namespace    http://tampermonkey.net/
// @version      2.1
// @description  Передача токена Max в приложение расписания
// @match        https://web.max.ru/*
// @noframes
// @grant        GM_xmlhttpRequest
// @grant        GM_setValue
// @grant        GM_getValue
// @grant        GM_registerMenuCommand
// @connect      *
// ==/UserScript==

(() => {
    'use strict';

    const DEFAULT_URL = 'http://localhost:8000/api/quick-sync';
    const URL_KEY = 'max_sync_backend_url';
    const API_KEY = 'max_sync_api_key';
    let lastSent = '';

    function toast(message) {
        const element = document.createElement('div');
        element.textContent = message;
        Object.assign(element.style, {
            position: 'fixed', bottom: '20px', right: '20px', zIndex: '2147483647',
            background: '#18263b', color: 'white', padding: '12px', borderRadius: '8px',
            font: '16px system-ui', maxWidth: 'min(360px, 90vw)'
        });
        document.body.append(element);
        setTimeout(() => element.remove(), 5000);
    }

    function settings() {
        return [GM_getValue(URL_KEY, DEFAULT_URL), GM_getValue(API_KEY, '')];
    }

    function sync(manual = false) {
        const [target, key] = settings();
        if (!key || key === 'my_super_secret_tampermonkey_key_999') {
            if (manual) toast('Сначала укажите API-ключ в настройках Max Schedule Sync.');
            return;
        }
        const frames = Array.from(document.querySelectorAll('iframe[src*="WebAppData="]'));
        const known = frames.find(frame => new URL(frame.src).hostname === 'schedule.vk-apps.com');
        const frame = known || (manual && frames.length === 1 ? frames[0] : null);
        if (!frame) {
            if (manual) toast('Откройте мини-приложение расписания в Max и повторите отправку.');
            return;
        }
        if (!manual && lastSent === frame.src) return;
        lastSent = frame.src;

        GM_xmlhttpRequest({
            method: 'POST',
            url: target,
            headers: {'Content-Type': 'application/json', 'X-API-Key': key},
            data: JSON.stringify({link: frame.src}),
            timeout: 15000,
            onload(response) {
                if (response.status === 200) {
                    toast('Токен Max сохранён. Запустите импорт в панели расписания.');
                } else if (response.status === 403) {
                    toast('Проверьте API-ключ в настройках Max Schedule Sync.');
                } else {
                    toast('Токен не сохранён. Откройте расписание в Max заново.');
                }
            },
            onerror: () => toast('Сервер недоступен. Проверьте адрес и повторите отправку.'),
            ontimeout: () => toast('Сервер не ответил. Повторите отправку из меню Tampermonkey.')
        });
    }

    function showSettings() {
        if (document.getElementById('max-schedule-settings')) return;
        const dialog = document.createElement('dialog');
        dialog.id = 'max-schedule-settings';
        Object.assign(dialog.style, {
            width: 'min(400px, 95vw)', padding: '20px', borderRadius: '12px',
            background: '#18263b', color: 'white', font: '16px system-ui'
        });
        dialog.innerHTML = `
            <form style="display:grid;gap:12px">
                <strong>Max Schedule Sync</strong>
                <label>Адрес API <input type="url" name="url" required style="width:100%"></label>
                <label>API-ключ <input type="password" name="key" required style="width:100%"></label>
                <div style="display:flex;gap:8px">
                    <button type="submit">Сохранить</button>
                    <button type="button">Отмена</button>
                </div>
            </form>`;
        const form = dialog.querySelector('form');
        const url = form.elements.namedItem('url');
        const key = form.elements.namedItem('key');
        [url.value, key.value] = settings();
        dialog.querySelector('button[type="button"]').onclick = () => dialog.close();
        url.oninput = () => url.setCustomValidity('');
        form.onsubmit = event => {
            event.preventDefault();
            const address = new URL(url.value);
            const local = ['localhost', '127.0.0.1', '[::1]'].includes(address.hostname);
            if ((address.protocol !== 'https:' && !(address.protocol === 'http:' && local))
                || !address.pathname.endsWith('/api/quick-sync') || address.username || address.password) {
                url.setCustomValidity('Введите адрес /api/quick-sync. Для удалённого сервера используйте HTTPS.');
                url.reportValidity();
                return;
            }
            GM_setValue(URL_KEY, address.href);
            GM_setValue(API_KEY, key.value.trim());
            dialog.close();
            lastSent = '';
            sync();
        };
        dialog.addEventListener('close', () => dialog.remove(), {once: true});
        document.body.append(dialog);
        dialog.showModal();
    }

    GM_registerMenuCommand('Настройки подключения', showSettings);
    GM_registerMenuCommand('Отправить токен расписания', () => sync(true));
    setInterval(sync, 1500);
})();
