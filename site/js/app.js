import { APP_NAME } from './config.js';
import { CEFR, COUNTRIES, DEGREE_NAME, LANG_NAME, NON_EU, OFFICIAL } from './rules.js';
import { buildDeck, languageText, safeUrl, today } from './matching.js';
import { allAreas, areaNames, loadJobs } from './sources.js';
import { download, experienceText, FORMATS } from './export.js';
import { portrait } from './portrait.js';
import { store } from './store.js';

const $ = (selector) => document.querySelector(selector);
const main = $('#main'), nav = $('#nav'), toastBox = $('#toast');
const calm = matchMedia('(prefers-reduced-motion: reduce)');

/** Build an element. Strings become text nodes, so ad text can never turn into markup. */
function h(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(props ?? {})) {
    if (value == null || value === false) continue;
    if (key.startsWith('on')) node.addEventListener(key.slice(2), value);
    else if (key === 'class') node.className = value;
    else if (['value', 'checked', 'selected', 'disabled', 'hidden'].includes(key)) node[key] = value;
    else node.setAttribute(key, value === true ? '' : value);
  }
  node.append(...children.flat(Infinity).filter((c) => c != null && c !== false && c !== ''));
  return node;
}

const ICONS = {
  match: 'M4 7a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2ZM8 2h10a3 3 0 0 1 3 3v12',
  dms: 'M4 5h16v11H11l-5 4v-4H4Z',
  profile: 'M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8ZM4 21a8 8 0 0 1 16 0',
  no: 'M6 6l12 12M18 6 6 18', yes: 'M12 20 4.500 12.700a4.600 4.600 0 0 1 7.500-5.200 4.600 4.600 0 0 1 7.500 5.200Z',
  undo: 'M9 7H15a5 5 0 0 1 0 10H8M9 7l3-3M9 7l3 3', back: 'M15 5l-7 7 7 7', out: 'M14 5h5v5M19 5l-8 8M10 6H5v13h13v-5',
  send: 'M5 12h13M13 6l6 6-6 6', close: 'M7 7l10 10M17 7 7 17',
};
function icon(name) {
  const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  svg.setAttribute('viewBox', '0 0 24 24');
  svg.setAttribute('aria-hidden', 'true');
  svg.classList.add('icon', `icon-${name}`);
  const path = document.createElementNS('http://www.w3.org/2000/svg', 'path');
  path.setAttribute('d', ICONS[name]);
  svg.append(path);
  return svg;
}

let toastTimer;
function toast(message, action) {
  toastBox.replaceChildren(h('span', {}, message), action ? h('a', { href: action.href }, action.label) : '');
  toastBox.classList.add('show');
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => toastBox.classList.remove('show'), 4000);
}

