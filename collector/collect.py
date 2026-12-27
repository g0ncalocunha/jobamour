#!/usr/bin/env python3
"""
Collect job ads for the website, using the sources in eu_job_finder.py.

Most official job services do not let a web page call them, so a scheduled GitHub Action runs
this and publishes the result as one JSON file per field. No personal filters are applied here:
experience, languages and degree are only compared in the visitor's browser.

    python collector/collect.py --out site/data                     every field, oldest first
    python collector/collect.py --out site/data --areas software --countries NL,IE --quick
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timezone

import eu_job_finder as finder

DAYS = 30                       # ignore ads older than this
MAX_JOBS = 1500                 # per field, so phones do not download too much
MAX_TEXT = 1400                 # characters of each description
DETAILS = {"eures": 25, "ba": 60, "nav": 40}
SKIP = {"uradprace"}            # a 190 MB download


class FeedEures(finder.Eures):
    """Ask for small groups of countries, so that large ones do not fill every result page."""
    GROUPS = [["DE", "AT", "CH", "LI"], ["FR", "BE", "LU", "NL"], ["ES", "PT", "IT", "MT", "CY", "GR"],
              ["IE", "DK", "SE", "NO", "FI", "IS"], ["PL", "CZ", "SK", "HU", "SI", "HR"],
              ["RO", "BG", "EE", "LV", "LT"]]

    def search(self):
        plan = []
        for term, countries in self.f.search_plan():
            if term in self.f.base_terms():
                groups = [[c for c in group if c in countries] for group in self.GROUPS]
                plan += [(term, group) for group in groups if group]
            else:
                plan.append((term, countries))
        return self.collect([lambda t=t, c=c: self.pages(t, c) for t, c in plan])


def compact(job) -> dict:
    """The parts the website shows. Contact e-mails are left out: the source page has them."""
    text = job.description
    if len(text) > MAX_TEXT:
        text = text[:MAX_TEXT].rsplit(" ", 1)[0] + " …"
    row = {
        "id": f"{job.source}:{job.id}", "source": job.source, "title": job.title, "employer": job.employer,
        "countries": job.countries, "location": job.location, "remote": job.remote, "description": text,
        "start": job.start_date, "salary": job.salary, "contract": job.contract, "schedule": job.schedule,
        "experience": job.experience_years, "experienceNote": job.experience_note,
        "degree": job.degree_rank, "degreeEquivalent": job.degree_equivalent_ok, "languages": job.languages,
        "adLanguage": job.ad_language, "published": job.published, "deadline": job.deadline,
        "positions": job.positions, "occupation": job.occupation, "areaMatch": job.area_match,
        "url": job.apply_url, "sourceUrl": job.source_url, "alsoOn": job.also_on,
    }
    return {k: v for k, v in row.items() if v not in (None, "", [], False)}


def read_json(path, default):
    try:
        with open(path, encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, ValueError):
        return default


def write_json(path, data):
    with open(path + ".part", "w", encoding="utf-8") as handle:
        json.dump(data, handle, ensure_ascii=False, separators=(",", ":"))
    os.replace(path + ".part", path)


def collect_area(area, countries, quick) -> tuple:
    filters = finder.Filters(countries, finder.parse_area(area), days=DAYS, foreign_ads=True)
    limit = 20 if quick else 100
    sources = []
    for name, kind in finder.SOURCES.items():
        if name in SKIP:
            continue
        kind = FeedEures if name == "eures" else kind
        sources.append(kind(filters, 50 if name == "eures" and not quick else limit))

    def run(source):
        try:
            return finder.run_source(source, 2 if quick else DETAILS.get(source.name, 30))
        except Exception as error:          # one broken source must not lose the others
            finder.log(f"[{source.label}] FAILED: {type(error).__name__}: {error}")
            return source, [], f"FAILED: unexpected {type(error).__name__}"

    jobs, statuses = [], {}
    with ThreadPoolExecutor(len(sources)) as pool:
        for source, found, status in pool.map(run, sources):
            jobs += found
            if not status.startswith("skipped"):
                statuses[source.label] = {"ok": not status.startswith("FAILED"), "status": status,
                                          "names": sorted({j.source for j in found})}
    return jobs, statuses


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", default="site/data")
    parser.add_argument("--areas", default="", help="comma separated, default all")
    parser.add_argument("--countries", type=finder.parse_countries, default=list(finder.COUNTRIES))
    parser.add_argument("--minutes", type=float, default=0, help="start no new field after this long")
    parser.add_argument("--quick", action="store_true", help="a few ads per source, for testing")
    args = parser.parse_args()
    os.makedirs(args.out, exist_ok=True)
    index_path = os.path.join(args.out, "index.json")
    index = read_json(index_path, {})
    known = index.get("areas") or {}
    areas = [a.strip() for a in args.areas.split(",") if a.strip()] or sorted(
        finder.AREAS, key=lambda a: (known.get(a) or {}).get("updated", ""))
    unknown = [a for a in areas if a not in finder.AREAS]
    if unknown:
        parser.error(f"unknown field: {', '.join(unknown)}")

    started, written = time.monotonic(), 0
    for area in areas:
        if args.minutes and time.monotonic() - started > args.minutes * 60:
            break
        finder.log(f"\n== {area}")
        jobs, statuses = collect_area(area, args.countries, args.quick)
        rows = [compact(j) for j in sorted(finder.spread(finder.merge(jobs))[:MAX_JOBS],
                                           key=lambda j: j.published or "", reverse=True)]
        # A source that is down today keeps yesterday's ads, until they expire
        path = os.path.join(args.out, f"{area}.json")
        old = read_json(path, {})
        failed = {n for label, s in (old.get("sources") or {}).items()
                  if not (statuses.get(label) or {"ok": True})["ok"] for n in s.get("names") or []}
        today, seen = date.today(), {r["id"] for r in rows}
        for row in old.get("jobs") or []:
            published = row.get("published") or ""
            fresh = published and (today - date.fromisoformat(published)).days <= DAYS
            if row["source"] in failed and row["id"] not in seen and fresh and row.get("deadline", "9") >= today.isoformat():
                rows.append(row)
        for label, status in statuses.items():
            if not status["ok"]:
                status["names"] = ((old.get("sources") or {}).get(label) or {}).get("names") or []
        if not rows:
            finder.log(f"{area}: nothing found, keeping the previous file")
            continue
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        write_json(path, {"area": area, "updated": now, "sources": statuses, "jobs": rows})
        known[area] = {"updated": now, "count": len(rows)}
        write_json(index_path, {"updated": now, "areas": known})
        written += 1
        finder.log(f"{area}: {len(rows)} jobs saved")
    return 0 if written else 1


if __name__ == "__main__":
    sys.exit(main())
