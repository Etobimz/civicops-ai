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

## Before public deployment
The current app is a local prototype. Replace the shared process-wide admin token with per-user expiring sessions and durable authentication, add rate limiting and CSRF protection, configure HTTPS (including secure cookies), retention/privacy controls and persistent database storage, and test backup/restore and accessibility. Health metrics are observed API calls, not externally measured uptime. No government branding/assets or real personal data are intended. External uptime checks, a CMS, generative AI and the planned public deployment are not yet implemented.