const outside = (href, props, ...children) => h('a', { href: safeUrl(href), target: '_blank', rel: 'noopener noreferrer', ...props }, ...children);
const shortDate = (iso) => (/^\d{4}-\d{2}-\d{2}$/.test(iso ?? '')
  ? new Date(`${iso}T12:00:00`).toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' }) : iso);
const TIDY = { fulltime: 'Full-time', parttime: 'Part-time', directhire: 'Direct hire', ns: '', 'keine angabe': '',
  unbefristet: 'Permanent', befristet: 'Fixed-term', heltid: 'Full-time', deltid: 'Part-time',
  'vanlig anställning': 'Regular job', 'tills vidare': 'Permanent' };
const tidy = (text) => String(text ?? '').split(/,\s*| \/ /).map((t) => TIDY[t.toLowerCase()] ?? t.replace(/^\p{Ll}/u, (c) => c.toUpperCase())).filter(Boolean).join(', ');

/* ---------- Jobs in memory ---------- */

const deck = { key: '', jobs: [], list: [], status: null, loading: false, last: null, run: 0 };

const seenKeys = () => new Set([...store.passed, ...store.matches.flatMap((m) => [m.id, m.key])]);

function refreshDeck() {
  const current = deck.list[0];
  deck.list = buildDeck(deck.jobs, store.profile, seenKeys());
  const index = current ? deck.list.findIndex((j) => j.key === current.key) : -1;
  if (index > 0) deck.list.unshift(...deck.list.splice(index, 1)); // do not swap the card being read
}

async function ensureJobs(force = false) {
  const key = JSON.stringify(store.profile);
  if (!force && deck.key === key) return;
  const run = ++deck.run;
  Object.assign(deck, { key, jobs: [], list: [], status: null, loading: true, last: null });
  showDeck();
  const status = await loadJobs(store.profile, (jobs) => {
    if (run !== deck.run) return;
    deck.jobs.push(...jobs);
    const before = deck.list[0]?.key;
    refreshDeck();
    if (deck.list[0]?.key !== before || !before) showDeck();
  });
  if (run !== deck.run) return;
  Object.assign(deck, { status, loading: false });
  if (!deck.list.length) showDeck();
  showSources();
}

/* ---------- Match page ---------- */

function facts(job) {
  return [
    ['Salary', job.salary], ['Start', shortDate(job.start)], ['Contract', tidy(job.contract)], ['Hours', tidy(job.schedule)],
    ['Apply by', shortDate(job.deadline)], ['Openings', job.positions > 1 ? String(job.positions) : ''],
  ].filter(([, v]) => v);
}
function wants(job) {
  return [
    ['Experience', experienceText(job)], ['Languages', languageText(job.languages)],
    ['Degree', job.degree == null ? '' : job.degree === 0 ? 'None needed' : `${DEGREE_NAME[job.degree].replace(/^\w/, (c) => c.toUpperCase())}${job.degreeEquivalent ? ' or equivalent' : ''}`],
  ].filter(([, v]) => v);
}
const table = (rows) => h('dl', {}, rows.map(([k, v]) => [h('dt', {}, k), h('dd', {}, v)]));

function jobCard(job, top) {
  const wanted = wants(job), offers = facts(job);
  return h('article', { class: `card${top ? ' top' : ''}`, 'aria-hidden': top ? null : 'true', inert: !top, tabindex: top ? '0' : null, 'aria-label': top ? `${job.title}, ${job.employer || 'employer not named'}` : null },
    h('div', { class: 'photo' }, portrait(job.employer || job.title, job.area ?? store.profile.areas[0]),
      h('span', { class: 'stamp yes' }, 'Like'), h('span', { class: 'stamp no' }, 'Pass')),
    h('div', { class: 'bio' },
      h('h2', {}, job.title),
      h('p', { class: 'who' }, [job.employer || 'Employer not named', job.location].filter(Boolean).join(' · ')),
      wanted.length > 0 && [h('h3', {}, 'Looking for'), table(wanted)],
      offers.length > 0 && [h('h3', {}, 'What I offer'), table(offers)],
      job.open.length > 0 && [h('h3', {}, 'Ask me about'), h('p', {}, `The ad doesn’t settle: ${job.open.join(', ')}.`)],
      job.description && [h('h3', {}, 'About me'), h('p', { class: 'about' }, job.description)],
      h('p', { class: 'via' }, 'Found on ', job.sourceUrl ? outside(job.sourceUrl, {}, job.source) : job.source,
        job.published && `, posted ${shortDate(job.published)}`)));
}

function renderMatch() {
  main.replaceChildren(h('section', { class: 'match' },
    h('h1', { class: 'sr' }, 'Match'),
    h('div', { class: 'stack', id: 'stack' }),
    h('div', { class: 'actions', id: 'actions' },
      h('button', { class: 'round undo', onclick: undo, 'aria-label': 'Undo last swipe', id: 'undo' }, icon('undo')),
      h('button', { class: 'round no', onclick: () => decide(false), 'aria-label': 'Pass' }, icon('no')),
      h('button', { class: 'round yes', onclick: () => decide(true), 'aria-label': 'Like' }, icon('yes'))),
    h('p', { class: 'keys' }, h('kbd', {}, '←'), ' pass ', h('kbd', {}, '→'), ' like ', h('kbd', {}, '↑'), h('kbd', {}, '↓'), ' read ', h('kbd', {}, 'Z'), ' undo'),
    h('div', { id: 'sources', class: 'sources' })));
  showDeck();
  showSources();
  ensureJobs();
}

function showDeck() {
  const stack = $('#stack');
  if (!stack) return;
  const [job, next] = deck.list;
  $('#undo').disabled = !deck.last;
  $('#actions').classList.toggle('idle', !job);
  document.querySelectorAll('#actions .yes, #actions .no').forEach((b) => { b.disabled = !job; });
  if (job) {
    const card = jobCard(job, true);
    stack.replaceChildren(...(next ? [jobCard(next, false)] : []), card);
    enableSwipe(card);
  } else if (deck.loading || !deck.status) {
    stack.replaceChildren(h('div', { class: 'notice', role: 'status' }, h('div', { class: 'pulse' }, portrait('waiting', store.profile.areas[0])),
      h('h2', {}, 'Looking for jobs near your type'), h('p', {}, 'Checking the job services for your countries.')));
  } else stack.replaceChildren(emptyDeck());
}

function emptyDeck() {
  const failed = deck.status.every((s) => !s.ok), passed = store.passed.length;
  const sites = store.profile.countries.flatMap((c) => OFFICIAL[c].map((s) => ({ ...s, country: COUNTRIES[c].name })));
  return h('div', { class: 'notice' },
    h('h2', {}, failed ? 'No job service answered' : 'That’s everyone for now'),
    h('p', {}, failed ? 'Check your connection, then search again.'
      : 'New ads are collected through the day. You can also widen your search or take a second look at the ones you passed.'),
    h('div', { class: 'row' },
      h('a', { class: 'button', href: '#/profile' }, 'Widen search'),
      h('button', { class: 'button quiet', onclick: () => ensureJobs(true) }, 'Search again'),
      passed > 0 && h('button', { class: 'button quiet', onclick: () => { store.passed = []; refreshDeck(); showDeck(); } }, 'Show passed jobs again')),
    h('details', {}, h('summary', {}, 'Official job sites for your countries'),
      h('ul', {}, sites.map((s) => h('li', {}, `${s.country}: `, outside(s.url, {}, s.name))))));
}

function showSources() {
  const box = $('#sources');
  if (!box || !deck.status) return box?.replaceChildren();
  const failed = deck.status.filter((s) => !s.ok), updated = deck.status.find((s) => s.updated)?.updated;
  box.replaceChildren(h('details', {},
    h('summary', {}, failed.length ? `${failed.length} of ${deck.status.length} sources didn’t answer` : `${deck.list.length} jobs to see`),
    h('ul', {}, deck.status.map((s) => h('li', {}, `${s.name}: ${s.ok ? `${s.count} ads read` : s.error}`)),
      updated && h('li', {}, `Collected ads last updated ${new Date(updated).toLocaleString('en-GB', { dateStyle: 'medium', timeStyle: 'short' })}`))));
}

function enableSwipe(card) {
  let start = null, dx = 0, active = false;
  const move = (x) => {
    dx = x;
    card.style.transform = `translateX(${dx}px) rotate(${dx / 22}deg)`;
    card.style.setProperty('--like', Math.min(1, Math.max(0, dx / 90)));
    card.style.setProperty('--pass', Math.min(1, Math.max(0, -dx / 90)));
  };
  const reset = () => {
    start = null; active = false;
    card.classList.remove('dragging');
    move(0);
  };
  card.addEventListener('pointerdown', (e) => {
    if (e.button || !e.isPrimary) return;
    start = { x: e.clientX, y: e.clientY, t: e.timeStamp };
  });
  card.addEventListener('pointermove', (e) => {
    if (!start || !e.isPrimary) return;
    const x = e.clientX - start.x, y = e.clientY - start.y;
    if (!active) {
      if (Math.abs(x) < 8 || Math.abs(x) < Math.abs(y)) return;
      active = true;
      card.setPointerCapture(e.pointerId);
      card.classList.add('dragging');
    }
    move(x);
  });
  card.addEventListener('pointerup', (e) => {
    if (!active) { start = null; return; }
    const speed = dx / Math.max(1, e.timeStamp - start.t);
    const go = Math.abs(dx) > Math.min(120, card.offsetWidth * 0.3) || (Math.abs(speed) > 0.6 && Math.abs(dx) > 40);
    card.addEventListener('click', (c) => { c.preventDefault(); c.stopPropagation(); }, { capture: true, once: true });
    if (go) decide(dx > 0, dx); else reset();
  });
  card.addEventListener('pointercancel', reset);
  card.addEventListener('dragstart', (e) => e.preventDefault());
}

function decide(like, from = 0) {
  const job = deck.list[0], card = $('.card.top');
  if (!job || !card) return;
  if (like) {
    const { area, score, ...kept } = job;
    if (!store.saveMatches([{ ...kept, area, matched: today(), notes: [] }, ...store.matches])) {
      card.style.transform = '';
      card.classList.remove('dragging');
      toast('This browser’s storage is full. Unmatch a few jobs to make room.');
      return;
    }
  } else store.passed = [...store.passed, job.id, job.key];
  deck.list.shift();
  deck.last = { job, like };
  card.classList.remove('top');
  const ghost = card.cloneNode(true), box = $('#stack').getBoundingClientRect();
  showDeck();
  showSources();
  renderNav();
  if (like) toast('It’s a match', { href: `#/dms/${encodeURIComponent(job.id)}`, label: 'Open DM' });
  if (!calm.matches) {
    ghost.classList.add('ghost');
    ghost.inert = true;
    Object.assign(ghost.style, { left: `${box.left}px`, top: `${box.top}px`, width: `${box.width}px`, height: `${box.height}px` });
    ghost.style.setProperty(like ? '--like' : '--pass', 1);
    document.body.append(ghost);
    const way = like ? 1 : -1;
    ghost.animate([{ transform: `translateX(${from}px) rotate(${from / 22}deg)` },
      { transform: `translateX(${way * (innerWidth * 0.7 + 300)}px) rotate(${way * 28}deg)` }], { duration: 320, easing: 'ease-in' })
      .finished.finally(() => ghost.remove());
  }
}

function undo() {
  if (!deck.last) return;
  const { job, like } = deck.last;
  if (like) store.saveMatches(store.matches.filter((m) => m.id !== job.id));
  else store.passed = store.passed.filter((k) => k !== job.id && k !== job.key);
  deck.list.unshift(job);
  deck.last = null;
  toastBox.classList.remove('show');
  showDeck();
  showSources();
  renderNav();
}

/* ---------- DMs ---------- */

const updateMatch = (id, change) => store.saveMatches(store.matches.map((m) => (m.id === id ? { ...m, ...change } : m)));

function closing(job) {
  if (!job.deadline) return '';
  const days = Math.round((new Date(`${job.deadline}T12:00:00`) - new Date(`${today()}T12:00:00`)) / 864e5);
  return days < 0 ? 'Closed' : days === 0 ? 'Closes today' : days <= 7 ? `Closes in ${days} ${days === 1 ? 'day' : 'days'}` : '';
}

function renderDms(id) {
  const matches = store.matches, open = matches.find((m) => m.id === id);
  if (!matches.length) {
    main.replaceChildren(h('section', { class: 'page' }, h('h1', {}, 'DMs'), h('div', { class: 'notice plain' },
      h('h2', {}, 'No matches yet'), h('p', {}, 'Jobs you like show up here, ready to apply.'),
      h('a', { class: 'button', href: '#/match' }, 'Start swiping'))));
    return;
  }
  const row = (m) => h('li', {}, h('a', { href: `#/dms/${encodeURIComponent(m.id)}`, 'aria-current': m === open ? 'true' : null },
    h('span', { class: 'avatar' }, portrait(m.employer || m.title, m.area)),
    h('span', { class: 'line' }, h('strong', {}, m.title), h('span', {}, m.employer || 'Employer not named')),
    m.applied ? h('span', { class: 'tag done' }, 'Applied') : closing(m) && h('span', { class: 'tag' }, closing(m))));
  main.replaceChildren(h('section', { class: `dms${open ? ' open' : ''}` },
    h('div', { class: 'inbox' }, h('header', {}, h('h1', {}, 'DMs'), h('a', { href: '#/profile/export' }, 'Export')),
      h('ul', {}, matches.map(row))),
    open ? thread(open) : h('div', { class: 'thread none' }, h('p', {}, 'Pick a match to read its messages.'))));
}

function thread(m) {
  const wanted = wants(m), offers = facts(m);
  const bubble = (...content) => h('div', { class: 'bubble' }, ...content);
  const notes = h('div', { class: 'notes' });
  const showNotes = () => {
    const list = store.matches.find((x) => x.id === m.id)?.notes ?? [];
    notes.replaceChildren(...list.map((n, i) => h('div', { class: 'bubble mine' }, h('p', {}, n.text),
      h('button', { 'aria-label': 'Delete note', onclick: () => { updateMatch(m.id, { notes: list.filter((_, j) => j !== i) }); showNotes(); } }, icon('close')))));
  };
  showNotes();
  const input = h('input', { type: 'text', id: 'note', maxlength: '1000', autocomplete: 'off', placeholder: 'Write a note to yourself', 'aria-label': 'Note to yourself, not sent to the employer' });
  const form = h('form', { class: 'compose', onsubmit: (e) => {
    e.preventDefault();
    const text = input.value.trim();
    if (!text) return;
    const old = store.matches.find((x) => x.id === m.id)?.notes ?? [];
    if (!updateMatch(m.id, { notes: [...old, { text, date: today() }] })) return toast('This browser’s storage is full, so the note wasn’t saved.');
    input.value = '';
    showNotes();
    notes.lastChild.scrollIntoView({ block: 'end' });
  } }, input, h('button', { class: 'round small', 'aria-label': 'Save note' }, icon('send')));
  return h('article', { class: 'thread' },
    h('header', {}, h('a', { class: 'backlink', href: '#/dms', 'aria-label': 'Back to all DMs' }, icon('back')),
      h('span', { class: 'avatar' }, portrait(m.employer || m.title, m.area)),
      h('div', { class: 'line' }, h('h2', {}, m.title), h('p', {}, [m.employer || 'Employer not named', m.location].filter(Boolean).join(' · ')))),
    h('div', { class: 'talk' },
      h('p', { class: 'when' }, `You matched on ${shortDate(m.matched)}`),
      bubble(h('p', {}, `Hi! We’re looking for: ${m.title}.`)),
      offers.length > 0 && bubble(h('p', {}, 'Here’s what we offer:'), table(offers)),
      wanted.length > 0 && bubble(h('p', {}, 'And what we’d like from you:'), table(wanted)),
      m.open?.length > 0 && bubble(h('p', {}, `Our ad doesn’t settle this, so check before you apply: ${m.open.join(', ')}.`)),
      m.description && bubble(h('details', {}, h('summary', {}, 'A bit more about the job'), h('p', { class: 'about' }, m.description))),
      bubble(h('p', {}, closing(m) === 'Closed' ? 'The closing date has passed, but the ad may still be up.' : 'Interested? Apply here:'),
        outside(m.url, { class: 'button' }, 'Open and apply ', icon('out')),
        m.sourceUrl && m.sourceUrl !== m.url && h('p', { class: 'via' }, outside(m.sourceUrl, {}, `See the ad on ${m.source}`)),
        (m.alsoOn ?? []).map((a) => safeUrl(a.url) && h('p', { class: 'via' }, outside(a.url, {}, `Also on ${a.source}`)))),
      notes),
    h('footer', {},
      h('div', { class: 'row' },
        h('button', { class: 'button quiet', 'aria-pressed': String(Boolean(m.applied)), onclick: () => { updateMatch(m.id, { applied: m.applied ? null : today() }); renderDms(m.id); } },
          m.applied ? `Applied ${shortDate(m.applied)} (undo)` : 'Mark as applied'),
        h('button', { class: 'button quiet danger', onclick: () => {
          if (!confirm(`Unmatch “${m.title}”? Your notes on it are deleted too.`)) return;
          store.saveMatches(store.matches.filter((x) => x.id !== m.id));
          store.passed = [...store.passed, m.id, m.key];
          if (deck.last?.job.id === m.id) deck.last = null;
          renderNav();
          location.hash = '#/dms';
        } }, 'Unmatch')),
      form));
}

/* ---------- Profile ---------- */

const EMPTY = { countries: [], areas: [], keywords: [], experience: null, languages: {}, degree: null, days: null, strict: false, foreignAds: false };

function profileForm(profile, { setup }) {
  const chip = (name, value, label, checked) => h('label', { class: 'chip' }, h('input', { type: 'checkbox', name, value, checked }), h('span', {}, label));
  const options = (pairs, current) => pairs.map(([value, label]) => h('option', { value, selected: String(current ?? '') === String(value) }, label));
  const eu = Object.keys(COUNTRIES).filter((c) => !NON_EU.includes(c));
  const countries = h('div', { class: 'chips' }, Object.entries(COUNTRIES).sort((a, b) => a[1].name.localeCompare(b[1].name))
    .map(([code, c]) => chip('country', code, c.name, profile.countries.includes(code))));
  const boxes = () => [...countries.querySelectorAll('input')];
  const setCountries = (codes) => { boxes().forEach((b) => { b.checked = codes.includes(b.value); }); };

  const languages = h('div', { class: 'languages' });
  const addLanguage = (code = '', level = 4) => {
    const row = h('div', { class: 'language' },
      h('select', { name: 'language', 'aria-label': 'Language' }, options([['', 'Choose a language'], ...Object.entries(LANG_NAME).sort((a, b) => a[1].localeCompare(b[1]))], code)),
      h('select', { name: 'level', 'aria-label': 'Level' }, options([[1, 'A1 beginner'], [2, 'A2 basic'], [3, 'B1 conversational'], [4, 'B2 confident'], [5, 'C1 fluent'], [6, 'C2 or native']], level)),
      h('button', { type: 'button', class: 'round small plain', 'aria-label': 'Remove language', onclick: () => { row.remove(); if (!languages.children.length) addLanguage(); } }, icon('close')));
    languages.append(row);
  };
  const spoken = Object.entries(profile.languages);
  spoken.length ? spoken.forEach(([c, l]) => addLanguage(c, l)) : addLanguage('en', 5);

  const face = h('div', { class: 'selfie' }, portrait('you', profile.areas[0]));
  const error = h('p', { class: 'error', role: 'alert' });
  const keywords = h('input', { type: 'text', id: 'keywords', value: profile.keywords.join(', '), placeholder: 'marine biologist, translator', maxlength: '200' });
  const experience = h('select', { id: 'experience' }, options([['', 'Don’t filter'], [0, 'None yet'], ...[1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 12, 15].map((n) => [n, `${n} ${n === 1 ? 'year' : 'years'}`])], profile.experience));
  const degree = h('select', { id: 'degree' }, options([['', 'Don’t filter'], [0, 'None'], [3, 'Secondary school'], [4, 'Vocational'], [6, 'Bachelor'], [7, 'Master'], [8, 'PhD']], profile.degree));
  const days = h('select', { id: 'days' }, options([['', 'Any time'], [1, 'Last day'], [3, 'Last 3 days'], [7, 'Last week'], [14, 'Last 2 weeks']], profile.days));
  const toggle = (id, checked, label, hint) => h('label', { class: 'toggle' }, h('input', { type: 'checkbox', id, checked }), h('span', {}, h('strong', {}, label), h('small', {}, hint)));
  const field = (id, label, control) => h('div', { class: 'field' }, h('label', { for: id }, label), control);

  const form = h('form', { class: 'profile', novalidate: true, onsubmit: (e) => {
    e.preventDefault();
    const checked = (name) => [...form.querySelectorAll(`input[name=${name}]:checked`)].map((i) => i.value);
    const number = (select) => (select.value === '' ? null : Number(select.value));
    const next = {
      countries: checked('country'), areas: checked('area'),
      keywords: [...new Set(keywords.value.split(',').map((k) => k.trim()).filter((k) => /[\p{L}\p{N}]/u.test(k)))],
      experience: number(experience), degree: number(degree), days: number(days),
      languages: Object.fromEntries([...languages.children].map((r) => [...r.querySelectorAll('select')].map((s) => s.value)).filter(([c]) => c).map(([c, l]) => [c, Number(l)])),
      strict: form.querySelector('#strict').checked, foreignAds: form.querySelector('#foreign').checked,
    };
    const problem = !next.areas.length && !next.keywords.length ? ['Pick at least one field, or type a job title.', '#fields']
      : !next.countries.length ? ['Pick at least one country.', '#where'] : null;
    error.textContent = problem?.[0] ?? '';
    if (problem) return form.querySelector(problem[1]).scrollIntoView({ block: 'center', behavior: calm.matches ? 'auto' : 'smooth' });
    store.profile = next;
    if (!store.profile) { error.textContent = 'This browser blocks storage for this site, so your profile can’t be saved. Private windows often do this.'; return; }
    location.hash = '#/match';
    if (!setup) toast('Profile saved');
  } },
    h('div', { class: 'intro' }, face, h('div', {}, h('h1', {}, setup ? 'Set up your profile' : 'Your profile'),
      h('p', {}, setup ? 'Tell us your type. We’ll line up jobs from across Europe for you to swipe on.' : 'Change what you’re looking for and your matches update.'))),
    h('fieldset', { id: 'fields', onchange: () => face.replaceChildren(portrait('you', form.querySelector('input[name=area]:checked')?.value)) },
      h('legend', {}, 'What do you do?'), h('div', { class: 'chips' }, allAreas.map((a) => chip('area', a, areaNames[a] ?? a, profile.areas.includes(a)))),
      h('div', { class: 'field' }, h('label', { for: 'keywords' }, 'Or type job titles, separated by commas'), keywords,
        h('small', {}, 'Titles outside the fields above find fewer jobs: they are searched live only in Sweden and remote listings.'))),
    h('fieldset', { id: 'where' }, h('legend', {}, 'Where would you work?'),
      h('div', { class: 'row' }, h('button', { type: 'button', class: 'button quiet', onclick: () => setCountries(eu) }, 'All of the EU'),
        h('button', { type: 'button', class: 'button quiet', onclick: () => setCountries([]) }, 'Clear')), countries),
    h('fieldset', {}, h('legend', {}, 'Which languages do you speak?'), languages,
      h('button', { type: 'button', class: 'button quiet', onclick: () => { addLanguage(); languages.lastChild.querySelector('select').focus(); } }, 'Add a language')),
    h('fieldset', {}, h('legend', {}, 'What do you bring?'), h('div', { class: 'pair' },
      field('experience', 'Experience', experience), field('degree', 'Highest degree', degree))),
    h('fieldset', {}, h('legend', {}, 'How picky are you?'), field('days', 'Posted', days),
      toggle('strict', profile.strict, 'Only sure things', 'Hide jobs that don’t state a requirement you filter on.'),
      toggle('foreign', profile.foreignAds, 'Show ads in languages I don’t speak', 'Useful with a translator. Jobs that require a language you don’t have stay hidden.')),
    h('div', { class: 'submit' }, error, h('button', { class: 'button big' }, setup ? 'Start matching' : 'Save profile'),
      setup && h('small', {}, 'Your profile and matches stay in this browser.')));
  return form;
}

function renderSetup() {
  main.replaceChildren(h('section', { class: 'page' }, h('p', { class: 'brand' }, h('img', { src: 'icon.svg', alt: '', width: 32, height: 32 }), APP_NAME),
    profileForm(EMPTY, { setup: true })));
}

function renderProfile(part) {
  const matches = store.matches;
  const exports = h('section', { class: 'panel', id: 'export', tabindex: '-1' }, h('h2', {}, 'Export your matches'),
    h('p', {}, matches.length ? `${matches.length} ${matches.length === 1 ? 'job' : 'jobs'} with links, details and your notes.` : 'Like a job first, then you can export it here.'),
    h('div', { class: 'formats' }, FORMATS.map((f) => {
      const usable = f.id === 'ics' ? matches.some((m) => m.deadline && !m.applied) : matches.length > 0;
      return h('button', { class: 'format', disabled: !usable, onclick: () => { download(f, store.matches); toast(`Saved job-matches.${f.ext}`); } },
        h('strong', {}, f.name), h('small', {}, f.id === 'ics' && matches.length && !usable ? 'No match states a closing date' : f.hint));
    })));
  const data = h('section', { class: 'panel' }, h('h2', {}, 'Your data'),
    h('p', {}, 'Your profile, matches and notes are saved only in this browser. When you search, your search words go to the live job services (Jobicy, and Arbetsförmedlingen if you chose Sweden).'),
    h('button', { class: 'button quiet danger', onclick: () => {
      if (!confirm('Delete your profile, matches and notes from this browser? This can’t be undone.')) return;
      store.clear();
      Object.assign(deck, { key: '', jobs: [], list: [], status: null, last: null, loading: false, run: deck.run + 1 });
      location.hash = '#/setup';
    } }, 'Delete everything'));
  main.replaceChildren(h('section', { class: 'page' }, profileForm({ ...EMPTY, ...store.profile }, { setup: false }), exports, data));
  if (part === 'export') { exports.scrollIntoView(); exports.focus({ preventScroll: true }); }
}

/* ---------- Navigation ---------- */

function renderNav() {
  const page = route()[0], count = store.matches.filter((m) => !m.applied).length;
  nav.hidden = page === 'setup';
  document.body.classList.toggle('bare', page === 'setup');
  nav.replaceChildren(h('a', { class: 'brand', href: '#/match' }, h('img', { src: 'icon.svg', alt: '', width: 32, height: 32 }), APP_NAME),
    ...[['match', 'Match'], ['dms', 'DMs'], ['profile', 'Profile']].map(([id, label]) =>
      h('a', { class: 'tab', href: `#/${id}`, 'aria-current': page === id ? 'page' : null }, icon(id), h('span', {}, label),
        id === 'dms' && count > 0 && h('span', { class: 'badge', 'aria-label': `${count} to apply to` }, count > 99 ? '99+' : String(count)))));
}

function route() {
  const [page, ...rest] = location.hash.replace(/^#\/?/, '').split('/');
  let part = rest.join('/');
  try { part = decodeURIComponent(part); } catch { part = ''; }
  if (!store.profile) return ['setup', ''];
  return [['match', 'dms', 'profile'].includes(page) ? page : 'match', part];
}

function render() {
  const [page, part] = route();
  document.title = `${{ setup: 'Set up your profile', match: 'Match', dms: 'DMs', profile: 'Profile' }[page]} · ${APP_NAME}`;
  if (toastBox.querySelector('a')) toastBox.classList.remove('show');
  renderNav();
  scrollTo(0, 0);
  ({ setup: renderSetup, match: renderMatch, dms: () => renderDms(part), profile: () => renderProfile(part) })[page]();
  if (part !== 'export') main.focus({ preventScroll: true });
}

addEventListener('keydown', (e) => {
  if (route()[0] !== 'match' || e.ctrlKey || e.metaKey || e.altKey || e.target.closest?.('input, select, textarea, summary')) return;
  const card = $('.card.top');
  const act = { ArrowLeft: () => decide(false), ArrowRight: () => decide(true), z: undo, Z: undo,
    ArrowDown: () => card?.scrollBy({ top: 160, behavior: calm.matches ? 'auto' : 'smooth' }),
    ArrowUp: () => card?.scrollBy({ top: -160, behavior: calm.matches ? 'auto' : 'smooth' }) }[e.key];
  if (!act || (e.repeat && !e.key.startsWith('ArrowUp') && !e.key.startsWith('ArrowDown'))) return;
  e.preventDefault();
  act();
});
addEventListener('hashchange', render);
render();
