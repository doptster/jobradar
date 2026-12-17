# 6 Dec 2026: run in the browser (Codespaces); app password saved from Settings

- **GitHub Codespaces:** `.devcontainer/` installs and builds on create, then starts the
  API, the scheduler and the web app on every start, with SQLite in `data/`. Guide:
  `docs/CODESPACES.md`. Tried here by running both scripts in a fresh clone as a codespace
  would: it installs, starts and serves. I couldn't run a real codespace from here.
  - Forms are allowed only from the codespace's own address
    (`JOBRADAR_ALLOWED_ORIGINS`); I replayed a real form request from other addresses and
    they're refused.
  - A Codespaces secret `GOOGLE_PASSWORD` is used as the mailbox password if present.
- **App password from Settings → Email:**
  - **Write-only:** shows "Saved ✓" with Replace and Remove, and is never sent back.
  - **Encrypted at rest:** Fernet, with the key in `data/secret.key` (mode 600) or
    `$JOBRADAR_SECRET_KEY`.
  - **`.env` still wins** over a saved password.
  - **Used everywhere:** email sync, the alert import at crawl time, the weekly digest email,
    and Test connection.
  - **API:** `GET/PUT/DELETE /email/password`.

---

# 5 Dec 2026, after Run #13: email reads only job mail; Gmail setup steps

- **Only emails that look job-related are opened** (Settings → Email, on by default,
  `email.job_mail_only`):
  - JobRadar first reads just the sender and subject of new emails.
  - It downloads an email only if it comes from a job site or hiring system (Greenhouse,
    Lever, Workday, SuccessFactors…), from a careers/recruiting/HR address, mentions a job
    word in the subject (application, interview, offer, role, next steps…), or names a
    company you've applied to.
  - Everything else (family, bank, shopping) is never downloaded. The job-alert import at
    crawl time opens only alert senders.
  - The sync message now says "Checked N new emails, opened M that look job-related".
  - All 6 example emails in the tests are screened correctly: the 5 job emails are opened,
    the newsletter isn't.
  - **Risk:** a recruiter writing from a personal address with a vague subject ("Catch up
    Thursday") about a company you haven't applied to would be skipped. Turn the setting off
    if that happens.
- **Gmail setup steps** in Settings → Email: 2-Step Verification, the app-password page link,
  `.env`, then Test connection. Spaces in a Gmail app password are ignored.
- **Claude's Gmail connector: skipped** (user's choice, 6 Dec). The app password is the only
  email route.

---

# Run #13, Phase L: 5 Dec 2026 (the right job: "May not be active" flags, compare jobs)

- **"May not be active" badge** on the list, the job page and the API (`ghost`):
  - **Signals:**
    - open 90+ days
    - reposted 3+ times
    - no salary and a generic ad (few skills, short text)
    - nothing new from that company for 60+ days
    - a "valid through" date that has passed (Workday/SuccessFactors and other feeds that
      give one)
  - **Flagged when two signals agree, or when open for half a year on its own.** Each badge
    lists its reasons.
  - **Never hidden automatically.** A Jobs filter chip, "Hide 'may not be active'", hides them
    when you want; the job page says "check it's still open before you spend time on it".
  - **On the snapshot:** 43 flagged, mostly standing ads at OKX and Airwallex open 25–35 weeks.
    No job had two signals before the half-year rule, because the snapshot is only a few weeks
    of crawls. Reposts and "nothing new" start counting as weekly crawls build history.
  - The thresholds are constants in `core/models.py` (`GHOST_*`).
- **Compare jobs:**
  - **How:** tick 2 or 3 jobs on the Jobs page, then press **Compare ticked jobs**
    (`/compare?fp=…`).
  - **Side by side:** fit and its parts, pay (listed or estimated, in your currency),
    interview chance, location and work mode, level and specialty, role nature, field,
    resume coverage, visa notes, dealbreakers, "may not be active" signals, posted date and
    your tracker status.
  - The best fit, pay and chance are highlighted. On a phone the table scrolls sideways.
  - **Radar chart** above the table ("Fit parts at a glance"): the 7 fit parts, one outline per job.
    Each job has its own colour and marker shape (circle, square, triangle). Markers that land
    on the same score are spread sideways so none is hidden. Colours are checked for
    colour-blind safety in light and dark mode.
- **Dealbreakers:** the default choice is now labelled **Fine with it** (was "Ignore"): the
  condition doesn't change the score. Stored value unchanged (`ignore`).
- **Checked live** on the snapshot app:
  - compare with 3 jobs
  - the filter chip (273 jobs left, no badges)
  - the job page line
  - desktop and 390px, no console errors
- **Code:**
  - `ghost()` in `core/models.py`, `Job.valid_through`
  - `JobRepo.company_last_new()` and the `ghost` filter
  - `JobOut.ghost`
  - web: `GhostBadge.tsx` and `app/compare/page.tsx`

---

# Run #13, Phase K: 5 Dec 2026 (the right job: "Not for me", dealbreakers, learning your picks)

- **"Not for me"**, on each job in the list and on the job page:
  - **Pick a reason:** too junior, too senior, not my specialty, not my field, on-site only,
    contract, recruitment agency post, pay too low, not this company, or other.
  - **The job is hidden.** Its page says what you chose, with **Undo**.
  - **Repeated reasons become suggestions** on Tuning ("Your Not for me choices"), e.g. "You
    said on-site only 3 times: hide on-site only jobs?" or "Leave out Acme from now on?".
    Nothing changes until you click **Yes, do it**.
  - The reasons and thresholds are data, in `orchestrator/feedback.yaml`.
- **Learning your picks:**
  - **Starts after 30 choices:** jobs you saved or applied to, plus jobs marked Not for me,
    with at least 5 of each.
  - **What it does:** a small model on the fit's parts, work mode and dealbreakers nudges
    each fit by up to ±10 points. Every nudged job says so ("Learned from your 34 choices…").
  - **Before 30 choices, nothing changes.** Tuning shows how many more it needs, and you can
    turn learning off there.
- **Dealbreakers** (Tuning → Dealbreakers). Each can be ignored, scored lower (10 points by
  default, adjustable) or hidden:
  - contract / fixed-term
  - on-site only
  - on-call / shift work
  - travel above 30%
  - early-stage startup
  - large corporate

  JobRadar reads them from the title and description, and the job page quotes the line.
  Visa limits stay in the Work visa card.
  - **On the 321-job snapshot:** contract 3, on-site only 4, on-call 20, large corporate 5.
    I read every quote; one false hit ("used by the Fortune 500", a customer, not the
    employer) is fixed.
  - The rules are in `career-match/rules.yaml` (`dealbreakers`).
- **Checked live** on the snapshot app:
  - Not for me hides the job, the banner shows, and Undo brings it back.
  - Hiding on-call takes 20 jobs out of the live preview.
  - Desktop and 390px, no console errors.
- **Preview:** a Dealbreakers card in Tuning, the quotes on job pages, and Not for me kept in
  this browser with Undo. Hits are computed by the app's rules at export, so they match. No
  learning in the preview.
- **Code:**
  - `career-match/dealbreakers.py` and `orchestrator/feedback.py`
  - the pipeline's Tuning step; `fit_scores.dealbreakers` column (migration `e5a7c9d1f3b2`)
  - API: `POST/DELETE /jobs/{fp}/feedback`, `GET /feedback` and
    `POST /feedback/suggestions/apply`
  - web: `NotForMe.tsx` and `FeedbackCard.tsx`

---

# Run #13, Phase J: 5 Dec 2026 (more channels in: alert emails, remote jobs, similar companies, titles)

- **More job-alert emails are read.** As well as LinkedIn and JobStreet, JobRadar now reads
  alerts from Indeed, NodeFlair, Glints, Hiredly and MyCareersFuture. It keeps the pay line
  when there is one, and strips tracking from links (an Indeed link keeps only its job key).
  - **"Where to subscribe"** (Settings → Email): links to each site, one line on where its
    alert button is, and your own search titles as the keywords to use.
  - **The parsers are tested on made-up emails** in each sender's layout. Real emails may
    differ: if one of them doesn't come through, forward me an example with personal details
    removed.
- **Remote jobs** (Settings → Companies → "Also look at remote jobs…", off by default):
  - Reads Remotive's public job feed (software and DevOps). It keeps only jobs open to
    Malaysia, Asia, APAC or anywhere, and drops "US only" or "Europe" ones.
  - **Remotive's terms:** credit Remotive and link to its page (every job does), fetch at
    most about 4 times a day (a crawl makes 2 requests), and don't pass the jobs on to other
    job boards. Its listings are 24 hours late.
  - **We Work Remotely is left out:** I couldn't confirm its terms allow this.
  - **Not tested live:** this cloud session can't reach remotive.com. The tests use a sample
    in Remotive's documented format. The first real crawl will confirm it.
- **More like the jobs you saved** (Tuning, and a link on the Jobs page when there's
  something to show):
  - **Companies:** ones you don't watch, ranked by how much their jobs read like the ones on
    your tracker. A rare shared field (payments, say) counts for more than a common one (data).
    Each says why, e.g. "its 'Lead Software Engineer, Infrastructure Platforms' reads like
    'Staff Software Engineer', which you saved (39% alike)". Recruiters are skipped.
  - **Titles:** titles that 2 or more of your saved jobs share and your search doesn't cover.
    "Add to search titles" adds one; titles you turned off in Tuning aren't suggested again.
- **Checked live** on the snapshot app: 10 similar companies with reasons, the subscribe
  guide, the remote toggle, desktop and 390px, no console errors.
