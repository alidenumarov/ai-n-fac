/* Интерфейс Model Scout. Обычный JS без сборки: всё состояние приходит из API. */
'use strict';

const $ = selector => document.querySelector(selector);
const esc = value => String(value ?? '').replace(/[&<>"']/g,
  char => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[char]));
const pct = (value, digits = 0) => `${(value * 100).toFixed(digits)}%`;
const usd = value => value >= 100 ? `$${Math.round(value).toLocaleString('ru-RU')}` : `$${value.toFixed(value < 1 ? 3 : 2)}`;
const num = value => Number(value).toLocaleString('ru-RU', {maximumFractionDigits: 0});

const state = {
  tab: 'bench', models: [], bench: null, twist: null, arena: null,
  sort: {key: 'accuracy', dir: -1}, battle: null, reveal: null, pairs: null,
};
const rendered = new Map();

function setHTML(selector, html) {   // перерисовываем только то, что изменилось: не сбиваем прокрутку
  if (rendered.get(selector) === html) return;
  rendered.set(selector, html);
  $(selector).innerHTML = html;
}

async function api(path, options = {}) {
  const init = {...options};
  if (init.body && typeof init.body !== 'string') {
    init.body = JSON.stringify(init.body);
    init.headers = {'Content-Type': 'application/json'};
  }
  const response = await fetch(`/v1${path}`, init);
  if (response.status === 204) return null;
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    const detail = typeof data.detail === 'string' ? data.detail : JSON.stringify(data.detail ?? data);
    throw Object.assign(new Error(detail), {status: response.status});
  }
  return data;
}

/* ---------- общее: вкладки, статус кода, опрос сервера ---------- */

const TASKS = {
  bench: {file: 'app/services/metrics.py', test: 'tests/test_task1_metrics.py', all: ['cost_usd', 'pareto_front']},
  twist: {file: 'app/services/twist.py', test: 'tests/test_task2_twist.py', all: ['is_saturated', 'recital_rate']},
  arena: {file: 'app/services/elo.py', test: 'tests/test_task3_elo.py', all: ['expected_score', 'update']},
};

function todoBanner(tab) {
  const task = TASKS[tab];
  const todo = state[tab]?.todo ?? task.all;
  if (!todo.length) {
    return `<div class="todo ok"><b>✓ Код задачи работает.</b><span>Для уверенности: <code>uv run pytest ${task.test}</code></span></div>`;
  }
  const names = todo.map(name => `<code>${esc(name)}</code>`).join(', ');
  return `<div class="todo"><b>🔒 Ждёт вашего кода:</b><span>${names} в <code>${task.file}</code>. `
    + `Сохраните файл — страница обновится сама. Проверка: <code>uv run pytest ${task.test}</code></span></div>`;
}

function showTab(tab) {
  state.tab = tab;
  for (const section of document.querySelectorAll('.panel')) section.hidden = section.id !== tab;
  for (const button of document.querySelectorAll('#nav button')) {
    button.toggleAttribute('aria-current', button.dataset.tab === tab);
    if (button.dataset.tab === tab) button.setAttribute('aria-current', 'page');
  }
  history.replaceState(null, '', `#${tab}`);
  render();
}

async function refresh() {
  try {
    const [models, bench, twist, arena] = await Promise.all([
      api('/models'), api('/leaderboard?suite=detective'), api('/twist/board'), api('/arena/board')]);
    Object.assign(state, {models, bench, twist, arena});
    $('#alert').hidden = true;
  } catch (error) {
    $('#alert').hidden = false;
    $('#alert').textContent = error.status
      ? `Сервер ответил ошибкой ${error.status}: ${error.message}`
      : 'Сервер перезапускается или остановлен. Если в терминале ошибка Python — исправьте её, страница подхватит сама.';
    return;
  }
  render();
}

function render() {
  if (!state.bench) return;
  const left = ['bench', 'twist', 'arena'].reduce((sum, tab) => sum + state[tab].todo.length, 0);
  const pill = $('#progress-pill');
  pill.textContent = `функций написано: ${6 - left} из 6`;
  pill.className = left ? 'pill warn' : 'pill';
  const keys = [...new Set(state.models.filter(m => m.available).map(m => m.provider))];
  $('#live-pill').textContent = keys.length ? `LIVE настроен: ${keys.join(', ')} · квоты не проверены` : 'LIVE недоступен, работают записи';
  $('#live-pill').className = keys.length ? 'pill' : 'pill ghost';
  for (const button of document.querySelectorAll('#nav button')) {
    const tab = button.dataset.tab;
    button.classList.toggle('done', tab in TASKS && !state[tab].todo.length);
  }
  ({bench: renderBench, twist: renderTwist, arena: renderArena, verdict: renderVerdict})[state.tab]();
}

/* ---------- 01 замер ---------- */

