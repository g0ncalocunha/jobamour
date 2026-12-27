// Turning matches into files. Every value is text from an ad, so each format escapes it.
import { DEGREE_NAME } from './rules.js';
import { languageText } from './matching.js';

const COLUMNS = [
  ['Title', (m) => m.title], ['Employer', (m) => m.employer], ['Location', (m) => m.location],
  ['Apply link', (m) => m.url], ['Status', (m) => (m.applied ? `Applied ${m.applied}` : 'To apply')],
  ['Apply before', (m) => m.deadline], ['Start', (m) => m.start], ['Salary', (m) => m.salary],
  ['Experience', (m) => experienceText(m)], ['Languages', (m) => languageText(m.languages)],
  ['Degree', (m) => (m.degree == null ? '' : DEGREE_NAME[m.degree])], ['Contract', (m) => m.contract],
  ['Schedule', (m) => m.schedule], ['Published', (m) => m.published], ['Not stated in the ad', (m) => (m.open ?? []).join(', ')],
  ['My notes', (m) => (m.notes ?? []).map((n) => n.text).join(' | ')], ['Source', (m) => m.source],
  ['Source link', (m) => m.sourceUrl], ['Matched on', (m) => m.matched], ['Description', (m) => m.description],
];

export function experienceText(job) {
  if (job.experience == null) return '';
  const years = job.experience ? `${job.experience}+ ${job.experience === 1 ? 'year' : 'years'}` : 'No experience needed';
  return job.experienceNote?.startsWith('assumed') ? `${years} (${job.experienceNote})` : years;
}

export function toCsv(matches) {
  const cell = (value) => {
    let text = String(value ?? '');
    if (/^[=+\-@\t\r]/.test(text)) text = `'${text}`; // stop ad text from running as a spreadsheet formula
    return /[",\n\r]/.test(text) ? `"${text.replace(/"/g, '""')}"` : text;
  };
  const rows = [COLUMNS.map(([name]) => name), ...matches.map((m) => COLUMNS.map(([, get]) => get(m)))];
  return `\uFEFF${rows.map((r) => r.map(cell).join(',')).join('\r\n')}\r\n`;
}

export const toJson = (matches) => JSON.stringify(matches.map((m) => Object.fromEntries(
  COLUMNS.map(([name, get]) => [name.toLowerCase().replace(/ /g, '_'), get(m) ?? '']))), null, 2);

export function toMarkdown(matches) {
  const plain = (t) => String(t ?? '').replace(/\s+/g, ' ').replace(/[\\`*_[\]<>#|]/g, '\\$&');
  const link = (u) => String(u).replace(/[()<>\s]/g, encodeURIComponent);
  return `# Job matches\n\n${matches.map((m) => [
    `## ${plain(m.title)}`, '', ...COLUMNS.slice(1, -1).filter(([name]) => !/link/i.test(name))
      .map(([name, get]) => [name, get(m)]).filter(([, v]) => v).map(([name, v]) => `- **${name}:** ${plain(v)}`),
    '', `[Apply](${link(m.url)})`, ''].join('\n')).join('\n')}`;
}

export function toHtml(matches) {
  const e = (t) => String(t ?? '').replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);
  const cards = matches.map((m) => `<article><h2>${e(m.title)}</h2><p>${e(m.employer || 'Employer not named')}, ${e(m.location)}</p><dl>${
    COLUMNS.slice(4, -1).filter(([name]) => !/link/i.test(name)).map(([name, get]) => [name, get(m)]).filter(([, v]) => v)
      .map(([name, v]) => `<dt>${e(name)}</dt><dd>${e(v)}</dd>`).join('')}</dl><p><a href="${e(m.url)}">${e(m.url)}</a></p></article>`).join('');
  return `<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Job matches</title><style>body{font:16px/1.5 system-ui,sans-serif;max-width:46rem;margin:auto;padding:1.5rem}article{border-top:2px solid;padding:1rem 0;break-inside:avoid;overflow-wrap:anywhere}h2{margin:0;font-size:1.2rem}dl{display:grid;grid-template-columns:max-content 1fr;gap:.2rem 1rem}dd{margin:0}</style></head><body><h1>Job matches</h1>${cards}</body></html>`;
}

/** Calendar with an all-day event on each closing date. */
export function toCalendar(matches, now = new Date()) {
  const text = (t) => String(t ?? '').replace(/[\\;,]/g, '\\$&').replace(/\r?\n/g, '\\n');
  const fold = (line) => {
    const parts = [];
    let current = '', size = 0;
    for (const c of line) {
      const bytes = new TextEncoder().encode(c).length;
      if (size + bytes > 73) { parts.push(current); current = ' '; size = 1; }
      current += c; size += bytes;
    }
    return [...parts, current].join('\r\n');
  };
  const stamp = now.toISOString().replace(/[-:]|\.\d+/g, '');
  const events = matches.filter((m) => m.deadline && !m.applied).flatMap((m) => {
    const next = new Date(`${m.deadline}T00:00:00Z`);
    next.setUTCDate(next.getUTCDate() + 1);
    return ['BEGIN:VEVENT', `UID:${encodeURIComponent(m.id)}@job-matcher`, `DTSTAMP:${stamp}`,
      `DTSTART;VALUE=DATE:${m.deadline.replace(/-/g, '')}`, `DTEND;VALUE=DATE:${next.toISOString().slice(0, 10).replace(/-/g, '')}`,
      `SUMMARY:${text(`Apply: ${m.title}${m.employer ? `, ${m.employer}` : ''}`)}`, `DESCRIPTION:${text(m.url)}`,
      'BEGIN:VALARM', 'ACTION:DISPLAY', 'DESCRIPTION:Closing soon', 'TRIGGER:-P2D', 'END:VALARM', 'END:VEVENT'];
  });
  return ['BEGIN:VCALENDAR', 'VERSION:2.0', 'PRODID:-//job-matcher//EN', ...events, 'END:VCALENDAR', ''].map(fold).join('\r\n');
}

export const FORMATS = [
  { id: 'csv', name: 'Spreadsheet', ext: 'csv', hint: 'CSV for Excel or Google Sheets', type: 'text/csv', make: toCsv },
  { id: 'html', name: 'Web page', ext: 'html', hint: 'To read, print or save as PDF', type: 'text/html', make: toHtml },
  { id: 'md', name: 'Markdown', ext: 'md', hint: 'For Notion, Obsidian or notes', type: 'text/markdown', make: toMarkdown },
  { id: 'ics', name: 'Calendar', ext: 'ics', hint: 'Closing dates with a reminder', type: 'text/calendar', make: toCalendar },
  { id: 'json', name: 'JSON', ext: 'json', hint: 'For other programs', type: 'application/json', make: toJson },
];

export function download(format, matches) {
  const url = URL.createObjectURL(new Blob([format.make(matches)], { type: `${format.type};charset=utf-8` }));
  const link = Object.assign(document.createElement('a'), { href: url, download: `job-matches.${format.ext}` });
  document.body.append(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 10_000);
}
