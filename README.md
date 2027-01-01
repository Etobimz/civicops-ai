# CivicOps AI
A fictional Canadian municipality's public-service portal and private website operations console. Portfolio prototype, not a real government service.

## v0.1
- Six service departments, AI-assisted routing using a local TF-IDF/logistic-regression classifier trained on 36 synthetic examples. No external API required. Suggestions are unvalidated and editable by users; not a generative LLM.
- SQLite-backed service requests, opaque private tracking reference, and status updates.
- Password-protected admin console and real API request counts, average response time, server-error counts and database health.
- Dockerfile, API integration tests, and GitHub Actions workflow for tests on pushes, pull requests and a weekly schedule. No artificial commit generation.

## Unreleased

### Tracking interruptions and cross-page anchor checks (January 1, 2027)

Opening the private tracker from an active Haven report now keeps the unfinished report in tab memory. Reopen Haven to continue; Clear chat or reload still discards it. Private tracking references remain in the separate tracker. The browser regression interrupts a corrected waste report, clears a fictional reference, resumes the unsent location, then checks guide failure recovery and handoff.

The operator and independent probes now check fragments between the two fixed public HTML pages using the HTML already fetched. A missing destination anchor marks the referring page as broken; an unavailable destination cannot verify its anchor. No extra requests or raw fragment storage. The HTTP regression covers repeated failure, one recovery, and no duplicate alerts. External links and JavaScript-generated links remain out of scope.


### Haven guide interruptions (December 31, 2026)

While choosing a request type, material, location or reviewing a draft, choose Ask a guide question to pause it. A guide question uses the published source lookup without replacing the report. Return to my request restores the prior prompt, choices and unsent text. Questions ending in a question mark at the location step are also treated as guide questions. A failed lookup keeps the question for retry. Clear chat or reload still discards the conversation. This is guided help, not open-ended AI; explicit tracking leaves the chat as before. Chromium covers a missed recycling report, material correction, interrupted collection-guide lookup and resume.

### Independent public monitoring (December 31, 2026)

The separate monitor uses a dedicated SQLite file containing only public HTTP checks and local admin alert events, not the application database. To enable the hourly GitHub Actions workflow after the verified public deployment, set the repository Actions variable CIVIC_MONITOR_ORIGIN to its exact public HTTPS origin. No credentials, email or webhook are needed. State is carried between scheduled runs using the Actions cache; eviction or a changed origin may break continuity, so it is not durable alert delivery. A failing check marks the workflow failed and still attempts to save state. A free host may cold-start, so the command makes a bounded warm-up check first. The independent results appear in Actions logs; they do not update the hosted admin dashboard. Test locally with the isolated HTTP fixture via unittest; the scheduled production target remains disabled until configured.

### Reversible department draft (December 31, 2026)

Changing departments in the request form keeps the previous type and location in tab memory and announces that they will not be submitted to the new department. Switching back restores them. Description stays editable; verify it still describes the chosen department. A successful submission clears all saved department details. Reload discards them; no browser storage is used. The browser regression covers Waste and Parks, then the existing interrupted submission and staff tracking flow.

### Floating Haven chat (December 30, 2026)

Open the round chat bubble at the lower right from any portal view. Close it with ×, Escape or a click outside. Reopening in the same tab restores the conversation and unsent message while you move between portal views. **Clear chat** starts over. Reloading the page discards chat. The standalone guide links to the portal with Haven open at `/#service-assistant`. The guide and other tabs do not share chat history.

### Everyday questions and tracking privacy (December 30, 2026)

“What happened to my report?” leads to private tracking. “What day do they take the bins out?” links to the collection guide and explains that the demo has no real dates. The browser warns about likely pasted tracking codes before displaying them in the conversation or sending a lookup. This heuristic can miss unusual codes and flag similar text. Use the separate tracker and fictional data only.

### Ask Haven (December 30, 2026)

**City of Northhaven** is the fictional municipality. **CivicOps AI** is the technology and operations platform. **Haven** is the optional resident assistant. Residents can still browse all six departments, use the request form, read the guide or track a case directly.

Try “My recycling hasn't been collected” → **Missed collection** → enter “Demo Library block” → **Review request**. Check the editable form before submitting. Haven carries the collection type forward and offers a correction. If the material is missing, it asks. Try a permit question to see a path with no location prompt. An existing draft or uncertain retry takes priority over a second draft or a different service card.

