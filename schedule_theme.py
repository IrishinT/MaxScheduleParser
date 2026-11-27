CSS = """
.site .schedule-filter { position: relative; }
.site .schedule-filter-fields { grid-template-columns: minmax(0, 1fr) minmax(0, 1.6fr); }
.schedule-search { position: relative; }
.schedule-results { position: absolute; z-index: 3; top: 100%; left: 0; right: 0; margin: 4px 0 0; padding: 5px;
  border: 1px solid var(--line); border-radius: 11px; background: var(--paper);
  box-shadow: 0 12px 28px #21193724; list-style: none; max-height: 250px; overflow-y: auto; }
.schedule-results li { padding: 8px 10px; border-radius: 7px; cursor: pointer; }
.schedule-results [aria-selected=true] { background: #eee5ff; color: #472786; }
.schedule-results small { display: block; font-weight: 400; }
.schedule-board[data-week=red] { --week-ink: #921b38; --week-tint: #fff0f2; --week-line: #f0c5cd; }
.schedule-board[data-week=blue] { --week-ink: #184b90; --week-tint: #edf5ff; --week-line: #c6daf5; }
.schedule-week { margin: 24px 0 16px; padding: 14px 18px; border: 1px solid var(--week-line);
  border-inline-start: 4px solid var(--week-ink); border-radius: 12px;
  background: var(--week-tint); color: var(--week-ink); }
.schedule-week h2 { margin: 0; }
.site .schedule-week .button { background: white; border-color: var(--week-line); color: var(--week-ink); }
.site .schedule-week .button:hover { background: var(--week-tint); border-color: var(--week-ink); }
.schedule-days { display: grid; gap: 24px; }
.schedule-day { margin: 0; }
.schedule-day-head { display: flex; flex-wrap: wrap; align-items: baseline; gap: 4px 12px; margin-bottom: 10px;
  padding: 8px 14px; border-radius: 10px; background: var(--week-tint); color: var(--week-ink); }
.schedule-day-head h2 { margin: 0; }
.schedule-day-head time { font-variant-numeric: tabular-nums; }
.schedule-day-empty { padding: 0 14px; }
.schedule-day-empty p { margin: 0; }
.schedule-lessons { display: grid; gap: 10px; }
.site .schedule-lesson { display: grid; grid-template-columns: minmax(130px, .7fr) minmax(0, 2fr) minmax(0, 1.3fr);
  gap: 16px; align-items: start; padding: 16px 18px; margin: 0;
  background: white; border-color: var(--week-line); }
.lesson-time { display: block; color: var(--week-ink); font-size: 19px; font-weight: 750; font-variant-numeric: tabular-nums; }
.lesson-subject { margin: 4px 0 0; font-size: 17px; line-height: 1.35; overflow-wrap: anywhere; }
.lesson-tag { display: inline-block; border-radius: 7px; padding: 3px 8px; background: #edf0f5;
  color: #3d485b; font-weight: 650; font-size: 13px; }
.lesson-tag[data-kind=lecture] { background: #eee5ff; color: #472786; }
.lesson-tag[data-kind=practice] { background: #e2f5eb; color: #145e43; }
.lesson-tag[data-kind=lab] { background: #e5efff; color: #164a99; }
.lesson-tag[data-kind=exam] { background: #ffedf0; color: #92193b; }
.lesson-tag[data-kind=seminar] { background: #fff1d9; color: #795018; }
.lesson-meta { display: grid; gap: 7px; margin: 0; padding-left: 14px; border-left: 1px solid var(--line); }
.lesson-meta dt { color: var(--muted); font-size: 13px; }
.lesson-meta dd { margin: 0; font-size: 14px; overflow-wrap: anywhere; }
.site .schedule-dialog { width: min(480px, calc(100% - 32px)); max-height: calc(100% - 32px); margin: auto;
  border: 1px solid var(--line); color: var(--ink); background: var(--paper); }
.schedule-dialog::backdrop { background: #21193785; }
@media (max-width: 650px) {
  .site .schedule-filter-fields { grid-template-columns: 1fr; }
  .site .schedule-lesson { grid-template-columns: minmax(0, 1fr); gap: 10px; }
  .lesson-meta { border-left: 0; border-top: 1px solid var(--line); padding: 8px 0 0;
    grid-template-columns: repeat(auto-fit, minmax(min(100%, 125px), 1fr)); }
}
"""