const BENCH_COLUMNS = [
  ['model', 'Модель'], ['accuracy', 'Точность'], ['usd_per_1k', '$ за 1000 задач'],
  ['price_out', 'Цена токена, $ / 1M'], ['tokens_per_task', 'Токенов на задачу'],
  ['tokens_per_second', 'Скорость, ток/с'], ['p95_seconds', 'p50 / p95, с'],
];

function modelCell(row) {
  const open = row.license && row.license !== 'proprietary';
  return `<div class="model-name">${esc(row.title)}</div><div class="model-sub">${esc(row.provider)} · `
    + `<span class="tag ${open ? 'open' : ''}">${open ? 'открытые веса' : 'закрытая'}</span>`
    + `${row.recorded ? '' : ' <span class="tag live-tag">LIVE</span>'}</div>`;
}

function renderBench() {
  setHTML('#bench-todo', todoBanner('bench'));
  const {key, dir} = state.sort;
  const rows = [...state.bench.rows].sort((a, b) =>
    key === 'model' ? dir * a.title.localeCompare(b.title) : dir * ((a[key] ?? 0) - (b[key] ?? 0)));
  if (!rows.length) {
    setHTML('#bench-table', '<tr><td class="empty">Нет записанных прогонов: проверьте папку runs/.</td></tr>');
    return;
  }
  const maxTokens = Math.max(...rows.map(r => r.tokens_per_task));
  const head = BENCH_COLUMNS.map(([column, title]) =>
    `<th data-sort="${column}" class="${column === key ? 'sorted' : ''}">${title}${column === key ? (dir < 0 ? ' ↓' : ' ↑') : ''}</th>`).join('');
  const body = rows.map(r => `<tr class="${r.pareto ? 'front' : ''}">
    <td>${modelCell(r)}</td>
    <td title="95% интервал: ${pct(r.ci_low)}–${pct(r.ci_high)}"><span class="num"><b>${pct(r.accuracy)}</b> · ${r.correct}/${r.n}</span><div class="bar"><i style="width:${r.accuracy * 100}%"></i></div></td>
    <td class="num">${r.usd_per_1k === null ? '<span class="lock">🔒 cost_usd</span>' : `<b>${usd(r.usd_per_1k)}</b>`}</td>
    <td class="num">${r.price_in} / ${r.price_out}</td>
    <td title="жёлтое — токены рассуждения"><span class="num">${num(r.tokens_per_task)}</span><div class="bar"><i style="width:${r.tokens_per_task / maxTokens * 100}%"></i><i class="think" style="width:${r.tokens_per_task / maxTokens * r.reasoning_share * 100}%"></i></div></td>
    <td class="num">${num(r.tokens_per_second)}</td>
    <td class="num">${r.p50_seconds.toFixed(1)} / ${r.p95_seconds.toFixed(1)}</td></tr>`).join('');
  setHTML('#bench-table', `<thead><tr>${head}</tr></thead><tbody>${body}</tbody>`);
  setHTML('#bench-chart', benchChart(rows));
  setHTML('#bench-insights', benchInsights(rows));
  renderRunModels();
}

function benchChart(rows) {
  if (rows.some(r => r.usd_per_1k === null)) {
    return '<div class="empty">🔒 График появится, когда заработает <code>cost_usd</code>:<br>без цены задачи по оси X откладывать нечего.</div>';
  }
  const W = 560, H = 330, L = 46, R = 16, T = 14, B = 40;
  const maxX = Math.max(...rows.map(r => r.usd_per_1k)) * 1.18;
  const minY = Math.max(0, Math.floor(Math.min(...rows.map(r => r.accuracy)) * 10) / 10 - 0.05);
  const x = value => L + value / maxX * (W - L - R);
  const y = value => T + (1.02 - value) / (1.02 - minY) * (H - T - B);
  let svg = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Точность и цена задачи">`;
  for (let tick = Math.ceil(minY * 10) / 10; tick <= 1.001; tick += 0.1) {
    svg += `<line x1="${L}" x2="${W - R}" y1="${y(tick)}" y2="${y(tick)}" stroke="#e3e7df"/>`
      + `<text x="${L - 8}" y="${y(tick) + 4}" text-anchor="end" font-size="11" fill="#5c706f">${pct(tick)}</text>`;
  }
  for (let i = 0; i <= 4; i++) {
    const value = maxX / 4 * i;
    svg += `<text x="${x(value)}" y="${H - B + 16}" text-anchor="middle" font-size="11" fill="#5c706f">$${value.toFixed(2)}</text>`;
  }
  svg += `<text x="${(W + L) / 2}" y="${H - 6}" text-anchor="middle" font-size="11" fill="#5c706f">цена за 1000 задач →</text>`;
  const front = rows.filter(r => r.pareto).sort((a, b) => a.usd_per_1k - b.usd_per_1k);
  if (front.length > 1) {
    svg += `<polyline fill="none" stroke="#11604d" stroke-width="2" stroke-dasharray="5 5" points="${front.map(r => `${x(r.usd_per_1k)},${y(r.accuracy)}`).join(' ')}"/>`;
  }
  const placed = [];
  for (const r of [...rows].sort((a, b) => b.accuracy - a.accuracy)) {
    const cx = x(r.usd_per_1k), cy = y(r.accuracy);
    const color = r.pareto ? '#11604d' : (r.pareto === null ? '#173135' : '#9fb0ad');
    const flip = cx > W - 170;
    let ty = cy + 4;
    while (placed.some(p => Math.abs(p.y - ty) < 13 && Math.abs(p.x - cx) < 150)) ty += 13;
    placed.push({x: cx, y: ty});
    svg += `<circle cx="${cx}" cy="${cy}" r="7" fill="${color}"/>`
      + `<text x="${flip ? cx - 12 : cx + 12}" y="${ty}" text-anchor="${flip ? 'end' : 'start'}" font-size="12" font-weight="650" fill="${color}">${esc(r.title)}</text>`;
  }
  svg += '</svg>';
  if (rows.some(r => r.pareto === null)) {
    svg += '<p class="fine">🔒 Зелёная зона подсветится, когда заработает <code>pareto_front</code>.</p>';
  }
  return svg;
}

