CSS = """
.admin { color-scheme: light; --ink: #211d35; --muted: #615a74; --paper: #fff;
  --line: #e8e3f1; --action: #5934bb; --button-text: #fff; background: #f7f5fb; }
.admin-shell { display: grid; min-height: 100vh; grid-template-columns: 244px minmax(0, 1fr); }
.admin-sidebar { background: #211937; color: #f8f3ff; padding: 30px 20px; }
.admin-brand { font-weight: 750; font-size: 19px; margin: 0 0 30px; display: flex; gap: 11px; align-items: center; }
.admin-symbol { width: 34px; height: 34px; flex: none; }
.admin .connection { display: grid; grid-template-columns: auto minmax(0, 1fr); gap: 7px 12px; }
.admin .connection dt { color: var(--muted); }
.admin .connection dd { margin: 0; }
.admin-nav { display: grid; gap: 6px; }
.admin-nav a { text-decoration: none; color: #e9defa; padding: 11px 13px; border-radius: 9px; font-weight: 600; }
.admin-nav a:hover, .admin-nav [aria-current=page] { background: #40305f; color: #fff; }
.admin main { width: 100%; max-width: 1100px; padding: 40px clamp(18px, 5vw, 62px) 60px; }
.admin header { margin-bottom: 26px; }
.admin h1 { font-size: clamp(29px, 4vw, 43px); line-height: 1.13; }
.admin h2 { font-size: 21px; letter-spacing: -.02em; }
.admin .card { border-radius: 16px; padding: clamp(17px, 3vw, 27px);
  box-shadow: 0 4px 16px #3c265208; margin-bottom: 18px; }
.admin input:not([type=checkbox]) { min-height: 44px; border-radius: 9px; padding: 9px 12px; }
.admin .button, .admin button { margin: 0; padding: 10px 16px; min-height: 44px; border-radius: 10px; }
.admin button:hover:not(:disabled), .admin .button:hover { filter: brightness(.94); }
.admin :focus-visible { outline: 3px solid #9f79f2; outline-offset: 3px; }
.admin .quiet { background: #f4eefc; border-color: #e6daf8; color: #512ca9; }
.admin .danger { background: #fff3f4; color: #951b3e; border-color: #f5cfd8; }
.admin .notice { background: #eee5ff; color: #472786; }
.admin .notice.error { background: #ffedf0; color: #92193b; }
.admin .state-pill { display: inline-block; padding: 5px 11px; border-radius: 999px;
  background: #eee5ff; color: #472786; font-size: 14px; font-weight: 650; }
.admin #import-status { --status-bg: #edf0f5; --status-ink: #3d485b; --status-accent: #66738a;
  border-top: 3px solid var(--status-accent); }
.admin #import-status[data-state=running] { --status-bg: #e5efff; --status-ink: #164a99; --status-accent: #2866cb; }
.admin #import-status[data-state=waiting] { --status-bg: #fff1d9; --status-ink: #795018; --status-accent: #a76516; }
.admin #import-status[data-state=done] { --status-bg: #e2f5eb; --status-ink: #145e43; --status-accent: #22805a; }
.admin #import-status[data-state=error] { --status-bg: #ffedf0; --status-ink: #92193b; --status-accent: #b5284f; }
.admin #import-badge { background: var(--status-bg); color: var(--status-ink); }
.admin progress { display: block; width: 100%; height: 12px; border: 0; border-radius: 99px;
  background: var(--status-bg); color: var(--status-accent); overflow: hidden; margin: 14px 0 10px; }
.admin progress::-webkit-progress-bar { background: var(--status-bg); }
.admin progress::-webkit-progress-value { background: var(--status-accent); border-radius: 99px; }
.admin progress::-moz-progress-bar { background: var(--status-accent); border-radius: 99px; }
.admin [hidden] { display: none !important; }
.admin .cards { display: grid; gap: 16px; grid-template-columns: repeat(auto-fit, minmax(min(100%, 300px), 1fr)); }
.admin .metrics { display: grid; gap: 12px; grid-template-columns: repeat(auto-fit, minmax(min(100%, 140px), 1fr)); margin: 14px 0; }
.admin .metric { background: #f8f5fd; border: 1px solid #e8dff4; border-radius: 12px; padding: 12px 15px; }
.admin .metric dt { color: var(--muted); font-size: 14px; font-weight: 600; }
.admin .metric dd { margin: 3px 0 0; font-weight: 700; }
.admin #import-metrics dd { font-size: 25px; font-variant-numeric: tabular-nums; }
.admin #import-metrics small, .admin #retry-reason { font-size: 14px; font-weight: 500; }
.admin .retry-card { background: #fff8eb; border-color: #f1dfbb; }
.admin .import-source button { display: block; margin-top: 16px; }
.admin .key-field { display: flex; gap: 8px; }
.admin .key-field button { flex: none; }
.admin .term-list { display: grid; gap: 10px; padding: 0; list-style: none; }
.admin .term-list li { border-bottom: 1px solid var(--line); padding: 11px 0; }
.admin details { border-top: 1px solid var(--line); margin: 18px 0 0; padding-top: 14px; }
.admin summary { font-weight: 650; margin-bottom: 10px; }
@media (max-width: 730px) {
  .admin-shell { display: block; }
  .admin-sidebar { padding: 16px 18px; }
  .admin-brand { margin-bottom: 12px; }
  .admin-nav { display: flex; flex-wrap: wrap; gap: 4px; }
  .admin-nav a { padding: 8px 10px; }
  .admin main { padding-top: 25px; }
}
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
async function poll() {
    try {
        const response = await fetch('/admin/import-status', {cache: 'no-store'});
        if (response.ok) render(await response.json());
    } catch {
        // Keep the last known progress while the connection recovers.
    } finally {
        setTimeout(poll, 3000);
    }
}
setTimeout(poll, 3000);
"""