Haven uses a guided conversation. The read-only `/api/haven` endpoint checks each question against the published guide and can suggest a department using the existing local classifier. Only matching guide excerpts have citations. Ambiguous guide topics prompt a choice. Explicit emergency and tracking phrases take priority. These rules have limited vocabulary and cannot reliably identify emergencies or answer arbitrary follow-ups. No generative model or paid service runs here.

The browser keeps the conversation in memory. Initial questions go to the server for lookup. Structured replies stay in the tab until handoff. **Clear chat** removes the conversation, including any pending reply, and leaves the separate request form alone. Use fictional details only and keep private references in the tracker.

Activity metrics now store route templates for new API calls and show generic labels for unmatched paths. The dashboard also masks tracking references in older entries. Existing database files may still contain the original historical paths.

## Start locally
Requires Python 3.11+.
```sh
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
export CIVIC_ADMIN_PASSWORD='choose-a-strong-local-password'
uvicorn app:app --reload
```
Open http://127.0.0.1:8000, then Administration to log in. Use fictional information only. Run tests with `python -m unittest discover -s tests -v`.

## Development roadmap

### Resident services and website operations

For each change, start with a resident’s own words and compare direct and assisted routes. Verify that a resident can correct a mistake, recover after a failure and recognize the outcome. Follow the same report into the staff queue and back to private tracking when applicable. Record the failure found and the regression test.

Next resident checks, in order:
- Verify the new reversible department draft on a physical phone and with a screen reader. Service cards and Haven already protect drafts at handoff.
- Try ambiguous wording, spelling mistakes and interruptions during a follow-up across all six departments. Check whether residents can ask a side question, resume and correct details without starting over. Measure incorrect suggestions separately from questions with no match.
- On a shared device, verify that a resident can clear sensitive information after tracking and that the next person cannot recover it through navigation. Test with keyboard and screen reader as well as mobile layouts.

1. **Website monitoring.** The notice editor now supports preview, publish, expiry and rollback for one homepage announcement. Fixed public entry-point and asset HTTP scans now record failures and repairs. The scanner now also verifies the service guide, same-page anchors and a bounded set of linked public static assets. Independent scheduled checks are implemented but require a public HTTPS origin. Cross-page fragments between the two fixed pages are checked; next: public activation, cold-start behavior, and external link coverage. Keep deployment preparation moving alongside this work.
2. **Accessible recovery.** Test a missed collection, damaged playground and permit question on real phones, with a keyboard and with a screen reader. Check disconnection before and after saving. Keep entered data and return one reference for each unchanged retry. Evaluate privacy-safe recovery after a reload separately.
3. **Service handoffs.** Verify that the receiving team can find transferred cases promptly even on a busy queue. Consider overdue work, reopening and useful resident updates without exposing internal history.
4. **Allow an optional photo.** Let residents preview, remove or skip a photo. Before enabling uploads, validate image content and size on the server, remove location metadata, limit access to authorized staff and test deletion and retention. A rejected image must leave the other fields intact. Retrying must never duplicate the report or image. Use synthetic images in the demo.

### Release priorities

- Prove the core reporting, correction and tracking flow works accessibly before expanding AI. Keep security, backups, deployment preparation and automated tests moving alongside it. The text-only flow must work independently of photo support.
- Complete the pre-deployment checks below, then verify a controlled public demo with fictional data. Check mobile and desktop layouts, keyboard navigation and recovery from failures.
- Continue with the editorial CMS, external uptime and broken-link checks, performance and accessibility monitoring, operational logs and document answers with verifiable citations. Repeat end-to-end checks and update demo documentation and video as milestones ship.

## Admin sign-in changes

Each login creates a separate one-hour session. SQLite stores a digest of the session token. Signing out revokes that browser's session. The dashboard clears its private data at expiry and prompts for sign-in. The administrator uses the configured administrator password; service staff have separate, department-scoped credentials. Existing pre-account session cookies require sign-in again.

Five failed attempts from the same client address block login until five minutes after the first failure. A successful login clears the counter. Configure trusted proxies carefully during deployment so users behind a proxy do not all share a limit. Set `CIVIC_SECURE_COOKIE=1` when serving over HTTPS.

## Staff accounts and queue (December 23, 2026)

The administrator username is `admin`. For a local fictional demo, provision one or more staff accounts with a JSON environment variable before starting the server:

```sh
export CIVIC_STAFF_ACCOUNTS='{"roads-clerk":{"password":"choose-a-different-local-password","department":"roads"}}'
```