FILTERS = r"""
const form = document.querySelector('#schedule-filters');
const semester = form.elements.semester;
const entity = form.elements.entity;
const search = document.querySelector('#entity-search');
const input = document.querySelector('#entity-query');
const results = document.querySelector('#entity-results');
const entries = [...entity.options].filter(option => option.value);
const normalize = value => value.toLocaleLowerCase('ru').replaceAll('ё', 'е').trim();
const params = new URLSearchParams(location.search);
const storageKey = 'schedule.preferences';
try {
    if (params.has('semester') || params.has('entity')) {
        localStorage.setItem(storageKey, JSON.stringify({semester: semester.value, entity: entity.value}));
    } else if (!params.has('week')) {
        const saved = JSON.parse(localStorage.getItem(storageKey) || 'null');
        if (saved && [...semester.options].some(option => option.value === saved.semester)) {
            if (saved.semester !== semester.value || saved.entity !== entity.value) {
                const target = new URLSearchParams({semester: saved.semester, entity: saved.entity || ''});
                location.replace('/schedule?' + target + location.hash);
            }
        }
    }
} catch {
    // Search and navigation still work if storage is unavailable.
}
let matches = [];
let active = -1;
function closeResults() {
    results.hidden = true;
    input.setAttribute('aria-expanded', 'false');
    input.removeAttribute('aria-activedescendant');
}
function activate(index) {
    active = index;
    const item = results.children[index];
    [...results.children].forEach((row, i) => row.setAttribute('aria-selected', String(i === index)));
    input.setAttribute('aria-activedescendant', item.id);
    item.scrollIntoView({block: 'nearest'});
}
function choose(option) {
    entity.value = option.value;
    input.value = option.text;
    input.setCustomValidity('');
    closeResults();
}
function showResults() {
    const words = normalize(input.value).split(/\s+/);
    matches = entries.filter(option => words.every(word => normalize(option.text).includes(word)));
    active = -1;
    results.replaceChildren();
    matches.slice(0, 15).forEach((option, index) => {
        const item = document.createElement('li');
        item.id = 'entity-option-' + index;
        item.setAttribute('role', 'option');
        item.setAttribute('aria-selected', 'false');
        item.textContent = option.text;
        const kind = document.createElement('small');
        kind.textContent = option.parentElement.label;
        item.append(kind);
        item.addEventListener('mousedown', event => event.preventDefault());
        item.addEventListener('click', () => choose(option));
        results.append(item);
    });
    if (!matches.length) {
        const item = document.createElement('li');
        item.setAttribute('role', 'option');
        item.setAttribute('aria-disabled', 'true');
        item.textContent = 'Совпадений нет';
        results.append(item);
    }
    results.hidden = false;
    input.setAttribute('aria-expanded', 'true');
    input.removeAttribute('aria-activedescendant');
}
input.value = entity.selectedOptions[0]?.text || '';
search.hidden = false;
document.querySelector('#entity-fallback').hidden = true;
input.addEventListener('focus', () => input.select());
input.addEventListener('input', () => {
    input.setCustomValidity('');
    showResults();
});
input.addEventListener('keydown', event => {
    if (event.key === 'Escape') {
        closeResults();
    } else if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
        event.preventDefault();
        if (results.hidden) showResults();
        const limit = Math.min(matches.length, 15);
        if (limit) activate(active < 0 ? (event.key === 'ArrowDown' ? 0 : limit - 1)
            : (active + (event.key === 'ArrowDown' ? 1 : -1) + limit) % limit);
    } else if (event.key === 'Enter' && !results.hidden && active >= 0) {
        event.preventDefault();
        choose(matches[active]);
    }
});
input.addEventListener('blur', closeResults);
form.addEventListener('submit', event => {
    if (input.value === entity.selectedOptions[0]?.text) return;
    const exact = entries.find(option => normalize(option.text) === normalize(input.value));
    if (exact) {
        choose(exact);
        return;
    }
    event.preventDefault();
    input.setCustomValidity('Выберите группу или преподавателя из результатов поиска.');
    input.reportValidity();
});
semester.addEventListener('change', () => {
    input.setCustomValidity('');
    input.value = entity.selectedOptions[0]?.text || '';
    form.requestSubmit();
});
"""

CALENDAR = """
const calendar = document.querySelector('#schedule-calendar');
const calendarButton = document.querySelector('#open-calendar');
calendarButton.addEventListener('click', () => calendar.showModal());
if (location.hash === '#calendar') calendar.showModal();
"""
