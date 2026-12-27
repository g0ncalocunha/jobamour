// Reading requirements out of ads and comparing them with a profile.
// This is the browser version of the same steps in collector/eu_job_finder.py.
import {
  COUNTRIES, AREAS, CEFR, DEGREE_NAME, LANG_NAME, LANG_WORDS, STOPWORDS, PATTERNS, DEGREE_PATTERNS,
} from './rules.js';

const re = (name, flags = '') => new RegExp(PATTERNS[name], flags);
const OPTIONAL = re('OPTIONAL'), NEGATED = re('NEGATED'), LANG_CUE = re('LANG_CUE'), ALTERNATIVE = re('ALTERNATIVE'),
  LEVEL = re('LEVEL'), EXPERIENCE = re('EXPERIENCE'), COMPANY = re('COMPANY'), EQUIVALENT = re('EQUIVALENT'),
  SALARY = re('SALARY', 'i');
const DEGREES = DEGREE_PATTERNS.map(([rank, pattern]) => [rank, new RegExp(pattern)]);
const LANG_FINDER = Object.entries(LANG_WORDS).map(([code, words]) => `(?<l_${code}>\\b(?:${words}))`).join('|');
const STOP = Object.entries(STOPWORDS).map(([code, words]) => [code, new Set(words)]);

export function fold(text) {
  return String(text ?? '').toLowerCase()
    .replace(/ß/g, 'ss').replace(/ø/g, 'o').replace(/æ/g, 'ae').replace(/ł/g, 'l')
    .normalize('NFKD').replace(/\p{M}/gu, '')
    .replace(/\u2019/g, "'").replace(/[\u2013\u2014]/g, '-');
}

/** HTML to plain text, keeping line breaks. */
export function clean(text) {
  const plain = String(text ?? '')
    .replace(/<(script|style)\b[\s\S]*?<\/\1>/gi, ' ')
    .replace(/<br\s*\/?>|<\/(p|li|ul|ol|div|h\d|tr)>/gi, '\n')
    .replace(/<[a-zA-Z/!][^>]*>/g, ' ');
  return decodeEntities(plain).replace(/[ \t\r\xa0]+/g, ' ').replace(/\s*\n\s*/g, '\n').trim();
}

const ENTITIES = { amp: '&', lt: '<', gt: '>', quot: '"', apos: "'", nbsp: ' ', ndash: '–', mdash: '—', hellip: '…',
  rsquo: '’', lsquo: '‘', ldquo: '“', rdquo: '”', bull: '•', euro: '€', pound: '£', auml: 'ä', ouml: 'ö', uuml: 'ü',
  Auml: 'Ä', Ouml: 'Ö', Uuml: 'Ü', szlig: 'ß', aring: 'å', Aring: 'Å', eacute: 'é', egrave: 'è', agrave: 'à', ccedil: 'ç' };
function decodeEntities(text) {
  return text.replace(/&(?:#(\d+)|#x([\da-f]+)|(\w+));/gi, (whole, dec, hex, name) => {
    if (name) return ENTITIES[name] ?? whole;
    const code = dec ? Number(dec) : parseInt(hex, 16);
    return code > 0 && code <= 0x10ffff ? String.fromCodePoint(code) : whole;
  });
}

export function toDate(value) {
  if (!value || value === true) return '';
  if (typeof value === 'number' || /^\d{10,}$/.test(String(value).trim())) {
    const number = Number(value);
    const date = new Date(number > 1e11 ? number : number * 1000);
    return Number.isNaN(date.getTime()) ? '' : date.toISOString().slice(0, 10);
  }
  return /^\d{4}-\d{2}-\d{2}/.exec(String(value))?.[0] ?? '';
}

/** The address if it is an ordinary web link, otherwise ''. */
export function safeUrl(value) {
  try {
    const url = new URL(String(value ?? '').trim());
    return ['http:', 'https:'].includes(url.protocol) ? url.href : '';
  } catch { return ''; }
}