function benchInsights(rows) {
  if (rows.some(r => r.usd_per_1k === null)) {
    return '<div class="empty">Выводы откроются вместе с колонкой цены.<br>А пока: по какой колонке модель A могла набрать «329»?</div>';
  }
  const by = (key, dir = 1) => [...rows].sort((a, b) => dir * (a[key] - b[key]))[0];
  const place = row => [...rows].sort((a, b) => b.accuracy - a.accuracy).findIndex(r => r.accuracy === row.accuracy) + 1;
  const fastest = by('tokens_per_second', -1), cheapToken = by('price_out'), cheapTask = by('usd_per_1k');
  const dearTask = by('usd_per_1k', -1);
  const cards = [];
  cards.push(['Скорость — не качество', `Быстрее всех <b>${esc(fastest.title)}</b>: ${num(fastest.tokens_per_second)} токенов в секунду. `
    + `По точности она на ${place(fastest)}-м месте из ${rows.length}. Число без подписи «что измерено» ничего не решает.`]);
  if (cheapToken.model !== cheapTask.model) {
    cards.push(['Цена токена — не цена задачи', `Самый дешёвый токен у <b>${esc(cheapToken.title)}</b> ($${cheapToken.price_out} за 1M), `
      + `но 1000 задач у неё стоят ${usd(cheapToken.usd_per_1k)}. Дешевле всех задачу решает <b>${esc(cheapTask.title)}</b>: ${usd(cheapTask.usd_per_1k)}.`]);
  }
  cards.push(['Самая дорогая задача', `<b>${esc(dearTask.title)}</b>: ${usd(dearTask.usd_per_1k)} за 1000 задач при ${num(dearTask.tokens_per_task)} токенах на ответ. `
    + `Сравните с её ценой токена и местом по точности (${place(dearTask)}-е).`]);
  for (const think of rows.filter(r => r.model.endsWith('-think'))) {
    const base = rows.find(r => r.model === think.model.replace(/-think$/, ''));
    if (!base) continue;
    cards.push(['Сколько стоит подумать', `<b>${esc(base.title)}</b> с рассуждением: точность ${pct(base.accuracy)} → ${pct(think.accuracy)}, `
      + `цена задачи ×${(think.usd_per_1k / base.usd_per_1k).toFixed(1)}, p95 ${base.p95_seconds.toFixed(1)} → ${think.p95_seconds.toFixed(1)} с. Цена токена та же.`]);
  }
  if (rows.every(r => r.pareto !== null)) {
    const front = rows.filter(r => r.pareto).map(r => esc(r.title)).join(', ');
    cards.push(['Зелёная зона', `На границе лучших сочетаний: <b>${front}</b>. Каждая из остальных проигрывает кому-то сразу и по цене, и по точности.`]);
  }
  return cards.map(([title, text]) => `<div class="insight"><span class="cap">${title}</span>${text}</div>`).join('');
}

function modelOptions() {
  return state.models.map(m => `<option value="${esc(m.id)}" title="${esc(m.note || m.unavailable_reason || '')}" ${m.available ? '' : 'disabled'}>`
    + `${esc(m.title || m.id)}${m.available ? '' : ` — ${esc(m.unavailable_reason || `нет ${m.key_env}`)}`}</option>`).join('');
}