Use a separate strong password for each account. Do not commit the environment variable or its credentials. Valid departments are roads, waste, parks, water, permits and general. Staff may read and update only their department's queue; administrators may see all queues and operational metrics. No web-based account editor exists yet; provisioning and revocation are deployment configuration. Restart after changing credentials or department scope; existing affected sessions become invalid.

The request queue now uses 50-record pages ordered by SQLite insertion order, with Previous, Next and Refresh requests controls. The browsing snapshot keeps page boundaries stable when newer reports arrive; Refresh requests starts a fresh traversal. SQLite row IDs are insertion-order cursors, not tracking references. Avoid VACUUM or external data rewrites during an active traversal. Department remains the visibility boundary; individual ownership controls status updates as described below. The public submission form trims surrounding whitespace and rejects descriptions shorter than eight characters, including a short assistant suggestion until the resident adds detail.

## Resident submission recovery (December 24, 2026)
The public form now disables simultaneous submits and reuses a random idempotency key for an unchanged report after a failed response. The server atomically stores a hash of the key, the normalized payload fingerprint and the new request reference; a replay returns the original receipt, while a different payload with that key returns 409. A separate submission gets a separate key, even with identical text. Existing clients without a key remain supported but do not get retry protection. The current form remembers the attempt only while this page is open; reload recovery and explicit cancel/retry controls remain follow-ups. Key records need a documented retention/reset policy before deployment.

Submission and tracking responses are marked no-store. The tracking screen has a Clear private reference action that also removes the earlier receipt and ignores stale tracking responses. This does not erase browser history, external logs or server records.

## Disposable demo submission abuse limit (December 30, 2026)

Disposable mode allows 10 new accepted reports per client in a five-minute window. Invalid submissions do not consume the quota, and an exact retry of a saved receipt is checked before rate and capacity limits, so it still recovers the original reference. Changed payloads with the same key still conflict. The SQLite write transaction makes quota consumption atomic with the report. Only a keyed digest of the trusted peer address is stored; expired rows are pruned on subsequent accepted submissions and excluded from backup copies. No raw addresses are stored by this limiter. A 429 includes Retry-After. The existing form retains the entered fields and key after errors. Shared proxies may share a quota unless trusted proxy configuration is verified; this is a demo storage-abuse guard, not full DDoS protection.

## Case ownership and concurrent edits (December 25, 2026)
Staff can claim an unassigned request in their department, update its status, and release their own case. Administrators can assign or reassign any case to a configured staff account in the same department, clear ownership, or update status. Residents still see only the public status, not staff names or revision numbers. Existing requests start unassigned at revision 0; the separate workflow table is created automatically.

Every assignment and status change includes the revision from the queue. A SQLite write transaction rejects stale revisions with HTTP 409 rather than overwriting a newer change. The dashboard refreshes after an attempted edit and displays the outcome. API clients must now send `expected_revision` with status changes; this is a deliberate API change. No assignment history or in-app account editor yet.

## Structured pothole reporting (December 26, 2026)

The Roads form offers an explicit Pothole issue type and requires a fictional intersection or landmark for that selection only. Other reports still work without a location; no account, GPS or home address is requested. A separate details table preserves older records and the legacy submission fingerprint. Authorized staff see the issue and location in the queue; public tracking still returns only category, status, creation time and reference. The form uses linked errors, invalid-field state and first-error focus, keeps entries after failed responses, and includes the structured details in the retry fingerprint. The API regression tests cover invalid combinations, same-key retry, changed-location conflict, staff scope, legacy compatibility and the original reference through a staff status update.

Try: choose Roads > Pothole, enter Maple Street at Lake Road, describe the fictional damage, and submit. Leave location blank first to see the field error. Claim the report as roads-clerk, update it, then track the same reference. See the follow-up checks below.

## Six-department intake and routing corrections (December 26, 2026)

- Each department offers two request types plus Other or unsure. The form and API use the same catalogue. A missed collection needs a fictional block or landmark, while schedule, permit and office questions skip location. Existing untyped submissions still work.
- Administrators can expand **Change department** beside a case and enter a private reason. The move clears ownership and preserves the status, original reported details and tracking reference. The original issue label records what the resident selected. A stale edit is rejected. Only administrators can open **Transfer history** to see the departments, actor, time and reason.
- **Open requests by department** counts all unresolved cases and those without an owner across the entire queue. Refresh requests to see new transfers. Access is checked on each server request. An already open staff page must refresh to reflect a move.