export function money(low, high, currency = '', period = '') {
  low = Number(low) || 0; high = Number(high) || 0;
  if (!low && !high) return '';
  const show = (n) => Math.round(n).toLocaleString('en-US');
  const unit = { annual: 'year', yearly: 'year', annually: 'year', monthly: 'month', weekly: 'week', daily: 'day',
    hourly: 'hour' }[String(period || '').toLowerCase()] ?? period;
  const amount = low && high ? (low === high ? show(low) : `${show(low)} - ${show(high)}`)
    : low ? `from ${show(low)}` : `up to ${show(high)}`;
  return [amount, currency, unit && `per ${unit}`].filter(Boolean).join(' ');
}

const escape = (text) => text.replace(/[\\^$.*+?()[\]{}|/]/g, '\\$&');

const COUNTRY_FINDERS = Object.entries(COUNTRIES).map(([code, { name, other }]) =>
  [code, new RegExp(`\\b(?:${[name.toLowerCase(), ...other].map(escape).join('|')})\\b`)]);
export function findCountries(text) {
  const folded = fold(text);
  return COUNTRY_FINDERS.filter(([, finder]) => finder.test(folded)).map(([code]) => code);
}

const sentences = (text) => fold(text).split(/[.!?;•·\n]+(?=\s|$)|\n+/).map((s) => s.trim()).filter(Boolean);

/** Is the clause around a match only a nice-to-have? */
function isOptional(sentence, start, end) {
  const before = sentence.slice(0, start);
  const left = Math.max(before.lastIndexOf(','), before.lastIndexOf('('),
    before.lastIndexOf(' but '), before.lastIndexOf(' aber ')) + 1;
  let right = sentence.indexOf(',', end);
  let clause = sentence.slice(left, right >= 0 ? right : undefined);
  while (right >= 0 && clause.trim().split(/\s+/).length <= 3 && !LANG_CUE.test(clause)) {
    right = sentence.indexOf(',', right + 1);
    clause = sentence.slice(left, right >= 0 ? right : undefined);
  }
  return OPTIONAL.test(clause);
}

/** Required languages as groups of alternatives: [{de: 5}, {en: 0, sv: 0}]. 0 = no level given. */
export function languagesInText(text) {
  const groups = [];
  for (const sentence of sentences(text)) {
    if (NEGATED.test(sentence) || !LANG_CUE.test(sentence)) continue;
    let previousEnd = -1, previousGroup = null;
    for (const match of sentence.matchAll(new RegExp(LANG_FINDER, 'g'))) {
      const code = Object.keys(match.groups).find((k) => match.groups[k] !== undefined).slice(2);
      const start = match.index, end = start + match[0].length;
      if (!LANG_CUE.test(sentence.slice(Math.max(0, start - 70), end + 70)) || isOptional(sentence, start, end)) continue;
      const found = LEVEL.exec(sentence.slice(end, end + 25))
        ?? /\b([abc][12])[ -]+(?:level )?(?:in )?$/.exec(sentence.slice(0, start));
      const level = found ? CEFR[found[1].toUpperCase()] : 0;
      if (previousGroup && ALTERNATIVE.test(sentence.slice(previousEnd, start))) {
        previousGroup[code] = Math.max(level, previousGroup[code] ?? 0);
      } else {
        previousGroup = { [code]: level };
        groups.push(previousGroup);
      }
      previousEnd = end;
    }
  }
  const unique = new Map();
  for (const group of groups) {
    const key = Object.keys(group).sort().join();
    const same = unique.get(key);
    if (!same) unique.set(key, group);
    else for (const code in group) same[code] = Math.max(same[code], group[code]);
  }
  return [...unique.values()];
}

export function adLanguage(text) {
  const words = (fold(text).match(/[a-z]+/g) ?? []).slice(0, 600);
  if (words.length < 25) return '';
  const [first, second] = STOP
    .map(([code, stop]) => [words.filter((w) => stop.has(w)).length / words.length, code])
    .sort((a, b) => b[0] - a[0]);
  return first[0] >= 0.12 && first[0] > second[0] * 1.15 ? first[1] : '';
}

