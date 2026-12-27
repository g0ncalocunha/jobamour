#!/usr/bin/env python3
"""Check that the website and the Python script read the same requirements out of real ads.

    python tests/parity.py site/data/software.json      (needs Node, and a file made by collect.py)
"""
import json
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "collector"))
import eu_job_finder as f  # noqa: E402

path = os.path.abspath(sys.argv[1])
with open(path, encoding="utf-8") as handle:
    jobs = json.load(handle)["jobs"]
script = """
import { readFileSync } from 'node:fs';
import * as m from './site/js/matching.js';
const { jobs } = JSON.parse(readFileSync(process.argv[1], 'utf8'));
console.log(JSON.stringify(jobs.map((j) => { const d = j.description ?? ''; return [m.experienceInText(j.title, d),
  m.degreeInText(j.title, d), m.languagesInText(`${j.title}\\n${d}`), m.adLanguage(d), m.matchesTerm('software engineer', m.fold(d))]; })));
"""
out = subprocess.run(["node", "--input-type=module", "-e", script, path], cwd=ROOT, capture_output=True, check=True)
wrong = 0
for job, web in zip(jobs, json.loads(out.stdout), strict=True):
    text = job.get("description", "")
    ours = json.loads(json.dumps([f.experience_in_text(job["title"], text), f.degree_in_text(job["title"], text),
                                  f.languages_in_text(job["title"] + "\n" + text), f.ad_language(text),
                                  f.matches_term("software engineer", f.fold(text))]))
    if ours != web:
        wrong += 1
        if wrong <= 8:
            print(job["id"], job["title"], "\n  python", ours, "\n  web   ", web)
print(f"{len(jobs)} ads, {wrong} read differently")
sys.exit(1 if wrong else 0)