Try a fictional blocked drain reported to Waste. Move it to Water, claim it there, change the status and check the original reference. The tracking page shows the new department and status without disclosing the reason or location.

Verified with the API suite and headless Chrome. A 375-pixel viewport covered all six forms, keyboard error focus and a lost response after saving. Desktop checks covered workload counts, transfer, history, staff claim and tracking. Physical-device and screen-reader verification remain open.

## Before public deployment
Add administrator-managed individual accounts, broader rate limits, HTTPS, retention controls and persistent database storage. Browser administration writes now check exact origin and Fetch Metadata; keep strict cookies and configure the public origin for HTTPS proxies. Test the full mobile browser flow and reload recovery. Test backup, restore and accessibility. Health metrics cover observed API calls. Point-in-time scans, single-slot notice CMS, cited extractive guide lookup and independent scheduled monitoring code exist. Public deployment and live activation of the monitor remain pending; broader crawling and real assistive-technology checks remain follow-ups.


## Website notices and browser write protection (December 27, 2026)

The administrator can save and preview a fictional homepage notice without exposing the draft. Publishing makes that immutable version visible, with a required expiry within 90 days. The public endpoint omits staff and history fields. The editor can withdraw the notice or restore a previously published, unexpired version; revision checks prevent competing edits. The latest 20 publication actions appear in the editor. A single announcement slot is intentional; scheduling multiple notices and a separate editor role remain future work. The homepage polls for changes once per minute, and checks expiry against the server. Plain text is rendered as text, never HTML.

Try: sign in as administrator, save "Fictional collection delay" with tomorrow's expiry, check the preview, publish, then return to Services. Save and publish a correction; restore the first version or withdraw it. Staff cannot edit notices. No scheduled expiry job is required.

Admin mutations reject foreign or opaque Origin and cross-origin browser Fetch Metadata, including sibling subdomains. For HTTPS behind a reverse proxy, set `CIVIC_PUBLIC_ORIGIN=https://your-exact-demo-host` (no trailing slash) and `CIVIC_SECURE_COOKIE=1`. Non-browser clients with no Origin or Fetch Metadata still require normal authentication. This does not replace authentication, rate limits or XSS prevention.

Remaining release work: verify the notice editor on mobile and with assistive technology; add real monitoring with repair verification; select a hosting plan with durable storage or clearly labeled disposable fictional data; test backup/restore and retention; verify public HTTPS and end-to-end resident/staff flow. No public deployment yet.

### Automated browser release smoke (December 27, 2026)

The Test CivicOps workflow also launches headless Chromium against a temporary local demo database. It tests a 375px missed collection form, keyboard validation and focus, network interruption before saving and after saving, recovery of the exact receipt, staff claim and update, clearing the reference, administrator preview/publish/restore and logout. Run locally with `pip install playwright`, `python -m playwright install chromium` and `python tests/browser_smoke.py`. This is an emulated mobile viewport, not a physical-device or screen-reader test.

## Website HTTP checks and recovery copies (December 28, 2026)

From the operator machine with access to the app's existing SQLite database, run `python site_probe.py --origin http://127.0.0.1:8000 --db civic.db` while the app is running. This makes six real HTTP GETs (homepage, stylesheet, script, health, service catalogue, notice); it records status, elapsed time and outcome, including unreachable/incorrect content. Redirects are failures, not followed. Only the operator sets the trusted origin; residents cannot choose scan targets. Sign in as administrator and Refresh metrics to see the latest scan and a repair marker when a previously failing path passes. The last 50 scans are retained; no results means not measured. This is not continuous external uptime or a full crawler. A separate host may probe the public URL using a local copy of the database; dashboard display requires access to the same database. Never transmit the database to a public monitor.

Backup: `python db_tools.py backup civic.db civic-backup.db`. Restore to a NEW path: `python db_tools.py restore civic-backup.db civic-restored.db`, stop the app, set `CIVIC_DB` to that restored path and restart. The SQLite backup API makes a consistent copy, verifies integrity and foreign keys, removes sessions and login limits, and refuses to overwrite any existing destination. Keep the mode-0600 files private and off GitHub; they contain fictional report descriptions and private references. No real personal data. Retention and durable hosting are still outstanding; this is not a hosted backup service.

### Disposable public-preview release guardrails (December 28, 2026)

