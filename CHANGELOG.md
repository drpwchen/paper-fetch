# Changelog

All notable changes to this project are documented here.

Format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/);
this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [1.15.1] — 2026-12-19 — `secret set` trims whitespace around the value

### Fixed
- `library_session.py secret set` stored a pasted value as is. An Elsevier TDM key saved with a
  leading tab made `requests` refuse the header, so every call failed before it was sent and the
  log said only "Elsevier 連線失敗". Leading and trailing whitespace is now removed before
  storing (prompt and pipe alike); whitespace inside the value is kept, and a value that is only
  whitespace counts as empty. Keys already stored are not touched: run `secret set` again.

### Tests
- `tests/test_secret_set_strip.py`: prompt, pipe, inner space, whitespace-only. No real store.

## [1.15.0] — 2026-12-09 — APA journals (10.1176, psychiatryonline.org) get a route (issue #8)

`library_session.py fetch 10.1176/ajp.2006.163.11.1905` ended at exit 6 ("no route serves that
host"): *Am J Psychiatry*, *Psychiatric Services* and the other APA Publishing journals had no
`ROUTES` entry. Reported, and the route confirmed working, by @drivysu.

### Added
- `ROUTES["10.1176"]`: `tpl`, `psychiatryonline.org`, `/doi/pdf/{doi}` (an Atypon site). Confirmed
  through a library proxy, headless, on five 10.1176 DOIs with `--title` matching at 100 %.
  No `holdings_pub` yet — the A-Z platform name is unverified, and a pattern matching nothing
  would read as a 0-journal platform and trigger the false "疑無訂閱" single-attempt.

### Fixed
- `paper_fetch.py`'s failure footer printed the "Wiley 付費可直接" `pdfdirect` URL for every DOI;
  it now appears only for Wiley prefixes (10.1002, 10.1111).

### Tests
- `tests/test_apa_route.py`: the 10.1176 route is picked directly (no doi.org lookup) and builds
  the `psychiatryonline.org/doi/pdf/<doi>` URL; the Wiley hint is Wiley-only. No network.

## [1.14.0] — 2026-11-21 — `reddit.auto_post`: a standing permission, off by default

### Added
- `reddit.auto_post` (default `false`) and an `auto_post` field on every draft (`draft --json`,
  the state file, `reddit_draft` in a failed `paper_fetch.py --json` envelope). Off: an agent
  shows the draft and posts nothing, as before. On: the user's standing permission for an agent
  that was fetching that paper for them to post the request itself — through the user's own
  posting integration, after the library layer also failed and after a `dedupe` that looked.
  This repo still never posts; the field is what such an integration checks.

### Changed
- AGENTS.md: the "draft, never a post" rule names the one exception (`auto_post: true`) and
  its preconditions.
- Docs since 1.13.0 (untagged commit): CHANGELOG wording, the RSS path vs `poll_cmd`.

### Tests
- `tests/test_reddit_auto_post.py`: default false on the draft and the envelope draft; true
  when configured; a refused envelope (OA) carries no draft to post.

## [1.13.0] — 2026-11-21 — poll reads threads again, through a browser hook

Measured the evening of 2026-11-21, after logging the browser in: the `*.rss` feeds stay 404
logged in too, and scripts get 403 from `/comments/<id>.json` — but `fetch("/comments/<id>.json")`
from an `/r/<sub>/` page in the logged-in browser answers 200 with the whole thread (from a
`/robots.txt` page the same fetch is 403). One tracked thread had a fulfiller's reply nobody
had seen since 1.12.0 reported it blind.

### Added
- `reddit.poll_cmd`: argv (`{id}` substituted) for a command that prints the JSON of
  `/comments/{id}.json`. When set, `poll` reads each thread through it instead of the dead
  feed; between threads it waits 3–8 s.
- `parse_listing()`: Reddit's thread JSON (post + comment tree; nested replies flattened,
  `more` stubs skipped; escaped or raw `body_html`) → the same entries `parse_feed()` makes,
  so replied / fulfilled / verified-by-poster work as before.
- `PollUnavailable`: the hook failed, printed no thread JSON, or printed a different thread.
  `poll` treats it like an unreadable feed — `BLIND`, exit `10`, one `poll_blind` — and records
  `poll_http: "cmd_failed"`, so `stale_days` does not close the thread.

### Changed
- Docs: logged-in RSS measured (404 too); "poll is blind" becomes "poll needs `poll_cmd`".
- (Corrected after tagging: an earlier wording listed a "Fixed" `&amp;` entry. That handling
  is only in the new `parse_listing`, which unescapes link URLs; `parse_feed` is unchanged.)

### Tests
- `tests/test_reddit_poll_cmd.py` (17): entry shape and UTC time, escaped `body_html`, nested
  replies and `more` stubs, other JSON shapes rejected; through the hook: link → fulfilled (and
  the hook gets the id), seen comment → no second event, plain reply → replied, poster's thanks
  → verified, failure / HTML / wrong shape / other thread → blind once and not "read", blind
  flag cleared on recovery, `stale_days` waits for a read.

## [1.12.0] — 2026-11-21 — Reddit switched RSS off: dedupe says "unavailable", poll says "blind"

Reddit announced the end of RSS for 2026-11-13. Thread feeds still answered 200 on 2026-11-03;
measured 2026-11-21 from the author's network:
`/r/Scholar/search.rss?q="10.1038/nrd3988"&restrict_sr=1&sort=new`, `/r/Scholar/new.rss`,
`/comments/<id>/.rss` and `/r/news/new.rss` all answer **HTTP 404** with an Atom body titled
"Not Found" (`server: snooserv`, rate-limit headers still present) — with the paper-fetch
User-Agent, python-requests' default UA and curl's default UA, and also via `fetch()` inside a
real browser (Edge, not logged in to Reddit — logged-in access was not tested). `search.json` answers 403 (HTML); `old.reddit.com/r/Scholar/new.rss`
redirects to `/login/?reason=lor2`. The earlier 429s were the ordinary one-request-a-minute
budget, not a disguised block. Before this release `dedupe` raised `RuntimeError("search HTTP
404")`, which crashed any caller that only caught `RateLimited`, and `poll` logged `HTTP 404`
per thread and exited `0` — replies went unseen, and after `stale_days` the thread would have
been closed as "no reply".

### Added
- `reddit.dedupe_cmd`: argv (`{doi}` substituted) for a command that searches Reddit some other
  way and prints `{"existing": [...]}`. Used instead of the dead search feed when set.
- `DedupeUnavailable` (carries `manual_url`, the r/Scholar search page for that DOI).
  `reddit_request.py dedupe` turns it into exit **10** with `"existing": null`, `unavailable`
  and `manual_url` on stdout — never `[]`.
- `poll`: a thread whose feed cannot be read is reported `BLIND` with its URL, the run exits
  **10**, and one `poll_blind` event (with an `action` line) goes to the notify sinks per thread.

### Fixed
- `dedupe` no longer crashes on a non-200: 404 / 403 / 5xx / network errors and a 200 that is
  not an Atom feed (an HTML page parses as XML too) are all `DedupeUnavailable`; 429 stays
  `RateLimited` (exit 7).
- `stale_days` closes a thread only when the last poll actually read its feed (200/304). An
  unreadable thread stays open instead of being written off as "no reply".

- `CITATION.cff` version/date brought up to this release (it still said 1.10.0).

### Tests
- `tests/test_reddit_dedupe.py` (22): 200 hit / 200 no match / 404 / 403 / 500 / HTML-200 /
  network error / 429 (and a real `reddit_get` 429 writing backoff to a temp state), the
  `dedupe_cmd` hook (success, empty, non-zero exit, no JSON, `existing: null`), CLI exits 0/7/10,
  `poll` blind → exit 10 + one event, stale guard both ways, blind flag cleared on recovery.

## [1.11.1] — 2026-11-15 — AGENTS.md slimmed; long-form lessons moved to docs/

Documentation only; no code or behaviour change (`VERSION` stays 1.11.0).

### Changed
- `AGENTS.md` is 187 lines (was 231) so it fits an agent's instruction budget with room to
  spare. The seven long "corollary" write-ups under "When a route looks broken, check
  entitlement FIRST" are now one-line rules, with the full account of each in the new
  [docs/route-lessons.md](docs/route-lessons.md).
- The maintainer-only details (live-only file list, backup path, external-PR review harness)
  moved to the new [docs/maintaining.md](docs/maintaining.md); `AGENTS.md` keeps the release
  ritual, the config note and a pointer.

## [1.11.0] — 2026-11-15 — r/Scholar replies reach a person even when the sink came later

Two requests were answered with a file-host link; `poll` logged `fulfilled` on time, but the
only configured sink was a phone push. The channel that reaches the person who acts on it was
added a week later — and nothing ever re-sent those two replies. A delivery that failed was
also lost for good (only a warning at the top of `status.md`).

### Added
- **Late delivery (`catch_up`).** Each tracked request keeps a per-sink ledger (`notified`) of
  the `replied` / `fulfilled` events that sink actually received. `poll` — and a passing
  `notify-test` — deliver whatever a usable sink missed, marked `catch_up: true` and rendered
  "(delivered late)". Sinks are identified by `name`, else a hash of their target, so
  reordering them does not re-send; `verified` / `closed` requests are never re-announced.
  Requests tracked before 1.11.0 that are still open may be announced once more after upgrading.