- **Preview:** unchanged. These need the crawl, your mailbox or your tracker's history.
- **Code:**
  - `email-ingest/alerts.py` and `classify.py`
  - new package `packages/sources/sources-remote` (source `remote_boards`)
  - `orchestrator/discover.py`; API `GET /discover/companies` and `/discover/titles`
  - web: `components/AlertGuide.tsx` and `DiscoverCard.tsx`

---

# Run #13, Phase I: 5 Dec 2026 (more Malaysian employers: Workday, SuccessFactors, a starter list)

- **Two new kinds of company job board.** Many big employers in Malaysia (Intel, HP, Micron,
  PayPal, Salesforce, Dyson, Razer and others) post on Workday or SAP SuccessFactors, which
  JobRadar couldn't read before.
  - **Workday:** reads the same public job list the careers site uses, filtered to Malaysia
    and Singapore. It then fetches each matching ad (up to 300 per board).
  - **SuccessFactors:** reads the career site's public sitemap and each job page.
  - **Workday rate-limits hard.** JobRadar waits 4 seconds between requests and backs off on a
    "too many requests" reply. If ads keep failing, it still lists the jobs (title, place,
    link) without the full ad rather than nothing. Dell and NVIDIA blocked or refused from
    this cloud machine, so they're left out; from a home connection they may work.
- **Starter list** (Settings → Companies, and the welcome wizard):
  - **About 55 employers** hiring tech roles in MY/SG, grouped by industry: fintech, crypto,
    big tech, data and AI, e-commerce, hardware, enterprise and banks.
  - **Each chip** shows the countries it hires in and its open MY/SG job count from the last
    check. Tick to watch; "Tick all hiring in Malaysia" ticks everyone hiring there.
  - **Every board was checked live** on 5 Dec. The list is in
    `packages/orchestrator/src/jobradar_orchestrator/employers.yaml`.
  - **To refresh the counts:** `uv run python scripts/check_employers.py --write`. It sends
    one request per board and reports any that have gone.
  - **Add your own:** "Add a board" now takes Workday and SuccessFactors too. You can paste
    the careers page address, e.g. `https://intel.wd1.myworkdayjobs.com/en-US/External`, and
    it's turned into the board name.
  - **"Watch this board"** on a job you added also knows the starter list, with no network
    call.
- **Checked live:**
  - Razer on Workday: 96 MY/SG jobs counted, 6 full ads read.
  - Alliance Bank on SuccessFactors: KL jobs with dates and descriptions.
  - Settings at desktop and 390px, no console errors.
- **Known gap:** a Workday job posted in several countries can include a non-MY/SG place
  (one Chengdu job came through Razer's Singapore filter). Your region filter still drops it
  from the list.
- **Preview:** unchanged; it's a snapshot and can't crawl.
- **Code:**
  - Sources: `sources-ats/workday.py` and `successfactors.py`; `_http.py` gains POST and
    back-off.
  - Starter list: `orchestrator/employers.py` and `employers.yaml`.
  - API: `GET /boards/starter`; `/boards/verify` accepts the two new kinds.
  - Web: the starter list in `components/PrefsEditor.tsx`.

---

# 4 Dec 2026: edit what you logged on a tracker card

- **Where:** each entry you logged on a card's timeline (Tracker → card) has an **Edit**
  link. You can change the kind, the date and the text, then **Save**, or **Delete** the
  entry.
- **Ordering:** an edited entry keeps its place in the timeline and shows "edited". A
  changed date feeds the reminders (e.g. "Interview tomorrow").
- **Status changes** (Applied → Screening…) can't be edited; they're the record of when the
  card moved.
- **Safety check:** each change is checked against when the entry was logged. If the
  timeline changed in another tab meanwhile, nothing is changed and you're asked to reload
  (409).
- **Preview:** the same edit and delete on its tracker cards (kept in this browser).
- **Code:** `ApplicationRepo.edit_log`; API: `PUT` and `DELETE
  /applications/{id}/log/{index}` (`at` is required); `LogEntry.edited_at`; web:
  `editLogEntry` and `deleteLogEntry` in `lib/actions.ts`, used by `app/tracker/[id]`.

---

# 4 Dec 2026: "About the company" on every job

- **Where:** the job page (above "What employees say") and the company page.
- **Without a key:** it shows what JobRadar already knows from its own jobs:
  - open and closed roles, and the countries
  - the company's domains (payments, fintech…)
  - roles reposted or open a long time
  - visa limits ("no sponsorship on 2 of 9 jobs")
  - your applications there, and whether you watch its board
- **With your key:** a "Look up the company" button asks Claude to search the web. It
  returns:
  - what the company does
  - short facts (founded, HQ, size, funding)
  - up to 5 recent news items, and the tech stack
  - a link for every source
- **Grounding:** only links that really came back in the search are kept. With none, the
  whole profile is dropped and it says "nothing reliable found".
- **Saved once per company**, so every job there shares it. "Look up again" refreshes it.
- **Recruiter posts for an unnamed client** say there's no company to look up yet, and the
  reviews panel is hidden for them.
- **Checked live:** with a scripted stand-in for the search (there's no key here), on desktop
  and 390px, with no console errors.
- **Needs you:** with your key, look up one company and judge the summary.
- **Preview:** shows the snapshot facts and a link to the company page. The web summary is
  app-only.
- **Code:**
  - `prep/about.py`
  - a shared web-search helper in `prep/generate.py`, now also used by the reviews and
    dossier code
  - API: `GET/POST /prep/about?company=&fp=`
  - Web: `components/AboutCompanyPanel.tsx`

---

# Run #12, Phase H: 4 Dec 2026 (choosing well: offer comparison, which resume works)

- **Offer comparison** (nav → *Offers*; from a tracker card in Offer, *Record this offer and
  compare*):
  - **Per offer:** base pay a month, months paid a year (13 = a 13th month or AWS), target
    bonus %, equity a year, allowances, and your own costs a month. For Singapore, an "On an
    Employment Pass" box (no CPF); for Malaysia, "No EPF".
  - **Take-home:**
    - **Malaysia:** YA 2025 resident brackets, EPF 11%, SOCSO and EIS up to the RM 6,000
      wage ceiling, the RM 9,000 personal relief, EPF relief up to RM 4,000, and the RM 400
      rebate.
    - **Singapore:** YA 2025 resident brackets, CPF 20% with the S$8,000 monthly and S$102,000
      yearly ceilings (none on an EP), and the S$1,000 earned income relief.
  - **Side by side** in your currency, sorted by what's left after your costs, with notes such
    as "SG offer pays 1.8× the gross of KL offer, but leaves you 1.1× as much after tax and
    your costs."
  - **Rates** live in `packages/offers/src/jobradar_offers/offers.yaml`, with the LHDN, KWSP,
    PERKESO, IRAS and CPF source links.
  - **Limits:** these are estimates. Only the standard reliefs are counted: no spouse,
    children, insurance or lifestyle reliefs, and no non-resident rates. Costs start blank
    (there's no made-up cost-of-living index). Currency conversion uses JobRadar's
    approximate rates.
  - **Checked:** tests use worked bracket totals (MY tax on the first RM 100k is RM 9,400; SG
    on the first S$80k is S$3,350, and on S$120k it's S$7,950).
  - **Fix found on the way:** the currency rate was being rounded to cents before it was used,
    which skewed SGD offers slightly. It's now exact.
- **Which resume works** (Analytics → *What gets replies*):
  - **When you apply** (a card moves to Applied or later, by hand or from an email
    suggestion), JobRadar records what you applied with:
    - which resume upload
    - whether you tailored it, and whether there was a cover letter
    - the title family, level and specialty, and the source
  - **The card** shows reply and interview rates per group. It only compares groups with 5 or
    more applications each, and otherwise says "too few to compare yet".
  - **Older applications** have no record and show as "unknown". The record starts from this
    version.
- **Checked live** on the snapshot app: a KL offer and an SG EP offer, the table and notes,
  tax checked by hand, desktop and 390px, no console errors.
- **Needs you:** check one take-home figure against your own payslip.
- **Preview:**
  - **Offers tab:** the same calculation, a port checked identical to Python on 10 offers.
    Offers are kept in this browser.
  - **"What gets replies" card:** groups the preview tracker by level, track and specialty.
    There's no tailoring in the preview.
- **Code:**
  - Modules: `packages/offers` (new), `orchestrator/applied_with.py` and
    `analytics/personal.py` (`what_gets_replies`).
  - API: `GET/PUT /offers` and `POST /offers/preview`.
  - Web: `app/offers`, `components/OffersEditor.tsx` and `components/RepliesCard.tsx`.

---

# Run #12, Phase G: 4 Dec 2026 (winning the interview: outreach drafts, mock interview)

- **Outreach drafts** (job page and tracker card → *Write to someone about this job*):
  - **Five kinds:** ask for a referral, a note to the hiring manager, a reply to a recruiter,
    a follow-up after applying, and a thank-you after an interview.
  - **Which one opens first:** recruiter posts open on the recruiter reply. A card in Applied
    or Screening opens on the follow-up, and Interviewing opens on the thank-you.
  - **With your API key:** Claude drafts it from your resume and the resume lines that match
    what the job asks for. Anything in the draft that your resume doesn't show (numbers,
    names, tools) is listed as "Not in your resume, so check or remove".
  - **Without a key:** a short plain template filled with your best-matching resume line.
    The templates live in `apply-assist/outreach.yaml`, so you can edit their wording.
  - **"I sent it: log it":** adds the message to the card's timeline (creating a Saved card
    if needed) and sets a follow-up date 7 days out. JobRadar never sends anything.
- **Mock interview** (Interview prep → *Mock interview*, needs your API key):
  - **Five questions for that application:**
    - first, up to 2 on what the job asks for that your resume doesn't show yet
    - then your strengths
    - then questions that fit the role's nature (more leadership for management-heavy
      roles)
  - **Grading:** you type each answer. It's scored 1–5 on structure, specifics, whether it
    proves the point and level fit, with what worked and what's missing.
  - **The stronger answer** uses only your resume and what you wrote, with "[add: …]" where
    a detail is missing. If it adds facts from neither, it's dropped and you're told why.
  - **Weak answers** (2 or less) show up as a focus line on the weekly routine.
  - **Rules:** the question rules and the rubric are in `prep/mock.yaml`.
- **Fabrication check:** it no longer flags sentence starters ("At PayCo…", "Could you…").
- **Checked live** with a scripted stand-in for Claude, since there's no key here:
  - draft, then "I sent it", gives a follow-up on 10 Dec
  - a mock session graded 3/5 with the stronger answer
  - desktop and 390px, no console errors
- **Needs you:** with your key, try one real draft and one mock answer and judge the
  quality.
- **Preview:** the job page has the same outreach templates, a port checked identical to
  Python on 10 drafts. "I sent it" logs to the preview tracker. The mock interview needs a
  key, so it's app-only.
- **Code:** `apply-assist/outreach.py`, `prep/mock.py`. API: `POST /jobs/{fp}/outreach`,
  `POST /jobs/{fp}/outreach/sent`, `POST /prep/mock/{app}`, `POST /prep/mock/{app}/answer`.
  Web: `components/OutreachPanel.tsx`, `app/prep/mock/[id]`, `components/MockInterview.tsx`.

---

# Run #12, Phase F: 4 Dec 2026 (staying informed: hard-to-fill roles, the weekly digest)

- **Hard-to-fill roles:**
  - **Reposts:** JobRadar counts a repost when the same job comes back with a new posting id,
    reopens after closing, or has its posting date moved forward by 2+ weeks.
  - **"Hard to fill"** means reposted 2+ times, or open 8+ weeks *and* at least twice as long
    as that company's usual (the market's usual when a company has fewer than 3 jobs).
  - **Why relative:** a flat "open 6 weeks" rule flagged 119 of 316 jobs, mostly evergreen
    Airwallex and OKX posts. The relative rule flags 33.
  - **Where it shows:**
    - a chip on the job ("Open 30 weeks (usually 14)") and a **Hard to fill** filter on Jobs
    - a line on the company page
    - a new recruiter-call question: ask why it's still open, since it strengthens your
      salary ask
  - **Older jobs start at 0 reposts.** Reposts are only seen from now on, so early flags come
    from "open long".