The optional `CIVIC_DISPOSABLE_DEMO=1` mode requires an exact HTTPS origin (`CIVIC_PUBLIC_ORIGIN`, or Render's assigned `RENDER_EXTERNAL_URL`), secure cookies and distinct passwords of at least 16 characters for admin and at least one staff account. The public page warns against real personal data. The preview holds at most 500 reports, retaining the latest 5,000 metric entries; existing idempotent receipts still recover at capacity. These limits bound demo storage, not traffic or availability. It is not a production service. Docker respects the provider PORT, uses one worker and suppresses raw access logs that would otherwise contain private tracking references. Platform/proxy logs must also be checked before release.

A draft `render.yaml` defines one free Docker web service, no paid resources, no persistent disk and manual deploys. Connect Render to this repository only, review the proposed plan, and supply private admin and staff credentials directly in its environment settings (never in chat or Git). Do not provide payment details or upgrade. The preview uses disposable SQLite; free Render instances lose local changes on spin-down/restart. If a real public report must persist, this setup is unsuitable. The startup validates credentials and HTTPS configuration but does not prove external TLS. Once deployed, verify the exact URL, login with distinct browser contexts, resident submission and tracking, staff claim/status, notice publishing, and public health/asset probes. No public host is provisioned by committing this file. Further release gates: public HTTPS smoke, host log and rate-limit review, retention/reset, physical mobile/screen-reader and broader monitoring.

Reference: https://render.com/docs/free and https://render.com/docs/blueprint-spec .

## Monitoring incident lifecycle (December 30, 2026)

Each operator scan records one open incident per failing public path and trusted origin. Repeated failures increment the incident's count, not its alert count. A successful check resolves that incident and captures one recovery alert. Both transitions are stored atomically with the scan and visible to the administrator; the local recipient is the configured administrator username `admin`. No email, webhook or external delivery occurs. Resolved history retains the latest 100 incidents; open incidents are not removed by retention. Removing an asset from the page does not prove it was repaired: an unobserved path stays open. The history starts with scans after this update; older scans are not retroactively converted. The test fixture returns HTTP 404 twice for the Parks service image, restores it, then checks that only one failure and one recovery were captured and staff cannot read them. Independent scheduled public checks remain a deployment follow-up.

## Fictional service-guide lookup (December 29, 2026)

Residents can browse /guide or request a published excerpt on the Services page. The lookup matches normalized topic phrases against eight versioned fictional sections, returns verbatim text with a direct section link, and abstains on zero or multiple topic matches. This is conservative extractive retrieval, not a generative LLM or comprehensive municipal policy search. Try "blocked storm drain" or "missed collection"; verify the linked source. Try an unrelated or mixed-topic question and expect a fallback. No real fees, dates or personal data. Tests verify all section links and mobile Chromium lookup. Follow-ups: broader paraphrase evaluation, actual assistive technology checks, and more source documents when needed.

## Bounded public link and anchor inspection (December 29, 2026)

The operator scan now includes /guide and inspects the two shipped public HTML pages for broken same-page anchors and linked public CSS, JavaScript, image and font resources (up to 24 additional static paths). Known public paths are checked; unexpected local paths or query-bearing links mark the page as unexpected_link without requesting or recording the suspect target. External links are not followed; cross-page fragments are now checked between the two fixed public pages; JavaScript-created links and full accessibility auditing remain out of scope. Scan twice after fixing a missing linked asset to see its repair flag. Regression tests exercise a real HTTP 404, broken anchor, repair and an unsafe tracking link that must not be fetched. The live-app browser and Docker probes cover seven fixed endpoints. Follow-up: independent scheduled public probes after an HTTPS host is available.

## Service directory images (December 29, 2026)

Each department has an original AI-generated scene of fictional Northhaven. The six local WebP files in `static/services/` load lazily. Each button keeps its text and works without the image. The images are decorative, so their empty alt text avoids repeating the department name to screen readers.

The site scanner discovers all six image paths in the HTML template alongside the seven fixed routes. The browser test decodes every image at a phone viewport and checks keyboard selection. For a manual fallback check, block one image request, reload the homepage and open that department from its text.

## Mobile directory-first navigation (December 30, 2026)

Active notices precede the compact hero; the six service cards follow it. Keyboard shortcuts focus the directory or open the full guide. Haven now floats independently of the page layout. On phones, decorative images sit beside readable card text rather than occupying full-width rows. The browser regression checks a 375px viewport with and without a published notice, heading focus, Tab to the first service card and horizontal overflow. Physical-device and screen-reader checks remain open.