- **Notifications say what to do.** Events now carry `reply_urls` (Reddit permalinks of the
  replies with links), `link_hosts` (e.g. `mediafire.com`), `dest` and a one-line `action`;
  the human-facing sinks print them, plus the `record_id`. Still never comment text or the
  offered link itself.
- **`--dest` on `draft` and `track`**: where the PDF should go once someone sends it (carried
  from the draft to the tracked request, shown by `verify`).

### Docs (README quality pass, 2026-11-14)
- README: added "Requirements & cost" and "Limitations", moved the support line up to the quickstart, and turned the footer into a `## Support 支持` section.
- Moved the competitor comparison table and the r/Scholar request walkthrough out of the README into `docs/comparison.md` and `docs/reddit-request.md`; the README keeps a short summary and a link.
- Added `SECURITY.md` and `CITATION.cff`.
- `docs/reddit-request.md`: late delivery, the new event fields, `--dest`.

### Tests
- `tests/test_reddit_catchup.py` reproduces the miss (reply ingested with no sink, sink added
  later → delivered on the next poll, once), a failed delivery being retried, `notify-test`
  catch-up, no catch-up for verified requests, and the rendered text.

## [1.10.0] — 2026-11-04 — after a layer-1 preprint, `library_session.py` goes on for the version of record

1.9.0 labelled the preprint honestly, but `library_session.py fetch` still stopped at it: the
direct browser route and the institutional proxy route — the ones that can get past the walls
in front of the published copies — never ran.

### Changed
- **`library_session.py fetch`: a layer-1 `preprint` / `accepted` result no longer ends the
  ladder.** Layer 1 already tried the prefix's TDM API and every OA copy, so those are not
  repeated; the ladder continues with the direct route (a real browser to the publisher, now
  also triggered when the version of record sat behind a bot wall) and then the institutional
  proxy route, exactly as for a layer-1 failure.
  - Version of record obtained (and content-checked) → it is `<out>`, exit `0`, and the
    preprint file is deleted (a re-downloadable OA copy, superseded by a verified PDF; logged
    `vor_upgrade`).
  - Not obtained (blocked / auth / no route / fail) → the labelled `<stem>.preprint.pdf` stays,
    exit `0` as in 1.9.0, plus a line naming why the version-of-record attempt failed and the
    walled URLs. A dead library session therefore no longer turns a preprint into exit `3` — read
    the log line if you want the VoR.
- `paper_fetch.py` on its own is unchanged (it has no browser or proxy layer).
- Tests: `tests/test_vor_upgrade.py` (no network, no browser).

 — 2026-11-04 — a preprint is labelled as a preprint, not passed off as the article

The smoke DOI `10.1186/s12984-023-01168-x` exited `0` with a PDF that was the Research Square
**preprint**: the published copies (BMC, PMC, Europe PMC) all wall scripts now, and `--title`
accepted the preprint at 65 % because the titles are near-identical. Nothing in the output said
it was not the version of record.

### Added
- **`version` in every successful envelope**: `published` / `accepted` (author accepted
  manuscript) / `preprint` / `null` (unknown), with `version_basis` and `source_url`. Evidence
  order: a preprint-server host (Research Square, bioRxiv/medRxiv, arXiv, SSRN, Preprints.org,
  OSF family, ChemRxiv, TechRxiv, Authorea, SportRxiv, …) or a doi.org link to a preprint-server
  DOI prefix → `preprint`; else Unpaywall's `version` for the oa_location the PDF came from;
  else a publisher TDM / landing route → `published`. The host wins over Unpaywall because
  Unpaywall labels this very Research Square copy `acceptedVersion`. bioRxiv/medRxiv are told
  apart from Cold Spring Harbor journals on the shared `10.1101` prefix by DOI shape.
- For `preprint` / `accepted`: the log says so in plain words, the envelope adds `vor_url`,
  `vor_blocked` (bot-walled candidates that may hold the version of record — PMC, Europe PMC,
  the publisher; open them in your own browser) and `zotero_attachment_title`
  (`Preprint PDF — not the version of record` / `Accepted Manuscript PDF — …`).
- Tests: `tests/test_version_label.py` (no network).

### Changed
- **A `preprint` / `accepted` PDF is saved as `<stem>.preprint.pdf` / `<stem>.accepted.pdf`**,
  not under the requested name; exit stays `0` and the envelope `path` points at the file.
  Callers that key success on "the requested file exists" will see such a result as missing —
  deliberately the conservative reading; read `path` and `version`. `library_session.py`'s
  layer 1 reads `path`, so it still reports `ok` and prints the label. Asking for a preprint's
  own DOI is not a warning and is not renamed. Unknown version keeps the requested name.
- **OA candidates are tried version-of-record first**, then unknown, accepted manuscript,
  preprint (stable within a rank). Unpaywall listed the Research Square copy before PMC, so the
  walled PMC URL — the one the user needs — was never tried and could not be reported.
- Publisher-route (VoR) downloads are otherwise unchanged: same file name, same output, plus
  `version: "published"` in the envelope.

## [1.8.1] — 2026-11-03 — PMC challenge markers from a real capture; hasPDF=N behind a wall (issue #7)

The 1.8.0 PMC classifier was built from sizes alone. A capture against the real hosts showed
three page variants, one of them too big for the size rule, and a misclassification.

### Fixed
- **Europe PMC now answers scripts with a Cloudflare HTTP 403** ("Just a moment..."), not a
  200 stub. It was already counted as a wall (`cf_challenge`) but bypassed the PMC handling, so
  an article whose Europe PMC `hasPDF=N` (author manuscript, HTML only) exited `7` "blocked"
  instead of the honest "no PDF". PMC hosts are now classified before the generic markers.
- **PMC's own `/pdf/` path serves its challenge for `hasPDF=N` PMCIDs too** (to a browser
  User-Agent; a plain one gets a 404). The `hasPDF` lookup now runs for both hosts.
- **PMC's reCAPTCHA variant** ("Checking your browser - reCAPTCHA", 20.5 KB — just over the
  20 KB stub limit) is `pmc_challenge` instead of the generic `recaptcha`, so the log names the
  right fix (open the PDF URL itself in a real browser).

### Changed
- `pmc_stub_kind` recognises named markers — PMC's proof-of-work page (`POW_CHALLENGE`), the
  reCAPTCHA title, Cloudflare's `_cf_chl_opt` / "just a moment" — at HTTP 200 or 403 and any
  size. Without a marker the 1.8.0 shape rule (200 + small HTML) still applies.
- Tests use minimal synthetic pages built from those markers; no captured HTML is committed.
- AGENTS.md smoke-test note and docs/publisher-tdm-apis.md: PMC / Europe PMC no longer serve
  PDFs to scripts; the smoke DOI now resolves to the Research Square preprint.

## [1.8.0] — 2026-11-03 — route by landing host for moved journals; PMC JS challenge is a wall (issue #7)

Two ways a fetch said "no full text" when the full text was there.

### Added
- **`paper_fetch.py` exits `7` (blocked)** when no PDF came back and every candidate that
  should have held one was a bot wall — the code `library_session.py` already used. The
  failed envelope carries `blocked: true`. A content rejection or a wrong-article PDF is
  evidence about the paper and stays `2`. Callers that treated every non-zero exit as "try
  the next layer" are unaffected; callers keyed on `== 2` should treat `7` as "retry in a
  real browser", never as "no full text".
- **`pmc_challenge`**: PMC (`pmc.ncbi.nlm.nih.gov/articles/PMC…/pdf/`) and Europe PMC
  (`?pdf=render`) answer scripts with HTTP 200 + a small JavaScript-challenge page (1.8 KB /
  5.5 KB) for articles they do hold. That is now recorded in `blocked_by` and named in the
  log, with the URL to open: a real browser must navigate to the **PDF URL itself** (the
  article page is not enough), then fetch in-page. Europe PMC's own `hasPDF=N` (author
  manuscript as HTML only) is checked and reported as the honest "no PDF" it is.
- **`paper_fetch.py` routes by doi.org landing host** for prefixes it has no TDM route for:
  landing on Elsevier (linkinghub / ScienceDirect), Wiley or Springer uses that publisher's
  TDM route. Elsevier is asked by the **PII** from the landing URL.

