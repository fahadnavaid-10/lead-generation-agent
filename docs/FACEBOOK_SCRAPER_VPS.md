# Facebook scraper: VPS deployment plan and guide

This guide covers running the Facebook scraper on the VPS: first on the leads you
already have, then automatically on new leads from the harvester.

It assumes a Debian or Ubuntu VPS on an Intel or AMD (x86-64) processor, with the
project in `/opt/leadgen`. If your folder is different, change `/opt/leadgen`
everywhere below.

---

## 1. How it works

The scraper has three steps. Only the first two run on a schedule. The third, which
saves contacts, always waits for you.

```
 Leads in Neon
      │
      ▼
 1. find_facebook_links.py ──── reads the lead's own website, saves facebook_url
      │                         (never opens facebook.com)
      ▼
 2. enrich_facebook_pages.py scrape ──── opens the Facebook page logged out,
      │                                  saves what it finds to a local file only
      ▼
 3. enrich_facebook_pages.py apply ──── preview; with --write, saves the new
                                        mobiles and emails to Neon
```

### Step 1: find the Facebook link (`scripts/find_facebook_links.py`)

**Which leads:** a lead is checked when it has a live website that the enrichment
worker has already crawled, no Facebook link yet, and is missing a mobile or an
email. Oldest leads go first.

**What it does:**
1. If the lead's "website" is itself a Facebook page, it uses that link straight away.
2. Otherwise it checks the site's `robots.txt` and skips the site if crawling isn't
   allowed. It also skips website builders and directories.
3. It reads the home page and looks for Facebook links, including links hidden in page
   code.
4. It drops links that aren't the business: share buttons, tracking pixels,
   website-builder pages (Wix, Squarespace and similar) and template placeholders.
5. If there are several links, it picks the one whose name is closest to the business
   name, so it doesn't pick the web designer's page.
6. If the home page has none, it tries one "contact" or "about" page.

**Speed:** 10 sites at a time, at most one request per second per site and at most
25 seconds per site. About 150 sites a minute.

**What it saves:** only `facebook_url` in Neon, and only when that field is empty. Its
progress is kept in `data/fb_page_links.jsonl`.

### Step 2: read the Facebook page (`enrich_facebook_pages.py scrape`)

**Which leads:** any lead that has a Facebook link and is missing a mobile or an email.
That includes links from step 1 and links the enrichment worker finds on new leads.

**What it does:**
1. Cleans the link, so a link to a post or video becomes the page itself.
2. Opens the page in Chrome, logged out, at least 8 seconds apart (10 by default).
   Images and video aren't loaded.
3. Reads only the **Intro** section, where the business lists its own phone, email
   and website. Posts and comments are never read, because they hold other people's
   details.
4. Keeps the page only if it's labelled as a business page, never a personal profile.
5. Checks that the page belongs to the lead, in this order:
   - the page lists the same website as the lead
   - the page lists the same phone number
   - the names match closely (80% or more) and the page shows the lead's suburb or
     state

   A page in a different state is always rejected. For rejected pages, the contact
   details are thrown away, not stored.

**What it saves:** results go to `data/fb_page_results.jsonl` only. Nothing is written
to Neon in this step.

### Step 3: save the contacts (`enrich_facebook_pages.py apply`)

Run with no flags, it only shows what would change. With `--write`, it saves.

For each matched lead it:
- **Fills gaps only.** It adds an AU mobile only if the lead has no mobile, and an email
  only if the lead has no email. It never replaces an existing mobile or email.
- **Replaces landlines.** A new mobile goes in the one phone field, replacing any
  landline there.
- **Skips risky contacts:**
  - anything on the suppression list (database table and `data/suppression.txt`)
  - emails that fail the email check
  - mobiles that already belong to another lead
- **Re-scores the lead.** Score and tier can only go up, never down.
- **Records where it came from:**
  - adds an `evidence` row linking to the Facebook page
  - adds `facebook_page` to `source_names`, which drives the web app's
    "Facebook scraper" badge and filter
  - writes the old values to `data/fb_page_changes.jsonl`

Each lead is saved in its own database transaction, so if one fails, only that lead is
rolled back.

### Safeguards