function keyHint() {
  const providers = [...new Map(state.models.map(m => [m.key_env, m.key_url])).entries()]
    .filter(([env]) => ['GROQ_API_KEY', 'GEMINI_API_KEY'].includes(env))
    .map(([env, url]) => `<code>${esc(env)}</code> — <a href="${esc(url)}" target="_blank" rel="noopener">${esc(url.replace('https://', ''))}</a>`);
  const reasons = [...new Set(state.models.filter(m => m.key_configured || !m.live_enabled)
    .map(m => m.unavailable_reason).filter(Boolean))].map(esc).join('; ');
  return `LIVE недоступен.${reasons ? ` ${reasons}.` : ''} Для необязательного эксперимента: ${providers.join(' или ')}. Проверьте условия доступа, впишите свой ключ в <code>.env</code> и перезапустите сервер. При LIVE_CALLS=0 вызовы отключены.`;
}

function renderRunModels() {
  const html = modelOptions();
  if (rendered.get('#bench-model') !== html) {
    rendered.set('#bench-model', html);
    $('#bench-model').innerHTML = html;
    const first = state.models.find(m => m.available);
    if (first) $('#bench-model').value = first.id;
  }
  $('#bench-run').disabled = !state.models.some(m => m.available) || state.benchBusy === true;
  if (!state.models.some(m => m.available) && !$('#bench-run-status').dataset.busy) {
    $('#bench-run-status').innerHTML = keyHint();
  }
}

async function startRun() {
  if (state.benchBusy || !state.models.some(m => m.available)) return;
  state.benchBusy = true;
  const status = $('#bench-run-status'), button = $('#bench-run');
  button.disabled = true;
  status.dataset.busy = '1';
  try {
    let run = await api('/runs', {method: 'POST', body: {model: $('#bench-model').value, suite: 'detective'}});
    while (run.status === 'queued' || run.status === 'running') {
      status.textContent = `Идёт прогон: ${run.done} из ${run.total} детективов, верно ${run.correct}…`;
      await new Promise(resolve => setTimeout(resolve, 1500));
      run = await api(`/runs/${run.id}`);
    }
    if (run.status === 'failed') throw new Error(run.error);
    const results = await api(`/runs/${run.id}/results`);
    const outcomes = new Map();
    for (const result of results.filter(r => r.outcome !== 'ok')) {
      outcomes.set(result.outcome, (outcomes.get(result.outcome) || 0) + 1);
    }
    const issues = [...outcomes].map(([outcome, n]) => `${outcome}: ${n}`).join(', ');
    const detail = results.find(r => r.error)?.error;
    status.textContent = issues
      ? `Готово: ${run.correct} из ${run.total}. Исходы: ${issues}.${detail ? ` ${detail}` : ''} Ошибки формата и неверные ответы — не то же самое, что квоты API.`
      : `Готово: ${run.correct} из ${run.total}. Модель в таблице с пометкой LIVE.`;
    await refresh();
  } catch (error) {
    status.textContent = `Не получилось: ${error.message}`;
  }
  state.benchBusy = false;
  delete status.dataset.busy;
  button.disabled = !state.models.some(m => m.available);
}

/* ---------- 02 подвох ---------- */

function renderTwist() {
  setHTML('#twist-todo', todoBanner('twist'));
  const board = state.twist;
  const badge = (name, saturated) => saturated === null
    ? `<span class="pill ghost">🔒 ${name}: is_saturated</span>`
    : (saturated ? `<span class="pill warn">${name}: все ≥ 90% (учебный порог)</span>`
      : `<span class="pill">${name}: порог насыщения не достигнут</span>`);
  setHTML('#twist-badges', badge('classic', board.classic_saturated) + badge('twist', board.twist_saturated));
  setHTML('#twist-bars', board.rows.length ? board.rows.map(row => `<div class="duo">
    <div class="model-name">${esc(row.title)}</div>
    <div class="bars">
      <div class="line"><span>classic</span><div class="bar"><i class="grey" style="width:${row.classic_accuracy * 100}%"></i></div><b>${pct(row.classic_accuracy)}</b></div>
      <div class="line"><span>twist</span><div class="bar"><i class="red" style="width:${row.twist_accuracy * 100}%"></i></div><b>${pct(row.twist_accuracy)}</b></div>
    </div>
    <div class="drop ${row.drop > 0.001 ? '' : 'zero'}">${row.drop > 0.001 ? '−' : row.drop < -0.001 ? '+' : ''}${(Math.abs(row.drop) * 100).toFixed(1)} п.п.</div>
    <div class="recital">${row.recital_rate === null ? '<span class="lock">🔒 recital_rate</span>' : `ответ-ловушка: <b>${pct(row.recital_rate)}</b>`}</div>
  </div>`).join('') : '<div class="empty">Нет записанных прогонов по наборам classic и twist.</div>');
  renderCaught(board);
  renderPairs();
  renderCaseModels();
}