### Fixed
- **Ann Rheum Dis `10.1136/annrheumdis-*`** (Elsevier since 2024, still BMJ's prefix) went
  to the BMJ `meta` route, found no `citation_pdf_url` and exited `2`. `library_session.py`
  now checks the landing host for known prefixes too, and switches route when the host
  belongs to a different one (`10.1136/annrheumdis-*` → the Elsevier `ck` route, PII from the
  landing URL when CrossRef has none). One header-only request; a failed lookup keeps the
  prefix route.
- Tests: `tests/test_landing_routes.py`, `tests/test_pmc_challenge.py` (no network).

## [1.7.0] — 2026-11-03

Notifications that other people can actually set up: three new channels, a test that tells
you which channel is broken and why, and no more silently unheard replies.

### Added
- **Notify channels** `discord` (webhook), `telegram` (bot) and `email` (SMTP, stdlib only),
  next to `ntfy`, `webhook` and `command`. No new dependencies. Webhook URLs, bot tokens and
  SMTP passwords are secret-store names (`url_secret`, `token_secret`, `password_secret`);
  `webhook` takes `url_secret` too.
- **`events:` per sink** — e.g. email only for `fulfilled` and `stale`.
- **No working sink → loud warning**: `track` and `poll` print it on stderr and `status.md`
  carries it at the top. A sink with a missing field or an unstored secret counts as not
  working. Before this, a reply was only appended to `events.jsonl` and could sit unseen for days.
- **Failed deliveries are visible**: each failure is appended to `events.jsonl`
  (`notify_failed`) and the sink is named at the top of `status.md` until it delivers again
  (`<state_dir>/notify_status.json`).
- **`library_session.py secret set|check <NAME>`** — store a secret (prompted, input hidden)
  or check that it is stored, on Windows and macOS. The Windows instructions used to point at
  a `secret.ps1` script that this repo does not ship.
- Tests: `tests/` (pytest, no network — local HTTP server, stub SMTP).

### Changed
- **`notify-test`** now sends through each sink separately and prints `OK` / `FAIL — reason`
  per sink with a hint (expired webhook, wrong bot token, Gmail app password, a scheduler's
  PATH…); exit `9` when any sink failed or none is configured; `--only <type|name|index>`.
  For Telegram it lists the chats that messaged your bot, so you can copy the `chat_id`.
- Sink errors never print a URL, token or password (request errors quote the full URL —
  for Discord and Telegram that *is* the credential).
- The `webhook` sink's 400 explains that Discord/Slack want their own format.

### Fixed
- **Publisher TDM keys could not be read outside the author's machine**: `paper_fetch.py`
  fetched them only through `~/.secrets/secret.ps1`, which the repo does not ship. It now
  reads the same cross-platform secret store as `library_session.py` (DPAPI / Keychain /
  env) and keeps `secret.ps1` only as a fallback. The "missing key" hints print
  `python library_session.py secret set <NAME>`.
- `VERSION` (and the User-Agent) still said 1.6.0 in the 1.6.1 release.

## [1.6.1] — 2026-10-24

### Added
- `reddit.stale_days` (default 21): a request with no reply at all after that long is closed
  by `poll` (event `stale`), so polling ends instead of running forever.
- `reddit.on_idle` / `reddit.on_active`: commands run when `poll` finds nothing open / when
  `track` opens a request — e.g. disable and re-enable the scheduled job.

## [1.6.0] — 2026-10-24

When every route has failed, the last finishes are interlibrary loan, the author, or asking
on r/Scholar. This release does the bookkeeping for the last one — and refuses it where the
honest answer is "the article is free, open it in a browser".

### Added
- **`reddit_request.py`** — `draft` (the subreddit's pinned format, author included:
  `[Article] <Title> + <Author> et al. (<Journal>, <Year>)`, body with citation, DOI, doi.org
  link and PMID; PubMed metadata, Crossref fallback), `dedupe` (r/Scholar search for the DOI),
  `track`, `poll`, `verify` (`pdf_verify` + optional `--registry`), `close`, `status`,
  `notify-test`. **It never posts.** State lives outside the repo (`~/.paper-fetch/reddit/`).
- **OA gate**: `draft` exits `8` and prints the OA location when Unpaywall says `is_oa` — a
  Karger gold-OA article blocked to scripts had been logged "no full-text route" and then
  requested from strangers. Without a working Unpaywall check it refuses unless
  `--skip-oa-check`.
- **`paper_fetch.py --json`**: a failed envelope carries `reddit_draft` — the draft, or
  `{"refused": …}` for OA / bot-walled / PubMed-free articles (layer 2's real browser first).
- **Polling within Reddit's unauthenticated budget**: one GET answers
  `x-ratelimit-remaining: 0, x-ratelimit-reset: ~56` — about one request a minute. Every
  Reddit request goes through one gate that waits out that budget (persisted, so a second
  process waits too); a 429 records a backoff and exits `7`, never a retry loop. A comment by
  someone other than the poster/AutoModerator → `replied`; with an off-Reddit link →
  `fulfilled` (candidate; links are never downloaded). Reddit chat is in no feed.
- **Tracking table**: `status` (and `status.md` beside the state file, rewritten on every
  change) lists each request — posted, replies, link offered, status, thanked. The poster's own
  `thanks solution verified` comment, seen by `poll`, marks a request `verified`;
  `verify <id> --manual` records a file checked by hand.
- **Notification sinks** (`reddit.notify`): `events.jsonl` always, plus `ntfy`, `webhook`,
  `command`. Events carry title, DOI, status, comment count — never comment text.

## [1.5.6] — 2026-09-08

Three issues filed from one afternoon of real fetches (#4, #5, #6). Each one was the tool
giving a confident wrong verdict — "no full text", "no route", "success" — where the honest
answer was "a wall", "a moved journal", "the wrong file".

### Fixed
- **#6 — a wrong article was written under the requested name and reported as success.**
  `--title` given, Elsevier TDM not entitled (first page only), the ladder fell through to the
  OA aggregators, and Semantic Scholar / Unpaywall pointed `10.1016/j.ultrasmedbio.2009.02.006`
  at an OSTI preprint by a *different* Huang (breast ultrasound tomography, 40 pages). The file
  landed as `Huang2009.pdf`, `pdf_verify` said `title_absent 10%`, the run said `✓` and exited
  `0`. `title_absent` was documented as "suspicious, does not block" (scanned layouts); in
  practice with a title it is far more often "wrong article". Now: the file is moved to
  `<stem>.rejected.pdf`, the ladder continues (the ClinicalKey route then fetched the real
  article, `match 100%`, and the reject was cleaned up), a run that ends with only a reject is
  non-zero, and the envelope carries `rejected_path` / `rejected_route`. `library_session`'s
  own `_content_check` does the same for the proxy routes. `no_text` stays a warning.
- **#5 — `10.4187` (Respiratory Care) → exit 6 `no_route`.** The journal left HighWire for
  Sage in 2025; doi.org now 302s to `journals.sagepub.com`. Added as a Sage tpl prefix.
  Generalised: **an unknown prefix resolves `doi.org` once** (`_route_by_host`, Location
  headers only, no browser, no proxy) and, when the landing host belongs to a listed route,
  uses that route under the new prefix (logged `host_alias`). Liebert `10.1089` — bought by
  Sage — now works the same way without an entry. Verified: `10.4187/respcare.07002` runs the
  Sage route and ends `reader_html` (「access options」— the library does not license it at
  Sage), exit `2`. That is the right answer; `6` was not.
- **#4 — Springer via proxy: `js_challenge` on a subscribed article was exit `2`.**
  `request.get` on the proxied `/content/pdf/…` URL gets Fastly's "Client Challenge" twice
  (primary and alt path). Now the tpl route **retries once as a real page navigation** to the
  article page (`landing` in ROUTES; the proxied doi.org resolver otherwise) with the PDF
  fetched from inside the page (`_proxy_nav_pdf`, the direct route's mechanics behind the
  proxy, including the per-subdomain login bounce). And a wall that is the last word — from
  any route, after any retry — is a new reason `blocked` → **exit `7`**, printed as such, so
  batch callers stop logging it as "no full text".
  What the retry showed on `10.1007/s00455-021-10310-7`: the challenge's `script.js` answers
  **HTTP 400** (from Fastly, `fastly-trace-id`) to patchright's Chromium *and* to the real
  Google Chrome binary launched under CDP, headful, same profile cookies — while the user's own
  logged-in Chrome on the same proxied URL renders the article and an in-page `fetch()` returns
  the 1.6 MB PDF, `match 100%`. So the retry is kept (it clears walls that only block
  `request.get`), but for this wall the finish is the user's own browser: the ClinicalKey-only
  WebBridge fallback was generalised into a publisher-agnostic one for tpl routes (lives with
  the user's deployment — it drives their browser through a local daemon — not in this repo).

### Changed
- Exit-code table gains `7` (blocked). `2` narrows again: it no longer covers "a bot wall
  answered every attempt". README / AGENTS.md / docs/operations.md / SKILL.md updated.
- `_content_check` returns a bool; `run_fetch` routes every success through one `done()`
  so the verify-reject and the wall-naming apply to direct, tpl, meta, lww and ck alike.
- `_drop_stale_partial` also removes `<stem>.rejected.pdf` once a verified article lands.
- ROUTES entries may carry `landing` (article page template on the same host) for the
  headful-nav retry; Springer/BMC and Sage have one.

## [1.5.5] — 2026-09-06

Two PubMed "free full text" articles came back as unobtainable: *Annals* GRADE Guidance 42
(`10.7326/ANNALS-24-02013`, Atypon) and Chen 2019 in *Eur J Phys Rehabil Med*
(`10.23736/S1973-9087.19.05545-X`, Minerva Medica). Reproducing them showed a hole in the
ladder rather than a wall too high: Unpaywall lists both as `closed`, the publisher pages are
Cloudflare-403 to scripts, neither is in PMC, and neither DOI prefix has an institutional-proxy
route — so layer 1 said "no OA copy" and layer 3 said `no_route` (exit 6). Nothing ever opened
the publisher's page in a browser *without* the proxy, which is all a free article needs.

### Added
- **PubMed's free-full-text flag as an OA signal** (`route_pubmed_free`, last rung of layer 1).
  One esearch (`"<doi>"[doi] AND free full text[sb]`) says whether PubMed knows the article is
  free; it is an index independent of Unpaywall and it knows about publisher-side free articles
  that carry no CC licence. When set, layer 1 tries the publisher landing page directly
  (publishers without a bot wall are done here); a walled landing page is recorded in
  `blocked_by` instead of being read as "no OA copy". Envelope: `free_at_publisher`.
- **The direct route** (`library_session._direct_pdf`, layer 1½): when layer 1 reports
  `free_at_publisher` or `blocked_by` — or `fetch … --direct` / `PAPERFETCH_DIRECT=1` — a real
  headful browser goes to `doi.org/<DOI>` with **no proxy and no login**, waits out the
  Cloudflare managed challenge (its page is localised — "請稍候…" here — so the markers, not an
  English title, are matched), collects `citation_pdf_url` and PDF-looking links, fetches them
  **from inside the page** (`fetch()` in the page's own network stack; `page.request.get`
  from the same context gets a 403 for the very same URL), follows one interstitial hop
  ("your download will start shortly" → one-shot token URL, as Minerva does), and falls back
  to a real navigation for publishers that answer with `Content-Disposition: attachment`.
  Logged as `kind: direct`; needs no library configuration at all.
- `publisher_refused` as a distinct outcome: the article page renders (no wall) but the PDF
  endpoint answers HTTP 403 with HTML. *Annals* does exactly this today — for a person in
  their own Chrome too, while `/doi/full-xml/` serves the JATS full text freely — so the log
  says "the publisher is refusing PDFs from this network right now", not "route bug" or
  "paywall".

### Changed
- `run_fetch` runs layer 1 **before** launching the browser (it never needed one) and lets
  layer 1's envelope decide headless vs headful. `_try_paper_fetch` now calls `paper_fetch.py
  --json` and keeps the envelope in `_L1_ENV`.

### Verified
- `10.23736/S1973-9087.19.05545-X`: layer 1 `blocked_by` (Cloudflare on the landing page)
  → direct route → challenge cleared → `freedownload.php` → `getfreepdf/<token>/….pdf`,
  378 KB, title verified. Exit 0.
- `10.7326/ANNALS-24-02013`: direct route clears Cloudflare, finds `/doi/pdf/…?download=true`,
  gets HTTP 403 HTML from it (and from `/doi/epdf/`, `/doi/reader/`) — logged
  `publisher_refused`. Same result from the user's own Chrome, so not a fingerprint issue.
- Note for the next reader: the Minerva URL the other agent had (`cod=R33Y2019N06A0754`) is
  not the DOI suffix — the DOI is `…19.05545-X`, from PubMed 30868834. Guessing a Minerva DOI
  from the article code gives a DOI that does not exist (Unpaywall 404).

## [1.5.4] — 2026-09-05

Issue #3: two open-access papers, both `is_oa=true` at Unpaywall, both ended in「所有候選皆未取得
有效 PDF」. Reproducing them showed three different things hiding behind that one line, none of
which was "no OA copy":

- **MDPI** (`10.3390/life15091404`): the publisher site is Cloudflare-403 to scripts, and the
  Europe PMC render endpoint happened to answer HTTP 500 that minute (the same URL served the
  5.8 MB PDF a few hours later). The article had been on MDPI's own CDN the whole time.
- **Springer/BMC** (`10.1186/s12984-026-02088-2`): `link.springer.com/content/pdf/…` now answers
  *every* scripted request — old OA articles, requests carrying the landing page's cookies,
  even a Chrome TLS fingerprint via curl_cffi — with HTTP 200 and a 3 KB "Client Challenge" JS
  page. Not a cookie gate: a JavaScript bot wall. The article is not in PMC yet (PMID only), so
  there was genuinely no scripted route — but the log said "no valid PDF" instead of "blocked".
- The smoke-test DOI in AGENTS.md (`10.1186/s12984-023-01168-x`) was hitting the same wall and
  only succeeded because it *is* in PMC.

### Added
- **`route_mdpi` for `10.3390`.** Builds the `mdpi-res.com/d_attachment/…/article_deploy/…pdf`
  CDN URL from the DOI (journal code + volume + 2-digit issue + article number; volume length
  from Crossref) and tries it with the DOI's journal code and with the journal's full name
  (`nu` → `nutrients`, `s` → `sensors`, `antiox` → `antioxidants` — MDPI names files either
  way). 16 of 17 sampled DOIs across 14 journals resolved on the first or second URL.
- **`blocked_by` in the envelope, `js_challenge` / `recaptcha` / `cf_*` in the log.** `_grab`
  now recognises the bot walls that answer a PDF URL with HTTP 200 + HTML (Springer's Client
  Challenge, PMC's reCAPTCHA page, Cloudflare) and names them; the final verdict says "N
  candidates behind a bot wall → layer 2's real browser" instead of "paywall or Cloudflare".
  An orchestrator can tell "blocked" from "absent" without parsing stderr.
- **Europe PMC search as the second DOI→PMCID source** (`_pmcid_lookup`), after NCBI idconv.

### Changed
- **`_grab` retries an HTTP 5xx once** after 3 s. Europe PMC's render endpoint is the only
  script-usable PDF endpoint for a PMCID (`pmc.ncbi.nlm.nih.gov/…/pdf/` is reCAPTCHA-gated,
  the REST `fullTextXML` is XML), so a transient 500 there used to be terminal.
- **`route_springer`** makes one request and, when the answer is the challenge page, says so
  and hands over to the PMC candidates instead of implying the article has no OA copy.
- **`library_session._classify`** returns `js_challenge` for the same stub, so the proxy layer
  no longer reads it as `reader_html` ("多半是無訂閱") and does not re-login for it.

### Notes
- Issue #3's suggestion 3 (run idconv regardless of which route ran first) was already the
  behaviour — `route_unpaywall` always queries idconv. Case 2 simply is not in PMC.
- For a Springer/BMC OA article that is not (yet) in PMC there is now no *layer-1* route;
  layer 3 still works. Verified 2026-09-05 through the institutional proxy: the Client
  Challenge does **not** appear there (headless `request.get`, no headful nav needed). The
  canonical `content/pdf` URL answered 404 and the `_reference.pdf` alt path served a 16-page
  *Article in Press* manuscript — which is also why the article is not in PMC yet.

## [1.5.3] — 2026-09-01

A batch run from another project asked for a Sage article (*J Appl Gerontol* 2022, 10.1177) the
library simply does not subscribe to (holdings lists three Sage titles; this is not one). The
route was fine — but the tool made that fact as expensive as possible to learn: reader HTML was
logged as `http_200`, treated as a possible auth lapse, re-logged-in and retried (same HTML);
a second run with `--title` then hit the 30 s proxy timeout twice. Four requests, one minute,
no new information after the first response. This release makes the first response final.

### Changed
- **`_classify` names the reader page.** HTTP 200 with an HTML body is now `reader_html`, not
  `http_200`; when the page carries a paywall phrase ("Access options", "Get access", "Buy
  article", …) the marker is logged as `note` and printed.
- **tpl routes no longer retry everything.** `_proxy_pdf` returns the classified status and
  `_tpl_verdict` decides: only auth-like statuses (`auth_expired`, 401/403/302) earn the
  fresh-login retry. `reader_html` retries once *only* when holdings says subscribed and in
  coverage (the per-subdomain proxy-auth case); `timeout`, Cloudflare, rate-limit and
  reader HTML on an unentitled journal are final, each with a message that says what it is
  and — explicitly — that `--title` is not a retry lever (it only affects verification of a
  PDF already in hand).
- **"疑無訂閱" pre-check.** When the journal is not in the holdings table *and* the publisher's
  platform holds ≤ 10 titles there (`holdings.platform_count`, new; wired through a
  `holdings_pub` key on tpl ROUTES entries), the fetch says so before the first request and
  makes a single attempt. Database-level platforms (Wiley 1586, Springer 320 titles) are
  unaffected — `subscribed=None` there still means "unknown, try".

### Notes
- Exit codes are unchanged: all of the above still exits `2` ("route ran, came back empty");
  the difference is one request instead of four and a stderr line that names the cause.
- `holdings.py platforms` remains the way to see which publishers are a-la-carte at your library.

## [1.5.2] — 2026-08-31

Re-running the three remaining "1-page `ok`" files from the same systematic-review batch with
1.5.1. Two of them turned out to be legitimate single pages (a Lancet *In Focus* news item; an
ECTS abstract that sits whole on the page it shares with two others) — the page-count
heuristic was right to warn and not block. The third exposed two small bugs on the way to the
honest answer (the journal simply is not in the library's ClinicalKey subscription).

### Fixed
- **`_crossref_pii` rejected PIIs whose ISSN check digit is `X`.** The pattern
  `[SB][0-9]{15}[0-9X]` only allowed an `X` in the last position, so `S1530891X26010232`
  (Endocrine Practice, ISSN 1530-891X) was silently dropped and the `ck` route reported
  "CrossRef alternative-id empty" although CrossRef had answered. Now
  `[SB][0-9]{7}[0-9X][0-9]{7}[0-9X]`.
- **`pdf_verify` did not NFKC-normalise page text**, so PDF ligatures (ﬁ/ﬂ/ﬀ) were stripped
  to a space and "beneﬁt" no longer matched "benefit" — an abstract that was entirely on the
  page verified as `title_absent 58%`. Same file now `match 100%`.

### Known
- `ck_webbridge_fallback.py` assumes the user's own browser carries a remember-me token and
  never sees the organization modal. It does see it (2026-08-31); until the modal handling is
  ported over from `library_session.py`, pick the institution by hand when the log shows
  `modal=True verifying=True`.

## [1.5.1] — 2026-08-31

One retrieval from a systematic-review retry batch exposed a third way the Elsevier TDM API
can hand back "a valid PDF that is not the article" — and this one passed every check: the
real first page of a *published* article, title intact, 5k characters, cut off
mid-Introduction. Layer 1 returned it as the full text; the ClinicalKey route, which the
library *is* entitled to, never ran. Three more such files were then found sitting in that
project's full-text folder logged `ok · match`. Fixing that revealed the second bug: once the
`ck` route finally ran, it timed out — the SPA's organization modal had changed shape.

### Fixed
- **`ck` route: the organization-choice modal is a radio group now.** ClinicalKey's
  `/auth/csas/session` answers `status=PATH_CHOICE` and renders「选择机构」; UI build
  `master-248835a` draws it as `input[name=path_choice_select]` + a `submit-button`, no longer
  as `button.pseudo-label`. The route's selector matched nothing, so it polled the PDF endpoint
  twelve times into `boot_timeout` while the modal sat there — and the log read exactly like
  "ClinicalKey is down" (Tomcat 500 on every `/service/*` call, header stuck on「访问验证…」).
  Both DOM generations are handled; the "remember this organization" box is ticked so later
  runs get `status=INITIALIZED` straight away. Diagnosed by comparing the automation profile
  with the user's own browser, where the same URL worked because it carried a remember-me
  token. Verified: institution picked, PDF on the first probe, `--title` match.
- **`route_elsevier` reads the `X-ELS-Status` response header.** For a DOI the TDM key is
  not entitled to, the API answers HTTP 200 + a first-page-only PDF and says so:
  `WARNING - Response limited to first page because requestor not entitled to resource`
  (entitled articles get `OK`). That response is now a rejection — kept as `.partial`, the
  ladder continues, `library_session.py` reaches `ck`. Verified on 4 such DOIs vs 1 entitled
  control; the Article Entitlement API would be the cleaner signal but is `403` for TDM keys.
- `pdf_gate` prints a warning for a single-page PDF with no reference section (what a
  first-page preview looks like). Warning, not rejection: a genuine one-page news item or
  editorial is indistinguishable from the bytes alone, and the header settles the Elsevier
  case where it matters.

### Added
- **`library_session.py fetch … --skip-layer1`** (or `PAPERFETCH_SKIP_LAYER1=1`): go straight
  to the proxy route. The human override for when layer 1 returns something no check catches
  — the retry agent wanted exactly this and had no way to ask for it.
- When the proxy route succeeds after layer 1 left a gate-rejected `<out>.pdf.partial`, that
  stale reject is removed so it cannot be mistaken for the article later.
- `10.1530` (Bioscientifica — J Endocrinol et al.) as a `meta, nav` route: the same Silverchair
  shape as OUP/Endocrine Society. Ported from the live deployment (added there 2026-08-29); at
  the reference library it ends in a Cloudflare 403 + no SFX target = no subscription, which is
  the first *honest* verdict that DOI had (it used to log exit `6`, "no route").

### Changed
- `README.md`, `docs/publisher-tdm-apis.md`, the skill and the `10.1016` route comment now
  describe the header, the `--skip-layer1` override, and the fact that a `%PDF` + title match
  is not proof of full text. `AGENTS.md` gains a fifth corollary: when the automation profile
  fails where the user's own browser succeeds on the same URL, diff the two before blaming
  the publisher.

## [1.5.0] — 2026-08-22

Everything here comes from one 147-paper systematic-review retrieval run, which surfaced two
failures no unit test would have caught: **an expired session is indistinguishable from a
missing paper**, and **a whole conference volume is indistinguishable from the article inside
it** — unless something goes and looks.

> ⚠ **Callers: exit code `2` has narrowed.** Auth failure is now `3`, and "no route for this
> prefix" is now `6`. An orchestrator that treats "non-zero = no full text" was already wrong;
> it is now wrong in a way it can fix. `check` returns `3` (not `2`) when the session expired.

### Added
- **`pdf_verify.py` — content-level verification, and rescue of an article from a whole
  volume.** `verify(pdf, title)` answers "is this file that article?"; `--extract` locates the
  article inside a proceedings volume and cuts out its pages, keeping the original as
  `<stem>_volume.pdf`. Acceptance is the longest **contiguous** run of the title in a page's
  normalised text (a bag-of-words score matches a proceedings page whose neighbouring
  abstracts merely share vocabulary), hyphenation across line breaks is folded back, and an
  ambiguous volume yields nothing rather than a guess. Verdicts: `match` · `volume_like` ·
  `title_absent` · `no_text` · `unreadable` · `no_title`. Validated against 11 real volumes:
  the page it picks matched the hand-checked page 11/11 (title 100% contiguous on the winner,
  runner-up 23–45%).
- **`--title "<article title>"` on both `paper_fetch.py` and `library_session.py fetch`** —
  runs that verification on whatever the ladder returns, cutting volumes down to the article
  automatically. `library_session.py` forwards the title to `paper_fetch.py` on layer 1. The
  envelope gains `verify`, `verify_detail`, `volume_path`, `extracted_pages`; `bytes` and
  `sha256` are recomputed after a cut.
- **Typed exit codes `3` (auth) and `6` (no route)**, split out of the old catch-all `2`, plus
  a documented batch discipline: run `check` first, abort the batch when the session is dead.
- **`10.1210` (Endocrine Society / JCEM)** as a `meta` route — the same Silverchair platform as
  OUP `10.1093`; it had been logging `no_route` while those papers were fetched by hand. The
  route comment records the verified Silverchair mechanics (article-pdf URL → watermark token
  URL that needs no cookie; non-navigation fetches are 403; the first navigation can bounce).
- **`pdf_from_landing` option for `meta` routes**, used by `10.1038`: derive the PDF URL from
  the landing URL when the article page carries no `citation_pdf_url` at all.
- `routes` now also lists routeless prefixes whose entitlement is *unknown* (`subscribed=None`).
  The old filter showed only prefixes known to be subscribed — hiding exactly the
  database-level platforms that are not in an A–Z list yet fetch fine.

### Fixed
- **A blocked resolver was reported as `no_pdf_meta`.** A Cloudflare 403 is an HTML page with
  no `citation_pdf_url` in it, so the meta route fell through and logged "this publisher
  advertises no PDF" for what was really "we never reached the article page" — the same wall
  under two names, on consecutive runs of the same DOI. Resolver responses are now classified
  (CF / 4xx / 5xx / login bounce) *before* the meta tag is looked for, and a resolver that
  lands directly on a PDF is accepted instead of discarded.
- `_citation_meta_pdf` no longer touches `r.status` when a headful navigation returned no
  response object, and it uses the landing URL as `Referer`.
- **A login failure inside `fetch` printed "route could not fetch"** — indistinguishable from a
  paper that has no route. It now says in as many words that this is an authentication problem
  and that `login` (which opens a real window) is the fix, and exits `3`.

### Changed
- The bundled skill is now `skills/paper-fetch/` (was `skills/paper-download/`), matching the
  project name. Invoke it as `/paper-fetch`.
- `10.1136` (BMJ) is annotated as **Cloudflare-flaky** rather than "passes first try": with
  `nav` verifiably in effect, the same subscribed DOI logged `cf_block` twice and one 403, two
  months after the route was added. The flag works; the wall moved. `AGENTS.md` gains the
  general form — *a verdict that once held can go stale* — and its corollary: check the **name**
  of a failure before trusting it.
- `README.md`, `AGENTS.md`, `docs/operations.md` and the skill all carry the new exit-code
  table, the check-before-batch rule, and the `--title` rule.

## [1.4.0] — 2026-08-19

ClinicalKey proxy route (`ck`) — closes the gap [#2](https://github.com/drpwchen/paper-fetch/issues/2)
left open: for *in press* Elsevier articles the TDM API serves only a cover sheet (now
rejected by the 1.3.1 content gate), and at libraries whose Elsevier access lives in
ClinicalKey rather than ScienceDirect, the ladder previously ended there.

### Added
- **`ck` route for ClinicalKey** (`10.1016` now dispatches to it after the TDM layer):
  navigate the remote-auth gate to CK's `content/playBy/doi/{doi}`, let the SPA bootstrap,
  then fetch `/service/content/pdf/watermarked/1-s2.0-{PII}.pdf` from the same context.
  The PII comes from CrossRef `alternative-id` — no SPA scraping. Verified end-to-end on
  two in-press APMR RCTs (10 pp/47k chars and 28 pp/55k chars, both passing the content
  gate; the TDM API had served covers for both).
- CK's "Choose organization" modal is handled automatically: options are buttons (not
  radio inputs), picked by new config `clinicalkey.institution_match` (regex; documented
  in `config.example.yaml`). A single option is picked without config; several unmatched
  options fail with the list printed. The modal can reappear on every run — the route
  handles it each time.
- New access-log statuses for the route: `no_pii`, `institution_unmatched`, `gate_reject`,
  `boot_timeout`.

### Fixed
- **"ClinicalKey through a rewriting proxy cannot load" was a headless artifact.** The CK
  SPA bootstraps fine in a *headful* context (same failure class as the Ovid "please
  wait" interstitial); headless hangs on the splash screen forever. The `ck` route is
  headful accordingly. While the SPA boots, the PDF endpoint answers HTTP 902/JSON or
  500 — the route polls (default 120 s, `PAPERFETCH_CK_BOOT_S`) instead of giving up.
- A synthetic click on CK's own download link does not trigger a download; fetching the
  URL from the page's context does. The route never relies on download events.

## [1.3.1] — 2026-08-19

Content-level PDF validation ([#2](https://github.com/drpwchen/paper-fetch/issues/2)).
`is_pdf()` only checked magic bytes, so for *in press* Elsevier DOIs the TDM API's one-page
cover sheet was accepted as full text and the route ladder stopped — worse than a plain
failure, because callers then believe they hold the article. File size does not discriminate
(an 876 KB cover was observed next to a 259 KB one); only page count plus extracted-text
volume does.

### Fixed
- **Every route's PDF now passes a content gate** (PyMuPDF; skipped with a warning if it is
  not installed): multi-page documents pass unconditionally, so scanned/image-only PDFs are
  unaffected. A single-page document is rejected when it carries a **"Journal Pre-proof"**
  or **"ARTICLE IN PRESS"** marker — the two in-press cover variants the Elsevier TDM API
  was observed to serve (the second contains title/authors/abstract and ~4k characters, so
  a bare character threshold misses it) — or when it has fewer than 3000 extracted
  characters. A rejected response no longer ends the run: the ladder keeps walking.
- Rejected-but-valid PDFs are kept at `<out>.partial` (still useful as a metadata source)
  and reported via new envelope fields `partial_path` / `reject_reason`.
- **Failure messages now distinguish three cases** instead of one generic "possibly
  paywalled" line: content rejected (in press — retry later or go institutional), Unpaywall
  `is_oa:true` with every candidate URL dead (`oa_claimed` in the envelope; the full text
  likely exists), and the genuine paywall/Cloudflare case.
- **`library_session.py`: Springer/BMC in-press articles now download.** The canonical
  `/content/pdf/{doi}.pdf` 404s while an article is in press, and `citation_pdf_url`
  still advertises that dead URL — but the landing page's own Download button serves an
  Article-in-Press proof at `{doi}_reference.pdf` (verified: a DOI whose every automatic
  route 404'd delivered a 70-page proof). tpl routes now accept optional `alt_paths`
  tried in order after the primary template; the Springer and BMC entries carry the
  `_reference.pdf` fallback.
- **`library_session.py`: a SweetAlert2 announcement modal on the gate's login page no
  longer wedges the run.** The modal's backdrop intercepts every pointer event, so the
  login submit click retried until the watchdog killed the browser — before anything
  reached the access log. `_login_submit_here` now confirms or removes such overlays
  (`_dismiss_overlays`) before submitting.

## [1.3.0] — 2026-08-15

Chinese-language sources. Everything so far started from a DOI; Taiwanese theses have none,
and Airiti's articles are addressed by the platform's own DocID. Two new entry points, both
verified end to end against live records.

### Added
- **`ndltd.py` — 臺灣博碩士論文知識加值系統 (ndltd.ncl.edu.tw).** `login` / `check` /
  `search` / `fetch`, by title, author or thesis ID, with `--json` envelopes
  (`ndltd.search/1`, `ndltd.fetch/1`). Full texts there are free; the work was in the site's
  machinery, and all four parts of it fail *silently*: a load-shedding captcha gate that can
  replace any navigation (it looks exactly like a session expiry — this is what defeated an
  earlier attempt at the site); a path-borne `ccd=` session token that makes hand-built URLs
  dead on arrival; a login bound to that token unless 保持我的登入狀態 is ticked; and a
  copyright-declaration popup carrying its own captcha, where clicking 我同意 unsolved only
  fires a JS alert. Downloads arrive as a WinZip of per-chapter PDFs, which the module merges
  in order into a single verified PDF (`--keep-zip` also keeps the original container).
- **`airiti.py` — 華藝線上圖書館.** `fetch` by DocID or DOI, plus a browser-rendered `search`
  (Airiti's result list is client-side, so a plain HTTP GET returns an empty shell). Uses the
  institutional proxy and existing session cookies.
- **[docs/chinese-sources.md](docs/chinese-sources.md)** — both platforms, their traps, and
  the entitlement rule below.
- `pymupdf` is now a declared dependency (chapter merge, page-count verification).

### Fixed
- **Airiti articles previously written off as "not subscribed" download fine.** Two bugs
  stacked: the cookie-consent banner cannot be dismissed with a normal click (Playwright sees
  the span as not visible, the exception gets swallowed, and the still-open banner then eats
  every later click with no error and no network request), and the PDF arrives as a **blob
  download** rather than a readable response body, so watching response bodies sees nothing.
  Fixed with an in-page JS dismiss plus download-event capture; an article that had been
  declared unavailable now downloads byte-identical to a manual download.
- Documented the matching entitlement rule: `holdings.py` is built from the A–Z e-journal
  list and Airiti is normally a **database-level** subscription, so a journal's absence from
  holdings says nothing about Airiti access. More generally — **"my automation cannot get it"
  is not evidence about your institution's entitlements.**

## [1.2.0] — 2026-08-08

Runs on macOS and Linux. The institutional-proxy layer was Windows-only in three
load-bearing places, none of which surfaced until the first credential read.

### Added
- **Pluggable secret store** — three backends behind one interface: `dpapi` (Windows DPAPI,
  unchanged), `keychain` (macOS login Keychain, service `paper-fetch`), `env` (plain
  environment variables). Selected by `secrets.backend` in `config.yaml` or the
  `SECRETS_BACKEND` environment variable; the default `auto` resolves per platform, so
  **existing Windows installs behave exactly as before with no config change.**
  Contributed by [@drivysu](https://github.com/drivysu) (#1).
- **POSIX process handling** — `_pid_alive` uses `os.kill(pid, 0)` off Windows, and the
  watchdog's tree-kill falls back to a recursive `pgrep -P` walk instead of `taskkill`.
  Deliberately not `os.killpg`: this process usually shares its process group with the
  interactive shell, so killing the group would take the user's terminal down with it. (#1)
- `psutil` promoted to a real dependency. It was always the preferred teardown path; without
  it an orphaned chromium leaks RAM until reboot.
- Per-platform install matrix in the README, and a `secrets.backend` section in
  [docs/library-setup.md](docs/library-setup.md).

### Changed
- `dpapi_get` / `dpapi_get_opt` / `dpapi_set` are now `secret_get` / `secret_get_opt` /
  `secret_set`; the DPAPI implementations stay as private helpers. A miss names the active
  backend and the command that stores the secret **for that backend**, rather than always
  printing the PowerShell one.

### Fixed
- `_dpapi_set` creates `~/.secrets` when absent (a first-run write used to fail).
- An unrecognized `secrets.backend` now exits at startup. It previously raised only on read
  while `secret_set` silently skipped — so a typo'd name looked like a stored cookie that
  kept disappearing.
- `keychain` on a machine with no `security(1)` raised a bare `FileNotFoundError`,
  indistinguishable from "secret not stored" — it sent you looking for the wrong problem.
  It now names the backend and what it needs.
- A locked macOS Keychain (SSH session, no GUI) no longer aborts a fetch that already
  succeeded: failing to persist a cookie degrades to a warning, the trade-off `env` already
  made.
- The POSIX tree-kill reports a missing `pgrep` on stderr instead of returning silently — a
  silent return reads as a clean teardown while chromium is still running.

### Known limitation
- `paper_fetch.py` still reads publisher TDM keys through the Windows PowerShell store, so
  **the TDM layer stays Windows-only** — `10.1016` (Elsevier) included. Off Windows those
  routes are skipped gracefully (but the printed hint still names PowerShell), leaving the
  open-access ladder and the full institutional-proxy layer. Porting it is next.

### Verification
- Windows regression on 11 Pro (26200) / Python 3.12.1 / psutil 7.2.2, diffing `master`
  against the merged commit: pre-existing DPAPI secrets decrypt to identical hashes,
  set→get round-trips (including non-ASCII), the miss path, `_pid_alive`, and the whole
  single-instance lock behaviour (stale-lock steal, live-lock exit 4) are unchanged; the OA
  ladder still returns a PDF end to end. The contributor verified macOS 15 / Python 3.12
  against a Django-style gate with a numeric CAPTCHA. **The Linux `env` path is reasoned
  about, not field-tested.**

## [1.1.0] — 2026-08-07

### Added
- **`citekey_lint.py`** — proves every citekey in your notes exists in Zotero's Better BibTeX
  library, and prints the authoritative key for that DOI when one doesn't. Works on notes/dirs
  (or `$NOTES_DIR`), bare `--keys` before you write them, and `--cards` JSON payloads. Exits
  0 clean / 1 offenders / **3 unverifiable** — if Zotero isn't running the check cannot pass,
  it can only decline to answer.

### Changed
- **The citekey is copied from Zotero, never reconstructed** (`skills/paper-download/SKILL.md`).
  The previous wording introduced the BBT key *as* the pattern `authorShortTitle2024`, which
  invites rebuilding it from author + title + year. Real BBT keys keep hyphens
  (`guerra-armas…`), case-fold unpredictably, and gain a `…2018a` disambiguator when an author
  publishes twice in a year — so a reconstructed key reads correct in review and points
  nowhere. No key retrievable → write `citekey: ""` and report it. No behavior change to the
  fetch pipeline.

## [1.0.1] — 2026-07-19

Docs only — gaps found watching a real first-time install (a colleague's AI agent
misdiagnosed a temporary rate-limit block as broken credentials and told the user to
apply for library accounts they already had).

### Added
- README **"When you get blocked"** section: block-signal triage table (login-gate
  rate-limit vs `cf_challenge` vs Ovid E3 seat cooldown vs exit `4`/`5`), how long to
  wait, and the stop-after-two-identical-failures rule.
- AGENTS.md: same stop-don't-retry discipline for agents, plus "verify credentials by
  manual browser login — never send the user off to apply for accounts they already have."

## [1.0.0] — 2026-07-14

**No more stubs.** Everything platform-generic that the reference implementation had been
holding back is now in the public edition; what remains yours to supply is genuinely yours
(your library's endpoints, your account, and — for SSO gates only — your `login()`).

### Added
- **The full LWW/Ovid signed-URL flow** (`_lww_ovid_pdf`), previously a documented stub:
  proxy DOI resolver → scrape the article number → `downloadpdf.aspx` viewer → signed
  `pdfUrl` fetched with the exact Referer chain (viewer, not article — an article Referer
  gets HTTP 503 and is what makes this route look dead), with retry while the proxy warms
  the PDF backend.
- **Ovid OCE fallback** (`_ovid_oce_pdf`) for ahead-of-print articles whose LWW viewer
  carries no signed `pdfUrl` — the PDF still exists on Ovid's other platform. Includes the
  pdf.js-viewer trap (match on `content-type: application/pdf`, never on the URL: the
  viewer's own URL contains the literal string `application-pdf`, and the naive regex saves
  88 KB of viewer HTML as a "PDF").
- **Ovid concurrent-licence-seat (E3) discipline**: "License Service Failure (Code: E3)"
  means a *seat* is occupied, not a rate limit — and it is raised above the proxy, so the
  response classifier never sees it. One attempt per fetch, `about:blank` immediately after
  to release the seat, a persisted cooldown (`PAPERFETCH_OVID_COOLDOWN_S`, default 30 min),
  and a dedicated `license_seat_e3` status so `stats` finally shows it.
- **Classic-Ovid platform branch**: an LWW licence can live only on the OCE/journals-lww
  platforms while the same subscribed article shows `/abstract/` on classic `www-ovid` —
  neither proves "not subscribed". The branch resolves it via the SFX detailed-XML API
  (`&sfx.response_type=multi_obj_detailed_xml`, a standard ExLibris feature): the LWW
  `getFullTxt` target 302s to the licensed OCE article, article number included, without
  costing an Ovid seat (`_sfx_lww_target`).
- **Generic form login — `login()` is no longer a stub.** `auth:` section in `config.yaml`
  (family / login path / field selectors / optional numeric-CAPTCHA keys / cookies to
  persist). `auth.family: form` covers the two most common gate families out of the box —
  EZproxy and Django/NetScaler-style portals, with offline CAPTCHA OCR (ddddocr) when
  configured; `auth.family: custom` remains for SSO redirect chains (OpenAthens/Shibboleth).
- **Per-subdomain proxy-handshake login** (`_login_submit_here`): on proxies that authorize
  each publisher subdomain separately, the login form must be submitted **on the bounce page
  itself** (its `?next=` chain completes the handshake) — a re-login at the gate's own page
  is a silent no-op while the session is still valid, and the subdomain stays unauthorized
  forever. Wired into the meta, LWW, and Ovid routes.
- **Unified `ROUTES` dispatch table** — one dict keyed by DOI prefix with
  `kind: tpl | meta | lww`, replacing `PROVIDER_ROUTES` + three parallel prefix sets.
  Adding a publisher is now one line. CJASN (`10.2215`, moved to LWW) added.
- **`routes` CLI command**: per-prefix scorecard from the access log, with
  subscribed/covered printed next to every failure — the dividing line between "route
  broken" and "article never entitled" — plus a holdings-gap list (subscribed articles
  hitting a prefix with no route).
- **Entitlement pre-check wired into `run_fetch`** (`holdings.py`, shipped in 0.5.0, now
  actually consulted before the proxy layer): warns when the article's year falls outside
  coverage ("the proxy will likely return reader HTML — NOT a broken route"), stamps
  `subscribed`/`covered`/`journal` onto every proxy log record, and honors
  `PAPERFETCH_SKIP_UNSUB=1` to skip the proxy for unentitled articles.
- **Route results carry a REASON** (`"pdf" | "auth" | "fail"`) instead of a bool: only an
  `"auth"` failure triggers the one fresh-login retry — re-running a `"fail"` is useless and
  on LWW costs a second Ovid seat.
- **Chromium launch self-heal**: headful launches can intermittently hang for minutes; a
  launch watchdog (`PAPERFETCH_LAUNCH_TIMEOUT_S`, default 90 s) kills the half-started
  chromium children (never the driver) and retries once. Plus `[t+…s]` progress marks on
  stderr so a hang pins down WHICH call blocked.
- Exception classification (`_classify_exc`): `redirect_loop` (the Highwire doi-org
  resolver signature — fixable by switching to a host resolver) and `timeout` are now
  distinguishable from generic `request_error` in the access log.
- `_classify` recognizes an unregistered proxy subdomain ("Host does not match" and
  friends) as `proxy_host_unregistered` — a library-side misconfiguration to report, not a
  route bug to debug.

### Changed
- **Throttle is now per-paper, not per-request**: the courtesy gap applies between papers;
  later steps of the same multi-step chain (resolver → viewer → PDF) use a small jitter.
  The full gap at every step added 30–45 s per paper for nothing.
- `paper_fetch.py` diagnostics are surfaced (last lines of stdout) when the OA/TDM layer
  comes back empty, instead of being swallowed.
- README / AGENTS.md / docs/library-setup.md rewritten around "complete, config-driven"
  instead of "architecture + stubs"; library-setup gains the `auth:` presets per family and
  a `persist_cookies` how-to.

### Migration
- `PROVIDER_ROUTES` / `_CITATION_META_PREFIXES` / `_HEADFUL_META_PREFIXES` / `_LWW_PREFIXES`
  no longer exist — custom entries move into `ROUTES` (`{"kind": "tpl", "host": …,
  "path": …}` / `{"kind": "meta", "nav": …, "host": …}` / `{"kind": "lww"}`).
- If you had implemented `login()` yourself, either translate it into `auth:` selectors
  (form gates) or keep your code under `auth.family: custom`.

## [0.5.2] — 2026-07-14

### Changed
- Pipeline cross-link updated: the reading-end repo `claude-paper-tools` was renamed to
  **`paper-review-and-digest`**. Docs only — no code change. The old GitHub URL redirects.

## [0.5.1] — 2026-07-14

### Added
- **`DISCLAIMER.md`** — acceptable use spelled out for people who won't read the Red lines:
  no warranty (MIT), use your own account, follow your library's licence and each publisher's
  ToS (systematic/bulk download is prohibited **even for legitimate subscribers**), don't
  remove the rate limit (it protects the institution's shared IP, not the publisher), respect
  the TDM API terms you signed for, don't redistribute retrieved PDFs, no affiliation with any
  publisher or institution. Linked from the README's Red lines.

## [0.5.0] — 2026-07-14

### Added
- **`holdings.py` — the entitlement layer, now actually shipped.** DOI → ISSN + year
  (CrossRef) → your library's holdings table → `subscribed` / `covered` / platform. This is
  what tells "the route is broken" apart from "you have no access to this article", the two
  being indistinguishable from the outside. Query side + schema are here; the table itself is
  yours to build (`docs/holdings.md`) — every library's A–Z e-journal page is different HTML,
  so no scraper is shipped. Previously the README claimed this capability without the code.
  New optional config key `holdings_db`.
- **`docs/holdings.md`**: why per-article link-resolver queries are an unreliable entitlement
  oracle, the six-column table schema, the multi-segment `coverage` parsing trap, and the
  "not in the table ≠ no access" caveat.
- **`AGENTS.md` rewritten for the agents that actually deploy this**: a verification smoke test
  in the happy path (OA DOI must yield a PDF before touching the library layer); a
  "check entitlement before you 'fix' a route" section; the orchestrator contract (`--json`
  envelope, exit codes `4`/`5` mean *retry*, never "no full text"; strictly serial; no external
  `timeout`); links to the four-family library setup guide.

### Changed
- **README reordered**: the three-repo pipeline table moved to the top; the verified
  publisher-route table promoted above Install (it is the substance of the repo); the
  entitlement trap demoted to a two-line pointer into `docs/holdings.md`; duplicate
  clone/install block removed; adaptation guidance consolidated into one "Adapting it to YOUR
  library" section after Use.

### Fixed
- `AGENTS.md` pointed at a README section that had moved to `docs/library-setup.md` in 0.4.1.

## [0.4.1] — 2026-07-14

### Changed
- **README restructured**: features first (route ladder → comparison → entitlement trap →
  verified routes), install/usage below; three reference sections moved to `docs/`
  (`publisher-tdm-apis.md`, `library-setup.md`, `operations.md`). Sci-Hub positioning toned
  down to a single factual sentence; dedicated badge and manifesto paragraph removed.

## [0.4.0] — 2026-07-14

### Added
- **Agent mode: `paper_fetch.py --json`.** Prints exactly one JSON envelope on stdout
  (`{schema, doi, ok, route, tried[], bytes, sha256, path, resolver_url?, elapsed_s}`);
  all route diagnostics are rerouted to stderr. Built for LLM-agent / batch orchestration:
  parse stdout, branch on typed exit codes, dedupe on `sha256`.
- README: capability-comparison table vs. other fetcher families (OA-only clients,
  Sci-Hub-based, multi-source-with-piracy-fallback), an explicit statement that Sci-Hub is
  absent from this architecture by design, a 30-second quickstart with a verified OA DOI,
  badges, and a four-family guide (EZproxy / OpenAthens–Shibboleth / VPN / custom portal)
  to identifying your library's off-campus setup and what `login()` work each implies.

### Changed
- **`paper_fetch.py` exit codes now match `library_session.py`'s table**: `0` PDF obtained ·
  `1` usage error · `2` all automatic routes exhausted. Previously usage errors exited `1`
  via a bare `sys.exit(msg)` and route exhaustion exited `2` — the numbers are unchanged in
  effect, but they are now an explicit, documented contract shared by both scripts.

## [0.3.1] — 2026-07-14

### Fixed
- **Elsevier TDM: dropped the `view=FULL` query parameter.** With `Accept: application/pdf`
  it is unnecessary, and Elsevier rejects it with `HTTP 400 INVALID_INPUT ("View parameter
  specified in request is not valid")` for a subset of articles — observed on several
  *Archives of PM&R* DOIs across publication years, while the identical request without the
  parameter returns the PDF. The 400 masqueraded as a coverage gap for an entire journal.
  Lesson: on a 400 from a TDM API, read the error body — the status code alone misleads.

## [0.3.0] — 2026-07-14

### Added
- **Semantic Scholar `openAccessPdf` fallback** in the OA layer (`paper_fetch.py`). It's an
  OA index independent of Unpaywall — it catches preprint-server and some hybrid-OA PDFs that
  Unpaywall misses. No API key required (429 is silently skipped).
- **Headful-navigation variant of the citation-meta route** (`_HEADFUL_META_PREFIXES`,
  `_citation_meta_pdf(nav=True, host=…)`). Some publishers front the resolver with a
  Cloudflare challenge that blocks headless requests; a real headful navigation clears it.
  Highwire sites additionally need an explicit resolver `host` (their generic `doi-org`
  resolver loops). Enables BMJ (`10.1136`), AJNR (`10.3174`), J Nucl Med (`10.2967`).
- More verified template/meta publishers: AJR (`10.2214`), Radiology/RSNA (`10.1148`),
  World Scientific (`10.1142`), Pediatrics (`10.1542`), European Respiratory J (`10.1183`),
  J Neurosurg (`10.3171`), Nature (`10.1038`).

### Changed
- **Corrected the BMJ verdict.** 0.2.0 documented BMJ as a Cloudflare "WAF dead end" clearable
  neither headless nor headful. That was a headless-only artifact: a headful navigation passes.
  BMJ is now a working route, and the README reframes the WAF section as a cautionary tale.
- `_classify` recognises the CF WAF interstitial ("Attention Required") and an unregistered
  proxy subdomain ("Host does not match" / "Oh noes!") as distinct terminal states.

### Notes
- Documented genuine dead ends (no route to add): JOSPT — no online entitlement; Thieme / JCO /
  Liebert — a library-side proxy misconfiguration (unregistered subdomain), not a route bug.

## [0.2.0] — 2026-07-14

### Added
- **Generic `citation_pdf_url` route** (`_citation_meta_pdf`) — a whole class of publishers
  with no DOI→PDF template still advertise the exact PDF URL in a `<meta name="citation_pdf_url">`
  tag on the article page (it's what Google Scholar indexes). Resolve the DOI through the
  proxy, read the meta, fetch it with the article as `Referer`. No reverse-engineering, fully
  headless. Verified on JAMA Network (`10.1001`); opt a publisher in via `_CITATION_META_PREFIXES`.
- **DOI→PMCID OA fallback** — asks NCBI's idconv for a PMCID and, if there is one, fetches the
  Europe PMC `?pdf=render` endpoint. Catches NIH author manuscripts that live in PMC but that
  Unpaywall either under-indexes or only points at a landing page.

### Changed
- NEJM (`10.1056`) template verified end-to-end (was shipped as an unverified guess).
- **Sage (`10.1177`), Taylor & Francis (`10.1080`), Oxford (`10.1093`) all verified working.**
  Sage and T&F use the plain path template; Oxford goes through the `citation_pdf_url` route.
  Every one of these had previously been written off as "returns HTML, needs reverse
  engineering" — see below.
- **BMJ (`10.1136`) removed from the route map.** Its proxied subdomain sits behind a
  Cloudflare **WAF block** ("Attention Required!"), which a stealth browser does not clear
  headless *or* headful. That is a real dead end, unlike the three above.

### Documentation
- ⚠️ **A publisher probe is only as good as your test article's entitlement — this is the
  single biggest trap in this whole problem space.** If the article isn't covered by your
  institution's subscription, the publisher's PDF endpoint returns reader/interstitial HTML
  or a 403 — *indistinguishable from a broken route*. **Three publishers in this project
  (Sage, Taylor & Francis, Oxford) were each declared "unsupported, needs reverse
  engineering". All three worked the moment they were retested with an article the library
  actually holds.** Two further wrinkles that make this hard to see:
  - Coverage is per-journal AND per-year: a library may hold a journal for *one 1990s issue*,
    or exclude ahead-of-print. "Subscribed" is not enough — check the article's year.
  - Link resolvers (SFX/360) are unreliable as an entitlement oracle: the same DOI returned a
    full-text target on one call and none minutes later. Your library's **A–Z e-journal list**
    (journal + platform + coverage years) is the stable source of truth; scrape it once.
- Clarified a trap worth knowing before you trust any "no full text" verdict: **one route
  failing does not mean the PDF doesn't exist.** A publisher's own platforms disagree —
  e.g. an ahead-of-print article can be missing from the journal site's PDF viewer while the
  aggregator (Ovid) serves it fine.
- ⚠️ Some aggregators enforce **concurrent-licence seats**, not just rate limits. Hitting one
  can return a licence-service error after a mere handful of requests, and that failure
  happens *above* the proxy layer — so it never appears in `access_log.jsonl` or `stats`.
  Tripping it degrades access for **everyone at your institution**. Don't automate through an
  aggregator to grind a batch; fetch the odd stubborn paper by hand.

## [0.1.0] — 2026-07-10

First public release. `paper_fetch.py` (OA / publisher TDM route ladder) is complete and
works out of the box. `library_session.py` ships the institutional-proxy **architecture**
with `login()` and `_lww_ovid_pdf()` left as documented stubs — the two pieces that are
inherently specific to your own library and must be implemented against it.

### Added
- **`paper_fetch.py`** — DOI in, PDF out. Routes by DOI prefix: Elsevier / Wiley / Springer
  TDM APIs, falling back to Unpaywall, then to your institutional link resolver.
- **`library_session.py`** — reference implementation of off-campus institutional fetching:
  remote-auth session persistence, proxy host-rewrite, `patchright` (stealth Playwright) to
  clear Cloudflare headlessly, a publisher route map (`PROVIDER_ROUTES`), an access log, and
  `stats` for learning your real rate ceiling empirically.
- **Cross-process lock** (`profile_lock`) — the chromium profile is exclusive, so concurrent
  `fetch`/`login`/`check` runs now queue instead of racing. A caller that waits past
  `PAPERFETCH_LOCK_WAIT_S` exits **4** with an actionable message. Stale locks (dead pid, or
  older than 30 min) are stolen automatically.
- **Watchdog** (`PAPERFETCH_TIMEOUT_S`, default 240 s) — bounds every run and exits **5**
  rather than hanging. It **tree-kills its own chromium**, so an aborted run never orphans a
  browser. (Wrapping the script in a bare `timeout` does *not* do this — it kills the parent
  and leaks the child. Don't.)
- **Documented exit codes**: `0` ok · `1` usage · `2` no route / auth failed · `4` profile
  busy · `5` watchdog abort. **`4` and `5` mean "retry serially", not "no full text".**
- **Rate-limit guardrails**: 15 s courtesy delay by default; setting `min_interval_s: 0`
  prints a warning explaining that publishers block the *entire institution's* IP range.

### Notes for agent / batch callers
- This tool is **serial by design**. Fanning `fetch` out across parallel workers deadlocks
  them on the shared browser profile; each then retries, burning time (and tokens, if they
  are LLM agents). Fetch in a serial pre-pass, then hand the PDF paths to your workers.
- `login` runs **headful** on purpose: the proxy's JS-redirect interstitial never completes
  in a headless browser. `check` stays headless.
- Unpaywall reporting `is_oa: true` does **not** guarantee a PDF exists — hybrid and
  ahead-of-print articles routinely report OA while offering no `url_for_pdf`. Fall through
  to the institutional route instead of concluding the paper is unavailable.

[Unreleased]: https://github.com/drpwchen/paper-fetch/compare/v1.2.0...HEAD
[1.2.0]: https://github.com/drpwchen/paper-fetch/compare/v1.1.0...v1.2.0
[1.1.0]: https://github.com/drpwchen/paper-fetch/compare/v1.0.1...v1.1.0
[1.0.1]: https://github.com/drpwchen/paper-fetch/compare/v1.0.0...v1.0.1
[1.0.0]: https://github.com/drpwchen/paper-fetch/compare/v0.5.2...v1.0.0
[0.5.2]: https://github.com/drpwchen/paper-fetch/compare/v0.5.1...v0.5.2
[0.5.1]: https://github.com/drpwchen/paper-fetch/compare/v0.5.0...v0.5.1
[0.5.0]: https://github.com/drpwchen/paper-fetch/compare/v0.4.1...v0.5.0
[0.4.1]: https://github.com/drpwchen/paper-fetch/compare/v0.4.0...v0.4.1
[0.4.0]: https://github.com/drpwchen/paper-fetch/compare/v0.3.1...v0.4.0
[0.3.1]: https://github.com/drpwchen/paper-fetch/compare/v0.3.0...v0.3.1
[0.3.0]: https://github.com/drpwchen/paper-fetch/compare/v0.2.0...v0.3.0
[0.2.0]: https://github.com/drpwchen/paper-fetch/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/drpwchen/paper-fetch/releases/tag/v0.1.0