| Problem | What happens |
|---|---|
| Facebook blocks us | Stops at once and won't open another page for **24 hours**. |
| 3 pages in a row fail or show a login wall | Stops for the day. |
| A page or site keeps failing | Pages are dropped after 3 failures and sites after 2. Unchecked leads always go first, so dead links can't hold up the queue. |
| The browser or a site freezes | A watchdog marks that lead as failed and restarts the job, up to 5 times. |
| The job is interrupted | Progress is saved as it goes, and the next run carries on. |
| The same job starts twice | Prevented by `flock` in the cron lines. |

There are no logins, fake accounts, proxies or CAPTCHA tricks. If Facebook pushes
back, it stops.

### Results so far (run from a laptop)

| Run | Leads checked | Leads improved | New mobiles | New emails |
|---|---|---|---|---|
| Leads that already had a Facebook link | 456 | 134 | 19 | 117 |
| 100 leads with links from step 1 | 100 | 26 | 11 | 19 |
| **Total** | **556** | **160** | **30** | **136** |

On a random sample of 300 leads, step 1 found a link on 45% of sites. The 100-lead run
was mostly Sydney trades, which did better than a random sample, so expect fewer
mobiles across all leads.

---

## 2. The plan

| Phase | What | How long |
|---|---|---|
| 0 | Prepare: push the code, secure the repo, check the VPS | 30 min |
| 1 | Install on the VPS and copy progress files | 30 min |
| 2 | Find Facebook links for existing leads (about 30,700 left) | 3–4 hours, once |
| 3 | Install the cron scheduler, which keeps the workers running 24/7 | 15 min |
| 4 | Daily jobs read existing leads' pages, 500 a day, then new leads' | About 4 weeks, then ongoing |
| 5 | Review and save contacts | 10 min a week |

The scheduler runs the same daily jobs for existing and new leads: older leads are read
first, then new ones.

---

## 3. Phase 0: before you start

1. **Push the latest code to GitHub.** The link finder and safeguards must be on `main`.
2. **Make the GitHub repo private.** Then add a deploy key so the VPS can still pull:
   GitHub repo → **Settings → Deploy keys → Add deploy key** (read-only).
3. **Check the workers are running.** The supervisor and enrichment worker last
   reported on 16 December. New leads only get a Facebook link once the enrichment
   worker has crawled their website.
4. **Check the VPS for local code changes:**

   ```bash
   cd /opt/leadgen && git status --short
   ```

   If this lists changed files, don't pull. Save them first, for example with
   `git stash`, or commit them to a branch.

5. **Check the VPS has enough room.** Chrome needs about 500 MB of free memory while the
   scraper runs.
6. **Find out how the workers are started now.** The new scheduler (section 6) takes
   over running them. Anything else that starts them must be switched off, or two copies
   will run side by side:

   ```bash
   pgrep -af "scripts/"; crontab -l; docker ps; systemctl list-units --type=service | grep -i lead
   ```

   Look for `supervisor.py` (often started with `nohup`, in `tmux` or `screen`), the
   `leadgen-*` Docker containers from `docker-compose.yml`, and `leadgen-*` systemd
   services from the README.

---

## 4. Phase 1: install

Run on the VPS.

**Get the code:**
```bash
cd /opt/leadgen && git pull origin main
```

**Create a Python environment** (Python 3.11 or newer):
```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
```

**Install Chrome and the libraries it needs.** This needs root, so add `sudo` if you're
not root:
```bash
.venv/bin/playwright install --with-deps chrome
```

Your Docker image doesn't include Chrome, so run the scraper directly on the server,
not in Docker.

**Check `.env`:** it must have the same `DATABASE_URL` as your other workers, which is
now the VPS's own Postgres rather than Neon. If Postgres runs on the VPS itself and has no
SSL set up, end the URL with `?sslmode=disable`:
```bash
DATABASE_URL=postgresql://USER:PASSWORD@localhost:5432/DBNAME?sslmode=disable
```
Without `sslmode`, the scripts require SSL, as Neon does. Check the connection with
`.venv/bin/python scripts/health_check.py --dry-run`: an error starting
`Cannot read the database` means the URL or SSL setting is wrong.