export function experienceInText(title, text) {
  const found = [];
  for (const sentence of sentences(text)) {
    for (const match of sentence.matchAll(re('YEARS', 'g'))) {
      const years = Number(match[1]), start = match.index, end = start + match[0].length;
      if (years <= 15 && EXPERIENCE.test(sentence.slice(Math.max(0, start - 60), end + 60))
        && !COMPANY.test(sentence.slice(Math.max(0, start - 45), start)) && !isOptional(sentence, start, end)) {
        found.push(years);
      }
    }
  }
  if (found.length) return [Math.max(...found), 'ad text'];
  title = fold(title);
  if (/\b(junior|trainee|intern|internship|graduate|entry[- ]level|praktikum|praktikant\w*|stage|stagiaire|werkstudent\w*|estagi\w*|becario|working student)\b/.test(title)) return [0, 'job title'];
  if (/\b(head of|director|principal|vp)\b/.test(title)) return [8, 'assumed from job title'];
  if (/\b(senior|sr|lead|staff)\b/.test(title)) return [5, 'assumed from job title'];
  return [null, ''];
}

export function degreeInText(title, text) {
  if (/\bph\.?d\b.{0,12}(?:position|student|candidate|fellow)|doktorand|doctorant|promovendus|doctoral (?:student|candidate|researcher)/.test(fold(title))) return [7, false];
  const ranks = [];
  let equivalent = false;
  for (const sentence of sentences(text)) {
    for (const [rank, pattern] of DEGREES) {
      const match = pattern.exec(sentence);
      if (match && !NEGATED.test(sentence) && !isOptional(sentence, match.index, match.index + match[0].length)) {
        ranks.push(rank);
        equivalent ||= EQUIVALENT.test(sentence);
      }
    }
  }
  return ranks.length ? [Math.min(...ranks), equivalent] : [null, false];
}

/** Fill the gaps of a live ad from its text. What the source states itself always wins. */
export function readText(job) {
  const text = job.description ?? '';
  if (job.experience == null) [job.experience, job.experienceNote] = experienceInText(job.title, text);
  if (job.degree == null) [job.degree, job.degreeEquivalent] = degreeInText(job.title, text);
  job.languages ??= [];
  for (const group of languagesInText(`${job.title}\n${text}`)) {
    if (!job.languages.some((known) => Object.keys(group).some((code) => code in known))) job.languages.push(group);
  }
  job.adLanguage ||= adLanguage(text);
  if (!job.salary) {
    const match = SALARY.exec(text);
    if (match) job.salary = `${match[0].replace(/\s+/g, ' ').trim()} (from ad text, check it)`;
  }
  return job;
}

/** Search words of a profile: language -> words. Free text counts for every language. */
export function termsOf(profile) {
  const terms = {};
  const add = (code, words) => { (terms[code] ??= []).push(...words); };
  for (const area of profile.areas ?? []) for (const [code, words] of Object.entries(AREAS[area] ?? {})) add(code, words);
  if (profile.keywords?.length) add('en', profile.keywords);
  return terms;
}