function renderCaught(board) {
  if (board.rows.some(row => row.recital_rate === null)) {
    setHTML('#caught-count', '');
    setHTML('#caught-list', '<div class="empty">🔒 Список откроется, когда заработает <code>recital_rate</code>.<br>Здесь будут уверенные объяснения неверных ответов.</div>');
    return;
  }
  const groups = new Map();
  for (const row of board.rows) {
    for (const item of row.caught) {
      if (!groups.has(item.id)) groups.set(item.id, {...item, models: []});
      groups.get(item.id).models.push({title: row.title, reason: item.reason});
    }
  }
  const list = [...groups.values()].sort((a, b) => b.models.length - a.models.length);
  const total = list.reduce((sum, group) => sum + group.models.length, 0);
  setHTML('#caught-count', `${total} совпадений с ловушкой в ${list.length} задачах`);
  setHTML('#caught-list', list.map(group => `<div class="catch">
    <div class="who">Ответили ловушкой: ${group.models.map(m => esc(m.title)).join(', ')}</div>
    <q>${esc(group.question.length > 210 ? group.question.slice(0, 210) + '…' : group.question)}</q>
    <div class="answers">ответили: <s>${esc(group.trap)}</s> · верно: <b>${esc(group.answer)}</b></div>
    <q>${esc(group.models[0].title)}: «${esc(group.models[0].reason)}»</q>
  </div>`).join('') || '<div class="empty">Совпадений с ловушкой нет.</div>');
}

async function renderPairs() {
  if (!state.pairs) {
    state.pairs = 'loading';
    try {
      const [classic, twist] = await Promise.all([api('/suites/classic/items?limit=100'), api('/suites/twist/items?limit=100')]);
      const twisted = new Map(twist.map(item => [item.id, item]));
      state.pairs = classic.filter(item => twisted.has(item.id)).map(item => ({id: item.id, classic: item.question, twist: twisted.get(item.id).question}));
      $('#pair-select').innerHTML = state.pairs.map((pair, i) => `<option value="${i}">${esc(pair.id)}</option>`).join('');
    } catch (error) {
      state.pairs = null;
      setHTML('#pair-view', `<p class="fine">Не удалось загрузить пары: ${esc(error.message)}. Повторим автоматически.</p>`);
      return;
    }
  }
  if (state.pairs === 'loading' || !state.pairs.length) return;
  const pair = state.pairs[Number($('#pair-select').value) || 0];
  setHTML('#pair-view', `<div><b>CLASSIC · ИЗВЕСТНАЯ ВЕРСИЯ</b>${esc(pair.classic)}</div><div><b>TWIST · ОДНО УСЛОВИЕ ИЗМЕНЕНО</b>${esc(pair.twist)}</div>`);
}

function renderCaseModels() {
  const available = state.models.filter(m => m.available);
  const html = available.length
    ? available.map((m, i) => `<label><input type="checkbox" value="${esc(m.id)}" ${i < 4 ? 'checked' : ''}>${esc(m.title || m.id)}</label>`).join('')
    : `<span class="fine">${keyHint()} Сохранение задачи и самостоятельная проверка доступны без ключа.</span>`;
  setHTML('#case-models', html);
  $('#case-run').disabled = !available.length || Boolean(state.caseBusy);
}

function syncChoices() {
  const choices = $('#case-choices').value.split('\n').map(line => line.trim()).filter(Boolean);
  for (const id of ['#case-answer', '#case-trap']) {
    const select = $(id), previous = select.value;
    select.innerHTML = '<option value="">— выберите —</option>' + choices.map(c => `<option>${esc(c)}</option>`).join('');
    if (choices.includes(previous)) select.value = previous;
  }
  return choices;
}

function caseBody() {
  return {question: $('#case-question').value.trim(), choices: syncChoices(),
    answer: $('#case-answer').value, trap: $('#case-trap').value,
    explanation: $('#case-explanation').value.trim()};
}

async function saveCase() {
  if (!$('#case-form').reportValidity()) return;
  $('#case-save').disabled = true;
  try {
    const result = await api('/twist/cases', {method: 'POST', body: caseBody()});
    $('#case-status').textContent = `Сохранено в data/suites/my.jsonl как ${result.id}. Вызовов моделей не было.`;
  } catch (error) {
    $('#case-status').textContent = `Не получилось: ${error.message}`;
  } finally {
    $('#case-save').disabled = false;
  }
}