**Moved from Neon? Check what the VPS database is missing.** The contacts saved on
24 December (26 leads) and the 101 Facebook links found on 19 December were saved to
Neon. If the VPS database was copied from Neon before then, it doesn't have them. You
don't need to re-scrape anything: the progress files you copy below hold it all, and
these two commands put back whatever the VPS database lacks:
```bash
.venv/bin/python scripts/find_facebook_links.py --limit 0 --write --no-restart
```
```bash
.venv/bin/python scripts/enrich_facebook_pages.py apply --write --exclude 83185 83260
```
The first restores the links (it logs `Restored N Facebook links`). The second saves the
contacts again, but only for leads still missing them. Run the preview (without
`--write`) first if you want to see the list.

**Copy your progress from the laptop.** This stops the VPS repeating finished work.
Run it on the laptop, from the `lead-generation-agent` folder:
```powershell
scp data/fb_page_results.jsonl data/fb_page_links.jsonl data/fb_page_changes.jsonl USER@VPS_IP:/opt/leadgen/data/
```

Keep the laptop copies too. `fb_page_changes.jsonl` is the only record of the
landlines that new mobiles replaced, so it's what you'd need to undo anything.

**Test both steps without saving anything** (on the VPS):
```bash
.venv/bin/python scripts/find_facebook_links.py --limit 10
```
```bash
.venv/bin/python scripts/enrich_facebook_pages.py apply --exclude 83185 83260
```

The first should list a few `WOULD SAVE` lines. The second should end with a
`Summary:` line and change nothing.

**Test reading one Facebook page.** This only writes to the local results file:
```bash
.venv/bin/python scripts/enrich_facebook_pages.py scrape --limit 1
```

If this shows `login_wall` or `blocked`, Facebook is treating the VPS more strictly than
your laptop. Stop here and run the page reader from the laptop instead.

---

## 4b. Test it on the VPS

Do this after copying the progress files and before installing the scheduler. Each test
is small, so it's safe to run by hand. Every command is run from `/opt/leadgen`.

**1. Database connection** (reads only):
```bash
.venv/bin/python scripts/facebook_report.py
```
Under `DATABASE` it should show your VPS database's host, not `neon.tech`, and lead
counts. The numbers under steps 1 to 3 come from the progress files, so they should
match your laptop.

**2. Link finder on 20 websites, saving the links:**
```bash
bash deploy/run_job.sh fb_links scripts/find_facebook_links.py --limit 20 --write
```
```bash
tail -5 logs/fb_links.log
```
The last line looks like `[20/30681] {'found': 9, 'none': 10, 'error': 1}`. Expect a
link on roughly half the sites. Mostly `error` means the VPS can't reach websites.

**3. Page reader on 10 pages:**
```bash
bash deploy/run_job.sh fb_pages scripts/enrich_facebook_pages.py scrape --limit 10
```
```bash
tail -15 logs/fb_pages.log
```
Each page gets a line such as `#12345 Smith Plumbing: matched (same_website)`. Good
results are mostly `matched`, with some `unavailable`. If you see `login_wall` or
`blocked`, Facebook treats the VPS's IP address more strictly than your laptop: stop
here and run the page reader from the laptop instead.

**4. The report again:**
```bash
.venv/bin/python scripts/facebook_report.py
```
The `Last 24 hours` rows now show the 20 sites and 10 pages.

**5. Preview the contacts it would save** (changes nothing):
```bash
.venv/bin/python scripts/enrich_facebook_pages.py apply --exclude 83185 83260
```

If all five look right, install the scheduler (section 6).

### Is it doing well? Reading the report

Run `.venv/bin/python scripts/facebook_report.py` any time. It reads the progress files
and the database, and changes nothing. It ends with a verdict:

- **GOOD:** pages are being read, matched and are giving contacts.
- **WARNING:** with the reason and what to do. It warns when:
  - no pages were read for 26 hours while some are waiting (the daily job didn't run)
  - over 30% of pages hit a login wall, a block or an error (Facebook is limiting the VPS)
  - over 20% of pages had no Intro section (Facebook may have changed its layout)
  - under half the pages that loaded matched their lead
  - 50 or more leads have contacts found but not saved (time for the weekly save)

What good numbers look like, from the runs so far:

| Measure | So far | Worry if |
|---|---|---|
| Websites with a Facebook link | 45% (random sample) to 67% | Under 25% |
| Pages matched to their lead | 80% | Under 50% |
| Pages refused (login wall, block, error) | 1% | Over 30% |
| Matched pages with an email | 89% | Near 0% |
| Matched pages with a mobile | 21% | Near 0% |

Mobiles are rarer than emails because many businesses list a landline on Facebook.

---

## 5. Phase 2: links for existing leads (once)

This reads about 30,700 websites and saves the Facebook links it finds. It runs through
the scheduler's job wrapper, so the daily link job (section 6) won't start a second copy
while this one is still going:
```bash
cd /opt/leadgen && nohup bash deploy/run_job.sh fb_links scripts/find_facebook_links.py --limit 31000 --write >/dev/null 2>&1 &
```

**Watch progress:**
```bash
tail -f logs/fb_links.log
```

It prints a line every 50 sites, for example `[1500/30681] {'found': 980, ...}`. You
can stop it at any time with `pkill -f find_facebook_links`, and run the same command
again to carry on.

---

## 6. Phases 3 and 4: the cron scheduler (keeps everything running 24/7)

The scheduler replaces `supervisor.py`. It's a block of cron jobs, kept in
`deploy/crontab.template`, that runs every part of the pipeline:

| Job | When | What it runs |
|---|---|---|
| `enrichment_worker` | Always on | `scripts/enrichment_worker.py` |
| `serper_harvester` | Always on | `scripts/google_serper_harvester.py` |
| `system_heartbeat` | Always on | `scripts/system_heartbeat.py` |
| `gemini_search_enricher` | Always on | `scripts/enrich_lead_gemini_search.py`: fills in missing lead details, 100 leads at a time, without using Serper credits |
| `fb_links` | Daily, midnight | Finds Facebook links for up to 5,000 leads |
| `fb_pages` | Daily, 2am | Reads up to 500 Facebook pages, oldest leads first (about 85 minutes) |
| `health_check` | Every 15 minutes | Checks the workers and emails you if something is wrong |
| Log rotation | Daily, 3:30am | Keeps 14 days of logs and rotates any log over 50 MB |

Times use the VPS's own time zone. Don't raise the 500-page limit: reading thousands of
pages a day from one server makes a block much more likely.

### How it keeps things running

- **Always-on workers** are started 1 minute after the server boots, and cron checks every
  5 minutes. If a worker has stopped or crashed, it's started again within 5 minutes.
- **Only one copy of each job** can run. Every job goes through `deploy/run_job.sh`, which
  takes a lock in `run/<job>.lock`. The Python process holds the lock for as long as it
  runs, so if a copy is still running, a new start does nothing.
- **Logs** for each job go to `logs/<job>.log`, with a line each time it starts or stops.
- **Health check:** every 15 minutes it records a `cron_scheduler` heartbeat (shown on the
  dashboard) and checks that:
  - the enrichment worker has reported in the last 15 minutes
  - the system heartbeat has saved stats in the last 10 minutes
  - the harvester isn't out of Serper credits
  - the disk has at least 2 GB free

  It emails `ALERT_EMAIL_TO` when something is wrong, at most every 6 hours for the
  same problem, and again when everything is back to normal.

### Install it

**1. Stop whatever runs the workers now** (see phase 0, step 6), so they don't run twice.
For example:
```bash
pkill -f scripts/supervisor.py
```
```bash
docker compose down
```
Make sure nothing restarts the old supervisor after a reboot either: a `@reboot` line in
`crontab -l`, a systemd service, or a Docker container with a restart policy.

**2. Add email alerts to `.env`** (optional, but without them nobody is told when
something stops):
```bash
ALERT_EMAIL_TO=you@example.com
SMTP_HOST=smtp.example.com
SMTP_PORT=587
SMTP_USER=...
SMTP_PASSWORD=...
```

**3. Check the health check works.** `--dry-run` only reads; it doesn't record anything or
send email:
```bash
.venv/bin/python scripts/health_check.py --dry-run
```

**4. Install the schedule:**
```bash
bash deploy/scheduler.sh install
```

It only adds its own block to your crontab, between `>>> leadgen scheduler >>>` markers,
and leaves your other lines alone. Running it again updates the block.

**5. After 5 minutes, check everything started:**
```bash
bash deploy/scheduler.sh status
```

The four always-on workers should show `running`. `gemini_search_enricher` needs
`GEMINI_API_KEY` or `GEMINI_API_KEYS` in `.env`; without one it stops straight away, and
`logs/gemini_search_enricher.log` says so.

### Other workers

- **The harvester** searches only the pilot trades and cities by default. Set
  `HARVEST_MODE=full` or `HARVEST_MODE=legacy` in `.env` for the wider lists.
- **The dashboard and web app** aren't part of this schedule. Keep running them the way
  you do now.

**How new leads flow through:**
1. The harvester adds a lead.
2. The enrichment worker crawls its website and often saves its Facebook link itself.
3. If it didn't, the midnight job looks for one.
4. The 2am job reads the page.
5. You review and save the contacts weekly (phase 5).

New leads only arrive while the harvester has Serper credits. It has been out of
credits since 11 December.

---

## 7. Phase 5: review and save contacts (weekly)

**1. Preview** (changes nothing):
```bash
cd /opt/leadgen && .venv/bin/python scripts/enrich_facebook_pages.py apply --exclude 83185 83260
```

**2. Check the `WOULD UPDATE` lines.** Look for:
- emails on a different business's domain, or a web agency's address
- branches in another state, such as `sales.wa@` for a Queensland lead

**3. Save,** adding any lead ids you want to skip after `--exclude`:
```bash
.venv/bin/python scripts/enrich_facebook_pages.py apply --write --exclude 83185 83260
```

Always keep `83185 83260` in the list: they're two leads with wrong emails that were
left out on purpose.

Saved leads show the "Facebook scraper" badge in the web app and appear under the
**Facebook Scraper** source filter.

---

## 8. Checking on it

| What | Command |
|---|---|
| Is the Facebook scraper doing well? | `.venv/bin/python scripts/facebook_report.py` |
| Which jobs are running | `bash deploy/scheduler.sh status` |
| Latest health check | `tail -8 logs/health_check.log` |
| Last link-finder runs | `tail -20 logs/fb_links.log` |
| Last page-reader runs | `tail -20 logs/fb_pages.log` |
| A worker's log | `tail -50 logs/enrichment_worker.log` |
| Pages read so far | `wc -l data/fb_page_results.jsonl` |
| Contacts saved so far | `wc -l data/fb_page_changes.jsonl` |

**What to look for in `logs/fb_pages.log`:**

| Message | Meaning | What to do |
|---|---|---|
| `Facebook blocked us recently. Not running again before …` | It's in the 24-hour pause | Nothing; it resumes by itself. If it happens often, lower `--limit`. |
| `pages in a row failed or needed a login` | Facebook is showing login walls | If it happens daily, the VPS is being treated strictly; run the reader from the laptop instead. |
| `The job got stuck and was stopped. Starting it again.` | The watchdog restarted it | Nothing, unless it happens every day. |
| `0 leads left to check` | Everything with a link has been read | Normal once existing leads are done. |

---

## 9. Stopping and undoing

**Stop everything:** this removes the schedule and stops every job:
```bash
bash deploy/scheduler.sh stop
```

**Stop only the Facebook scraper:** delete the `fb_links` and `fb_pages` lines from
`deploy/crontab.template`, run `bash deploy/scheduler.sh install`, then:
```bash
pkill -f find_facebook_links; pkill -f enrich_facebook_pages
```

To start everything again, run `bash deploy/scheduler.sh install`.

**Undo saved contacts:** there's no undo script. Each line in
`data/fb_page_changes.jsonl` has the lead id with its `before` and `after` values
(phone, mobile flag, email, email status, score and tier). Use it to restore a lead by
hand or with a small script. Leads changed by the scraper all have `facebook_page` in
`source_names`.

---

## 10. Risks

- **Facebook's rules:** its terms and `robots.txt` prohibit automated collection without
  written permission. It could block the VPS's IP address.
- **Spam Act:** Australia's Spam Act 2003 restricts using harvested addresses for
  marketing. Get advice before emailing or texting these contacts.
- **Facebook changes:** a redesign could stop the page reader working. You'd see many
  `no_intro` results, or nothing matched.
