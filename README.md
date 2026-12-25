# CivicOps AI
A fictional Canadian municipality's public-service portal and private website operations console. Portfolio prototype, not a real government service.

## v0.1
- Six service departments, AI-assisted routing using a local TF-IDF/logistic-regression classifier trained on 36 synthetic examples. No external API required. Suggestions are unvalidated and editable by users; not a generative LLM.
- SQLite-backed service requests, opaque private tracking reference, and status updates.
- Password-protected admin console and real API request counts, average response time, server-error counts and database health.
- Dockerfile, API integration tests, and GitHub Actions workflow for tests on pushes, pull requests and a weekly schedule. No artificial commit generation.

## Unreleased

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

## Proposed four-week release plan
1. Week 1: baseline functionality, UI, CI, GitHub repository, deploy a controlled fictional-data demo.
2. Week 2: real retrieval-based AI assistant with citations, editorial CMS, validation and expanded automated tests.
3. Week 3: accessibility checks, external uptime probes, broken-link checks, operational logs and hardened authentication. Deploy validated candidate.
4. Week 4: final smoke testing, responsive and accessibility review, demo video, documentation and truthful résumé bullets.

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

## Case ownership and concurrent edits (December 25, 2026)
Staff can claim an unassigned request in their department, update its status, and release their own case. Administrators can assign or reassign any case to a configured staff account in the same department, clear ownership, or update status. Residents still see only the public status, not staff names or revision numbers. Existing requests start unassigned at revision 0; the separate workflow table is created automatically.

Every assignment and status change includes the revision from the queue. A SQLite write transaction rejects stale revisions with HTTP 409 rather than overwriting a newer change. The dashboard refreshes after an attempted edit and displays the outcome. API clients must now send `expected_revision` with status changes; this is a deliberate API change. No assignment history or in-app account editor yet.

## Before public deployment
Add administrator-managed individual accounts, CSRF protection, broader rate limits, HTTPS, retention controls and persistent database storage. Test the full mobile browser flow and reload recovery. Test backup, restore and accessibility. Health metrics cover observed API calls. External uptime checks, a CMS, generative AI and public deployment are planned.
