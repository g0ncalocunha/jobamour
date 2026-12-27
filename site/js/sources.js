// Where jobs come from: the files our collector publishes, plus the services a web page may call itself.
import { COUNTRIES, LANG_WORDS, AREAS } from './rules.js';
import { clean, findCountries, fold, money, readText, safeUrl, termsOf, toDate } from './matching.js';

const TIMEOUT = 25_000;

async function getJson(url) {
  const response = await fetch(url, { signal: AbortSignal.timeout(TIMEOUT), credentials: 'omit', referrerPolicy: 'no-referrer' });
  if (!response.ok) throw new Error(`HTTP ${response.status}`);
  return response.json();
}

async function collected(profile) {
  const index = await getJson('data/index.json');
  const known = Object.keys(index.areas ?? {});
  // Free search words can occur in any field, so they need every file
  const areas = profile.keywords?.length ? known : known.filter((a) => profile.areas.includes(a));
  if (!areas.length) return { jobs: [], updated: null };
  const files = await Promise.allSettled(areas.map((a) => getJson(`data/${a}.json`)));
  const good = files.filter((f) => f.status === 'fulfilled').map((f) => f.value);
  if (!good.length) throw files[0].reason;
  return {
    jobs: good.flatMap((file) => file.jobs.map((job) => ({ ...job, area: file.area }))),
    updated: good.map((f) => f.updated).sort()[0],
  };
}

const canRead = (profile, code) => profile.foreignAds || !Object.keys(profile.languages ?? {}).length
  || (profile.languages[code] ?? 0) >= 3;

async function sweden(profile) {
  const terms = termsOf(profile);
  const words = [...new Set([...(terms.en ?? []), ...(canRead(profile, 'sv') ? terms.sv ?? [] : [])])].slice(0, 6);
  const results = await Promise.all(words.map((q) => getJson(`https://jobsearch.api.jobtechdev.se/search?${new URLSearchParams({ q, limit: 100 })}`)));
  return results.flatMap((r) => r.hits ?? []).filter((x) => !x.removed).map(parseSweden);
}

export function parseSweden(x) {
  const label = (key) => clean(x[key]?.label);
  const address = x.workplace_address ?? {}, page = safeUrl(x.webpage_url);
  const languages = (x.must_have?.languages ?? []).flatMap((item) => Object.entries(LANG_WORDS)
    .filter(([, words]) => new RegExp(`^(?:${words})`).test(fold(item.label))).map(([code]) => ({ [code]: 0 })));
  const ranks = (x.must_have?.education_level ?? []).map(({ label: text }) => {
    const t = fold(text);
    return t.includes('forskar') ? 8 : t.includes('eftergymnasial') ? (t.includes('tre ar') ? 6 : 5) : t.includes('gymnasial') ? 3 : null;
  }).filter((r) => r != null);
  const countries = findCountries(address.country || 'Sverige');
  return readText({
    id: `Arbetsförmedlingen:${x.id}`, source: 'Arbetsförmedlingen', title: clean(x.headline), employer: clean(x.employer?.name),
    occupation: label('occupation'), countries,
    location: [address.city || address.municipality, COUNTRIES[countries[0]]?.name ?? address.country].filter(Boolean).join(', '),
    description: clean(x.description?.text), start: clean(x.access).slice(0, 80),
    salary: clean(x.salary_description).slice(0, 200) || (label('salary_type') ? `${label('salary_type')} (amount not stated)` : ''),
    contract: [label('employment_type'), label('duration')].filter(Boolean).join(' / '), schedule: label('working_hours_type'),
    published: toDate(x.publication_date), deadline: toDate(x.application_deadline), positions: x.number_of_vacancies,
    languages, degree: ranks.length ? Math.min(...ranks) : null,
    experience: x.experience_required === false ? 0 : null,
    url: safeUrl(x.application_details?.url) || page, sourceUrl: page,
  });
}

async function arbeitnow() {
  return ((await getJson('https://www.arbeitnow.com/api/job-board-api?page=1')).data ?? []).map(parseArbeitnow);
}

export function parseArbeitnow(x) {
  const url = safeUrl(x.url);
  return readText({
    id: `Arbeitnow:${x.slug}`, source: 'Arbeitnow', title: clean(x.title), employer: clean(x.company_name),
    countries: findCountries(x.location), location: clean(x.location), remote: Boolean(x.remote), description: clean(x.description),
    occupation: (x.tags ?? []).join(', '), contract: (x.job_types ?? []).join(', '), published: toDate(x.created_at), url, sourceUrl: url,
  });
}

async function jobicy(profile) {
  const words = termsOf(profile).en ?? [];
  const query = new URLSearchParams({ count: 100, geo: 'europe', tag: words.join(',').slice(0, 140) });
  return ((await getJson(`https://jobicy.com/api/jobs?${query}`)).jobs ?? []).map(parseJobicy);
}

export function parseJobicy(x) {
  const geo = clean(x.jobGeo), level = fold(x.jobLevel), url = safeUrl(x.url);
  const experience = /junior|entry/.test(level) ? 0 : /senior/.test(level) ? 5 : /director/.test(level) ? 8 : null;
  const named = findCountries(geo);
  return readText({
    id: `Jobicy:${x.id}`, source: 'Jobicy', title: clean(x.jobTitle), employer: clean(x.companyName),
    countries: /\b(europe|emea|eu|eea|anywhere|worldwide)\b/i.test(geo) ? Object.keys(COUNTRIES) : named.length ? named : ['other'],
    location: `Remote (${geo})`, remote: true, description: clean(x.jobDescription || x.jobExcerpt),
    salary: money(x.salaryMin, x.salaryMax, x.salaryCurrency, x.salaryPeriod), contract: [x.jobType ?? []].flat().join(', '),
    experience, experienceNote: experience == null ? '' : 'assumed from level',
    published: toDate(x.pubDate), deadline: toDate(x.expiryDate), url, sourceUrl: url,
  });
}

/** Ask every source at once. onJobs runs as each one answers; a source that fails does not stop the others. */
export async function loadJobs(profile, onJobs) {
  const status = [];
  const tasks = [
    ['EURES and national services', async () => {
      const { jobs, updated } = await collected(profile);
      return { jobs, updated };
    }],
    ['Jobicy (remote)', async () => ({ jobs: await jobicy(profile) })],
  ];
  if (profile.countries.includes('SE')) tasks.push(['Arbetsförmedlingen, Sweden', async () => ({ jobs: await sweden(profile) })]);
  if (profile.countries.includes('DE')) tasks.push(['Arbeitnow, Germany', async () => ({ jobs: await arbeitnow() })]);
  await Promise.all(tasks.map(async ([name, run]) => {
    try {
      const { jobs, updated } = await run();
      status.push({ name, ok: true, count: jobs.length, updated });
      onJobs(jobs.filter((j) => j.title && j.url));
    } catch (error) {
      status.push({ name, ok: false, count: 0, error: error.name === 'TimeoutError' ? 'took too long' : 'did not answer' });
    }
  }));
  return status;
}

export const areaNames = {
  software: 'Software', data: 'Data', 'it-support': 'IT support', mechanical: 'Mechanical', electrical: 'Electrical',
  nursing: 'Nursing', hospitality: 'Hospitality', construction: 'Construction', logistics: 'Logistics', finance: 'Finance',
  marketing: 'Marketing', sales: 'Sales', teaching: 'Teaching', research: 'Research',
};
export const allAreas = Object.keys(AREAS);
