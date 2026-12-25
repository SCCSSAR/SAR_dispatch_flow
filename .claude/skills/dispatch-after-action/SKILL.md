---
name: dispatch-after-action
description: Guided after-action review of ONE Dispatch Turbo callout or live dispatch test. Reads Cloud Run logs first (latency, memory, staging provider, geocode sanity, warnings), then interviews the dispatcher in three rounds across intake/OCR, staging, Slack, D4H, CalTopo, process, corrections, and feature asks — then writes a findings report to gitignored research/ and drafts (never auto-files) GitHub issues, plus a short paste-ready summary for the D4H incident's admins-only Private Data field, and a D4H event log continuation from Slack. On a real callout that ended in a find, it also reads the incident map for the find location and produces the values for D4H's Lost Behavior (LPB) tab. Trigger on "after action", "AAR", "post-callout review", "debrief the dispatch", "lessons learned", "we had a callout", "we had a real dispatch", "post-mortem the dispatch", "update the D4H timeline", "D4H event log". Scope is the Dispatch Turbo SOFTWARE only — not incident management, search tactics, or field operations.
---

# Dispatch Turbo — After-Action Review

**Objective:** capture everything learnable from a single dispatch — one real callout, or one live end-to-end test — while it's still fresh, and convert it into tracked work (GitHub issues), durable context (MEMORY.md), and hardened rules (CLAUDE.md Locked Decisions) instead of losing it.

**Repo:** the Dispatch Turbo code checkout — work from there. (Maintainer note: since the
2026-09 migration that is the `SCCSSAR/SAR_dispatch_flow` clone, **not** the older personal
checkout, which is now the ops/tracker repo `SCCSSAR/SAR_dispatch_flow-ops`.)

> **This skill references maintainer-only files that are not published in this repository.**
> `docs/release-notes.md`, `docs/ops-runbook.md`, `docs/dispatcher-guide.md` and the
> `scripts/` helpers are withheld from the public tree and live in the ops repo. Steps that
> name them are runnable by the maintainer only; every other step works from this repo
> alone. Nothing here is a broken link — the files exist, just not here.

## Scope fence — read this before asking anything

This review covers **the Dispatch Turbo software and its integrations only**: the intake form, OCR, the staging pipeline, Everbridge, Slack, D4H, CalTopo, geocoding, and the dispatch console UI.

It does **not** cover incident management, search strategy, team assignments, field tactics, subject outcome, or agency coordination. If the dispatcher raises one of those, acknowledge it, note it in a single "Out of scope — passed along" line in the report, and steer back. A SAR unit has its own operational debrief process; this is not it, and blurring the two makes the report useless to both audiences.

**One exception: find data (Step 2.5).** Where and when the subject was found is recorded as *data*, because it is what the team's Lost Person Behavior (LPB) statistics are built from. That means distance, bearing, find feature and times, entered in D4H's Lost Behavior tab (which feeds ISRID and the Cal OES equivalent) and logged locally so our own finds can sit beside ISRID's. It does not open a review of search tactics, assignment choices, or why the find took as long as it did. Those stay out.

**Second exception: on-scene debrief notes (Round 3).** Whatever the team raised at the field debrief is recorded close to verbatim in its own report section, Turbo or not, so it isn't lost (Bill, 2026-11-08). Record it, and don't analyze it, rank it or draft issues for it; an operational lesson belongs to the team's own process. A point about Turbo also goes through Steps 3 and 4 like any other finding.

**One dispatch per run.** If several callouts happened since the last review, run the skill once per dispatch — the log windows, the metrics, and the findings are all per-incident. Ask which one first.

## Hard rules

