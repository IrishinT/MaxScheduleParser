CSS = """
.site { color-scheme: light; --ink: #211d35; --muted: #615a74; --paper: #fff;
  --line: #e8e3f1; --action: #5934bb; --button-text: #fff; background: #f7f5fb;
  --red: #9b2147; --red-bg: #ffedf3; --blue: #2948a2; --blue-bg: #e8efff; }
.site-top { background: #211937; }
.site-top-inner { max-width: 1240px; margin: auto; padding: 14px 24px; display: flex; flex-wrap: wrap;
  align-items: center; gap: 10px 20px; }
.site-brand { display: inline-flex; align-items: center; gap: 9px; color: #fff; text-decoration: none;
  font-size: 17px; font-weight: 750; }
.site-brand img { flex: none; }
.site-nav { display: flex; flex: 1; flex-wrap: wrap; gap: 4px; }
.site-nav a { text-decoration: none; color: #e9defa; padding: 9px 11px; border-radius: 9px; font-weight: 600; }
.site-nav a:hover, .site-nav [aria-current=page] { background: #40305f; color: #fff; }
.site .site-top .quiet { background: #40305f; border-color: #604d81; color: #fff; }
.site main { width: 100%; max-width: 1100px; padding: 34px clamp(18px, 5vw, 62px) 60px; }
.site main.narrow { max-width: 720px; }
.site header { margin-bottom: 26px; }
.site h1 { font-size: clamp(29px, 4vw, 43px); line-height: 1.13; }
.site h2 { font-size: 21px; letter-spacing: -.02em; }
.site .card { border-radius: 16px; padding: clamp(17px, 3vw, 27px);
  box-shadow: 0 4px 16px #3c265208; margin-bottom: 18px; }
.site input:not([type=checkbox]) { min-height: 44px; border-radius: 9px; padding: 9px 12px; }
.site .button, .site button { margin: 0; padding: 10px 16px; min-height: 44px; border-radius: 10px; }
.site button:hover:not(:disabled), .site .button:hover { filter: brightness(.94); }
.site :focus-visible { outline: 3px solid #9f79f2; outline-offset: 3px; }
.site .quiet { background: #f4eefc; border-color: #e6daf8; color: #512ca9; }
.site .danger { background: #fff3f4; color: #951b3e; border-color: #f5cfd8; }
.site .notice { background: #eee5ff; color: #472786; }
.site .notice.error { background: #ffedf0; color: #92193b; }
.site .state-pill { display: inline-block; padding: 5px 11px; border-radius: 999px;
  background: #eee5ff; color: #472786; font-size: 14px; font-weight: 650; }
.site #import-status { --status-bg: #edf0f5; --status-ink: #3d485b; --status-accent: #66738a;
  border-top: 3px solid var(--status-accent); }
.site #import-status[data-state=running] { --status-bg: #e5efff; --status-ink: #164a99; --status-accent: #2866cb; }
.site #import-status[data-state=waiting] { --status-bg: #fff1d9; --status-ink: #795018; --status-accent: #a76516; }
.site #import-status[data-state=done] { --status-bg: #e2f5eb; --status-ink: #145e43; --status-accent: #22805a; }
.site #import-status[data-state=error] { --status-bg: #ffedf0; --status-ink: #92193b; --status-accent: #b5284f; }
.site #import-badge { background: var(--status-bg); color: var(--status-ink); }
.site progress { display: block; width: 100%; height: 12px; border: 0; border-radius: 99px;
  background: var(--status-bg); color: var(--status-accent); overflow: hidden; margin: 14px 0 10px; }
.site progress::-webkit-progress-bar { background: var(--status-bg); }
.site progress::-webkit-progress-value { background: var(--status-accent); border-radius: 99px; }
.site progress::-moz-progress-bar { background: var(--status-accent); border-radius: 99px; }
.site [hidden] { display: none !important; }
.site .cards { display: grid; gap: 16px; grid-template-columns: repeat(auto-fit, minmax(min(100%, 300px), 1fr)); }
.site .metrics { display: grid; gap: 12px; grid-template-columns: repeat(auto-fit, minmax(min(100%, 140px), 1fr)); margin: 14px 0; }
.site .metric { background: #f8f5fd; border: 1px solid #e8dff4; border-radius: 12px; padding: 12px 15px; }
.site .metric dt { color: var(--muted); font-size: 14px; font-weight: 600; }
.site .metric dd { margin: 3px 0 0; font-weight: 700; }
.site #import-metrics dd { font-size: 25px; font-variant-numeric: tabular-nums; }
.site #import-metrics small, .site #retry-reason { font-size: 14px; font-weight: 500; }
.site .retry-card { background: #fff8eb; border-color: #f1dfbb; }
.site .import-source button { display: block; margin-top: 16px; }
.site .key-field { display: flex; gap: 8px; }
.site .key-field button { flex: none; }
.site .integration-cards { align-items: start; grid-template-columns: repeat(2, minmax(0, 1fr)); }
.site .integration-cards form + form { margin-top: 12px; }
.site .copy-feedback { color: #145e43; font-size: 14px; margin: 0; }
.site .copy-feedback:empty { display: none; }
.site .copy-feedback[data-error] { color: #92193b; }
.site .copy-buffer { position: fixed; width: 1px; height: 1px; opacity: 0; }
.site .term-list { display: grid; gap: 10px; padding: 0; list-style: none; }
.site .term-list li { border-bottom: 1px solid var(--line); padding: 11px 0; }
.site details { border-top: 1px solid var(--line); margin: 18px 0 0; padding-top: 14px; }
.site summary { font-weight: 650; margin-bottom: 10px; }
@media (max-width: 820px) {
  .site-top-inner { padding: 12px 18px; justify-content: space-between; }
  .site-nav { order: 3; flex-basis: 100%; }
  .site-nav:empty { display: none; }
  .site-nav a { padding: 8px 10px; }
  .site main { padding-top: 25px; }
}
@media (max-width: 680px) {
  .site .integration-cards { grid-template-columns: minmax(0, 1fr); }
}
"""