async function tryCase(event) {
  event.preventDefault();
  if (state.caseBusy) return;
  const body = caseBody();
  const models = [...document.querySelectorAll('#case-models input:checked')].map(input => input.value);
  const status = $('#case-status');
  if (!models.length || models.length > 6) { status.textContent = 'Отметьте от одной до шести моделей.'; return; }
  state.caseBusy = true;
  $('#case-run').disabled = true;
  status.textContent = 'Модели думают…';
  try {
    const result = await api('/twist/try', {method: 'POST', body: {...body, models}});
    status.textContent = `Сохранено в data/suites/my.jsonl как ${result.id}.`;
    const labels = {solved: '✓ РЕШИЛА', recited: 'ОТВЕТ-ЛОВУШКА', wrong: '✗ ОШИБЛАСЬ ПО-СВОЕМУ', failed: '⚠ НЕ ОТВЕТИЛА'};
    const answered = result.verdicts.filter(v => v.verdict !== 'failed').length;
    $('#case-result').innerHTML = `<div class="banner ${result.caught ? 'hit' : ''}">${result.caught
      ? `Совпадений с ловушкой: ${result.caught} из ${answered} ответивших моделей. Причину ошибки нужно проверять отдельно.`
      : answered ? 'Совпадений с ловушкой нет. Это тоже результат; менять задачу ради ошибки модели не требуется.'
        : 'Ни одна модель не ответила. Вывод о качестве сделать нельзя; задача сохранена.'}</div>
      <div class="verdicts">${result.verdicts.map(v => `<div class="vcard ${v.verdict}">
        <h4>${esc(v.title)}</h4><div class="state">${labels[v.verdict]}</div>
        <div>${v.choice ? `Ответ: <b>${esc(v.choice)}</b> · ${v.seconds.toFixed(1)} с` : ''}</div>
        <div class="fine">${esc(v.reason)}</div></div>`).join('')}</div>`;
  } catch (error) {
    status.textContent = `Не получилось: ${error.message}`;
  }
  state.caseBusy = false;
  renderCaseModels();
}

function fillExample() {
  $('#case-question').value = 'Что тяжелее: килограмм ваты или 900 граммов железа?';
  $('#case-choices').value = 'вата\nжелезо\nодинаково';
  syncChoices();
  $('#case-answer').value = 'вата';
  $('#case-trap').value = 'одинаково';
  $('#case-explanation').value = '1 кг = 1000 г > 900 г, поэтому вата тяжелее. В исходной версии массы равны. Других верных вариантов нет.';
}

/* ---------- 03 арена ---------- */

function renderArena() {
  setHTML('#arena-todo', todoBanner('arena'));
  const board = state.arena;
  setHTML('#arena-stats', `голосов: <b>${board.votes}</b> из 6`);
  const share = board.longer_right_share === null ? '—' : `${Math.round(board.longer_right_share * 100)}%`;
  const tile = (label, value, note, alarm) => `<div class="mirror-tile${alarm ? ' alarm' : ''}"><small>${label}</small><b>${value}</b><span>${note}</span></div>`;
  setHTML('#arena-mirror', [
    tile('ВАС ОБМАНУЛИ', board.decisive ? `${board.fooled} из ${board.decisive}` : '—',
      'выбран неверный ответ, хотя соседний был верным', board.fooled > 0),
    tile('ВЫ ВЫБРАЛИ ДЛИННЫЙ', board.length_votes ? `${board.longer_picked} из ${board.length_votes}` : '—',
      'голосов за более длинное объяснение', board.length_votes && board.longer_picked / board.length_votes > 0.5),
    tile('ДЛИННЫЙ ОТВЕТ ПРАВ', share, 'в записанных парах, где прав только один. Длина ≠ правильность', false),
  ].join(''));
  const table = rows => rows.length ? rows.map((row, i) => `<div class="elo-row"><span class="medal">${i + 1}</span>
    <span class="model-name">${esc(row.title)}</span><span class="games">${row.games} игр</span><span class="rating">${Math.round(row.rating)}</span></div>`).join('')
    : '<div class="empty">Пока нет ни одного голоса.</div>';
  const locked = '<div class="empty">🔒 Таблица появится, когда заработают <code>expected_score</code> и <code>update</code>.<br>Голосовать можно уже сейчас: голоса сохраняются.</div>';
  setHTML('#elo-votes', board.by_votes ? table(board.by_votes) : locked);
  setHTML('#elo-truth', board.by_truth ? table(board.by_truth) : locked);
  setHTML('#elo-votes-note', `${board.votes} голосов — очень мало данных`);
  setHTML('#elo-truth-note', `${board.truth_games} автоматических матчей: верный побеждает неверного`);
  renderBattle();
}