- **Weekly digest** (Settings → *Weekly digest*, off by default):
  - **When:** after the scheduled crawl, at most once a week, and skipped when nothing
    changed.
  - **What it lists:** new Apply-now picks with why, reminders due, saved jobs that closed,
    salary changes, boards found, and hard-to-fill roles among your picks and tracked jobs.
    Links go to `JOBRADAR_PUBLIC_URL`, which setup now writes for you.
  - **By email:** Gmail SMTP with the same app password as email import, sent to yourself.
  - **By Telegram:** add a bot token from @BotFather to `.env` as `JOBRADAR_TELEGRAM_TOKEN`
    and your chat id in Settings.
  - **Testing it:** Settings shows a preview of the next digest and a *Send test now* button.
    A test send doesn't count as that week's digest. The card also warns when the password or
    token is missing from `.env`.
  - **From the command line:** `jobradar digest --preview` or `jobradar digest --send-now`.
- **Fixed:** on a first visit (no last-visit cookie) every job title on the Jobs page ended
  in "NaN". This came from Phase B2.
- **Not tested live:** a real email or Telegram send. That needs your app password or bot
  token; the code is tested with fakes.
- **Code:**
  - Hard to fill: `core/models.py` (`urgency`, `usual_open_weeks`), `storage/repositories.py`
    (`_reposted`, `usual_weeks`) and a migration adding `jobs.reposts`.
  - Digest: the new `packages/notify` (`EmailNotifier`, `TelegramNotifier`) and
    `orchestrator/digest.py`.
  - API `GET /notify/digest`, `POST /notify/test`; web `components/DigestCard.tsx` and
    `UrgencyBadge.tsx`.
- **Preview:** jobs show the same chip and a *Hard to fill* filter. Labels are computed by the
  app's rule at export.

---

# Run #12, Phase E: 4 Dec 2026 (more jobs in: the bookmark button, boards found for you)

- **"Add to JobRadar" button** (Settings → *Add to JobRadar button*):
  - Drag "+ JobRadar" to your bookmarks bar. On a job page (LinkedIn, JobStreet, a careers
    site), click it.
  - JobRadar opens with the Add-a-job form already filled in: title, company, location,
    country, link and the job text. You check it, then press *Add and score it*.
  - **The title is read from the page title**, which is more reliable than the body, e.g.
    "Acme hiring Head of Engineering in Kuala Lumpur | LinkedIn" or
    "… Job in Petaling Jaya - Jobstreet".
  - **The site's menus and "People also viewed" are cut off** the text.
  - **What it sends:** what your own browser shows you, only to your JobRadar address.
    JobRadar never visits LinkedIn. If a page is busy, select the job text first; the button
    sends your selection instead.
  - **Phones:** bookmarklets are clumsy there, so the card points to *Add a job* (paste)
    instead.
- **Job boards found for companies you've seen:**
  - **What's checked:** companies whose jobs reached you through alert emails or that you
    added, and that you don't watch and aren't recruiters. Each is checked once for its own
    board on Greenhouse, Lever, Ashby or SmartRecruiters.
  - **When:** after each crawl, email sync and added job.
  - **Limits:** at most 10 companies a run. A company with no board is re-checked after 30
    days.
  - **Where it shows:** Settings lists the boards found, each with **Watch** or **Not
    interested**. The Jobs page links there when there are any. Nothing is added without your
    click.
- **Checked live:**
  - On a stand-in LinkedIn page for a Wise job: the button filled the form correctly; adding
    it found Wise's real Greenhouse board (19 jobs); *Watch* added `wise` to your Greenhouse
    boards.
  - Stripe, already on the watchlist, was correctly not suggested.
- **Code:**
  - `orchestrator/manual.py` (`parse_page`, `clean_page_text`) and `orchestrator/boards.py`
  - API: `POST /jobs/manual/capture`, `GET /boards/suggestions`
  - Web: `components/CaptureButton.tsx`, `app/jobs/capture`, `components/BoardSuggestions.tsx`

---

# Run #11, Phase D: 3 Dec 2026 (run JobRadar yourself)

- **Start here:** [docs/SELF_HOSTING.md](SELF_HOSTING.md). In short: install Docker, clone,
  run `./scripts/setup.sh` (Windows: `scripts\setup.ps1`).
- **What the setup asks:**
  - where it runs: this PC only, your home network too (phone on Wi-Fi), or a server with a
    domain over HTTPS (Caddy gets the certificate)
  - a password: required for the last two
  - your Anthropic key and Gmail app password: optional, typed hidden, written to `.env`
    only
  - then it builds, starts, waits until JobRadar answers and prints the address.

  Running it again keeps everything, so it is also how you update after `git pull`.
- **Password (`JOBRADAR_PASSWORD`):**
  - The browser asks once; any user name works.
  - The dashboard's server passes the password to the API. Without it the API answers 401,
    except `/health`.
  - Unset, nothing changes; that's fine for "this PC only".
- **Safer defaults:** the API (8000) and dashboard (3000) now listen on the computer itself
  only. Before, both were open to the network with no password.
- **Backups:** `./scripts/backup.sh` (a database dump, keeps 14); restore steps are in the
  guide.
- **Two crawl-schedule fixes found while writing the PC instructions:**
  - **Missed crawls run on the next start.** A weekly crawl due while the PC was off used to
    be skipped. Now it runs a minute after JobRadar next starts, and one due during sleep
    runs on wake.
  - **The weekly crawl ran a day late.** The scheduler library numbers weekdays from Monday,
    so "Monday 02:17" ran on Tuesdays. Fixed and tested.