INTEGRATIONS_POLL = """
async function refreshIntegrations() {
    if (!document.hidden) {
        try {
            const response = await fetch('/admin/integrations-status', {cache: 'no-store'});
            if (response.status === 401) return;
            if (response.ok) {
                const statuses = await response.json();
                for (const [name, status] of Object.entries(statuses)) {
                    const field = document.getElementById(name + '-status');
                    if (field && field.textContent !== status) field.textContent = status;
                }
            }
        } catch {
            // Keep the previous status when the server is temporarily unreachable.
        }
    }
    setTimeout(refreshIntegrations, 5000);
}
setTimeout(refreshIntegrations, 5000);
"""

COPY_FIELDS = """
const feedback = document.querySelector('#copy-feedback');
async function copyField(event) {
    const button = event.currentTarget;
    const input = document.getElementById(button.dataset.copy);
    let copied = false;
    try {
        if (navigator.clipboard) {
            await navigator.clipboard.writeText(input.value);
            copied = true;
        }
    } catch {
        // The legacy clipboard API also works for local HTTP deployments.
    }
    if (!copied) {
        const buffer = document.createElement('textarea');
        buffer.value = input.value;
        buffer.readOnly = true;
        buffer.className = 'copy-buffer';
        (button.closest('dialog[open]') || document.body).append(buffer);
        buffer.focus();
        buffer.select();
        buffer.setSelectionRange(0, buffer.value.length);
        try {
            copied = document.execCommand('copy');
        } catch {
            copied = false;
        } finally {
            buffer.remove();
            button.focus();
        }
    }
    feedback.toggleAttribute('data-error', !copied);
    feedback.textContent = copied ? 'Скопировано.' : 'Не удалось скопировать. Выделите значение и скопируйте вручную.';
}
document.querySelectorAll('[data-copy]').forEach(button => button.addEventListener('click', copyField));
"""

POLL = """
const bar = document.querySelector('#import-progress');
const statusCard = document.querySelector('#import-status');
const badge = document.querySelector('#import-badge');
const message = document.querySelector('#import-message');
const counter = document.querySelector('#import-count');
const metrics = document.querySelector('#import-metrics');
const groups = document.querySelector('#import-groups');
const total = document.querySelector('#import-total');
const retry = document.querySelector('#import-retry');
const retryTime = document.querySelector('#retry-time');
const retryReason = document.querySelector('#retry-reason');
const key = document.querySelector('#tampermonkey-key');
const toggleKey = document.querySelector('#toggle-key');
document.querySelector('#max-token').addEventListener('keydown', event => {
    if (event.key !== 'Enter') return;
    event.preventDefault();
    const maxButton = event.target.form.querySelector('button[value="max"]');
    if (!maxButton.disabled) event.target.form.requestSubmit(maxButton);
});
toggleKey.addEventListener('click', () => {
    const show = key.type === 'password';
    key.type = show ? 'text' : 'password';
    toggleKey.textContent = show ? 'Скрыть' : 'Показать';
    toggleKey.setAttribute('aria-pressed', String(show));
});
function render(status) {
    if (badge.textContent !== status.label) badge.textContent = status.label;
    statusCard.dataset.state = status.state;
    if (message.textContent !== status.detail) message.textContent = status.detail;
    message.hidden = !status.detail;
    metrics.hidden = !status.total;
    retry.hidden = !status.retry_at;
    if (status.retry_at && retryTime.textContent !== status.retry_at) {
        retryTime.textContent = status.retry_at;
        retryReason.textContent = status.reason;
    }
    bar.hidden = !status.running;
    if (status.total) {
        bar.max = status.total;
        bar.value = status.completed;
        const percentage = Math.floor(100 * status.completed / status.total) + '%';
        if (counter.textContent !== percentage) counter.textContent = percentage;
        if (groups.textContent !== String(status.completed)) groups.textContent = status.completed;
        if (total.textContent !== ' из ' + status.total) total.textContent = ' из ' + status.total;
    } else {
        bar.removeAttribute('value');
        counter.textContent = '';
    }
    document.querySelectorAll('[data-import-action]').forEach(button => button.disabled = status.running);
    document.querySelector('#cancel-import').hidden = !status.queued;
}
let pollTimer;
let pollingEnabled = true;
function schedulePoll() {
    clearTimeout(pollTimer);
    if (pollingEnabled && !document.hidden) pollTimer = setTimeout(poll, bar.hidden ? 15000 : 3000);
}
async function poll() {
    if (document.hidden) return;
    try {
        const response = await fetch('/admin/import-status', {cache: 'no-store'});
        if (response.status === 401) {
            pollingEnabled = false;
            message.hidden = false;
            message.textContent = 'Сессия истекла. Войдите снова, чтобы видеть ход загрузки.';
            return;
        }
        if (response.ok) render(await response.json());
    } catch {
        // Keep the last known progress while the connection recovers.
    } finally {
        schedulePoll();
    }
}
document.addEventListener('visibilitychange', schedulePoll);
schedulePoll();
"""