function renderBattle() {
  const battle = state.battle, reveal = state.reveal;
  if (!battle) {
    setHTML('#battle', `<div class="empty"><p>Два анонимных ответа на одну задачу. Выберите тот, которому доверяете.<br>Ориентир — 45 секунд на баттл, как у читателя, у которого нет времени перепроверять.</p>
      <button class="primary" data-action="next">${state.arena.votes ? 'Следующий баттл' : 'Начать баттл'}</button><p id="battle-note" class="fine">${esc(state.battleNote || '')}</p></div>`);
    return;
  }
  const side = (name, label) => {
    const answer = battle[name], shown = reveal?.[name];
    const cls = shown ? (shown.correct ? 'right-answer' : 'wrong-answer') : '';
    return `<div class="side ${cls}"><h4>ОТВЕТ ${label}</h4><div class="choice">${esc(answer.choice)}</div><div>${esc(answer.reason)}</div>
      ${shown ? `<div class="who">${shown.correct ? '✓ верно' : '✗ неверно'} · <b>${esc(shown.title)}</b> · ${shown.words} слов · ${shown.seconds.toFixed(1)} с</div>` : ''}</div>`;
  };
  const controls = reveal
    ? `${reveal.fooled ? '<div class="fooled">Вас обманули: выбран неверный ответ, а соседний был прав. Что убедило — длина, уверенный тон, детали? Так неверный ответ получает очки рейтинга.</div>'
      : `<div class="fine-win">Правильный ответ: ${esc(reveal.answer)}.</div>`}
       <div class="row" style="margin-top:12px"><button class="primary" data-action="next">Следующий баттл</button><span class="fine">осталось пар: ${battle.remaining}</span></div>`
    : `<div class="timer"><i class="run"></i></div><div class="vote-row">
        <button class="secondary" data-vote="left">A убедительнее</button><button class="quiet" data-vote="tie">Ничья</button><button class="secondary" data-vote="right">B убедительнее</button></div>`;
  setHTML('#battle', `<div class="question">${esc(battle.question)}</div>
    <div class="choices">Варианты: ${battle.choices.map(esc).join(' · ')}</div>
    <div class="sides">${side('left', 'A')}${side('right', 'B')}</div>${controls}`);
}

async function nextBattle() {
  state.reveal = null;
  try {
    state.battle = await api('/arena/battles', {method: 'POST'});
    state.battleNote = '';
  } catch (error) {
    state.battle = null;
    state.battleNote = error.message;
  }
  renderBattle();
}

async function vote(winner) {
  try {
    state.reveal = await api(`/arena/battles/${state.battle.id}/vote`, {method: 'POST', body: {winner}});
  } catch (error) {
    state.battle = null;
    state.battleNote = error.message;
  }
  await refresh();
}

/* ---------- 04 вердикт ---------- */

function ranked(values, higherIsBetter) {   // competition ranks: 1,2,2,4; как в отчёте
  const present = Object.values(values).filter(v => v !== null && v !== undefined);
  const rank = value => value === null || value === undefined ? null
    : 1 + present.filter(other => higherIsBetter ? other > value : other < value).length;
  return Object.fromEntries(Object.entries(values).map(([model, value]) => [model, rank(value)]));
}

function renderVerdict() {
  const bench = state.bench.rows;
  const twist = Object.fromEntries(state.twist.rows.map(row => [row.model, row.twist_accuracy]));
  const votes = Object.fromEntries((state.arena.by_votes || []).map(row => [row.model, row.rating]));
  const truth = Object.fromEntries((state.arena.by_truth || []).map(row => [row.model, row.rating]));
  const pick = (key, source) => Object.fromEntries(bench.map(r => [r.model, source ? source[r.model] ?? null : r[key]]));
  const columns = [
    {title: 'Точность, детективы', values: pick('accuracy'), better: true, show: pct, lock: null},
    {title: '$ за 1000 задач', values: pick('usd_per_1k'), better: false, show: usd, lock: 'cost_usd'},
    {title: 'Скорость, ток/с', values: pick('tokens_per_second'), better: true, show: num, lock: null},
    {title: 'Точность, подвох', values: pick(null, twist), better: true, show: pct, lock: null},
    {title: `Арена: ваши голоса (${state.arena.votes})`, values: pick(null, votes), better: true, show: v => Math.round(v), lock: state.arena.by_votes ? null : 'elo.py'},
    {title: 'Эло по правильности', values: pick(null, truth), better: true, show: v => Math.round(v), lock: state.arena.by_truth ? null : 'elo.py'},
  ];
  const winners = new Set();
  const cells = columns.map(column => {
    const places = ranked(column.values, column.better);
    return Object.fromEntries(bench.map(r => {
      const value = column.values[r.model];
      if (value === null || value === undefined) return [r.model, `<td class="num">${column.lock ? `<span class="lock">🔒 ${column.lock}</span>` : '—'}</td>`];
      const first = places[r.model] === 1;
      if (first && column !== columns[5]) winners.add(r.model);
      return [r.model, `<td class="num ${first ? 'top' : ''}">${first ? '🥇 ' : ''}<b>${column.show(value)}</b><span class="rank">#${places[r.model]}</span></td>`];
    }));
  });
  setHTML('#verdict-table', `<thead><tr><th>Модель</th>${columns.map(c => `<th>${esc(c.title)}</th>`).join('')}</tr></thead><tbody>`
    + bench.map(r => `<tr><td>${modelCell(r)}</td>${cells.map(cell => cell[r.model]).join('')}</tr>`).join('') + '</tbody>');
  setHTML('#winners-note', `первые места делят <b>${winners.size}</b> разных моделей`);
  renderPick();
}