const termCache = new Map();
/** Every word of the term occurs in the (folded) text; endings may differ. */
export function matchesTerm(term, text) {
  let finders = termCache.get(term);
  if (!finders) {
    finders = (fold(term).match(/[\p{L}\p{N}_+#.]+/gu) ?? []).map((w) => {
      const long = w.length > 4;
      return new RegExp(`(?:(?<![\\p{L}\\p{N}_])|(?<=[a-z]))${escape(long ? w.slice(0, Math.max(4, w.length - 2)) : w)}${long ? '' : '(?![\\p{L}\\p{N}_])'}`, 'u');
    });
    termCache.set(term, finders);
  }
  return finders.length > 0 && finders.every((finder) => finder.test(text));
}

const localDay = (date) => `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, '0')}-${String(date.getDate()).padStart(2, '0')}`;
export const today = () => localDay(new Date());

/**
 * Compare a job with a profile. Returns null when it clearly does not fit, otherwise
 * { score, open } where open lists what the ad leaves unsaid.
 */
export function judge(job, profile, terms = termsOf(profile)) {
  const open = [];
  if (job.countries?.length) {
    if (!job.countries.some((c) => profile.countries.includes(c))) return null;
  } else open.push('country');

  if (job.deadline && job.deadline < today()) return null;
  if (profile.days && job.published) {
    const since = new Date();
    since.setDate(since.getDate() - profile.days);
    if (job.published < localDay(since)) return null;
  }

  // The collector already checked ads against the full text of their field
  let areaMatch = job.area && profile.areas?.includes(job.area) ? job.areaMatch : '';
  const all = Object.values(terms).flat();
  if (!areaMatch && all.length) {
    const title = fold(job.title), body = fold(`${job.occupation ?? ''} ${job.description ?? ''}`);
    if (all.some((t) => matchesTerm(t, title))) areaMatch = 'title';
    else if (all.some((t) => matchesTerm(t, body))) areaMatch = 'ad text';
    else return null;
  }
  if (areaMatch === 'suggested by source') open.push('field');

  if (profile.experience != null) {
    if (job.experience == null) open.push('experience');
    else if (job.experience > profile.experience) return null;
  }

  if (profile.degree != null) {
    if (job.degree == null) open.push('degree');
    else if (job.degree > profile.degree) {
      if (!job.degreeEquivalent) return null;
      open.push(`degree (${DEGREE_NAME[job.degree]} or equivalent)`);
    }
  }

  const spoken = profile.languages ?? {};
  if (Object.keys(spoken).length) {
    const canRead = (code) => profile.foreignAds || (spoken[code] ?? 0) >= CEFR.B1;
    const groups = job.languages ?? [];
    for (const group of groups) {
      if (!Object.entries(group).some(([code, level]) => (spoken[code] ?? 0) >= (level || CEFR.B1))) return null;
    }
    if (!groups.length) {
      if (job.adLanguage && !canRead(job.adLanguage)) return null;
      open.push('language');
    } else if (job.adLanguage && !canRead(job.adLanguage)) {
      open.push(`ad is written in ${LANG_NAME[job.adLanguage] ?? job.adLanguage}`);
    }
  }

  if (profile.strict && open.length) return null;
  const score = ({ title: 6, 'ad text': 3 }[areaMatch] ?? 0) - open.length + (job.salary ? 1 : 0) + (job.start ? 1 : 0);
  return { score, open };
}

/** Same title, employer and town: the same job on two sites. */
export function sameJobKey(job) {
  const employer = fold(job.employer).replace(/\b(gmbh|ag|bv|b v|ab|sa|srl|ltd|se|co kg|nv|lda)\b|[^\p{L}\p{N}_]/gu, '');
  if (!employer) return job.id;
  const title = fold(job.title).replace(/\([^)]{1,12}\)/g, '').replace(/[^\p{L}\p{N}_]/gu, '');
  return `${title}|${employer}|${fold(job.location).split(',')[0].trim()}`;
}

/** Best first, taking turns between countries so a large one does not fill the deck. */
export function buildDeck(jobs, profile, seen = new Set()) {
  const terms = termsOf(profile), unique = new Map();
  for (const job of jobs) {
    if (seen.has(job.id)) continue;
    const verdict = judge(job, profile, terms);
    if (!verdict) continue;
    const key = sameJobKey(job);
    if (seen.has(key)) continue;
    const entry = { ...job, ...verdict, key };
    const other = unique.get(key);
    if (!other || other.score < entry.score) unique.set(key, entry);
  }
  const queues = new Map();
  const order = [...unique.values()].sort((a, b) => b.score - a.score || (b.published ?? '').localeCompare(a.published ?? ''));
  for (const job of order) {
    const country = job.countries?.length > 5 ? 'many' : job.countries?.find((c) => profile.countries.includes(c)) ?? '';
    if (!queues.has(country)) queues.set(country, []);
    queues.get(country).push(job);
  }
  const deck = [], lists = [...queues.values()];
  for (let i = 0; deck.length < order.length; i++) for (const list of lists) if (list[i]) deck.push(list[i]);
  return deck;
}

export function languageText(groups) {
  const levels = Object.fromEntries(Object.entries(CEFR).map(([k, v]) => [v, k]));
  return (groups ?? []).map((group) => Object.entries(group)
    .map(([code, level]) => `${LANG_NAME[code] ?? code}${level ? ` ${levels[level]}` : ''}`).join(' or ')).join(', ');
}