1. **Read-only against both environments.** Never run `build-dev.sh` / `build-sccssar-dev.sh`, never deploy, never `terraform apply`. This is an observation task. Fixes that come out of it go through the normal branch → commit → PR → Bill-merges → build workflow in a *separate* session or a later step, never inline here.
2. **PII stays in `research/`.** Real callouts carry subject name, DOB, physical description, home address, and reporting-party contact info — and the Event Name itself embeds street plus agency. **Responder and team-member names count too** (a named responder who was missed, declined, or needed a manual add is still a person). The full report is written to gitignored `research/after-action/` (see Step 5). Anything that flows *outward* — GitHub issues, MEMORY.md, CLAUDE.md, `docs/release-notes.md`, PR bodies — must be PII-free: describe the *shape* of the input ("a v2 JPEG whose residence line omitted the city and whose street name was written as one word"), never the content. This is the "No PII in logs" guarantee (CLAUDE.md Critical Privacy & Security #3) extended to after-action artifacts; the repo is bound for public release (issue #332) and git history is permanent. The one exception is the D4H summary (Step 5), which goes into an admins-only D4H field and may name internals; it still carries no subject detail and no responder names.
3. **Do not file GitHub issues without explicit confirmation.** Draft the bodies, show them, wait for a yes. Filing creates visible tickets others act on. See `feedback_no_premature_issue_filing` — this rule has been violated before. When a review produces many issues, show them in ONE batch for a single go/no-go rather than one round-trip per issue.
4. **Don't classify a dispatch as "real" or "test" on your own.** Ask. Event names get reused across testing sessions and a mutual-aid callout can look like a typo (the 2026-07-18 out-of-county mutual-aid dispatch was a real callout that looked like noise).
5. **Distinguish "new" from "known."** Before writing up any finding as novel, grep MEMORY.md, CLAUDE.md, `docs/release-notes.md`, and `gh issue list --state all --search "<term>"`. A rediscovered known issue is still worth a line in the report ("recurred, N-th occurrence") but it is not a new issue, and filing it as one creates duplicates.
6. **Ask for the intake form.** The photographed or PDF form is the single most valuable artifact in the review — it explains OCR findings that logs alone make unintelligible. Ask the dispatcher to hand it over and save it into the report directory alongside `report.md`. On the 2026-07-24 review the form is what turned "staging landed in the wrong city" into a precise root cause.

## Step 0 — Identify the incident, and check auth FIRST

### 0a. Auth preflight — both environments, before asking anything

Do this before any interview question. If the logs are unavailable, the whole shape of the review changes and you need to know now, not after the dispatcher has answered six questions.

**Every project ID, gcloud configuration name and operator account comes from
`deploy.env` in the repo root** — the gitignored file described by `deploy.env.template`.
Never hardcode them here or in a command you run; read them, so this skill works for
whoever is running it. If `deploy.env` is missing, say so and stop: without it you cannot
know which projects to query.

```bash
# Read both environments' settings out of deploy.env.
for env in dev sccssar-dev; do
  eval "$(ENV_NAME=$env bash -c '. ./deploy.env; \
    printf "CFG=%q; ACCT=%q; PROJ=%q\n" "$GCLOUD_CONFIG" "$OPERATOR_ACCOUNT" "$PROJECT"')"
  printf '%s: config=%s account=%s project=%s\n' "$env" "$CFG" "$ACCT" "$PROJ"
done
```

```bash
GCLOUD="${GCLOUD:-$(command -v gcloud)}"
ORIG=$($GCLOUD config configurations list --filter='is_active=true' --format='value(name)')
for env in dev sccssar-dev; do
  CFG=$(ENV_NAME=$env bash -c '. ./deploy.env; printf "%s" "$GCLOUD_CONFIG"')
  $GCLOUD config configurations activate "$CFG" >/dev/null 2>&1
  if $GCLOUD auth print-access-token >/dev/null 2>&1; then echo "$CFG: OK"; else echo "$CFG: EXPIRED"; fi
done
$GCLOUD config configurations activate "$ORIG" >/dev/null 2>&1
```

**`gcloud auth login` is an interactive browser flow — you cannot run it. The dispatcher must.** When a config reports EXPIRED, print the exact pair below and ask them to run it, then re-check. Reviewing a dispatch on one environment only needs that environment's auth; say so rather than blocking on both.

Build the pair from `deploy.env` rather than reciting it — substitute that
environment's `GCLOUD_CONFIG` and `OPERATOR_ACCOUNT`:

```
gcloud config configurations activate <GCLOUD_CONFIG> && gcloud auth login <OPERATOR_ACCOUNT>
```

**Activate the profile FIRST, authenticate SECOND** — `gcloud auth login` writes `core/account` into whichever config is active, so authenticating to "fix" a 403 corrupts the profile you were in (bitten 2026-07-17 and 2026-07-19). After the dispatcher re-auths, verify the config's account did not drift before trusting it. If an environment returns `PERMISSION_DENIED`, its `core/account` has probably drifted to another environment's account: `$GCLOUD config set account <OPERATOR_ACCOUNT> --configuration <GCLOUD_CONFIG>` and retry, taking both values from `deploy.env`. Full recipes: `docs/ops-runbook.md`. Always restore the original active config when the review ends.

If auth genuinely cannot be obtained, say the log half is degraded and proceed to the interview — but **never guess at what the logs would have said.**

### 0b. Enumerate recent dispatches so the dispatcher can pick

Don't ask "which dispatch?" cold — show them the list. Unbounded by incident window, ~14 days, per env:

```bash
$GCLOUD logging read \
  'resource.type=cloud_run_revision AND resource.labels.service_name=dispatch-console AND "create-map request" AND timestamp>="<14d-ago-UTC>"' \
  --project <PROJECT> --configuration=<GCLOUD_CONFIG> --limit=100 \
  --format="value(timestamp,jsonPayload.message,resource.labels.revision_name)"
```

**Pass `--configuration=` on every gcloud query in this review (logs, revisions, secrets), with values from `deploy.env`.** The config-switching commands in the preflight above are the only exception. `--project` alone runs as whichever config is *active*, so the other environment's query comes back `PERMISSION_DENIED`, which looks like an auth failure but isn't one (2026-09-17). Also write the flags out in full: under zsh, a `C="--project … --configuration …"` variable is **not** word-split, so gcloud gets one unrecognized argument.

Timestamps are UTC — convert to Pacific before showing them, or a 2026-07-19T05:44Z hit will look like the wrong day (it's the evening of 07-18 PT). **The event name in this line is truncated to 40 characters** (`event[:40]` in the handler), so `'2026-07-18 XXSO Joseph D. Grant County P'` is log truncation, not an event-name bug — don't report it as one.

### 0c. Confirm identity

- **Which dispatch** — date, approximate local time, event name.
- **Which environment** — `sccssar-dev` (EB `full` / Slack `full` — **production, real dispatchers, real pages**) or personal-dev (EB `safe` / Slack `shadow`). Confirm against the `Feature flags loaded` line in Pull E, never assume.
- **Real callout or test** (Hard rule 4).
- **Who dispatched** — firsthand or secondhand. Secondhand answers get marked as such; they shouldn't drive a Locked Decision.

Then pin the build, because every finding's interpretation depends on which code ran:

```bash
git log --oneline -3
cat VERSION
```

Compare against Pull A's serving revision and the `App version: <x.y.z> (phase=…, sha=…)` startup line. Per Session Rule #8, never assume the deployed build matches HEAD.

## Step 1 — Pull the logs BEFORE the interview

Logs first is deliberate: it lets you ask *"I see the LKP geocoded to a point 8 miles outside the city — did the staging list look wrong to you?"* instead of *"anything unusual?"*, and it catches what the dispatcher never saw. Present log findings during the interview as priming, not afterward as a separate report.

### Window

`create-map request` fires **mid-dispatch** — after OCR and after the dispatcher's textarea review, which can take many minutes. So do **not** anchor −15 min on it. Use **create-map − 45 min → create-map + 90 min**, then confirm empirically that `OCR request received` falls inside the lower bound and widen if it doesn't. (On 2026-07-24 the upload was 9 minutes before create-map; a longer review would have fallen outside a 15-minute window.) The +90 covers the polling chain, late YES arrivals, and any post-dispatch correction.

Explicit UTC bounds only — never `--freshness`, which is anchored to run time and can't express an incident boundary:

```python
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
PT = ZoneInfo("America/Los_Angeles"); UTC = ZoneInfo("UTC")
createmap_pt = datetime(2026, 7, 24, 11, 56, tzinfo=PT)   # from Pull A / Step 0b
lo = (createmap_pt - timedelta(minutes=45)).astimezone(UTC).isoformat()
hi = (createmap_pt + timedelta(minutes=90)).astimezone(UTC).isoformat()
print(lo, hi)
```

### Pull A — pin the incident and its serving revision

```bash
$GCLOUD logging read \
  'resource.type=cloud_run_revision AND resource.labels.service_name=dispatch-console AND "create-map request" AND timestamp>="<lo>" AND timestamp<="<hi>"' \
  --project <PROJECT> --configuration=<GCLOUD_CONFIG> --limit=50 \
  --format="value(timestamp,jsonPayload.message,resource.labels.revision_name)"
```

`create-map request | sub=… event='<Event Name>'` is the one line every successful dispatch emits regardless of revision or staging source. **There is no happy-path "dispatch complete" log line** — `/send-notification` emits warnings only and nothing on success. So Pull A anchors the whole timeline, and dispatch-time facts (EB event id, Slack channel, tally ts) come from the Firestore incident doc, not from logs. See "Could not measure." **That doc is deleted about 24 hours after polling ends**: it carries `expire_at = last_poll_at + 24 h`, so it 404'd on 2026-09-17 for a 09-15 callout. **Read it in the first review session, within a day of Everbridge closing, and save the JSON into the report directory** (Firestore REST `GET …/documents/incidents/<event_id>` with a gcloud access token). The `Send: event_id=… notif=… channel=…` INFO line gives the ids, and the `#active-incidents` tally message (✅ confirmed / ❌ declined / ⏳ no response, plus per-group names) is the durable reconciliation source.

### Pull B — the dispatch itself, in full

The single highest-value pull: every application log line for the ~10 minutes around the dispatch, in order. This is where the geocode queries, staging anchors, Pass B entries, event-name reconstruction, and CalTopo calls all live.

```bash
$GCLOUD logging read \
  'resource.type=cloud_run_revision AND resource.labels.service_name=dispatch-console AND timestamp>="<ocr_start>" AND timestamp<="<createmap+90s>" AND jsonPayload.message!=""' \
  --project <PROJECT> --configuration=<GCLOUD_CONFIG> --limit=300 --format="value(timestamp,severity,jsonPayload.message)"
```

Read the full geocode URLs. `httpx` logs every outbound request at INFO, so the Nominatim / Google Maps / Geoapify / CalTopo / EB / D4H / Slack calls are all here with their **query strings and coordinates** — which is how you check geocode sanity (below) and spot label bleed-through such as a staging entry geocoded as `q=CalTopo Map ID:, CA`. **Since the #23 redactor, the values of `q`, `address`, `filter`, `bias` and the Census `x`/`y` read `REDACTED`**: the host, path and status survive, the query text and coordinates do not. So these lines still prove *which* provider answered, but no longer *what* it was asked or where it answered.

### Pull C — OCR latency and memory

**`scripts/oom-check` is not in this repository.** It was dropped when the code moved to the public repo, so a `~/bin/oom-check` symlink from an older setup points at nothing. Use this query for every review, same-day included. It surfaces OOMs (`Memory limit` in `textPayload`), cold-start `startup rss_baseline_mib=…`, and `OCR request complete | … total_ms=… rss_post_mib=… delta_mib=… gc_recovered_mib=… gc_collected=…`:

```bash
$GCLOUD logging read \
  'resource.type=cloud_run_revision AND resource.labels.service_name=dispatch-console AND ("OCR request received" OR "OCR request complete" OR "startup rss_baseline_mib" OR "Memory limit") AND timestamp>="<lo>" AND timestamp<="<hi>"' \
  --project <PROJECT> --configuration=<GCLOUD_CONFIG> --limit=50 --format="value(timestamp,jsonPayload.message,textPayload)"
```

Read: `total_ms` (dispatcher-perceived wait), `content_length` (upload size), `delta_mib`, `gc_recovered_mib`, any OOM at all (one reopens #519), and whether a cold start immediately preceded the upload (it inflates `total_ms`).

### Pull D — staging provider telemetry

```bash
$GCLOUD logging read \
  'resource.type=cloud_run_revision AND resource.labels.service_name=dispatch-console AND ("Staging source compare" OR "Staging sequential" OR "Staging fallback" OR "Geoapify staging candidates" OR "Overpass staging candidates" OR "apply-staging-override") AND timestamp>="<lo>" AND timestamp<="<hi>"' \
  --project <PROJECT> --configuration=<GCLOUD_CONFIG> --limit=200 --format="value(timestamp,jsonPayload.message)"
```

Parse with regex, not field position: `geoapify_ms=(\d+)`, `overpass_ms=(\d+)`, `geoapify_count=(\d+)`, `geoapify_ok=(True|False)`, `radius_m=(\d+)`, and from the override line `outcome=(\w+)`, `nearby_count=(\d+)`, `mode=(\w+)`.

- **sccssar-dev** (`STAGING_SHADOW=off`, sequential — production): `Staging sequential | source=geoapify …` on success. A `Staging fallback | primary=geoapify backup=overpass …` line means **Geoapify failed in production** — the highest-value thing this pull can find. Target zero.
- **personal-dev** (`STAGING_SHADOW=on`, parallel shadow): `Staging source compare | …` carries both providers.
- **A revision whose `Feature flags loaded` lacks `STAGING_SOURCE=`** is pre-Geoapify code and logs only `Overpass staging candidates | …`. Zero Geoapify hits then means *old revision*, not failure — this blind spot hid the mutual-aid dispatch on 2026-07-19.
- `radius_m=1200` is normally the OCR-time lookup. The staging map also calls `/apply-staging-override`: `radius_m=300` is a typed search or a tapped spot, and **Search this area** sends 300 to 1200. Tell them apart by the `apply-staging-override |` line that follows, not by the radius. Several of these lines now mean the dispatcher looked around the map, which is what it is for. Ask why only when many searches end in no `Staging override applied` entry, or when the choice was made late.

Sanity baseline (2026-07-18 soak): Geoapify typically sub-second, ~500 ms; one real Overpass outage took 20.5 s while Geoapify covered it in ~507 ms.

### Pull E — every warning and error

```bash
$GCLOUD logging read \
  'resource.type=cloud_run_revision AND resource.labels.service_name=dispatch-console AND severity>=WARNING AND timestamp>="<lo>" AND timestamp<="<hi>"' \
  --project <PROJECT> --configuration=<GCLOUD_CONFIG> --limit=200 \
  --format="value(timestamp,severity,jsonPayload.message,textPayload,httpRequest.status,httpRequest.requestUrl)"
```

**`httpRequest.status` and `httpRequest.requestUrl` are mandatory in the format string.** Cloud Run emits *request* logs that have **no `jsonPayload` and no `textPayload`** — with the older format string they render as completely blank rows and you silently lose them. On 2026-07-24 two blank rows were 4xx responses that, paired with two `auth` warnings, revealed a mid-incident ID-token expiry. When a row still looks empty, re-pull that second as `--format=json` and inspect `httpRequest`.

| Log text | What it means |
|---|---|
| `Token verification failed` + nearby 4xx request logs | dispatcher's Google ID token expired mid-incident (~1 h) — issue #455 |
| `no_eb_email … replied YES but has no email` | responder NOT auto-invited to Slack; also absent from D4H (both key on email) |
| `All Overpass mirrors exhausted` | staging had no OSM source; issues #453 / #484 |
| `Geoapify /v2/places returned HTTP …` / `Geoapify API failed` | primary staging provider degraded |
| `Staging dispatcher failed` | staging blew up wholesale — dispatcher saw no recommendations |
| `LKP not recorded — falling back to Residence address` | blank-LKP path exercised |
| `Staging Pass B geocode failed (Nominatim + Google Maps)` | staging text unresolvable |
| `CalTopo map creation failed` / `CalTopo rate limited` | CalTopo leg failed |
| `D4H create failed` / `raised unexpected` / `post-create partial failure` | D4H leg failed or half-succeeded |
| `Poll-incident: doc not found … chain ends` | polling chain terminated early — arrivals may have stopped being tracked |
| `Memory limit` (textPayload) | OOM — reopens #519 immediately |
| `rate_limit … transaction expired on attempt N/3` (1.11.80+) or `… on first attempt — retrying once` (older) | the rate limiter's Firestore transaction expired and was retried (#92). Recovered if the same request still returned 2xx. Standing check 20 |
| `Unhandled exception: InvalidArgument` next to the line above, plus a 500 | every retry ran out and the request failed. The dispatcher saw an error, for example "Individual contacts — unavailable (server returned 500)". Standing check 20 |
| `Unhandled exception: <any other class>` | an uncaught exception returned 500. Always new until proven known |

Triage each hit as **expected-and-benign**, **known** (cite the issue, count the recurrence), or **new**. Use the bracket-pair technique for anything ambiguous (`feedback-cloud-run-log-bracket-pair-technique`).

### Pull F — flags and revision context

```bash
$GCLOUD logging read \
  'resource.type=cloud_run_revision AND resource.labels.service_name=dispatch-console AND ("Feature flags loaded" OR "App version:") AND timestamp>="<day-start>"' \
  --project <PROJECT> --configuration=<GCLOUD_CONFIG> --limit=20 --format="value(timestamp,resource.labels.revision_name,jsonPayload.message)"
$GCLOUD run revisions list --service dispatch-console --project <PROJECT> --configuration=<GCLOUD_CONFIG> --region us-central1 \
  --format="table(metadata.name,metadata.creationTimestamp)" --limit=6
```

`Feature flags loaded: EVERBRIDGE_MODE=… SLACK_MODE=… STAGING_SOURCE=… STAGING_SHADOW=…` plus `App version: <x.y.z> (phase=…, sha=…)` are ground truth for what ran. These only appear on a cold start, so widen the window to the whole day if the incident didn't trigger one.

### Log-noise warning

An hour of EB polling produces ~240 `poll_task[post_discovery] ENQUEUED` lines plus ~240 httpx `GET https://api.everbridge.net/rest/notifications/…` lines, which will swamp any broad pull. When searching the post-dispatch window for responder events, exclude them:

```bash
... --format="value(timestamp,severity,jsonPayload.message)" | grep -vE "everbridge\.net|poll_task\[post_discovery\]"
```

## Step 1.5 — Standing regression checks

Run these every time, whether or not the dispatcher mentions anything. Each exists because it has failed before, silently, in a way the dispatcher couldn't see.

1. **Geocode sanity — does the LKP coordinate actually land in the requested city?** Logs can no longer answer this (Pull B, #23 redaction), so read the positions off the **CalTopo map** instead (the Step 2.5b snippet works on any map, found or not). Check that the LKP and Residence markers sit where their titles say, and that every staging marker is in the same city as the LKP; the distance column makes a stranded marker obvious. On 2026-09-25 this was the only route available. **This is the check that would have caught the worst finding this project has recorded.** On 2026-07-24 an LKP whose two-word street name had been written as one word returned a coordinate in a **different city ~8 miles away**: the one-word form does not exist in the requested city, and Nominatim matched a same-named street elsewhere while ignoring both the city and the ZIP that were present in the query. `_house_number_consistent()` passed because the wrong city had that house number too, and Google Maps — the spelling-correction fallback — is only consulted on Nominatim *failure*, never on a confident *wrong answer*. Cross-check the staging candidates' city names against the LKP's expected city; a list of addresses in a city nobody mentioned is the tell. **Also read the intake's Residence when the LKP is blank.** A placeholder there (`N/A`, `TBA`, `TBD`, `None`) is geocoded as an address: on a 2026-11-18 mutual-aid callout `N/A, CA` matched a business whose map listing is named "N/A", 193 mi from the search, and anchored all staging, the Slack staging pin and the D4H incident location (ops#703). Reproduce with the bare placeholder plus `, CA`; that query carries no subject data.
2. **Did the dispatcher have to correct or retract anything after dispatching?** Ask explicitly (Round 3) and look for the signature: repeated `apply-staging-override` lines, a re-edited event name, or an EB/Slack correction. On 2026-07-24 a stale city string survived the dispatcher's manual edits into the Everbridge body and **responders were paged to the wrong city** — the tool logged nothing wrong at all. No log line will ever surface this class; only the question will.
3. **A responder replied YES but never landed in the Slack channel.** Two distinct causes, don't conflate them:
   - `no_eb_email` — the EB contact has no email, so there was nothing to look up. Handled by design: not invited, ⚠️ posted to the channel, dispatcher adds manually. **Live-validated on a real callout 2026-07-24 and praised by the dispatcher.** The fix is an ops one (add the responder's `@sccssar.org` email to their EB contact), not code.
   - A `users.lookupByEmail` raise or `invite_user` failure at poll time is **permanent, not self-healing** — `_apply_responder_diff` persists the arrival *before* the Slack action, so the next 15-second cycle treats them as known and never retries (verified 2026-07-22 against `backend/main.py:7420-7476`; the in-code "self-heal" comment is wrong). Any occurrence is a real responder who lost channel access on a real search — report it loudly.
4. **EB YES count vs D4H ATTENDING rows.** These diverge whenever a responder's email is missing or mismatched — and `no_eb_email` drops them from **both** Slack and D4H, since both key on email (confirmed 2026-07-24: 4 YES, 3 D4H rows). Also 2 of 11 dropped on the 2026-07-06 callout. Count `D4H per-YES sync done` lines and compare.
5. **The tri-count tally matched Everbridge.** `✅N confirmed ❌M declined ⏳K no response` (#592/#596) should reconcile exactly. EB's `confirmed` means *responded at all* (Yes **or** No), which is why the counts parse `allDetails[]` rather than `confirmedCount`. Note a responder can reply NO and later YES — `allDetails[]` carries every response, so the later YES surfaces as a new arrival on the next poll. That's correct behavior and worth explaining if the dispatcher is surprised by it.
6. **Which staging location was actually used — and by whom.** Two separate questions: what the *dispatcher* selected, and where the *field* ultimately staged. On 2026-07-24 the dispatcher used none of the recommendations (hand-searched Google Maps), and first-on-scene then relocated staging again because the chosen site was too small. A pattern of "not #1" is the strongest signal available on the ranking heuristic, and nothing else measures it.
7. **Secrets in logs.** `httpx` logs full request URLs at INFO, so any API key passed as a query parameter is written to Cloud Run logs in plaintext. Confirmed 2026-07-24 for the Google Maps key. Grep the window for `key=`, `token=`, `signature=`, `apiKey=` and report anything found.
8. **Auth/token expiry during the incident.** `Token verification failed` plus 4xx request logs roughly an hour after the dispatcher opened the page means the Google ID token expired while the browser was still polling (issue #455). Only visible if Pull E includes `httpRequest.status`.
9. **CalTopo marker sanity.** Exactly one `cp`; LKP `placemark2`; residence `hut` present even on geocode failure; no marker on Null Island; officer entry blue `point` unless sole entry (wilderness case). **Also check for markers far outside the search area** — a bad LKP geocode leaves the LKP/residence markers stranded even after a staging override re-anchors staging, and on 2026-07-24 another dispatcher deleted one by hand as a distractor.
10. **Deployed version vs HEAD.** Pull A's revision and the `App version:` line against `VERSION` and `git log`. State any gap explicitly.
11. **Form-version prefix in the event log.** Entry 2 must read `v1 Intake form processed…` or `v2 …`. A v2 form misread as v1 produces wrong checkbox answers with no other diagnostic trail.
12. **Event Name year vs the form's other dates.** Compare the year in the Event Name against the Last Seen date, any MUPS date, and the Event Number prefix (`26-…`). On 2026-09-15 the Date of Request read `2020` while the same form said `26` in three other places, and nobody noticed during the incident (ops#724, 3rd occurrence).
13. **Officer staging that was KEPT far from the LKP.** `Staging Pass B … officer address far from LKP — kept` means the #773 guard trusted the officer's text. Read what the officer actually wrote on the form. A single word that points at another field (`Residence`) gets geocoded as a *place name*: on 2026-09-15 it became a hotel 11.7 mi away (ops#866). Reproduce the geocode with just the word + city; that query carries no subject data.
14. **Is the bot's staging pin still in the incident channel?** Since #673 the order is welcome → staging → CalTopo. If staging is missing, check Pull E for `Staging message skipped`. No such WARNING means it *was* posted and later deleted, usually by an admin correcting staging (the designed recovery path; first live use 2026-09-15). Note any hand-posted replacement link: it bypasses the "staging text IS the maps query" rule.
15. **Memory growth during polling.** An OOM that follows ~50–60 min of `/poll-incident` is ops#851. Record the post-OCR `rss_post_gc_mib`, the minutes from EB send to OOM, and the number of polls in between, so the per-poll growth can be computed. **Also check for a `/create-doc` on the SAME instance** (`labels.instanceId` on the request logs): every September OOM followed a successful one by 16–57 min, and a callout whose create-doc 401'd polled a full hour on one instance without an OOM (2026-09-18). A trace with a create-doc in it is not a pure poll-path measurement. The 2026-10-02 and 2026-10-05 OOMs had **no** create-doc anywhere in the window, so record which kind each new one is.
16. **Unreadable-word markers in the summary.** Search the summary (the D4H description holds it verbatim) for `[Low Confidence]` and `[??]`, the placeholders Gemini writes for illegible handwriting. Nothing in the pipeline detects them, so one in an address field is geocoded literally: on 2026-10-05 a residence became `<number> [Low Confidence] Drive`, Google answered with the bare city, and the Residence marker went on the city centroid (ops#872). Compare the field with the form.
17. **Do all staging surfaces name the same place?** Compare the `Staging Area for Resources:` line, recommendation `1.`, and the CalTopo `cp` marker. Slack's staging link is built from `1.`, CalTopo from OCR-time map data, and D4H gets the line, so a hand edit of the line alone splits them with no warning. On 2026-10-05 the line said one place while Slack and CalTopo said another, and the field received three staging answers in five minutes (ops#873). A line whose text matches neither Turbo's own strings (for example, a Google-Maps-formatted address with a ZIP) was typed or pasted by hand.
18. **Repeated uploads of the same form.** Several `OCR request received` lines with the same `content_length` mean the dispatcher fed the same form in again, usually chasing a better read. Ask what looked wrong. Re-uploading cannot fix an illegible field: the same smudge reads the same way every time (three identical rejections on 2026-10-05).
19. **Vendor 403s are not a credential problem until proven.** For any CalTopo or D4H `403`, split the failures by `labels.instanceId` and note whether a bare HTML body came back instead of a vendor JSON error. A whole instance refused while others succeed, with a bare page, is a block at the vendor's load balancer: on 2026-10-02/03 and 2026-10-04 it was the AWS WAF "Amazon IP Reputation List" catching Google Cloud's shared egress (ops#875, ops#876). Don't rotate credentials on that evidence; a deliberately wrong credential returns 401, not 403.
20. **Firestore rate-limit transaction expiry.** Every rate-limited request (`/ocr`, `/create-map`, `/create-doc`, `/apply-staging-override`, `/everbridge-groups`, `/everbridge-contacts`, `/send-notification`, `/close-incident-polling`, `/send-followup-notification`, `/confirm-draft-sent`) commits a Firestore transaction first. Count the `transaction expired` lines in the window. For each one, find the request it belongs to on the same `labels.instanceId` and record whether it **recovered** (the request returned 2xx) or **ran out** (`Unhandled exception: InvalidArgument` and a 500). Record the endpoint and what the dispatcher saw. A run-out on `/send-notification` fails **before** anything is paged (the rate check runs ahead of the Step 1.5 skeleton), so a second click is safe; say so if the dispatcher hesitated. Root cause is unknown. It fires under a second after the transaction begins, on warm instances, so it is not #522's 60 s cold-start case. Baseline (2026-11-05): personal-dev 2 expiries in about 33 rate-limited requests on revision 00320, the first one recovered and the second ran out; sccssar-dev 0 in 18 over 30 days. **Record the count every time, zero included, and compare it with the baseline:** a rise after sccssar-dev gets Direct VPC egress (ops#875 Task 7) points at the network path. Any run-out is a real dispatcher-visible failure: report it loudly.
21. **Subject identifiers against the paper form.** Read the subject's **name**, the subject's **phone** (Q2), and the agency **Event #** off the form, character by character, and compare them with what Turbo sent: the Slack welcome, the D4H description and the CalTopo Residence marker. These are the values people act on outside Turbo. Responders use the name to confirm identity on scene. The phone feeds an exigent cell-phone ping. The Event # is the only cross-reference D4H search can match. On 2026-11-07 a photographed form produced a misread first name that responders had to confirm on scene, and a **one-digit misread of the subject's phone**. The Ops chief avoided pinging the wrong number only because he read it off the paper. The dispatcher missed both in the textarea. An Event # also came out with an inserted space. **A match in D4H or Slack proves the FINAL text, not Turbo's read.** Both carry the dispatcher's edited textarea, so ask what Turbo first showed for any field that matches. On that callout, a checkbox reported as "12 of 12 correct" from the D4H description had in fact been inverted by OCR and fixed by hand. The CalTopo Residence marker is the exception: it is built from OCR-time data, so it shows Turbo's original read of the name.

## Step 2 — The interview, three rounds

Lead each round with what the logs already showed, then ask. Keep it conversational; follow up when an answer is interesting rather than marching through the list. Record answers verbatim-ish — the dispatcher's own words about what felt wrong are the highest-value content in the whole document, and paraphrasing sands off the detail that later turns out to matter.

**Round 1 — Intake and processing**
- Ask for the form (Hard rule 6) if you don't have it yet.
- Anything about **the form itself** we haven't seen before? Handwriting, layout, a field used in a new way, an unusual agency, mutual aid, scan quality, blank or contradictory fields, an annotation-filled PDF? **Missing or partial data from the requesting agency** — a residence line with no city, a street name written as one word, an abbreviation — is a first-class finding, not a footnote; it's usually the root of a geocoding failure.
- Anything new in **how Dispatch Turbo processed it** — OCR misreads, checkbox inversions, wrong age or DOB, wrong event name, wrong agency, Koester bracket, LPB answers?
- **Which fields did you edit** in the textarea, and were you correcting the tool or adding context it couldn't have known? (Closest thing to a real OCR-accuracy measurement.)
- **Did you check the checkbox answers against the form?** If not, say so in the report — it's unrecoverable after the fact and shouldn't be recorded as "no problems found."
- How long did it feel from upload to dispatch, versus usual?

**Round 2 — Integrations**
- **Staging** — were the recommendations good? Was #1 one you'd have picked? Anything absurd, too far, closed, inaccessible? Enough options? **Was the site big enough** for the resources that showed up? Did the wilderness/no-POI case come up? If the logs show overrides, why did you override?
- **Slack** — anything novel or unexpected? Channel creation, who got pre-added, who was missing, invites, the pinned welcome, the CalTopo follow-up unfurl, DMs, the `#active-incidents` tally, at-risk text rendering, responder confusion?
- **D4H** — incident created cleanly? Attendance populated as responders replied? Roles right? Cleanup needed afterward? Blank-name or duplicate rows?
- **CalTopo** — map created, markers right, base layer right, title clean, comments present, link worked from a phone? **Did anyone else edit or delete anything on the map?**

**Round 3 — Process, corrections, and asks**
- **Did you have to correct, retract, or re-send anything after dispatching?** (Standing check 2. Ask this every time — it is the highest-consequence question in the review and no log line will surface it.)
- Anything else unusual — timing, network, browser, phone vs laptop, a repeated step, a hang, a refresh that lost work?
- **Did you have to do anything manually that the tool was supposed to do?** (Manual-intervention count is the sharpest single quality metric.)
- **Was there anything you chose not to use because you didn't trust it?** Did you fall back to a pre-Turbo manual workflow at any point? (Trust is the actual adoption blocker. A dispatcher opening Google Maps by hand mid-dispatch is a red alert regardless of what the logs say.)
- Did anyone call or text you with a question the tool should have already answered?
- **What came up in the on-scene debrief?** Ask for any notes, Turbo-related or not, and record them under the second scope-fence exception. On 2026-11-07 the debrief raised that one person cannot safely fit the bike rack and load e-bikes alone; it took the UAS team at the SO to help, which delayed UAS.
- **What worked? Did anyone praise anything, or say something was better than before?** Ask this explicitly — every other question in this skill is failure-shaped, so positives go unrecorded unless invited, and that quietly distorts prioritization. On 2026-07-24 responders volunteered that the instant Slack invite plus real information on replying YES was great, and that it bought tolerance for a staging change mid-dispatch. Losing that would have made a correctness fix look strictly more important than the feedback loop it depends on.
- **Any new features requested or mentioned** — by you, another dispatcher, search management, a responder, or an outside agency? Capture who asked and the underlying need, not just the proposed solution.

## Step 2.5 — Find data for the LPB tab (real callouts that ended in a find)

Skip for tests, and for searches that ended without a find (record the outcome in one line and move on). Otherwise this step has two outputs:

1. **An entry sheet for D4H's Lost Behavior tab.** D4H is the system of record, and its LPB tab is what feeds ISRID and the Cal OES equivalent. The tab is **not reachable through the D4H API** — re-checked 2026-09-11 against D4H's published spec (v7.5.2) and by searching a filled-in tab's values in live responses (`experiments/d4h/notes/lpb-api-recheck-2026-09-11.md`). **One exception:** the tab's IPP IS the incident location Turbo writes at dispatch. Everything else is entered by hand, and the sheet turns that into a copy job. Re-check when D4H's spec version moves past 7.5.2; D4H ships APIs unannounced.
2. **One row in the local finds log**, `research/lpb-local/finds.csv`, so our first-hand finds can be shown beside ISRID's statistics, which are thin for several categories (e.g. 8 records for Hiker in urban areas).

### 2.5a Which map

Start from the CalTopo map id in the report header, then **ask whether the field worked on that map or on a copy or a new one.** Plans sometimes copy the Turbo map. Read the map the field actually used.

**On mutual aid the requesting agency owns the map**, and its markers follow its own conventions, not Turbo's. Do not identify the find or the IPP from a title or a symbol there: a marker labelled "subject" can be a sighting, a photo location or the subject's school (2026-11-18). Ask the human whether the find location is known and, if it is, which marker it is. Often our team never learns it; then record "find location not known" and skip distance and bearing.

### 2.5b Read it (read-only)

One signed GET. CalTopo is **one team across both environments**, so either project's `caltopo-*` secrets work; use whichever environment's gcloud auth is current. The raw response contains the find location, so it is saved into the report directory, never printed.

```bash
G=/opt/homebrew/share/google-cloud-sdk/bin/gcloud; P=<project>; C=<gcloud_config>
export CALTOPO_TEAM_ID="$($G secrets versions access latest --secret caltopo-team-id --project $P --configuration=$C)" \
       CALTOPO_CREDENTIAL_ID="$($G secrets versions access latest --secret caltopo-credential-id --project $P --configuration=$C)" \
       CALTOPO_CREDENTIAL_SECRET="$($G secrets versions access latest --secret caltopo-credential-secret --project $P --configuration=$C)"
python3 - <MAP_ID> <REPORT_DIR> <<'EOF'
import ast, base64, datetime as dt, hashlib, hmac, json, math, os, re, sys, time, urllib.error, urllib.parse, urllib.request
map_id, out_dir = sys.argv[1], sys.argv[2]
consts = {t.id: n.value.value for n in ast.parse(open("backend/caltopo.py").read()).body
          if isinstance(n, ast.Assign) for t in n.targets
          if isinstance(t, ast.Name) and isinstance(n.value, ast.Constant)}
path = f"/api/v1/map/{map_id}/since/0"
for attempt in range(3):   # CalTopo returns transient 5xx (#706); retry those only
    exp = int(time.time() * 1000) + 120_000
    sig = base64.b64encode(hmac.new(base64.b64decode(os.environ["CALTOPO_CREDENTIAL_SECRET"]),
          f"GET {path}\n{exp}\n".encode(), hashlib.sha256).digest()).decode()
    q = urllib.parse.urlencode({"id": os.environ["CALTOPO_CREDENTIAL_ID"], "expires": exp, "signature": sig})
    try:
        body = json.load(urllib.request.urlopen(consts["CALTOPO_BASE_URL"] + path + "?" + q, timeout=30))
        break
    except urllib.error.HTTPError as e:
        if e.code < 500 or attempt == 2:
            raise
        time.sleep(1.5 * (attempt + 1))
json.dump(body, open(os.path.join(out_dir, f"caltopo-{map_id}.json"), "w"), indent=2)
feats = body["result"]["state"]["features"]
markers = [f for f in feats if f["properties"].get("class") == "Marker"]
from zoneinfo import ZoneInfo
PT = ZoneInfo("America/Los_Angeles")   # same as Step 1; a fixed -7 is wrong half the year
def when(p):
    ms = p.get("-originally-created-on") or p.get("-created-on")
    return dt.datetime.fromtimestamp(ms / 1000, PT).strftime("%Y-%m-%d %H:%M") if ms else "?"
for f in markers:
    p = f["properties"]
    tag = "FIND" if re.search(r"\b(subject|mp)\s+(found|location)\b", p.get("title", ""), re.I) else \
          "LKP " if p.get("marker-symbol") == consts["SYMBOL_LKP"] else "    "
    print(tag, repr(p.get("title", ""))[:48], p.get("marker-symbol"), when(p))
finds = [f for f in markers if re.search(r"\b(subject|mp)\s+(found|location)\b", f["properties"].get("title", ""), re.I)]
lkps = [f for f in markers if f["properties"].get("marker-symbol") == consts["SYMBOL_LKP"]]
if len(finds) == 1 and len(lkps) == 1:   # anything else: ask the human (2.5c)
    (lng1, lat1), (lng2, lat2) = lkps[0]["geometry"]["coordinates"][:2], finds[0]["geometry"]["coordinates"][:2]
    p1, p2, dl = math.radians(lat1), math.radians(lat2), math.radians(lng2 - lng1)
    km = 2 * 6371.0088 * math.asin(math.sqrt(math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2))
    brg = (math.degrees(math.atan2(math.sin(dl) * math.cos(p2),
           math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl))) + 360) % 360
    print(f"LKP -> find: {km / 1.609344:.2f} mi ({km:.2f} km), bearing {brg:.0f} deg")
EOF
```

The FIND pattern matches a marker titled **"Subject Found", "MP Found", "Subject Location" or "MP Location"** (the team labels it either way, and either can mean alive or deceased). Do not ask the team to rename a marker to suit this regex; widen the regex, but only for Turbo-created maps, and never to a bare "Subject" (2.5a). On 2026-09-25 the dispatcher renamed "Subject Location" to "Subject Found" so the old pattern would match, which hid the gap. Timestamps use `-originally-created-on`, which survives a map copy; the plain `-created-on` resets to the copy time.

### 2.5c Confirm with the human

- **Exactly one FIND:** confirm it is the find. **None or several:** show the marker list and ask. Never pick one yourself: a clue, a sighting or a second subject all look like a find to a regex.
- **Measure from the IPP the incident ended up using, not the one it started with.** You get half the information you want at the start of an incident, and half of that is wrong. Turbo's LKP marker is the intake's location at dispatch, and the scene often learns a better PLS after the search starts (2026-09-10: the PLS turned out to be a restaurant learned on scene, not the intake's mall address). Ask whether Plans moved the IPP or the scene learned a better PLS. If either happened, measure from that point and record which.
- The snippet prints distance (great-circle) and initial compass bearing from Turbo's LKP marker to the find, **only when there is exactly one of each**. If Plans used a different IPP, or the map is the agency's (it has no Turbo LKP marker), recompute from the saved JSON using the markers the human named. Report miles first, then km.

### 2.5d The entry sheet (goes in the report)

One line per D4H Lost Behavior field, in D4H's order, with the value and where it came from:

| D4H field | Source |
|---|---|
| Initial Planning Point | **Starts as Turbo's dispatch location**, which is the intake's first guess (D4H takes it from the incident location; 6 m apart on #03766). **Move it to the 2.5c IPP whenever that differs.** D4H never updates it on its own: on #03768 it still held the intake address, so D4H reported 4.95 mi against 5.32 mi from the PLS the incident actually used. On a callout with no LKP the incident location is the Residence geocode, and on 2026-11-18 a placeholder Residence put it 193 mi from the search |
| Incident Type | One of ISRID's 13 Minimum fields. Turbo does not set it, so it exports blank until someone does: in the 2026-11-09 export it was blank on #03799, #03804 and #03806 and read `Search` on #03832. A D4H dropdown: record D4H's own term, and ask |
| Scenario/Cause | One of ISRID's 13 Minimum fields, and nothing pre-fills it. It describes how the subject came to be missing, so it depends on the find. A D4H dropdown: record D4H's own term, never a guessed one (values seen include `Lost`, `Overdue`, `Despondent`, `Medical`). Propose one from the find report and the intake, say why, and ask |
| Population Density / Terrain / Eco-Region Domain | **Pre-filled by 2.5f**, then confirmed with the human. Eco-region is **Temperate** for Santa Clara County (Bailey: Mediterranean division = Humid Temperate) |
| Subject Category, Fitness, Experience, Equipment | Category from the intake's LPB section; ask for the rest |
| Total Time Lost | Last seen → find, measured from the **same sighting the IPP uses**: if the incident learned a later sighting, both move to it (#03787: an 11:15 police contact, not the intake's 10:05). Needs a date on the last-seen value; ask if it is time-only. **Take the date from the form, not Turbo's summary**: OCR misreads dates (ops#724), and a Lost Time over 24 h on a callout paged the same day is a misread until the form says otherwise (#03806: the summary's 10-24 gave 124 h, the form's 10-29 gave 4 h). **Typed by hand as whole hours**, not computed: round the sheet's value |
| Total Search Time | Everbridge send → find. **Typed by hand as whole hours**, not computed: round the sheet's value |
| Find Location | FIND marker, decimal degrees. **Enter the coordinates, not only an address:** on #03780 the find address was entered but the pin stayed on the IPP, so D4H stored a zero distance and showed Distance and Bearing as "-" |
| Find Elevation, Find Feature | Ask. Find Feature is a D4H dropdown: record D4H's own term, never a guessed one |
| Mobility | Hours the subject was actually **moving**, last seen → stopped or found, rest excluded (ISRID 2016 p. 51: moves 10 h, sleeps 5 h, moves 3 h = 13). Knowable only from a subject found alive who can say, or a cognitively impaired subject still moving when found. **Leave it blank when unknown; never estimate.** It feeds ISRID's mobility model, and D4H shows no hover text for it |
| Outcome *(Involved tab, not the LPB tab)* | One of D4H's four: Life Saved, Person Assisted, Not Located, Deceased. ISRID's Minimum Dataset needs well / injured / DOA / no trace, and D4H's alive options cannot say which, so also write **"Found well"** or **"Found injured"** in the LPB tab's General Comments (ISRID 2016 p. 53: injured = more than minor cuts, any hypothermia, or a carry-out) |

**Marker time is a proxy for find time.** The FIND marker's creation time is when someone *placed* it, which can lag the find. Present it as a suggestion, and take the human's time when they have one.

**Read the tab back after saving, before admins lock the incident.** D4H keeps what its form stored, which is not always what was typed: in the September incidents reviewed 2026-10-12, the tab disagreed with the AAR in a different way on every incident that had a find. Reopen the incident and check these against this sheet:

- **Distance From IPP and Bearing Travelled** match 2.5c, allowing for D4H's display rounding. A **"-"** means the find pin never moved off the IPP. A **different number** means the IPP is still Turbo's dispatch location, or the find pin is off.
- **Eco-Region Domain** reads Temperate. #03780 and #03783 both read **Dry**; whether that is the dropdown's default is unverified, so check it every time.
- **Search Time and Time Lost** equal the sheet's values rounded to whole hours. D4H computes neither; both are hand-typed, which is how #03780 came to hold 7 h against the sheet's 16.4 h and #03787 was first entered as 4 h / 13 h against 5 h / 10 h.
- **Incident Type and Scenario/Cause are set.** Nothing fills either at dispatch, and a blank costs the record two of ISRID's 13 Minimum fields.
- **The incident's basic-info location matches the tab's IPP.** D4H keeps them as two separate fields and never syncs them. On #03787 the IPP was corrected while the incident location stayed at `[0, 0]` from the vendor outage, so the map and the tab disagreed by 7,900 mi. The location is readable through the API (`location.coordinates`, lng first), so compare it with the 2.5c IPP rather than by eye.

**If the LPB tab was already filled in before the review, compare the same way.** Compute IPP → find from D4H's own coordinates and compare with the map. On 2026-09-09 they disagreed by 0.11 mi (1.13 mi in D4H, 1.24 mi on the map) because D4H's find location had resolved to a street name with no house number while the map marker was placed in the field. Recommend the map coordinates, and say which record should be corrected.

### 2.5f Environment pre-fill (Population Density, Terrain, Eco-Region)

The same classifier that prints the `Environment:` line at dispatch, so the AAR and the app can never disagree about the rule. Two routes:

1. **The dispatch ran 1.11.75 or later:** take `Environment classified | population=… terrain=… relief_m=… interface=…` from the Pull B window. **On 1.11.74 exactly, if the line says `interface=True`, use route 2**: the edge rule arrived in 1.11.75.
2. **Older dispatch, or no such line:** run the production classifier on the IPP. The snippet lifts the block out of **merged** `origin/main` (never the checked-out branch, which may be a contributor's unreviewed PR), refuses to run it unless it is only constants and function definitions, and swaps in a stdlib stand-in for `httpx`, which system python lacks. It sends only coordinates rounded to ~110 m, like the app.

```bash
python3 - <REPORT_DIR>/caltopo-<MAP_ID>.json [<ipp_lat> <ipp_lng>] <<'EOF'
import ast, asyncio, json, logging, math, re, subprocess, sys, time, types, urllib.error, urllib.parse, urllib.request
# MERGED code only: never the checked-out branch, which may be a contributor's unreviewed PR.
if subprocess.run(["git", "fetch", "-q", "origin", "main"]).returncode != 0:   # offline: last-fetched main is still merged code
    print("warning: git fetch failed; using the last-fetched origin/main", file=sys.stderr)
src = subprocess.run(["git", "show", "origin/main:backend/main.py"], capture_output=True, text=True, check=True).stdout
block = src[src.index("# ── BEGIN LPB environment classifier"):src.index("# ── END LPB environment classifier")]
# Refuse to run unless the slice is only constants and function definitions, so a moved
# marker fails loudly instead of executing module code with side effects.
def _allowed_call(c):
    return (isinstance(c.func, ast.Name) and c.func.id in ("tuple", "range")) or (
        isinstance(c.func, ast.Attribute) and c.func.attr == "compile"
        and isinstance(c.func.value, ast.Name) and c.func.value.id == "re")
for node in ast.parse(block).body:
    ok = isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) or (
        isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant)) or (
        isinstance(node, (ast.Assign, ast.AnnAssign))
        and all(_allowed_call(c) for c in ast.walk(node) if isinstance(c, ast.Call)))
    if not ok:
        sys.exit(f"ABORT: unexpected {type(node).__name__} at line {node.lineno} of the classifier block")
class _Resp:
    def __init__(self, status, raw): self.status_code, self._raw = status, raw
    def json(self): return json.loads(self._raw)
class _Client:
    def __init__(self, *a, **k): pass
    async def __aenter__(self): return self
    async def __aexit__(self, *exc): return False
    async def get(self, url, params=None):
        def call():
            try:
                with urllib.request.urlopen(url + "?" + urllib.parse.urlencode(params or {}), timeout=60) as r:
                    return _Resp(r.status, r.read())
            except urllib.error.HTTPError as e:
                return _Resp(e.code, b"{}")
        return await asyncio.to_thread(call)
ns = {"re": re, "math": math, "asyncio": asyncio, "time": time, "logger": logging.getLogger("aar"),
      "httpx": types.SimpleNamespace(AsyncClient=_Client)}
exec(block, ns)
ns["_ENV_BUDGET_S"] = 30   # no dispatcher is waiting; urllib reconnects per call, so 4 s is too tight
if len(sys.argv) == 4:                       # Plans moved the IPP: pass it explicitly
    lat, lng = float(sys.argv[2]), float(sys.argv[3])
else:                                        # default: Turbo's LKP marker
    sym = next(n.value.value for n in ast.parse(open("backend/caltopo.py").read()).body
               if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == "SYMBOL_LKP")
    lkps = [f for f in json.load(open(sys.argv[1]))["result"]["state"]["features"]
            if f["properties"].get("marker-symbol") == sym]
    if len(lkps) != 1:
        sys.exit(f"{len(lkps)} LKP markers: pass the IPP as <lat> <lng>")
    lng, lat = lkps[0]["geometry"]["coordinates"][:2]
env = asyncio.run(ns["_classify_environment"](lat, lng))
print(ns["_format_environment_line"](env))
print({k: env[k] for k in ("population", "point_population", "terrain", "relief_m", "interface")})
if env["population"] == "urban":   # AAR only: dispatch never evaluates urban terrain (Locked Decision)
    async def _urban_relief():
        async with _Client() as c:
            dp = ns["_ENV_COORD_DP"]
            return await ns["_env_relief_m"](c, round(lat, dp), round(lng, dp))
    relief = asyncio.run(_urban_relief())
    if relief is None:
        print("D4H Terrain suggestion: not determined (elevation lookup unavailable); ask")
    else:
        pick = "Hilly or Mountainous" if relief >= ns["_ENV_RELIEF_CUTOFF_M"] else "Flat"
        print(f"D4H Terrain suggestion (AAR only): {pick} ({relief:.0f} m relief within 2 km)")
EOF
```

**Map the result onto D4H's dropdowns, then let the human choose** — the Census flag cannot split the pairs:

| Classifier | D4H Population Density | D4H Terrain |
|---|---|---|
| `urban` | Urban **or** Suburban (most SCCSSAR callouts are Urban) | The snippet's **AAR-only** suggestion (Flat, or Hilly or Mountainous, from the same relief helper and cutoff). ISRID's Urban tables ignore terrain, so dispatch never looks it up; D4H still asks for it, so the AAR does (Bill, 2026-09-11) |
| `rural`, `mountainous` | Rural **or** Wilderness | Hilly **or** Mountainous (Cal OES Type 3 = Hilly; Types 2 and 1 = Mountainous) |
| `rural`, `flat` | Rural **or** Wilderness | Flat |
| `interface=True` | Say so, and ask: the LKP sits at an urban–wilderness edge | — |

Record the human's final D4H choices in the report **next to** the classifier's suggestion. Every disagreement is a calibration point for the rule, which rests on few labels so far.

### 2.5e Append to the local finds log

`research/lpb-local/finds.csv`, gitignored. Create it with this header if absent, and skip the append if the D4H incident number is already present:

```
d4h_incident,month,category,population_density,terrain,eco_region,dist_mi,dist_km,bearing_deg,find_feature,time_lost_h,search_time_h,outcome
```

**No coordinates, names, or addresses in this file.** Those stay in the report directory with the rest of the PII (Hard rule 2). The month is enough to order the rows; the D4H number joins back to the full record when needed.

## Step 2.6 — Continue the D4H event log (every real callout)

Turbo writes the event log into the D4H incident description up to dispatch and stops at `<time> - D4H incident request filed at dispatch time`. The rest of the incident (arrivals, briefing, clues, resource changes, find, debrief, home safe) lives in the Slack channel and sometimes in a Google Doc. This step turns those into lines the dispatcher edits and pastes into D4H after Turbo's last line. Run it on every real callout, find or not; skip it for tests. **It can run on its own** when the dispatcher asks only for the timeline: do Step 0, then this step, and skip the rest of the review.

### 2.6a Read the anchor

A read-only GET of the incident, by D4H activity id (the report header, or Firestore `d4h_activity_id`).

```bash
G=/opt/homebrew/share/google-cloud-sdk/bin/gcloud; P=<project>; C=<gcloud_config>
export D4H_ACCESS_TOKEN="$($G secrets versions access latest --secret d4h-access-token --project $P --configuration=$C)"
[ -n "$D4H_ACCESS_TOKEN" ] || { echo "ABORT: no D4H token (gcloud auth expired?)"; exit 1; }
python3 - <ACTIVITY_ID> <REPORT_DIR> <<'EOF'
import ast, html, json, os, re, sys, urllib.request
act, out = sys.argv[1], sys.argv[2]
c = {t.id: n.value.value for n in ast.parse(open("backend/d4h.py").read()).body
     if isinstance(n, ast.Assign) for t in n.targets
     if isinstance(t, ast.Name) and isinstance(n.value, ast.Constant)}
req = urllib.request.Request(f"{c['BASE_URL']}/team/{c['TEAM_ID']}/incidents/{act}",
      headers={"Authorization": "Bearer " + os.environ["D4H_ACCESS_TOKEN"], "Accept": "application/json"})
body = json.load(urllib.request.urlopen(req, timeout=30))
json.dump(body, open(os.path.join(out, "d4h-incident.json"), "w"), indent=2)
desc = html.unescape(re.sub(r"<br\s*/?>", "\n", body.get("description") or ""))
log = desc.split("Event Log:", 1)[1].split("\n---", 1)[0].strip().splitlines() if "Event Log:" in desc else []
print(f"event log: {len(log)} lines; last: {log[-1] if log else 'NONE'}")
print("Google Doc:", re.findall(r"Incident Log:\s*(https://docs\.google\.com/\S+)", desc) or "none in D4H description")
print("startsAt", body.get("startsAt"), "endsAt", body.get("endsAt"))
EOF
```

The token guard matters: with expired gcloud auth, `secrets versions access` prints an error and exports an empty token, and the GET then fails with a 401 that looks like a D4H permissions problem (2026-11-08).

### 2.6b Gather the sources

- **The Slack incident channel.** Its name is in Turbo's `Slack incident channel created: #<name>` line; its id is Firestore `slack_channel_id`, or search private channels by name. Read the whole channel, paginating to the end, **and every thread that has replies**. A channel read returns thread parents only: on 2026-11-07 the welcome pin had 11 replies that the channel read did not include. Without a Slack connector, ask the dispatcher to export or paste the channel.
- **The Google Doc, when there is one.** Find it in this order:
  1. The `Incident Log: <url>` line the snippet prints. The frontend appends it to the end of the textarea ([index.html](../../../frontend/index.html), `Incident Log: ${doc_url}`), not to the Event Log section, and D4H has it only when the Doc was created **before** Send.
  2. Otherwise, a `Google Doc created | … doc_id=<id>` line in the Step 1 window. The URL is `https://docs.google.com/document/d/<id>`.
  3. Otherwise, search the reviewer's Drive for the event name, then ask whether the dispatcher or the Ops Chief made a Doc separately.

  Turbo creates the Doc in the dispatcher's own Drive, so the reviewer's Drive connector may not open it (2026-09-15). If it can't, ask the operator to share it with the reviewer's account, or to paste it. Entries in the Doc carry their writer's own times.
- **D4H attendance**, for each member's Ocean # (the member `ref`; the member list covers anyone with no attendance row) and for the home-safe check and each row's start and end (2.6d). **Read it at review time**, not from a snapshot saved the night of the callout: dispatchers add rows by hand at close-out, and an early snapshot misses them. `d4h._get_attendance` shows the shipped query.
- **Who held which role.** Slack rarely says who was IC, Ops Chief or Plans. Ask the dispatcher.
- **What never reached the channel.** Ask the Ops Chief (often the dispatcher) for their notes and phone or text logs, and what teams reported in person or by radio. On 2026-11-07 the K9 handler told Ops the dog trailed well to a bus stop; the only trace in Slack was a joke two hours later. A verbal report goes in with the time the Ops Chief gives, or into the gaps when there is none.

### 2.6c Write the lines

Each line matches Turbo's own: `YYYY-MM-DD HH:MM - <event>: <people>`, Pacific, 24-hour, plain ASCII (same `pbcopy` rule as the D4H summary). Write each person as full D4H name **and** Ocean #, `Bill Burns (305)`; the Ocean # is the three-digit team number members post with ("Home safe 305"). Several people go comma-separated on one line, and extra detail (a count, a second time) follows a semicolon. Name the person the event is **about**; when someone else reported it, add `(per <name>)`. D4H is the system of record and already holds attendance by name, so names belong here (an exception to Hard rule 2, like the D4H summary). Fix obvious typos in what people posted ("Event article" is a scent article) and use D4H full names, not nicknames.

**The time is the Slack post time**, cut to the minute, never rounded. Team protocol is to update the channel as soon as practicable, and that is precise enough (Bill, 2026-11-08). Do not adjust a post time toward when you think the event happened, and do not mark it as approximate. Use a different time only when the message states one ("found at 18:55") or the entry comes from the Doc, which has its own times. **Times the Ops Chief supplies from memory carry `(approx)` after the time:** `2026-11-07 18:30 (approx) - IC briefing for K9 teams`.

Include too much rather than too little; the dispatcher trims. In time order:

- **First responder confirmed**, with the count and the time the last one was added (from the bot's `<name> added` thread replies).
- **ETAs for overhead only** (Operations Section Chief, IC, Plans) and for anyone reported as delayed. Routine member ETAs are noise.
- **Every arrival** at staging or on scene. **The Ops Chief's arrival is a required milestone:** when only an ETA was posted, ask the Ops Chief for the arrival time and write it as an arrival. Label an arrival "first" only after that, since the Ops Chief is often first on scene and the last to post it (2026-11-07).
- **IC briefings**, often one per team group as teams arrive: ask the Ops Chief for each. **Assignments issued**: one line per team, all at the post's time, so each can be trimmed on its own.
- **Clues and investigation,** each with the plan it drove when there was one: scent article collected, interviews, information relayed by the agency, sightings, where a K9 trail went ("<handler> reports <dog> on strong trail until the bus stop. … Plan is to send …").
- **Resource changes:** requested, approved, cancelled, delayed, mutual aid, extra drivers or vehicles.
- **Changes of tempo or strategy.**
- **Subject found** at the post's time, with the condition (well, injured, deceased) and distance from the IPP when Step 2.5 has them, plus any recall to staging.
- **Debrief.**
- **Last home safe** only, not every post (if it says "home safe a while ago", say so on its line). Then, at its time, `Home safe not posted: <people>`: field responders only. Ask about anyone who never posted from the scene and leave out those who worked remotely.

Leave out channel joins and the other `added` lines (attendance records them), acknowledgements, and banter. **A joke that carries a clue is a clue:** write the clue in plain words, and ask the dispatcher when you can't tell.

### 2.6d Gaps — reported, never pasted

List these under the paste block, never as placeholders inside it:

- **Milestones with no post**, typically the IC briefing and the debrief. Give the nearest posted event as a hint ("assignments issued 18:29").
- **Incident close time.** The team closes an incident at the **debrief**, not at the last home safe (Bill, 2026-11-08). If D4H `endsAt` still equals `startsAt`, say so and give the debrief time, or flag that it is missing.
- **Attendance gaps:** anyone on scene in Slack with no D4H attendance row (a delayed responder who never replied in Everbridge never gets one; 2026-11-07), and any K9 on scene with no animal row.
- **Attendance times.** A search is door to door, in county too: the drive home and overnight stays while deployed count, because Disaster Service Worker (DSW) insurance covers that time (Ops rule, relayed by Bill, 2026-12-24). A row that stops at the find or the debrief leaves the drive home uncovered, so flag it and list the proposed end for each person. Only attendance ends move: an in-county incident still closes at the debrief, and it still starts at the page time, which ISRID reads as "SAR notified". (Training is sign-in to sign-out with no drive time, because DSW covers only the training itself.)
  - **End:** the person's own home-safe post. The timeline keeps only the last one, so read them all here. For a field responder who never posted, propose 30 minutes after the arrival back at the Sheriff's Office (SO) or after a teammate's home-safe post, and mark it `(assumed)`.
  - **Start:** the page time in county. For mutual aid, the departure from the SO is close enough.
  - **Multi-day stay:** split the rows between the two days' incidents with no gap and no double count.
  - **Stood down or cancelled:** responders keep a one-hour minimum, so a one-hour row is correct.
  - **Dispatcher rows are different: never flag or raise a short one.** Dispatchers add their own time. Dispatch only means just the time worked, often short and typically starting 30 to 60 minutes before the incident. A dispatcher who was also Ops Chief on the search gets their full search time, so ask which it was.

## Step 2.7 — Intake feedback for the SO Ops Deck (every real callout)

The Sheriff's Office Ops Deck dispatchers write the intake form. **On mutual aid our own dispatcher usually types it** from the agency's request; then the same findings go to the Dispatching class instead (for example, leave a field blank when the value is not known, never `N/A`), and this section says so in one line. This step gathers **every intake problem the review found**, OCR misreads included, into one section Bill can lift unchanged into a note to them. Look in Round 1 answers, standing checks 12 and 16, the Event Log's `corrected` and `left blank` lines, fields the dispatcher edited, and the findings table.

**Sort each problem by what the form shows** (Hard rule 6: look at the form at full resolution, cropping into the scratchpad, rather than inferring from the misread):

- **Written in a way a person would misread:** a digit that could be two digits, a gap inside a number, writing across a box edge, an overwrite. This goes under *For the form*, with one suggestion the writer can act on with a pen.
- **Missing or not what the field asks for:** a blank question, a city in the Agency box. Also *For the form*.
- **Written so a person reads it correctly, and Turbo misread it anyway:** this goes under *Turbo's side*, labelled as needing no change to the form. The test is the human reader: if you and the dispatcher both read it right, the misread is Turbo's. Include these too. They tell the Ops Deck which fields Turbo gets wrong, and feedback that lists only their mistakes reads as blame for ours.
- **A borderline call on a field that matters** (name, phone, LKP, residence): ask the dispatcher, who held the paper. On 2026-11-07 a first name with crowded middle letters was first filed as the writer's fault; both the dispatcher and a second reviewer read it correctly.
- **A problem with both sides** (a gap the writer left and Turbo copied): put it under *For the form*, and say what Turbo is changing in parentheses in the Effect.

The section's shape, plain ASCII, inside a `text` code fence in the report so it renders line by line. Use the form's printed field labels, which are what the Ops Deck sees:

```
Intake feedback | <date> callout | Agency Event # <number, no stray spaces> | v<1|2> form, <handwritten|typed>, <photo|PDF>

What helped:
- <what made this form easy to work from>

For the form:
- <Field>: <what happened> | Effect: <what it caused> | Suggestion: <one pen-level change>

Turbo's side, no change needed on the form:
- <Field>: <what Turbo did> | Effect: <what it caused> | Status: <plain status>
```

**Status says only what is true:** `fixed in <version>`, `being fixed` (only when work is under way), `planned`, `open`, `corrected by the dispatcher`, `corrected automatically`, or `no change planned`. A planned redesign is not "being fixed".

- **Describe each error by shape, not by value:** "one digit of the subject's phone, a 7, was read as a 4". The SO owns this data, but a note travels, so leave out the subject's name, DOB, address and full phone number. The Event # lets them pull the form.
- **Every item states its effect**, including a near miss: "an exigent ping would have gone to the wrong number; caught because the dispatcher read the paper". The effect is what makes a writer care about one field over another.
- **When the form arrived as a photo of handwriting**, end *For the form* with a `Format:` item that suggests sending the fillable PDF. Turbo reads the PDF's typed fields almost without error and misreads a real share of handwriting, so this is the one change that removes a whole class of errors (CLAUDE.md, "v2 form routing").
- No responder names, and no ops issue numbers (they can't open them).
- With no problems, write `No intake problems found.` and keep *What helped*.

## Step 3 — Log findings the dispatcher didn't mention

State plainly anything the logs surfaced that didn't come up — a fallback they didn't feel, a warning that never reached the UI, a latency spike, a wrong coordinate they interpreted as "no results nearby." These are the most valuable findings in the review, because they're invisible from the dispatcher's seat and they grow silently until they bite during a real search.

**Where the dispatcher's own root-cause theory and the logs disagree, say so plainly and show the evidence.** On 2026-07-24 the dispatcher attributed the wrong-city anchor to a missing city on the residence line; the logs showed the city *and* a ZIP were present in the geocode query, which pointed at a different and more tractable fix. Getting this right is the difference between fixing the cause and hardening the wrong layer.

Also state what you **could not** measure, and why. Known gaps as of 2026-07-24:

- **No end-to-end dispatch-duration telemetry.** The product's premise is 20-35 min → 2-3 min, and there is no completion log line, so only OCR→create-map is derivable. Any post-dispatch correction tail is entirely invisible. Offer to file an issue for a `send-notification complete | total_ms=…` line.
- **No log of which staging entry was chosen** (only `/apply-staging-override` outcome/mode when an override happens). **The CalTopo map answers it after the fact:** a `cp` at index 0 whose description is `Dispatcher-specified staging` with no `/apply-staging-override` log line means the dispatcher promoted a list entry with the pick-list's **Use this**, which runs entirely in the browser. The title keeps the promoted entry's own text (e.g. "Officer-designated…"), so trust the description, not the title.
- **No log of textarea edits**, so OCR-correction counts are self-reported.
- **Slack channel membership and tally text** need Slack API or Firestore reads, not Cloud Run logs.

## Step 4 — Classify every finding

Assign exactly one disposition. Resist the pull toward filing everything.

- **Bug** → draft a GitHub issue. If it touches `backend/main.py` handlers or an integration client, note that the fix PR needs the Failure-mode Discipline six-question pass plus a `feature-dev:code-reviewer` run.
- **Feature request** → draft an issue capturing the *need* and who asked, priority-tagged (🔴/🟡/🔵).
- **Known recurrence** → no new issue; comment on the existing one and count the recurrence in the report.
- **Locked-Decision candidate** → a failure mode with a guardrail worth pinning forever. Needs **code + test pin + CLAUDE.md** to survive. Propose the row, don't write it unilaterally.
- **Ops fix, not code** → e.g. a missing email on an Everbridge contact record. Name the action and the owner.
- **Doc fix** → `docs/dispatcher-guide.md`, `architecture.md`, `ops-runbook.md`. There is **no md→pdf tooling** here, so a `dispatcher-guide.md` edit requires regenerating `dispatcher-guide.pdf` by hand.
- **Validation / no action** → something that worked, especially a path awaiting live proof. Record it; it's how untested-landmine items get closed.
- **Accepted / no action** → record it with the reason, so it isn't re-litigated next quarter.
- **Out of scope** → the single passed-along line.

## Step 5 — Write the report

`research/after-action/<YYYY-MM-DD>-<short-slug>/report.md` — create the dirs, and save the intake form alongside it. **`research/` is gitignored; never commit it.** Full detail including PII is acceptable *here and only here*.

```markdown
# After-action — <event name>, <YYYY-MM-DD>

**Dispatch:** <date, OCR time / dispatch time PT> · **Env:** <sccssar-dev (PRODUCTION) | personal-dev> · **REAL CALLOUT | test**
**Serving revision:** <rev> · **VERSION:** <x.y.z> · **Deployed sha:** <sha> · **repo main at review:** <sha>
**Modes:** EB <mode> / Slack <mode> / staging <source> / shadow <on|off>
**Dispatcher:** <who> (firsthand|secondhand) · **Reviewed:** <date>
**Intake:** <v1|v2, handwritten|typed, JPEG|PDF, size>
**EB notification:** <id> · **D4H activity:** <id> · **CalTopo:** <map id> · **event_id:** <id>

## Headline
<2-5 sentences: did it work, and what's the one thing to fix.>

## Alerts
<Step 1.5 results, most severe first, with ✅ for the checks that passed. "None" is welcome.>

## Measurements
| Metric | Value | Notes |
|---|---|---|
| OCR total_ms | | cold start? upload size? |
| RSS delta / gc recovered | | OOMs: |
| Firestore transaction expiries | | recovered N / ran out M (standing check 20) |
| Staging provider / latency / candidate count | | fallbacks? |
| Override attempts | | how many returned zero? |
| Staging entry used — dispatcher / field | | #1? relocated on arrival? |
| EB confirmed / declined / no-response | | matched EB UI? |
| Slack channel vs YES count | | gap? |
| D4H ATTENDING vs YES count | | gap? |
| Manual interventions | | enumerate them |
| Upload → EB send | | log-measured: `/ocr` request → `/send-notification` request. The ONE timing the D4H summary trends use; always record it |
| Perceived time to dispatch | | plus any correction tail |
| CalTopo | | map id, marker count, latency |

## Root cause
<For the primary finding: the data, what the code did with it, which guard passed and why, and which layer should have caught it. Quote the actual log lines and query strings.>

## Operational sequence
<Numbered, if the dispatcher had to recover from something. This is the part that turns a bug into a priority.>

## Interview
### Intake and processing
### Staging
### Slack
### D4H
### CalTopo
### Process
### What worked — positive signals
### Feature asks

## Log findings not seen by the dispatcher

## Find data (LPB)
<Step 2.5: map read (id, copy or original), IPP used, distance/bearing, the D4H entry sheet, the read-back result, any D4H-vs-map disagreement, and whether the finds.csv row was appended. "Not found" or "test" in one line when skipped.>

## Could not measure

## Findings and dispositions
| # | Finding | Disposition | Tracked as |
|---|---|---|---|

## On-scene debrief notes
<Round 3, close to verbatim, attributed to roles not names. "No debrief held" or "not asked" in one line.>

## Out of scope — passed along

## Intake feedback for the SO Ops Deck (shareable)
<Step 2.7, in its fixed shape, ready to lift into a note.>

## D4H event log (paste-ready)
<Step 2.6c lines only, inside a `text` code fence, no commentary. Unfenced, rendered Markdown joins the lines into one paragraph.>

## D4H event log gaps
<Step 2.6d: missing milestones, incident close time, attendance gaps and proposed times.>

## D4H summary (paste-ready)
<see "The D4H summary section" below>
```

### The D4H summary section

The last section of `report.md` is a short summary Bill pastes into the D4H incident's **Private Data** field (labelled **Secure** once saved). D4H limits that field to administrators, which in practice means the dispatchers, so it may name Turbo internals and ops issue numbers. The API does not expose the field (spec 7.5.2), so the paste is manual by design; Bill is already in the record for the LPB tab.

Rules:

- **Plain ASCII only.** No `·`, em dashes, curly quotes or emoji. On 2026-09-27 every `·` pasted into D4H as `¬∑`, because `pbcopy` read UTF-8 as Mac Roman. Use `|` as the separator. Check with `LC_ALL=C grep -n '[^ -~]'` before handover.
- **No subject detail and no find data.** Both are already in the D4H record (involved person, LPB tab). **No responder names** — a lesson is never about a person.
- **Fixed layout, about 15 lines:**
  1. `Dispatch Turbo review, <review date> | v<deployed version>` — a fixed string, so D4H search finds every review.
  2. `Dispatch: <upload → EB send> upload to page | <#1 staging used, or what was used instead>, <N> overrides | EB / D4H / Slack matched <a> / <b> / <c>` — the same three facts every time.
  3. `For dispatchers and Plans:` — at most three takeaways. Each must give someone something **new** to do (the Session Rule #11d call-to-action test); standing advice is cut. Nothing speculative: a lesson the dispatcher is still unsure of waits for a second occurrence. Field feedback about how to read Turbo's output (e.g. map markers) belongs here. If nothing passes, write `No new actions.`
  4. `Turbo changes:` — what is being done, each with a plain status (fixed in vX, planned, deferred to <date>, third-party / no action) and its `(ops#N)` where one exists. Internals such as an OOM belong here, stated by their user-visible effect first.
  5. `Trends, last <N> real callouts (<first> to <last>):` — three fixed lines: upload → EB send (median and range), #1 staging used as-is (`k of N`), EB / D4H / Slack matched exactly (`k of N`). An optional fourth line for ONE recurring field-visible issue with a running count; omit it when nothing recurs. Compute from earlier reports' `## D4H summary` sections first, then their Measurements tables. Real callouts only, never tests. Write `n/a` or `about` where an older report measured something different — never guess a number.


Then write the **PII-free** distillates:

- **MEMORY.md** — one "Recent sessions" row. Bump "Current state" if material state changed. Durable context gets its own `project-*` / `feedback-*` file, linked.
- **GitHub issues** — show every drafted body in one batch, get one go/no-go, then file. Never put a closing keyword adjacent to `#N` unless you intend GitHub to close that issue on merge (guardrail #534 — this has auto-closed a live issue before).
- **CLAUDE.md** — only if a Locked Decision or Session Rule was genuinely discovered or refined. Most reviews shouldn't touch it. Propose, don't apply.
- **`docs/release-notes.md`** — only if a new VERSION was actually deployed (Session Rule #11c). A review alone deploys nothing.

Repo-file edits go on a branch, chained in one Bash call per Session Rule #14. Never `git add -A`. Never self-merge.

## Step 6 — Close out

First copy the event log continuation and tell Bill to paste it into the incident description, after Turbo's `D4H incident request filed at dispatch time` line.

**Copy it as HTML, not plain text.** D4H's description editor is rich text and joins plain-text lines into one paragraph on paste (2026-11-08). The snippet puts both an HTML copy, with `<br>` between lines (the same break Turbo writes through the API), and a plain-text copy on the clipboard, so either kind of target pastes line by line. Give it the section heading:

```bash
python3 - research/after-action/<dir>/report.md "D4H event log (paste-ready)" <<'EOF'
import html, subprocess, sys
t = open(sys.argv[1]).read()
sec = t.split(f"## {sys.argv[2]}\n", 1)[1].split("\n## ", 1)[0]
lines = "\n".join(l for l in sec.splitlines() if not l.startswith("```")).strip("\n").split("\n")
subprocess.run(["osascript", "-l", "JavaScript", "-e",
    'function run(a){ObjC.import("AppKit");const p=$.NSPasteboard.generalPasteboard;p.clearContents;'
    'p.setStringForType($(a[0]),"public.html");p.setStringForType($(a[1]),"public.utf8-plain-text")}',
    "<br>".join(html.escape(l) for l in lines), "\n".join(lines)], check=True)
print(f"copied {len(lines)} lines")
EOF
```

Then copy the D4H summary to the clipboard and tell Bill to paste it into the incident's Private Data field:

```bash
sed -n '/^## D4H summary/,$p' research/after-action/<dir>/report.md | sed '1d' | LANG=en_US.UTF-8 pbcopy
```

When Bill is ready to send the Ops Deck feedback, run the same snippet with the heading `"Intake feedback for the SO Ops Deck (shareable)"`. Blank lines inside the note survive as empty lines, so its sections keep their spacing in an email.

Restore the original gcloud config. Report in-session: headline, alerts, findings table, what got filed versus drafted, what's still open. Then the copy-pasteable next-session prompt (Session Rule #11a) naming the immediate next action.

## Growing this skill

When a review surfaces a check that *should* have been standing — a metric nobody was watching, a log string worth grepping every time, a question that unlocked something — add it to Step 1.5 or Step 2 in the same session. Every numbered check here exists because something failed silently once, and the 2026-07-24 XXSO MAIN review alone added checks 1, 2, 7, 8, the positive-signals question, and most of the Pull-E format string. Same growth pattern as `backend/test_doc_parity.py`.