- **Checked:**
  - Live with a password (including non-ASCII characters): no password gives 401; the
    correct one shows the Jobs page; a form save works through it.
  - The setup script, with a stand-in for Docker: `.env` values with `$ # = & \` survive,
    secrets never print, and options 2 and 3 refuse to continue without a password.
  - Compose reads the values correctly.
- **Not checked here:**
  - A real `docker compose up`: this container has no Docker engine. CI builds all three
    images.
  - `setup.ps1` running on Windows. CI checks that it parses and passes PSScriptAnalyzer.
- **Preview:** About now has a "Run your own" paragraph, and says your preview data can't be
  moved across (it lives only in that browser).

---

# Run #11, Phase C2: 3 Dec 2026 (company pages)

- **Click any company name** (in the job list or on a job page) to open its page:
  - its open jobs, best fit first, and how many have closed
  - new postings per week for the last 12 weeks
  - visa and who-may-apply limits across its jobs, e.g. "No visa sponsorship on 2 of 9"
  - its job board: "you watch it", or **Find its job board** then **Watch this board**
  - your applications there
  - what employees say (the same reviews panel as the job page)
- **Recruiter posts that may be this company:** a recruiter post is listed only under the
  company whose job posts it reads *most* like, with a clear margin over the next closest
  company. The reasons are shown, e.g. "headquartered in Singapore", "same domain".
  - **Why so strict:** a looser version matched the same generic recruiter posts to Grab,
    Airwallex and Bybit alike.
  - **On the current snapshot:** no stored company resembles your Head of Engineering
    InsurTech client, so nothing is guessed for it. That's the honest result; it will change
    as more companies are crawled.
  - Agency names starting with "Talent" now count as recruiters.
- **Code:** `packages/orchestrator/src/jobradar_orchestrator/companies.py`,
  `GET /companies/{name}`, `POST /companies/{name}/find-board`.
- **Preview:** company pages from the snapshot: jobs, postings by week (posting dates), visa
  limits and review links. Recruiter guesses are app-only.

---

# Run #11, Phase C1: 3 Dec 2026 (better Malaysian salary estimates)

- **Where Malaysia stands:** the snapshot has 209 listed Singapore salaries (mostly
  MyCareersFuture) and 1 Malaysian one, the salary you entered on the Head of Engineering
  job. Estimates need 20 per market, so Malaysian jobs have none yet.
- **New sources of Malaysian salaries:**
  - **Alert emails:** the pay line on a JobStreet or LinkedIn alert card ("RM 15,000 – RM
    20,000 per month") is now read, so those jobs arrive with a listed salary.
  - **Salaries you know** (Settings → Salary data): an offer, a recruiter's budget, a friend's
    pay. These are used only to train estimates and never shown as a job. Adding or removing
    one re-estimates every job in the background.
  - **Salaries you enter on jobs you added** already counted.
- **Settings → Salary data** shows each market's count against the 20 needed, and whether
  estimates are on. The "no estimate" text on a job page links there.
- **A bias fix I found while testing:** with 20 Malaysian rows against 209 Singapore rows, the
  model put Malaysian jobs at Singapore-like pay (MYR 34–66k for roles whose real numbers were
  MYR 12–30k). The cause: Malaysian rows from emails and data points have no job description,
  so the model learned skills only from Singapore jobs.
  - Now a market with fewer than 60 rows is estimated from its own salaries only (medians by
    level), always marked low confidence. In the same test that gave MYR 20.5–27.5k.
  - `salary-estimator` 0.2.0.
- **Preview:** Analytics has a "Salary data" card with the same counts from the snapshot.

---

# Run #11, Phase B2: 3 Dec 2026 (what's new since your last visit)

- **Jobs page, at the top:** "Since your last visit (2 days ago): 77 new jobs · 2 at your
  Apply-now fit · 1 new to apply to now · 1 saved job closed · 1 salary added or changed".
  Under **Details** it lists which saved job closed and each salary as before → after.
- **New** pill on jobs first found after your last visit, and a **New since last visit** filter
  chip. The "77 new jobs" link turns that filter on.
- **What counts as a visit:** a gap of more than 10 minutes between page views starts a new
  visit. Reloading or clicking around doesn't reset what's "new". It's stored in two cookies
  (`jr_seen`, `jr_last_visit`).
- **Under the hood:**
  - `JobRepo.upsert` now remembers a job's previous listed salary and when it changed, and a
    crawl records when a job closed (`Job.prev_salary`, `salary_changed_at`, `closed_at`).
  - API: `GET /jobs/summary?since=`, and `new_since` on `/jobs` and `/jobs/top-picks`.
  - Logic: `packages/analytics/src/jobradar_analytics/news.py`.
- **Preview:** the snapshot never changes, so it shows only what you added since your last
  visit (jobs and salaries), and it says so.
- Small fix: the Jobs filter form now resets when a link changes the filters. Before, a chip
  could show the old state after clicking a link.

---

# Run #11, Phase B1: 3 Dec 2026 (contacts, timeline, follow-ups, reminders)

- **Application page** (Tracker → "Details" on any card, `/tracker/<id>`):
  - **Timeline:** status moves plus what you log (call, email, interview, note), with an
    optional date, e.g. an interview on Friday.
  - **Contacts:** name, role, email, phone, LinkedIn link.
  - **Follow-up date:** pick a day and you're reminded then.
  - **Notes,** plus the recruiter-call notes from the job page.
- **To-do strip on the Tracker and a count badge in the nav:**
  - interview today or tomorrow (with a link to its prep)
  - a follow-up date that's due
  - applied or screening with no activity for 7 days: "worth a short follow-up?"
  - 21 days: "mark it as ghosted?". This is a button you press; nothing moves on its own.

  Setting a follow-up date replaces the 7-day nudge. Thresholds are in `tracker:` in
  `config.yaml`.
- **Code:** `packages/tracker/src/jobradar_tracker/reminders.py` (a pure function),
  migration `a1c3e5f7b9d2`, and the API `PATCH /applications/{id}/details`,
  `POST /applications/{id}/log`, `GET /tracker/reminders`.
- **Preview:** the same page and reminders, kept in your browser. Boards you saved earlier
  carry over. The reminder rules match Python exactly on 400 random cases.

---

# Run #11, Phase A: 3 Dec 2026 (recruiter-call prep, resume gaps)

- **Before the recruiter call** (job page; open by default for recruiter posts and jobs you
  added):
  - **Questions to ask,** picked from what the post leaves out: who the client is, the budget,
    visa sponsorship, team size and reporting line, how hands-on the role is, office or remote.
    There are also three that are always worth asking (why it's open, the interview steps,
    what success looks like).
  - **A salary script** in the job's currency, from the posted range, JobRadar's estimate or
    market bands, and never below your minimum. When there's no market data it says to ask for
    their budget first.
  - **What to lead with** from your resume.
  - **A notes box** for the call.

  Rules: `packages/prep/src/jobradar_prep/callprep.yaml`.
- **What your top jobs ask for that your resume doesn't show** (Analytics, and the Resume page):
  across your 30 best matches, the responsibilities and skills that keep coming up as gaps,
  e.g. "architecture and technical direction: 15 of 30". Each comes with an example from a job
  and the resume bullet closest to it to strengthen.
- Both work in the preview too, with exact JS/Python parity on every snapshot job.

---

# Run #9: 3 Dec 2026 (add a job by hand, and why the crawl missed it)

You got a recruiter DM for a LinkedIn job (Head of Engineering, KL, an unnamed InsurTech client)
that JobRadar never showed. **Why it was missed:**
- **LinkedIn isn't crawled**, because its terms forbid scraping.
- **A recruiter posted it** without naming the client, so there was no company board to watch.
- **Its level ("head")** wasn't among your saved target levels.
- **A classifier gap:** a "Head of Engineering" post written in delivery terms (sprints, code
  reviews, squads) was treated as non-software. That's now fixed (taxonomy 0.1.1), so crawled
  posts like it are kept too.

**New: Add a job** (Jobs page button, and in the preview):
- **The form:** paste the post (plus the link if you have it). "Fill in from the text" guesses
  the title, company and location. It uses Claude when a key is set, a heuristic otherwise; on
  your DM it got "Head of Engineering", Kuala Lumpur, Malaysia.
- **Scoring:** the job is scored like any other (fit, role match, prep brief) and appears in
  your list with an "Added by you" label.
- **"Why JobRadar didn't show this":** a panel on the job page lists each reason with its fix:
  - an uncrawled site, with the fix of turning on job-alert emails
  - a recruiter with an unnamed client
  - a company not on your watchlist, with **one-click "Watch this company"** when it has a
    Greenhouse / Lever / Ashby / SmartRecruiters board
  - your filters: region, level, title keywords, kind of role (the same check the crawl uses,
    so they can't disagree)
  - Tuning hiding it
  - a fit under your Apply-now bar
- **Already in your list:** if a pasted job is already there, it says so and adds your link as
  another source.
- **Coverage card:** counts these jobs as "Added by you", which shows how often the crawl
  misses jobs you care about.

**Salary later:** jobs you added get an **Add salary / Edit salary** button next to their salary
line (from / to / currency, per month), e.g. after the recruiter call. It's converted like a
listed salary, and the fit, Apply now and the diagnosis update. Clear removes it.

**Bug fixed on the way:** jobs that came only from alert emails (or now, manual adds) were marked
closed at the next crawl, because those sources aren't re-fetched every run. They now stay
until 30 days after they were last seen.

---

# Run #8: 2 Dec 2026, unattended (Malaysia coverage, Coverage card, duplicates)

You asked me to get the permissions I needed and keep going while you were away.

- **Permission granted:** the environment can now reach `apply.workable.com` and
  `api.smartrecruiters.com` (approved before you left).
- **New source: SmartRecruiters** (public API, no login). Most Malaysian tech hiring I could
  verify is on it. It lists only your countries (MY, SG) and fetches full ads only for
  engineering / IT roles, so big employers' factory and sales jobs don't slow the crawl.
- **Watchlist:** each of these was checked live for Malaysian openings on 2 Dec:
  - Grab
  - foodpanda (Delivery Hero)
  - Experian
  - Bosch
  - Western Digital
  - Continental

  Settings → Companies can verify any SmartRecruiters company, e.g.
  jobs.smartrecruiters.com/**Grab**.
- **Result on a live crawl:** Malaysia went from **24 jobs at 1 company (Bybit) to 55 at 4**
  (Grab 26, Bybit 24, Experian 4, Bosch 1). These include Grab's Lead Software Engineer,
  Backend / Fullstack / Customer Data Platform and Lead Data Engineer roles in Petaling Jaya.
  320 active jobs in total.
- **Coverage card** (Analytics). For each source it shows:
  - jobs found
  - **only here**: jobs no other source found, i.e. what you'd miss without it
  - the MY / SG split and number of companies

  With alert emails on, it also shows what share of LinkedIn / JobStreet alert jobs the crawl
  missed. It lists what to switch on next.
- **Duplicates fixed:** MyCareersFuture lists employers by legal entity ("Grabtaxi Holdings Pte.
  Ltd.", "Okbl Pte. Ltd.") while company boards use the brand, so the same Grab and OKX roles
  appeared twice. Dedupe now maps those names to the brand; jobs found on both sides went from
  2 to 6. Merged jobs show the brand name. The aliases are in
  `packages/core/src/jobradar_core/models.py` → `COMPANY_ALIASES`.

**Not done:**
- **Workable:** Workable temporarily blocks clients that ask for boards that don't exist, and my
  very first test was one. I couldn't verify any Malaysian board on it, so there's no Workable
  source yet. The host is allowed, so it can be added once a real board name is known.
- **Hosts I can't use:** other job-board systems Malaysian firms use (Workday, Teamtailor,
  Recruitee) need per-company hosts, so I didn't add them.
- **One cosmetic leftover:** one merged Agoda job still shows "Agoda Company Pte. Ltd.".

**Still needs you:**
- **The biggest remaining gap** is LinkedIn and JobStreet. Turning on **job-alert email import**
  (a Gmail app password in `.env`, see README) covers them without scraping, and the Coverage
  card will then show how much the crawl misses.
- **An Anthropic API key** for review summaries, web search and tailoring. This cloud session
  can't store one for that host; put it in `.env` when you self-host.
- **Delete** the merged `wip/run7` branch on GitHub; this session isn't allowed to delete
  branches.

---

# Run #7: 2 Dec 2026 (pay currency, Apply now in the list, interview prep, reviews)

1. **Minimum pay in any currency:**
   - Set it on **Tuning → Your minimum pay** (amount + MYR/SGD/USD; Settings edits the same
     field). It drives the salary part of every fit score and Apply now.
   - The Jobs page min-salary filter has its own currency picker, for a quick per-view filter.
   - Apply now only includes jobs whose pay (listed, or estimated if you use estimates) clears your
     minimum. A toggle lets unknown-pay jobs in.
2. **Apply now** is now up to **3 highlighted rows at the top of the list**, and it follows the
   current filters. The default fit bar went from 80 to **75**: since the role-match blend
   (Run #4), scores rarely pass about 85, and on the snapshot nothing cleared 80 except two Bybit
   roles with no listed pay. When nothing qualifies, the page says so and links to Tuning.
3. **Sources vs LinkedIn / Indeed / Glassdoor:** see "Coverage" below.
4. **"How to prepare for this interview"** on every job page. It's built from rules
   (`packages/prep/src/jobradar_prep/focus.yaml`); no LLM is needed. It covers:
   - the interview loop at that level, and how to split your prep time
   - the job's themes, each quoting the JD sentence it came from (e.g. "Growth and
     experimentation": design an experiment platform, metrics, an experiment story)
   - **stories to have ready** for what the job asks that your resume doesn't show
   - skills to brush up on, and practice links from the curated bank
5. **"What employees say"** on every job page:
   - links to Glassdoor, Indeed, JobStreet, Blind and Reddit for that company
   - with a Claude key, a **Summarise reviews** button: Claude searches, then summarises (rating
     as shown, good / not so good, what engineers say) with sources. A claim with no link from
     the actual search is dropped. JobRadar doesn't scrape review sites.

### Coverage: how our sources compare (283-job snapshot)
- **Singapore (good):**
  - MyCareersFuture: 157 jobs. Most employers hiring on an EP must advertise there, so it covers
    most of the SG market LinkedIn shows, often with salaries.
  - Company boards (Greenhouse/Ashby): 101 jobs, straight from the source, fresher than
    reposts.
  - 110 companies in all.
- **Malaysia (weak):** 24 jobs, all from one company (Bybit). JobStreet and Hiredly block automated
  access, and LinkedIn, Indeed and Glassdoor are off by default because of their terms.
- **To not miss jobs:**
  1. Turn on **job-alert email import** (LinkedIn + JobStreet alerts; needs a Gmail app password).
     It's the main way to cover what those sites show.
  2. Add a Claude key and turn on **web search** for career pages.
  3. Add more company boards to the watchlist.
  4. LinkedIn / Indeed scraping via JobSpy exists but is opt-in, at your own risk under their
     terms.

**Housekeeping:** branch `wip/run7` is merged into `main`. This session can't delete remote
branches (the proxy refuses), so delete it on GitHub when convenient.

---

# Run #6: 2 Dec 2026 (work-visa limits for Singapore jobs)

Your request: filter out SG jobs that don't sponsor a visa or that say Singaporean / PR only.

- JobRadar now reads three kinds of limit from Singapore job descriptions and quotes the sentence:
  - **Citizens / PR only** (2 jobs in the snapshot): e.g. "this position is open to Singapore
    Citizens only", "Singaporeans only", "SC/PR only".
  - **No visa sponsorship** (1): e.g. "This role does not offer visa sponsorship".
  - **Prefers local candidates** (36, mostly OKX, TikTok and ByteDance): "will be prioritising
    applicants who have a current right to work in Singapore, and do not require sponsorship".
    This is softer than a flat no, so it's its own setting.
- **Tuning → Work visa:** tick "I'd need a work visa for Singapore jobs", then choose Ignore, Score
  lower or Hide for each limit. Defaults: hide citizens/PR-only and no-sponsorship, score
  prefers-local 15 points lower. With the box unticked nothing changes, but job pages still show
  the label.
- A badge shows on the job list ("Citizens / PR only"), and the job page quotes the exact
  sentence. Hidden jobs say why and link back to Tuning.
- Not counted as a limit: "Singapore citizens, PRs **or otherwise authorised to work**", and
  mentions of the company Visa.
- `config.example.yaml` gains a `tuning:` block (`needs_visa_for: [SG]` plus the three choices).
  Malaysia isn't covered yet. The rules are in `rules.yaml` → `work_auth`, so adding "Malaysians
  only" is a data change.

---

# Run #5: 2 Dec 2026 (Tuning tab)

Your feedback: "Senior / Lead Software Development Engineer in Test" ranked high, but you don't do
test work, and you asked for a way to tune the finder and the fit. The cause: JobRadar didn't know
a job's **specialty**. It saw "Lead … Engineer", a matching level, Python and CI/CD, and counted
it as a good match.

- **Specialties:** every job is now tagged Backend, Frontend, Full-stack, Mobile, QA / test,
  DevOps / SRE / platform, Data engineering, ML / AI, Security, Embedded / firmware or Hardware /
  non-software. The tag comes from the title first, then the job description. Jobs that don't say
  clearly (about 1 in 5) are scored as usual.
- **New Tuning page** (`/tuning`, also in the preview):
  - **Want / OK / Hide** per specialty. Defaults come from your resume: your specialty and its
    neighbours are Want (for a backend resume: Backend, Full-stack, DevOps/SRE, Data engineering),
    and everything else is OK. "OK" jobs lose 15 points (adjustable). Hidden jobs leave the list
    and Apply now, but aren't deleted: the Jobs page shows "7 hidden by your tuning · show".
  - **Keywords:** hide jobs whose title contains a word (e.g. "test", "sales"), and boost jobs that
    mention one (e.g. "payments", +5 points).
  - **Finder:** related titles on or off, one by one; how recent postings must be; the Apply-now
    thresholds.
  - **Live preview:** your top 20 re-ranked before you save, with before → after scores and ↑/↓
    moves, plus counts of hidden, scored-lower and boosted jobs.
- **On the snapshot:** setting QA / test and Hardware to Hide removes exactly 7 jobs: the SDET
  role, 2 test-development roles, a QA engineer, mechatronics, and 2 chip validation roles.
- **Settings → Advanced** now has the "years of experience" weight, which was missing, and uses
  the real default weights.

Code: specialty rules in `packages/career-match/src/jobradar_career_match/rules.yaml` →
`specialties`, `specialty_rules`; detection in `specialty.py`; the `_Tuning` step in
`orchestrator/pipeline.py`; `apps/api/src/jobradar_api/routers/tuning.py`;
`apps/web/src/components/TuningEditor.tsx`.

**Worth your review:** the specialty patterns. In particular, check that the jobs under "Security"
and "ML / AI" are the ones you'd expect: a job can mention AI without being an ML role.

---

# Run #4: 1 Dec 2026 (fit compares your resume with the job description)

Your question: "can the fit score also compare my resume vs the job description and nature?" Yes.
Each job now gets a **role match** on top of the skills/level/salary fit:

- **Responsibilities:** what the JD asks you to do (architecture, leading a team, hiring, mentoring,
  cross-team work, strategy, stakeholders…) is matched line by line to your resume. The job page
  shows each JD line next to your resume line, or "not shown in your resume".
- **Nature of the role:** how much of the job is people/strategy management versus hands-on work,
  compared with how your resume reads. For example, a Head role read by a hands-on lead's resume
  gives "This role is ~70% people/strategy management; your resume reads ~20%".
- **Domain:** payments, crypto, data/ML and so on. The same domain scores best, an adjacent one
  (payments ↔ crypto) is partial, and a new domain is noted as a gap.
- **Wording overlap:** TF-IDF similarity between your resume and the JD, shown relative to your
  best-matching job in the crawl.

**Final fit = 65% previous fit + 35% role match.** The weights and the share are in `rules.yaml`.
The job page has a new **"How your experience matches this role"** section. There is also an
optional **"Deep compare with Claude"** button, which needs your API key and runs only when you
click it. It gives a requirement-by-requirement verdict that quotes your resume, and the result
is saved per job.

Calibrated on the real 283-job snapshot:
- **Boilerplate:** JD sentences about the company, equal opportunity, the hiring process,
  benefits and "how to apply" are ignored. Before this, "we value diversity when hiring" counted as
  a hiring responsibility.
- **Thin evidence:** parts with only one or two signals are pulled toward neutral.
- **Domain needs 2 mentions:** a domain counts only when the JD mentions it in 2+ sentences, and
  generic tech words ("infrastructure", "AI", "security") don't count as a domain by
  themselves.

The preview runs the same code in the browser. It agrees with Python on all 849 resume×job test
pairs, up to a 0.001 rounding difference (https://claude.ai/artifact/CYNxN4RbL352SZW9c2uDpJ).

Code: `packages/career-match/src/jobradar_career_match/role.py` (rules: `rules.yaml` →
`domains`, `jd_boilerplate`, `role_weights`, `role_share`), `deep.py`, the blend in
`orchestrator/pipeline.py` (`_RoleBlender`), `apps/web/src/components/RoleMatchPanel.tsx`.

**Worth your review:** the signal and domain patterns in `rules.yaml`. They're regexes, so expect
some misses and false hits. Example: "built at Agoda" in a company blurb still counts as
"shipping and delivery". Tell me where a job page's mapping looks wrong and I'll tune them.

---

# Run #3: 1 Dec 2026 (resume is now required)

Your feedback: "it still didn't ask for my resume". Fixed in both places:

- **Real app:** every page redirects to the setup wizard until a resume is uploaded. Step 1 can't
  be skipped, and it shows what was read (name, current title, years, skills). The new step 2,
  **"Titles that fit you"**, scores Senior / Lead / Staff / Principal / EM / Senior EM / Head from
  your resume (0–100). Each title shows quoted evidence ("Architected the event-driven order
  pipeline…") and gaps ("No clear evidence of managing managers"), marks step-downs and stretches,
  and lists how many open jobs there are at that level. Strong fits are pre-ticked; the ticked
  titles become your search.
- **Every job** is re-scored from your resume as soon as it's uploaded. That includes a new
  experience component (the JD's "8+ years" against yours), and each job page has a **"Your resume
  vs this job"** panel showing what you cover and what's missing.
- **Preview** (https://claude.ai/artifact/CYNxN4RbL352SZW9c2uDpJ): it now starts by asking for your
  resume, as a PDF or pasted text. The resume is read **in your browser and never uploaded**. You
  get the same title fits, and all 283 jobs are re-scored with gaps. The browser runs the same
  rules file as the app; on the test resumes the scores matched exactly.

How the title scores work: `packages/career-match/src/jobradar_career_match/rules.yaml`. It's
readable and editable. Each level lists the years it usually expects and the weighted evidence it
looks for. 30% of the score is years, 70% is evidence.

---

# Overnight handoff #2: 30 Nov 2026 (your preview feedback)

Everything from your 8 comments is built, tested and pushed. Interview prep (Phase 4)
is done too. Preview (static snapshot, updated): https://claude.ai/artifact/CYNxN4RbL352SZW9c2uDpJ

| Your comment | What changed | Where |
|---|---|---|
| 1. SG jobs should show SGD | Salaries show the job's own currency first, then yours: "SGD 11k–15k/mo (≈ MYR 36k–49k)". Filters still use your currency. | `core/fx.py`, normalizer, `SalaryText` |
| 1b. Chance per job | **Interview chance %** on every job, sortable ("Best interview chance"). It's a rough prior until ~20 tracker outcomes, then learned from your own results. | pipeline scoring, `fit_scores.chance` |
| 2. Track status from email | Read-only IMAP (Gmail app password) every 30 min. Interview invites, rejections, offers and assessments become **suggested** updates on the Tracker ("Acme wants to interview you → Interviewing?"). Nothing moves until you click Accept. Job-alert emails (LinkedIn, JobStreet) become jobs, which fills the MY gap. | `packages/email-ingest`, Tracker, Settings → Email |
| 3. Why "no confidence" / mostly medium | No estimate for MY: too little MY salary data, and guessing from SG pay was badly wrong. "Medium" means dozens to a few hundred comparable salaries; "high" needs 500+. Listed salaries now carry a "listed" tag. Tooltips explain all of this. | `SalaryText` |
| 4 + 7. Resume + preferences in the portal | **Setup wizard** (`/welcome`): upload resume → it suggests your title, level, years, skills and target titles stepping **up** (Staff Engineer, Engineering Manager, Head of Engineering) → where & pay → skills → company watchlist (add any company, checked live) → first crawl. **Settings** edits the same things plus crawl day/time, Apply-now thresholds and fit weights. `config.yaml` stays as defaults; storage, LLM provider and keys stay server-side. | `/welcome`, `/settings`, `/preferences` API |
| 5. Google / web search | Opt-in `web_search` source: Claude searches the web for postings on company career pages. A posting is kept **only if its link appeared in the real search results**, so there are no invented jobs. Capped at 6 searches per crawl (≈ US$0.02–0.05 each). | `packages/sources/sources-web`, Settings → Companies |
| 6. Highlight the best few | **"Apply now"** strip: up to 5 jobs with fit ≥ 80, at your levels, posted in the last 3 weeks, pay at or above your floor, not yet tracked. Each says why. It stays empty rather than lowering the bar. | Jobs page, `analytics/picks.py` |
| Phase 4 | Interview prep: a 2-week plan created **automatically** when a card hits Interviewing (weighted to the level: staff/head roles get more system design and leadership), ending with a mock interview and company research. Calendar (.ics) export, a weekly practice routine with spaced repetition, a curated question bank (every item links to its public source; CI checks the links), Claude-generated likely questions with answers from your resume, and a company dossier with cited sources. | `packages/prep`, Interview prep page |

## Needs you

1. **Anthropic API key**, to try tailoring, cover letters, generated questions, the dossier and
   web search for real. Tonight these were all tested with a fake model only.
   - **This cloud session:** environment menu → **jobradar** → Edit → environment variable
   `ANTHROPIC_API_KEY`. A new session picks it up.
   - **Your Docker setup:** put it in `.env`.
2. **Email:** create a Gmail app password (Google Account → Security → 2-Step Verification →
   App passwords), put it in `.env` as `JOBRADAR_IMAP_PASSWORD`, then Settings → Email →
   Connect → Test connection. Subscribe to JobStreet and LinkedIn job alerts for your titles.
   The email parsers were built from synthetic emails in each sender's format, so please
   forward or describe one real alert so I can calibrate them.
3. **Try the wizard with your real resume** (`/welcome`). The title suggestions are the part
   I'd most like your opinion on.

## Known gaps (run #2)

- Email classification is rules-first. Unusual wording falls back to the LLM, which needs the key.
- The question bank is small (21 items). Your feedback on which topics matter most for
  Lead → Staff/Head interviews will shape what gets added.
- Docker compose still hasn't been run end to end here (no Docker daemon). CI builds all images.

---

# Overnight handoff: 29–30 Nov 2026

You went to sleep after Phase 0. This file says what got built, what I decided on your
behalf, and what needs **you**.

## TL;DR

- **Phases 1, 2, 3 and 5 are done.** Each one passed CI on GitHub before the next started.
  Phase 4 (interview prep) and Phase 6 (polish/spin-outs) are left for after your review,
  as planned.
- A real crawl works: **~5,900 postings fetched, ~290 relevant kept and scored** (Lead /
  Staff / Head roles in MY + SG). About half have listed salaries; the rest get calibrated
  estimates (SG only, see below).
- **Two things need your decision:** (1) how to cover **Malaysian job boards** (JobStreet,
  Hiredly), and (2) adding an **LLM key** so you can try resume tailoring and cover letters.

## What shipped

| Phase | Commit | Compare | Highlights |
|---|---|---|---|
| 1 MVP | `087de4e`, `6ce9f92` | [diff](https://github.com/doptster/jobradar/compare/ec3f46f...6ce9f92) | Greenhouse/Lever/Ashby + MyCareersFuture sources, title taxonomy (IC ↔ management ladders), normalizer (FX → monthly MYR), dedupe, rule fit score with reasons, tracker state machine, dashboard: filters, job detail, Kanban |
| 2 | `ec2bf79` | [diff](https://github.com/doptster/jobradar/compare/6ce9f92...ec2bf79) | Calibrated salary estimator, opt-in LinkedIn/Indeed adapter, Bybit KL |
| 3 | `d030478` | [diff](https://github.com/doptster/jobradar/compare/ec2bf79...d030478) | LLM providers (Claude default / OpenAI / Ollama), resume parse + grounded tailoring + print-to-PDF, assisted apply pack |
| 5 | `e58bb5f` | [diff](https://github.com/doptster/jobradar/compare/d030478...e58bb5f) | Market + personal analytics dashboard, response-likelihood model |

**Tags:** this environment can't push git tags (the proxy blocks it). If you want them
on GitHub, run:

```bash
git tag phase-1 6ce9f92 && git tag phase-2 ec2bf79 && git tag phase-3 d030478 && git tag phase-5 e58bb5f && git push --tags
```

## Try it

```bash
cp config/config.example.yaml config/config.yaml   # edit titles/levels/salary/watchlist
cp .env.example .env                               # add ANTHROPIC_API_KEY for tailoring
docker compose up -d --build                       # http://localhost:3000
docker compose exec worker jobradar crawl          # first crawl (~3 min)
```

Then go to **Resume**, upload your PDF (it improves fit scores), open a job, and choose
**Tailor & apply**.

## Decisions I made (easy to change)

- **Default watchlist (19 boards)**: I probed ~200 company names against the public ATS
  APIs and kept the ones with active MY/SG/APAC roles: bybit, stripe, binance, okx, xendit,
  thunes, agoda, airbnb, coinbase, datadog, twilio, okta, mongodb, elastic, gitlab (Greenhouse);
  ninjavan, crypto, nium (Lever); airwallex, notion (Ashby). Edit it in `config.yaml`.
- **Relevance rules**: a bare "Engineer" or "Engineering Manager" title must show software
  evidence in the JD. This dropped semiconductor, construction and AV roles that
  MyCareersFuture is full of. A remote role outside MY/SG counts only if it's open to
  APAC or globally.
- **Salary estimates are not made for Malaysia**: almost all labelled salaries come from
  MyCareersFuture (SG). Extrapolating SG pay to KL gave unrealistic numbers (MYR 54–74k for
  a KL Principal), so MY jobs show "Salary not listed" until MY training data exists.
  Measured on real SG data (5-fold CV): median error **20%** (median baseline 28%), and
  the P25–P75 band holds the true salary **54%** of the time (target ≈50%). Confidence shows
  as "medium", not "high", on purpose.
- **Resume PDF** is rendered as print-ready HTML (browser "Save as PDF") instead of a
  server PDF library. There are no system dependencies, and the output is ATS-friendly.
- **Tailoring never fabricates silently**: any suggestion that adds numbers, names or
  skills not found in your resume is flagged ⚠ and left unchecked by default.
- **Response chance** is a labelled rough prior until you have ~20 outcomes in the
  tracker, then it becomes a logistic regression on your own history.
- **Default LLM**: Claude Opus 5.5 with server-side refusal fallbacks enabled.
  `llm.provider: ollama` runs fully local.

## Needs your decision

1. **Malaysian boards (JobStreet, Hiredly, Glints).** Only Bybit has MY engineering roles on
   a public ATS, so MY coverage is thin (24 of 290 jobs). JobStreet has no public API.
   Reading it means scraping its private web API, which its Terms of Service forbid, and
   I was blocked from even probing it. Options:
   - **a) Email alerts (recommended):** set up JobStreet/LinkedIn job alerts and let JobRadar
     parse the alert emails from Gmail. That's legitimate, low-risk, and gets MY coverage.
   - **b) Opt-in scraper** like the LinkedIn one: off by default, used at your own risk.
   - **c) Skip it** and rely on ATS + MyCareersFuture + manual "add job by URL" (not built yet).
2. **LLM key**: add `ANTHROPIC_API_KEY` to `.env` to try tailoring, cover letters and LLM
   resume structuring. Without a key, those fall back to keyword coverage only.
3. **Phase 4 (interview prep)**: OK to start? It needs your judgement on which sources the
   "real past questions" should come from (e.g. Glassdoor and LeetCode Discuss have ToS
   limits; public engineering blogs and GitHub question banks are fine).

## Known gaps

- The weekly market chart is front-loaded: older postings were never seen, so trends become
  meaningful after a few weekly crawls.
- Docker images build in CI, but I couldn't run `docker compose up` here (no Docker
  daemon). The API/worker/web were run directly and tested against a live crawl.
- The Kanban uses a "Move to…" select, not drag and drop.
- There's no auth. It's designed as single-user self-hosted; don't expose it to the
  internet as is.
- `HANDOFF.md` screenshots aren't in the repo. Phase 6 adds a demo seed + screenshots for
  the README.

## Minimum pay per country, and a Crawl now that shows progress (6 Dec)
- **Per-country minimum:** `search.salary.by_country` (`{MY: {min_monthly, currency}}`, currency defaults to
  that country's own). `SalaryPref.floor(country)` uses the country's minimum when set, else the general one.
  Used by fit (reason "Below your SG minimum"), Apply now, the apply pack's salary answer and call prep.
  Edited in Welcome → Where & pay, Settings → Where & pay and Tuning → Your minimum pay (`CountryFloors`).
- **Crawl now:** `CrawlStatus` under the Jobs header polls `/crawl/runs`: "Starting the crawl…", then
  "Crawling… started N min ago", then "Last crawl: N new, M updated, K problems" (with details) and the list
  refreshes. Naive UTC timestamps from the API are parsed as UTC. A crawl that raises is now marked finished
  with `errors.crawl`, so the UI never waits forever.
- **Crawl progress (follow-up):** `crawl_runs.progress` (migration f6b8d0e2a4c3) holds
  `{step, source, done, total, found, at}`; `at` is a heartbeat saved at least every 20 s while reading.
  `CrawlRunRepo.close_dead()` closes runs quiet for 15 min (app restarted mid-crawl), so they don't block
  Crawl now. Each source is stopped after 10 min (`SOURCE_TIME_LIMIT`), keeping what it found. The API log
  now shows `source <name>: N jobs in Ns`.

## Fit pay reasons in the job's own currency (7 Dec, first session on the Windows PC)
- **Pay reasons:** "Below your SG minimum" and "Pays up to" now show the amount in the job's country
  currency (SGD for an SG job) instead of your currency (MYR). The comparison is unchanged (both sides
  in your currency). The text uses the salary's saved local view (`local_max`/`local_min`), or converts
  with the default FX rates when there is none (`_in_job_currency` in `jobradar_fit_score.rule`).
  Scorer version unchanged, so stored fits stay valid; reasons refresh on the next crawl.
- **UTF-8 on Windows:** every `read_text()` (YAML rules, `config.yaml`, fixtures) now names
  `encoding="utf-8"`. Before, Windows read them as cp1252: call prep crashed on `callprep.yaml`, and
  any non-ASCII text in your config would be garbled. `packages/core/tests/test_encoding.py` fails on a
  new bare `read_text`/`write_text`. The secret-key `0o600` check is POSIX-only (Windows has no modes).
- **Running on Windows without Docker:** uv, Python 3.12 and Node 22 live under `D:\tools`. A local
  `start-jobradar.cmd` (not committed, machine-specific paths) opens the API and web app in two windows.
- **Crawl check:** a full crawl took ~4.5 min with no errors. SmartRecruiters is the slow one (~150 s): one
  detail request per engineering/IT posting at the polite 0.5 s per-host interval. That's by design.

## Claude can use JobRadar: an MCP server (7 Dec)
- **Why:** the owner won't buy an API key, so LLM features in the app stay optional. Instead, Claude Desktop /
  Claude Code (on the owner's Claude plan) call JobRadar as tools and do the reasoning themselves: no LLM code
  per feature. New workspace app `apps/mcp` (`jobradar-mcp`, official `mcp` SDK 2.x, `MCPServer`, stdio).
- **Thin layer:** every tool calls the JobRadar API over HTTP (`JOBRADAR_API_URL`, `JOBRADAR_PASSWORD` sent as
  `X-JobRadar-Key` like the web app), so there's one writer and the same rules. API down → a clear tool error.
- **Tools (v1):** read-only `search_jobs`, `apply_now_picks`, `get_job` (description trimmed to 6,000 chars),
  `recruiter_call_prep`, `whats_new`, `tracker`, `tracker_reminders`, `my_resume`, `my_search_settings`,
  `crawl_status`, `salary_data`; one write, `save_to_tracker` (status "saved", 409 → "already tracked").
  Nothing applies or sends; a test fails if a non-read-only tool other than `save_to_tracker` appears.
- **Setup:** `apps/mcp/README.md` (Claude Desktop config, `claude mcp add`). CI, Dockerfile, mypy and pytest
  paths include `apps/mcp`.
- **Next:** write tools one at a time (status moves, notes, Not for me, add a job / salary point, tuning).

## Alert emails: LinkedIn's 2026 layout, and newsletters aren't interviews (7 Dec)
- **LinkedIn cards:** LinkedIn's "recommended jobs" emails now link the "Company · Location" and pay
  lines to the job too. The parser treated any job link as the next card, so every card lost its
  company and the company line became a "title" (86 junk jobs, all dropped). Now runs linking to the
  same job are one card; only a different job starts a new one. `<style>`/`<script>` text is ignored.
  On the owner's mailbox: 527 alert jobs read (was 86), 328 pass the filters; the next crawl added
  156 jobs (MY 57 → 126). Fixture `linkedin_recommended_2026.html` (synthetic).
- **Bulk mail:** `EmailMessage.bulk` (List-Unsubscribe / List-Id / Precedence: bulk). Bulk mail is never
  an interview, offer, rejection, assessment or "received", unless it comes from a hiring system
  (`HIRING_SENDERS`: Greenhouse, Lever, Calendly, ...). The first sync had suggested "Interviewing" for
  6 newsletters (ByteByteGo, LeetCode, ...). Alerts are checked first, so they still work.
- **Known gaps:** 17 alert jobs had an unrecognised location (fixed below); a few software titles get no
  title family (e.g. "Lead Software Engineer (Point of Sales)"). MY listed pay is still scarce (3 of 20).
- `prep/plan.py`: `"\;"` → `"\\;"` (same output, no SyntaxWarning).

## Neighbourhood locations map to MY/SG (8 Dec)
- The "17 alert jobs without a location" did have one: LinkedIn names the area, not the city ("Mid Valley City (Hybrid)",
  "Kota Damansara", "Puchong", "Bukit Jalil", "Changi"). The normalizer's `CITIES` table didn't know them, so the
  country fell to OTHER and the country filter dropped them. Added common Klang Valley, Penang, Johor and Singapore
  areas (names also used abroad, such as Woodlands or Orchard, are left out). Matching is now whole-word, so a short
  name like "Tuas" can't match inside another word. Regions (Klang Valley, Johor) set the country only.
- On the owner's mailbox only the 2 "Vietnam (Remote)" alert jobs are still dropped for country (336 pass, was 328).

## Software titles that got no job type (8 Dec)
- 18 alert jobs were dropped as "not a software role". Most were software jobs named in ways the taxonomy
  missed: banks' "Head of Development", "Lead, Development", "IT Development", "Technical Development Lead";
  the kind after the role ("Architect - Blockchain"); "Engineering and Solutioning Lead"; "Embedded System Lead";
  "Team Lead, Compliance Tech"; framework-only titles ("Angularjs"); and "Software Engineer (Point of Sales)",
  which the non-software word "sales" vetoed. `TaxonomyExpander` 0.1.2 covers these. Look-alikes stay out via
  `_NON_SOFTWARE` (business, learning & development, talent, property, real estate, fundraising). Development titles
  aren't in `_SOFTWARE_TITLE`, so with a job description they still need software evidence.
- On the owner's mailbox 6 alert jobs are still dropped for family, all consulting, integration or test postings
  (346 pass, was 336).

## MY pay estimates derived from SG pay (8 Dec)
- MY had 3 listed salaries (20 needed), and no allowed source lists MY pay: Greenhouse and SmartRecruiters never
  do, none of 143 MY descriptions mention RM amounts, and LinkedIn alerts show pay on ~4% of MY jobs. The owner
  declined JobStreet alerts and chose a derived fallback.
- `GBMSalaryEstimator` 0.3.0, opt-in `derive: {MY: {from: SG, ratio: auto | <number>}}`: a market below
  `min_country` is estimated as the source market's estimate for the same job times the ratio. Always low
  confidence; `SalaryRange.derived_from` / `derived_ratio` label it. `auto` = median of (listed pay / source
  estimate) over the market's own salaries, needing `min_calibration` (3) of them; a salary whose ratio is outside
  0.15-1.5 is ignored (the owner's data has a team lead at MYR 1,000/mo), and so is a fitted ratio outside that.
  Own data wins as soon as the market reaches `min_country`. Off unless configured.
- `salary_data()` adds `derived` per market (fits the estimator when a derived market is short of data). Web:
  "est. ... from Singapore pay" with the ratio in the tooltip and job page; Settings > Salary data shows it.
  MCP `pay()` says "rough estimate: SG pay ... x 0.4".
- Owner's config: `ratio: auto, min_calibration: 2` -> 0.40 from 2 real MY salaries (0.35 and 0.46).
- **A guess never hides or marks down a job.** Derived estimates are shown, but count as unknown pay: stored as
  `salary_source = "derived"` (min-salary filters treat it like no salary), top picks treat it as pay unknown, and the
  fit score gives the unknown-pay 0.5 when it's below your floor ("Salary not listed (up to MYR 13,401/mo, a rough
  estimate from SG pay)"). Without this every MY job fell below the MYR 26k floor on a 0.4 ratio.

## Interview prep with Claude Desktop (10 Dec)
- The owner has no LLM key, so the web app's AI prep (likely questions, mock grading, dossier, company research)
  was off. Claude Desktop now does that part through the MCP server, on the owner's Claude plan; JobRadar supplies
  the structure from its existing rules.
- MCP tools: `interview_prep` (one call: job + fit + role match, `/prep/brief`, company facts, resume trimmed to
  8,000 chars, and for a tracked job its prep plan and last mock scores), `start_mock_interview` (continues an
  unfinished set, else starts one with `grader=claude`), `save_mock_grade`, `mock_interview_results`. Mocks stay per
  tracked job; an untracked job gets a ToolError telling Claude to ask, then `save_to_tracker`.
- MCP prompts (shortcuts in Claude's + menu): `prep_for_interview`, `mock_interview`, `recruiter_call`. They say to
  use only resume facts and to write [add: ...] for missing details.
- API: `POST /prep/mock/{app}?grader=claude` (no LLM key needed), `GET /prep/rubric`, `POST /prep/mock/{app}/grade`.
  `jobradar_prep.mock.make_grade` is shared with `grade_answer`: score clamped 1-5, at most 3 points each, and a
  stronger answer with claims in neither the resume nor the answer (`find_new_claims`) is dropped with a note.
  `Grade.by = "claude"` marks Claude-graded answers.
- Web: with no key, the mock page points to the Claude shortcut and shows saved results read-only ("graded in
  Claude"). Weak answers feed the weekly routine's focus as before.
- Not built (owner chose 1, 2, 5 of 5): a story bank and per-round debriefs.

## Interview briefing as a tabbed artifact (10 Dec)
- The `prep_for_interview` MCP prompt now asks Claude Desktop for one self-contained HTML artifact with a header
  (fit, years, skills, pay) and a tab per prep area: Overview (match board), What they want, Interview rounds, Likely
  questions, Your gaps, Company, Questions to ask, Practice (checklist kept in the browser). Tested on an Airwallex
  lead role; the example page is private to the owner and not in the repo.

## Interview prep fixes from the Airwallex test (13 Dec)
- Practice: bank items can carry `themes` (focus.yaml keys). The prep brief puts up to 3 themed items first (growth:
  feature flags, A/B sample size; frontend/fullstack: rendering, Web Vitals; payments: idempotency, double entry; ml_ai:
  LLM workflows and agents; devops_sre: postmortems), skipping a theme an earlier pick already covers, then one per
  category. Themed items never go into general prep
  plans or the weekly routine. A lead-level job prefers staff-level items (no Two Sum; staff leadership reading).
- Skills: `llm` now also matches agentic, AI agents, gen AI, retrieval-augmented generation and prompt engineering
  (not "RAG", which is also red/amber/green status). Run `jobradar rescore` after deploying so fit gaps update.
- Mock interviews: when the role match has fewer than `max_gaps` gaps, the rest go to skills the job lists and the
  resume doesn't show (`by_skill` in mock.yaml first, in the job's order; then one language question at most, skipped
  when the job offers the language as one option, e.g. "Python, Java/Kotlin or Node.js"), with
  the job-description line quoted. `new_session` takes the fit gaps.

## Technical-round practice: follow-ups, resume deep dives, system design round (13 Dec)
- Follow-ups: in Claude Desktop each mock question now gets up to 2 follow-ups (aimed at the weakest part of the
  answer) before grading. `Grade.follow_ups` keeps them; their answers count as the user's own words in the
  stronger-answer check. The rubric gained `depth`; `GET /prep/rubric` adds `follow_ups` (max) and example `probes`
  per category (mock.yaml `follow_ups`). The web app's own LLM grading still grades single answers.
- Resume deep dives: `resume_questions` picks resume lines (bulleted or with a number; contact lines skipped) and
  ranks a number, the job's skills, and led/built verbs first. A normal mock has one (`resume.in_mix`); `focus=resume`
  (`POST /prep/mock/{app}?focus=resume`, MCP `start_mock_interview(focus="resume")`, shortcut "Resume deep dive")
  makes them all resume questions, filled up with strengths. Headcounts ("team of 8") aren't treated as metrics.
- System design round (`jobradar_prep.design`, design.yaml): the task is picked from the job's title (x3) and
  description: payments wallet, experimentation, dispatch, checkout, AI assistant, notifications, search, event
  pipeline, else a partner API with webhooks. Stages: requirements, rough numbers, API, data model, architecture, deep
  dive, failures and monitoring, plus delivery for lead and above (~45 min). Each stage lists what a strong answer
  covers. API: `POST/GET /prep/design/{app}` (`?task=` to choose), `POST /prep/design/{app}/grade`; minutes per stage
  are from the previous save, and over-time ignores gaps over 2 hours. MCP: `start_design_round`,
  `save_design_stage`, `design_round_results`; shortcut "System design round" ends with a scorecard artifact.
  Web: the mock page shows the saved round read-only.

## Coding round (13 Dec)
- `jobradar_prep.coding`, coding.yaml: 8 original problems (apply transfers exactly once, sliding-window rate
  limiter, conversion funnel, packing text into LLM chunks, top K words, build order, LRU cache, merging intervals),
  each with a JavaScript starter, tests (`args` -> `expected`, or `ctor` + `ops` for a class) and hints. A round is the
  themed problem the job matches most (title hits x3) plus a general one; a new round avoids the last round's
  problems. `tests/coding_refs.py` holds Python reference solutions and the tests check every expected value
  against them.
- API: `POST/GET /prep/coding/{app}`, `POST /prep/coding/{app}/attempt` (code, tests passed, minutes; clears the old
  grade), `POST /prep/coding/{app}/grade` (409 before an attempt), `GET /prep/coding/rubric`.
- Web: `/prep/coding/[id]` (linked from the mock page). Code runs in a Web Worker from a Blob URL, stopped after 3 s;
  results compare as JSON with sorted keys. The timer per problem and the draft code are kept in localStorage. JavaScript
  only: Python would need Pyodide from a CDN.
- MCP: `start_coding_round` (returns the web link; `JOBRADAR_WEB_URL`, default http://127.0.0.1:3000),
  `coding_round_results` (code trimmed to 8,000 chars), `save_coding_grade`; shortcut "Coding round". Verified end to
  end on a copy of the DB: endless loop stopped, 3/3 and 2/3 runs, submit, grade shown on the page.

## Clean-up: shared grading, split prep router and MCP server (17 Dec)
- Removed unused code: `specialty_settings`, the `JobExpired` event, `alert_id`. `start-jobradar.cmd` (the
  owner's local launcher) is in `.gitignore`.
- `jobradar_prep.grading`: `FollowUp`, `score_1_to_5`, `points` (at most 3) and `answered` (follow-ups with an answer)
  are shared by mock answers, design stages and coding attempts. In the API, `ScoredIn` (score validated 1-5 by
  pydantic, 422) is the base of the three grade request models.
- `routers/prep.py` (867 lines) is now the `routers/prep/` package, one module per topic: plans, generated (the
  key-only questions and dossier, kept), company, call, mock, design, coding, plus `common` (`app_job`,
  `search_client`, `ScoredIn`, `MOCK`). Same 33 routes. Function-level imports moved to the top.
- `/prep/about` loads every job once instead of twice: ~510 ms -> ~360 ms on 569 jobs. The rest is turning all jobs
  into models; a company column on `jobs` would fix that if it grows.
- MCP: `server.py` is now the entry point only; `core` (server object, client, annotations, formatting), `jobs`,
  `prep` (prep tools) and `prompts` (shortcuts). Tests patch `core.DESCRIPTION_LIMIT`. The module note no longer
  says saving to the tracker is the only write.
- Web: `lib/labels.ts` (`CATEGORY`, `scoreTone`) replaces copies in MockInterview, DesignRoundView, CodingRound,
  PrepBriefPanel and the prep page.
