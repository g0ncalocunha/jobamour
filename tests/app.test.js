import test from 'node:test';
import assert from 'node:assert/strict';
import { buildDeck, clean, judge, languagesInText, matchesTerm, fold, safeUrl, experienceInText } from '../site/js/matching.js';
import { parseArbeitnow, parseJobicy, parseSweden } from '../site/js/sources.js';
import { toCalendar, toCsv, toHtml, toJson, toMarkdown } from '../site/js/export.js';

const profile = { countries: ['NL', 'DE'], areas: ['software'], keywords: [], languages: { en: 5 }, experience: 3, degree: 6, days: null, strict: false, foreignAds: false };
const job = (over = {}) => ({ id: 'x:1', source: 'x', title: 'Software Engineer', employer: 'Acme', countries: ['NL'], location: 'Delft, Netherlands',
  area: 'software', areaMatch: 'title', experience: 2, degree: 6, languages: [{ en: 0 }], url: 'https://example.com/1', ...over });

test('keeps a job that fits and drops one that asks for more', () => {
  assert.deepEqual(judge(job(), profile).open, []);
  assert.equal(judge(job({ experience: 5 }), profile), null);
  assert.equal(judge(job({ degree: 7 }), profile), null);
  assert.equal(judge(job({ languages: [{ de: 4 }] }), profile), null);
  assert.equal(judge(job({ countries: ['FR'] }), profile), null);
  assert.equal(judge(job({ deadline: '2001-01-01' }), profile), null);
  assert.equal(judge(job({ published: '2001-01-01' }), { ...profile, days: 7 }), null);
});
test('either language is enough, and equivalent experience counts', () => {
  assert.ok(judge(job({ languages: [{ de: 0, en: 0 }] }), profile));
  assert.deepEqual(judge(job({ degree: 7, degreeEquivalent: true }), profile).open, ['degree (master or equivalent)']);
});
test('unknowns are listed, or dropped when strict', () => {
  const vague = job({ experience: undefined, degree: undefined, languages: undefined });
  assert.deepEqual(judge(vague, profile).open, ['experience', 'degree', 'language']);
  assert.equal(judge(vague, { ...profile, strict: true }), null);
});
test('ads in a language the visitor did not list', () => {
  const german = job({ languages: undefined, adLanguage: 'de' });
  assert.equal(judge(german, profile), null);
  assert.ok(judge(german, { ...profile, foreignAds: true }));
});
test('typed job titles are matched against the ad', () => {
  const own = { ...profile, areas: [], keywords: ['marine biologist'] };
  assert.equal(judge(job(), own), null);
  assert.ok(judge(job({ title: 'Marine Biologists wanted' }), own));
  assert.ok(matchesTerm('.NET', fold('Senior .NET developer')));
  assert.ok(matchesTerm('προγραμματιστής', fold('Ζητείται προγραμματιστής')));
});
test('deck merges duplicates, skips seen jobs and alternates countries', () => {
  const jobs = [job(), job({ id: 'y:1', source: 'y' }), job({ id: 'x:2', title: 'Software Developer' }), job({ id: 'x:3', countries: ['DE'], location: 'Bonn' })];
  const list = buildDeck(jobs, profile);
  assert.equal(list.length, 3);
  assert.deepEqual(list.slice(0, 2).map((j) => j.countries[0]).sort(), ['DE', 'NL']);
  assert.equal(buildDeck(jobs, profile, new Set([list[0].key])).length, 2);
});
test('reads requirements from text', () => {
  assert.deepEqual(languagesInText('You are fluent in English. German is a plus.'), [{ en: 0 }]);
  assert.deepEqual(experienceInText('Engineer', 'At least 4 years of experience with Java'), [4, 'ad text']);
});
test('live sources: html is stripped and bad links are refused', () => {
  const a = parseArbeitnow({ slug: 'a', title: 'Dev <b>x</b>', url: 'javascript:alert(1)', location: 'Berlin, Germany', description: '<p>Hi &amp; bye</p><script>x</script>', created_at: 1798061241 });
  assert.equal(a.url, ''); assert.equal(a.description, 'Hi & bye'); assert.deepEqual(a.countries, ['DE']);
  assert.equal(parseSweden({ id: 1, headline: 'Utvecklare', webpage_url: 'https://example.com/a', workplace_address: { municipality: 'Lund' } }).location, 'Lund, Sweden');
  assert.deepEqual(parseJobicy({ id: 1, jobTitle: 'Dev', jobGeo: 'USA', url: 'https://example.com' }).countries, ['other']);
  assert.equal(safeUrl('data:text/html,x'), '');
  assert.equal(clean('a<br>b'), 'a\nb');
});
test('exports escape ad text', () => {
  const list = [job({ title: '=HYPERLINK("x")', employer: '<img src=x>', deadline: '2027-01-31', description: 'a, "b"\nc', open: [], notes: [{ text: 'call' }] })];
  const csv = toCsv(list);
  assert.ok(csv.includes(`"'=HYPERLINK(""x"")"`)); assert.ok(csv.includes('"a, ""b""\nc"'));
  assert.ok(!toHtml(list).includes('<img')); assert.ok(toMarkdown(list).includes('\\<img'));
  assert.equal(JSON.parse(toJson(list))[0].my_notes, 'call');
  const ics = toCalendar(list);
  assert.ok(ics.includes('DTEND;VALUE=DATE:20270201'));
  assert.ok(ics.split('\r\n').every((l) => new TextEncoder().encode(l).length <= 75));
});