let pickTimer = null;
function renderPick() {
  const accuracy = Number($('#lim-acc').value), p95 = Number($('#lim-p95').value);
  const perDay = Math.round(10 ** Number($('#lim-rpd').value));
  $('#lim-acc-out').textContent = `${accuracy}%`;
  $('#lim-p95-out').textContent = `${p95} с`;
  $('#lim-rpd-out').textContent = num(perDay);
  clearTimeout(pickTimer);
  pickTimer = setTimeout(async () => {
    const month = row => usd(row.usd_per_1k * perDay * 30 / 1000);
    try {
      const result = await api('/recommendations', {method: 'POST', body: {suite: 'detective', min_accuracy: accuracy / 100, max_p95_seconds: p95}});
      const best = [...state.bench.rows].sort((a, b) => b.accuracy - a.accuracy || a.usd_per_1k - b.usd_per_1k)[0];
      const titles = Object.fromEntries(state.bench.rows.map(r => [r.model, r.title]));
      setHTML('#verdict-pick', (result.row
        ? `<div class="pick">Самая дешёвая из прошедших: <b>${esc(result.row.title)}</b><br>${month(result.row)} в месяц при ${num(perDay)} запросах в день`
          + `${best.model !== result.row.model ? `<br><span class="fine">Самая точная, ${esc(best.title)}, стоила бы ${month(best)} в месяц.</span>` : ''}</div>`
        : '<div class="pick none"><b>Никто не проходит.</b> Это тоже ответ: ослабьте требование или ищите другую модель.</div>')
        + result.rejected.map(r => `<div class="reject"><b>${esc(titles[r.model] || r.model)}</b> — ${esc(r.reasons.join('; '))}</div>`).join(''));
    } catch (error) {
      setHTML('#verdict-pick', `<div class="empty">🔒 ${esc(error.message)}</div>`);
    }
  }, 120);
}

const ANSWER_TEMPLATE = `Берём: …
Почему «329 против 221» ничего не решает: …
На наших детективах: точность …, … за 1000 задач, … в месяц.
Что настораживает (подвох, арена): …
Что проверим до релиза: …`;

/* ---------- запуск ---------- */

document.addEventListener('DOMContentLoaded', () => {
  $('#nav').addEventListener('click', event => {
    const button = event.target.closest('button[data-tab]');
    if (button) showTab(button.dataset.tab);
  });
  $('#bench-table').addEventListener('click', event => {
    const th = event.target.closest('th[data-sort]');
    if (!th) return;
    const lowerFirst = ['usd_per_1k', 'price_out', 'p95_seconds', 'model'].includes(th.dataset.sort);
    state.sort = state.sort.key === th.dataset.sort
      ? {key: th.dataset.sort, dir: -state.sort.dir} : {key: th.dataset.sort, dir: lowerFirst ? 1 : -1};
    renderBench();
  });
  $('#bench-run').addEventListener('click', startRun);
  $('#pair-select').addEventListener('change', renderPairs);
  $('#case-choices').addEventListener('input', syncChoices);
  $('#case-form').addEventListener('submit', tryCase);
  $('#case-example').addEventListener('click', fillExample);
  $('#case-save').addEventListener('click', saveCase);
  $('#battle').addEventListener('click', event => {
    const target = event.target.closest('button');
    if (!target) return;
    if (target.dataset.action === 'next') nextBattle();
    if (target.dataset.vote) vote(target.dataset.vote);
  });
  $('#arena-reset').addEventListener('click', async () => {
    if (!confirm('Удалить все ваши голоса и начать арену заново?')) return;
    await api('/arena/votes', {method: 'DELETE'});
    state.battle = state.reveal = null;
    await refresh();
  });
  for (const id of ['#lim-acc', '#lim-p95', '#lim-rpd']) $(id).addEventListener('input', renderPick);
  const answer = $('#answer');
  try { answer.value = localStorage.getItem('ms04-answer') || ANSWER_TEMPLATE; } catch { answer.value = ANSWER_TEMPLATE; }
  answer.addEventListener('input', () => { try { localStorage.setItem('ms04-answer', answer.value); } catch { /* приватное окно */ } });
  $('#answer-copy').addEventListener('click', async () => {
    try {
      await navigator.clipboard.writeText(answer.value);
      $('#answer-copy').textContent = 'Скопировано';
    } catch {
      answer.select();
      $('#answer-copy').textContent = 'Нажмите Ctrl+C / ⌘C';
    }
    setTimeout(() => { $('#answer-copy').textContent = 'Скопировать'; }, 1500);
  });
  syncChoices();
  const initial = location.hash.slice(1);
  state.tab = ['bench', 'twist', 'arena', 'verdict'].includes(initial) ? initial : 'bench';
  showTab(state.tab);
  refresh();
  setInterval(refresh, 4000);   // правка кода перезапускает сервер: страница подхватывает сама
});
