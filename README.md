<img src="assets/icon.svg" width="64" height="64" alt="">

# Job Matcher

Swipe through job offers from across Europe. Fill in a profile, like or pass on each job, then apply to your matches from the DMs page. Works on phones and computers.

## How it works

- `site/` is the whole app: plain HTML, CSS and JavaScript, no build step. Profiles, matches and notes stay in the visitor's browser.
- `collector/` gathers ads from EURES and the national job services, because most of them do not let a web page call them directly. It is built on `eu_job_finder.py`.
- `.github/workflows/site.yml` runs the collector four times a day and publishes the site to GitHub Pages. Fields take turns, so each is refreshed about once a day or two. The job files live on the `job-data` branch, not in the main history.
- Arbetsförmedlingen (Sweden), Arbeitnow and Jobicy are also asked live from the browser.

## Run it on your computer

```
pip install -r collector/requirements.txt
python collector/collect.py --out site/data --areas software --countries NL,IE --quick
npm start
```

Then open http://localhost:8080. `npm test` runs the tests, and `python tests/parity.py site/data/software.json` checks that the site and the script read ads the same way.

## Publish it

1. In the repository settings, under Pages, set the source to **GitHub Actions**.
2. Under Actions, run **Collect jobs and publish site** once to collect the first jobs.

Optional sources need a free key, added as a repository secret: `ADZUNA_APP_ID` and `ADZUNA_APP_KEY`, `JOOBLE_API_KEY`, `FRANCE_TRAVAIL_CLIENT_ID` and `FRANCE_TRAVAIL_CLIENT_SECRET`.

## Change things

- Fields, search words and languages: edit `collector/eu_job_finder.py`, then run `python collector/export_web_rules.py`.
- App name: `site/js/config.js`, `site/index.html` and `site/manifest.webmanifest`.
