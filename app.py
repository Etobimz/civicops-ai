"""CivicOps AI: fictional municipal services and website operations demo."""
import mimetypes
import os, secrets, sqlite3, time, hmac, hashlib, json, re
from contextlib import contextmanager
from pathlib import Path
from datetime import datetime, timezone
from fastapi import FastAPI, HTTPException, Request, Response, Query
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse, HTMLResponse
from pydantic import BaseModel, Field
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from site_probe import recent_checks, recent_incidents, validate_origin
from service_guide import find_excerpt, guide_html, matching_articles

ROOT = Path(__file__).parent
DB = os.getenv("CIVIC_DB", str(ROOT / "civic.db"))
ADMIN_PASSWORD = os.getenv("CIVIC_ADMIN_PASSWORD", "")
DISPOSABLE_DEMO = os.getenv("CIVIC_DISPOSABLE_DEMO") == "1"
DEMO_REQUEST_LIMIT = 500
DEMO_METRIC_LIMIT = 5000
DEMO_SUBMISSION_LIMIT = 10
DEMO_SUBMISSION_WINDOW = 300
SESSION_SECONDS = 3600
LOGIN_WINDOW = 300
MAX_FAILURES = 5
BOOT_TIME = time.monotonic()
SERVICES = [
    {"id":"roads","name":"Roads & sidewalks","description":"Report potholes, damaged sidewalks, snow or street lighting.","icon":"road"},
    {"id":"waste","name":"Waste & recycling","description":"Report missed collection, request a bin or find recycling information.","icon":"waste"},
    {"id":"parks","name":"Parks & recreation","description":"Report playground damage, park maintenance or facility concerns.","icon":"park"},
    {"id":"water","name":"Water & drainage","description":"Report water leaks, flooding or drainage problems.","icon":"water"},
    {"id":"permits","name":"Permits & planning","description":"Ask about construction permits, renovations or zoning.","icon":"permit"},
    {"id":"general","name":"General inquiries","description":"Get help with other municipal services.","icon":"help"},
]
# One catalogue drives both the resident form and server validation.
# Only reports requiring an on-site visit ask for a fictional location.
ISSUES = {
    "roads": {
        "pothole": ("Pothole", "Enter an intersection or nearby landmark for the pothole."),
        "streetlight": ("Streetlight outage", "Enter the nearest intersection or pole number."),
    },
    "waste": {
        "missed_pickup": ("Missed collection", "Enter the collection block or a nearby landmark."),
        "collection_schedule": ("Collection schedule", None),
    },
    "parks": {
        "playground": ("Damaged playground", "Enter the park name and play area."),
        "park_maintenance": ("Park maintenance", "Enter the park name and nearest landmark."),
    },
    "water": {
        "blocked_drain": ("Blocked storm drain", "Enter the nearest intersection or landmark."),
        "water_leak": ("Water leak", "Enter the street and nearest landmark."),
    },
    "permits": {
        "renovation": ("Renovation permit question", None),
        "zoning": ("Zoning question", None),
    },
    "general": {
        "office_hours": ("Office hours", None),
        "service_help": ("Help finding a service", None),
    },
}

def load_accounts():
    # Staff credentials are provisioned outside the app, never in the repository.
    accounts = {}
    if ADMIN_PASSWORD:
        accounts["admin"] = {"password": ADMIN_PASSWORD, "role": "admin", "department": None}
    staff = json.loads(os.getenv("CIVIC_STAFF_ACCOUNTS", "{}"))
    if not isinstance(staff, dict):
        raise ValueError("CIVIC_STAFF_ACCOUNTS must be a JSON object")
    departments = {service["id"] for service in SERVICES}
    for username, config in staff.items():
        if (username == "admin" or not re.fullmatch(r"[a-zA-Z0-9._-]{1,64}", username)
                or not isinstance(config, dict)
                or not isinstance(config.get("password"), str) or not config["password"]
                or config.get("department") not in departments):
            raise ValueError("Invalid staff account configuration")
        accounts[username] = {"password": config["password"], "role": "staff",
                              "department": config["department"]}
    return accounts

def configured_origin():
    return os.getenv("CIVIC_PUBLIC_ORIGIN") or (os.getenv("RENDER_EXTERNAL_URL") if DISPOSABLE_DEMO else None)


def validate_demo_config(accounts, origin, secure_cookie):
    # Fail closed rather than publish an insecure browser administration flow.
    if not origin or not origin.startswith("https://") or validate_origin(origin) != origin:
        raise ValueError("Disposable demo requires an exact HTTPS public origin.")
    if secure_cookie != "1":
        raise ValueError("Disposable demo requires secure session cookies.")
    passwords = [account["password"] for account in accounts.values()]
    if ("admin" not in accounts or not any(account["role"] == "staff" for account in accounts.values())
            or any(len(password) < 16 for password in passwords)
            or len(set(passwords)) != len(passwords)):
        raise ValueError("Configure distinct passwords of at least 16 characters for administrator and staff.")


ACCOUNTS = load_accounts()
if DISPOSABLE_DEMO:
    validate_demo_config(ACCOUNTS, configured_origin(), os.getenv("CIVIC_SECURE_COOKIE"))
EXAMPLES = {
    "roads": ["pothole in the road", "broken street light", "sidewalk ice snow", "traffic signal not working", "cracked pavement", "street needs plowing"],
    "waste": ["garbage was not collected", "missed recycling pickup", "broken waste bin", "trash collection schedule", "compost cart missing", "rubbish on curb"],
    "parks": ["broken playground swing", "park grass needs mowing", "damaged park bench", "recreation centre", "tree branch in park", "sports field maintenance"],
    "water": ["water leak", "flooded basement drainage", "storm drain blocked", "water pressure low", "burst water pipe", "standing water flooding"],
    "permits": ["building permit", "renovation approval", "zoning restriction", "construction application", "garage permit", "planning development"],
    "general": ["contact customer service", "general question", "where do I get help", "office opening hours", "city inquiry", "need assistance"],
}
texts, labels = zip(*[(t, c) for c, ts in EXAMPLES.items() for t in ts])
MODEL = make_pipeline(TfidfVectorizer(ngram_range=(1,2)), LogisticRegression(max_iter=500)).fit(texts,labels)
app = FastAPI(title="CivicOps AI", version="0.1.0")
# Slim container images may lack the OS media type table for WebP.
mimetypes.add_type("image/webp", ".webp")
app.mount("/static", StaticFiles(directory=ROOT/"static"), name="static")

@contextmanager
def db():
    con=sqlite3.connect(DB, timeout=5)
    con.row_factory=sqlite3.Row
    con.execute("PRAGMA foreign_keys=ON")
    try:
        con.execute("CREATE TABLE IF NOT EXISTS requests (id TEXT PRIMARY KEY, category TEXT, description TEXT, status TEXT, created TEXT)")
        con.execute("""CREATE TABLE IF NOT EXISTS request_workflow (
            request_id TEXT PRIMARY KEY REFERENCES requests(id) ON DELETE CASCADE,
            assignee TEXT, revision INTEGER NOT NULL)""")
        con.execute("""CREATE TABLE IF NOT EXISTS request_details (
            request_id TEXT PRIMARY KEY REFERENCES requests(id) ON DELETE CASCADE,
            issue_type TEXT NOT NULL, incident_location TEXT NOT NULL)""")
        con.execute("""CREATE TABLE IF NOT EXISTS department_changes (
            request_id TEXT NOT NULL REFERENCES requests(id) ON DELETE CASCADE,
            revision INTEGER NOT NULL, previous TEXT NOT NULL, destination TEXT NOT NULL,
            actor TEXT NOT NULL, reason TEXT NOT NULL, changed_at TEXT NOT NULL,
            PRIMARY KEY (request_id, revision))""")
        con.execute("CREATE TABLE IF NOT EXISTS submission_keys (key_hash BLOB PRIMARY KEY, payload_hash BLOB NOT NULL, request_id TEXT NOT NULL)")
        con.execute("CREATE TABLE IF NOT EXISTS metrics (id INTEGER PRIMARY KEY, path TEXT, status INTEGER, ms REAL, created TEXT)")
        con.execute("CREATE TABLE IF NOT EXISTS account_sessions (token_hash BLOB PRIMARY KEY, username TEXT NOT NULL, binding BLOB NOT NULL, expires INTEGER NOT NULL)")
        con.execute("CREATE TABLE IF NOT EXISTS login_limits (client BLOB PRIMARY KEY, failures INTEGER NOT NULL, until INTEGER NOT NULL)")
        con.execute("CREATE TABLE IF NOT EXISTS submission_limits (client BLOB PRIMARY KEY, accepted INTEGER NOT NULL, until INTEGER NOT NULL)")
        con.execute("""CREATE TABLE IF NOT EXISTS notice_versions (
            id INTEGER PRIMARY KEY, title TEXT NOT NULL, body TEXT NOT NULL,
            expires_at INTEGER NOT NULL, actor TEXT NOT NULL, created TEXT NOT NULL)""")
        con.execute("""CREATE TABLE IF NOT EXISTS notice_state (
            singleton INTEGER PRIMARY KEY CHECK(singleton=1),
            draft_id INTEGER REFERENCES notice_versions(id),
            live_id INTEGER REFERENCES notice_versions(id), revision INTEGER NOT NULL)""")
        con.execute("""CREATE TABLE IF NOT EXISTS notice_publications (
            revision INTEGER PRIMARY KEY, version_id INTEGER REFERENCES notice_versions(id),
            action TEXT NOT NULL, actor TEXT NOT NULL, created TEXT NOT NULL)""")
        yield con
        con.commit()
    finally: con.close()

def now(): return datetime.now(timezone.utc).isoformat()
def token_hash(token):
    return hashlib.sha256(token.encode()).digest()

def credential_binding(username, account, token):
    # A credential or scope change invalidates old sessions without storing the raw token.
    message = json.dumps([username, account["role"], account["department"], token]).encode()
    return hmac.digest(account["password"].encode(), message, "sha256")

def authorized(req, admin_only=False):
    token = req.cookies.get("civic_session")
    if token:
        with db() as con:
            row = con.execute("SELECT username, binding, expires FROM account_sessions WHERE token_hash=?",
                              (token_hash(token),)).fetchone()
        if row and row["expires"] > time.time():
            username = row["username"]
            account = ACCOUNTS.get(username)
            if account and hmac.compare_digest(row["binding"], credential_binding(username, account, token)):
                req.state.session_expiry = row["expires"]
                if admin_only and account["role"] != "admin":
                    raise HTTPException(403, "Administrator permission required.")
                return {"username": username, "role": account["role"], "department": account["department"]}
    raise HTTPException(401, "Sign-in required.")

@app.middleware("http")
async def measure(request:Request, call_next):
    start=time.monotonic()
    # Browser writes to the cookie-authenticated administration API must originate
    # from this exact site (not merely a sibling subdomain). Non-browser clients
    # without browser provenance headers still need normal authentication.
    if request.url.path.startswith("/api/admin/") and request.method not in ("GET", "HEAD", "OPTIONS"):
        expected = configured_origin() or f"{request.url.scheme}://{request.url.netloc}"
        origin = request.headers.get("origin")
        site = request.headers.get("sec-fetch-site")
        if (origin is not None and origin != expected) or (site is not None and site not in ("same-origin", "none")):
            from fastapi.responses import JSONResponse
            return JSONResponse({"detail": "Cross-origin administrative write rejected."}, status_code=403,
                                headers={"Cache-Control": "no-store"})
    response=await call_next(request)
    response.headers['Referrer-Policy'] = 'no-referrer'
    response.headers['X-Content-Type-Options'] = 'nosniff'
    if request.url.path.startswith("/api/admin/"):
        response.headers["Cache-Control"] = "no-store"
        if hasattr(request.state, "session_expiry"):
            response.headers["X-Session-Seconds"] = str(max(0, request.state.session_expiry - time.time()))
    if request.url.path == "/api/requests" or request.url.path.startswith("/api/requests/"):
        response.headers["Cache-Control"] = "no-store"
    if request.url.path.startswith("/api/") and request.url.path not in ("/api/admin/metrics",):
        route = request.scope.get("route")
        path = getattr(route, "path", None) or "/api/(unmatched)"
        with db() as con:
            con.execute("INSERT INTO metrics(path,status,ms,created) VALUES (?,?,?,?)",
                        (path,response.status_code,round((time.monotonic()-start)*1000,2),now()))
            if DISPOSABLE_DEMO:
                con.execute("DELETE FROM metrics WHERE id <= COALESCE((SELECT id FROM metrics ORDER BY id DESC LIMIT 1 OFFSET ?),0)",
                            (DEMO_METRIC_LIMIT,))
    return response

@app.get("/")
def home(): return FileResponse(ROOT/"static/index.html")
@app.get("/api/health")
def health():
    with db() as con: con.execute("SELECT 1")
    return {"status":"ok","database":"ok","process_uptime_seconds":int(time.monotonic()-BOOT_TIME)}
@app.get("/api/services")
def services():
    return [
        {**service, "issues": [
            {"id": key, "label": label, "location_prompt": prompt}
            for key, (label, prompt) in ISSUES[service["id"]].items()
        ]}
        for service in SERVICES
    ]

class TextInput(BaseModel): text:str=Field(min_length=3,max_length=500)
@app.get("/guide", response_class=HTMLResponse)
def public_guide():
    return guide_html()

@app.post("/api/guide/lookup")
def guide_lookup(data: TextInput, response: Response):
    response.headers["Cache-Control"] = "no-store"
    return find_excerpt(data.text)

@app.post("/api/assistant")
def assistant(data:TextInput):
    vector=MODEL[0].transform([data.text])
    if vector.nnz==0:
        return {"category":"general","message":"I couldn't confidently match this to a service. Please choose General inquiries or select a service manually.","method":"TF-IDF + logistic regression"}
    probabilities=MODEL.predict_proba([data.text])[0]
    category=str(MODEL.classes_[probabilities.argmax()])
    s=next(s for s in SERVICES if s["id"]==category)
    return {"category":category,"message":f"Suggested service: {s['name']}. {s['description']} Please verify the category before submitting.","method":"TF-IDF + logistic regression"}

@app.post("/api/haven")
def haven(data: TextInput, response: Response):
    """Read-only first turn. Follow-up choices stay in the current browser tab."""
    response.headers["Cache-Control"] = "no-store"
    topics = [article[0] for article in matching_articles(data.text)]
    # Never treat an explicit emergency or tracking question as a new case.
    if "emergency" in topics:
        return {"intent": "emergency", "guide": find_excerpt("emergency")}
    if "tracking" in topics or re.search(r"\btrack (my |a |an )?(report|complaint|case)\b", data.text, re.I):
        return {"intent": "tracking", "guide": find_excerpt("tracking reference")}
    if len(topics) > 1:
        return {"intent": "clarify", "choices": topics}

    guide = find_excerpt(data.text)
    if topics:
        return {"intent": "service", "category": topics[0], "guide": guide}

    # Discard matches driven only by filler words in the small training set.
    words = set(MODEL[0].build_analyzer()(data.text))
    signal = words.intersection(MODEL[0].vocabulary_) - {
        "in", "the", "in the", "was", "not", "was not", "where", "do", "get",
        "where do", "do get", "needs", "on", "is", "working", "not working",
    }
    if not signal:
        return {"intent": "clarify", "choices": []}
    return {"intent": "service", "category": assistant(data)["category"], "guide": guide}


class NewRequest(BaseModel):
    category:str
    description:str=Field(max_length=500)
    issue_type: str | None = Field(default=None, max_length=32)
    incident_location: str | None = Field(default=None, max_length=160)

def report_field_error(field, message):
    raise HTTPException(422, [{"loc": ["body", field], "msg": message}])

@app.post("/api/requests", status_code=201)
def create(data:NewRequest, request: Request):
    if data.category not in {s["id"] for s in SERVICES}: raise HTTPException(400,"Unknown category")
    description = data.description.strip()
    if len(description) < 8:
        raise HTTPException(422, "Describe the issue in at least 8 characters, excluding surrounding spaces.")
    issue_type = (data.issue_type or "").strip() or None
    location = (data.incident_location or "").strip() or None
    choices = ISSUES[data.category]
    if issue_type and issue_type not in choices:
        report_field_error("issue_type", "Choose a valid issue type for this department.")
    prompt = choices[issue_type][1] if issue_type else None
    if prompt and not location:
        report_field_error("incident_location", prompt)
    if location and not prompt:
        report_field_error("incident_location", "This request does not need a location.")
    # A random key identifies one submission attempt, not one description.
    # The key is optional for compatibility with existing API clients.
    key = request.headers.get("Idempotency-Key")
    if key is not None and not re.fullmatch(r"[A-Za-z0-9_-]{22,128}", key):
        raise HTTPException(400, "Invalid submission key.")
    key_hash = token_hash(key) if key is not None else None
    # Preserve the legacy fingerprint for reports without structured details.
    payload = [data.category, description]
    if issue_type is not None:
        payload.extend([issue_type, location])
    payload_hash = token_hash(json.dumps(payload, ensure_ascii=False))
    with db() as con:
        # Serialize the check and insert, even for concurrent requests/workers.
        con.execute("BEGIN IMMEDIATE")
        if key_hash is not None:
            previous = con.execute("SELECT payload_hash, request_id FROM submission_keys WHERE key_hash=?",
                                   (key_hash,)).fetchone()
            if previous:
                if not hmac.compare_digest(previous["payload_hash"], payload_hash):
                    raise HTTPException(409, "This submission key belongs to a different report. Start a new submission.")
                if not con.execute("SELECT 1 FROM requests WHERE id=?", (previous["request_id"],)).fetchone():
                    raise HTTPException(409, "This report is no longer available. Start a new submission.")
                return {"id": previous["request_id"], "status": "Submitted"}
        # Check the capacity only after replay recovery, so a saved receipt
        # remains recoverable when the demo fills up.
        if DISPOSABLE_DEMO and con.execute("SELECT COUNT(*) FROM requests").fetchone()[0] >= DEMO_REQUEST_LIMIT:
            raise HTTPException(503, "This fictional demo is full. Your details are still available; try again after the operator resets it.")
        if DISPOSABLE_DEMO:
            # Count only new accepted reports, not lost-response replays or invalid input.
            # Use the trusted ASGI peer address; never trust arbitrary forwarded headers.
            host = request.client.host if request.client else "unknown"
            client = hmac.digest(ADMIN_PASSWORD.encode(), b"submission:" + host.encode(), "sha256")
            current = int(time.time())
            con.execute("DELETE FROM submission_limits WHERE until<=?", (current,))
            limit = con.execute("SELECT accepted,until FROM submission_limits WHERE client=?", (client,)).fetchone()
            if limit and limit["accepted"] >= DEMO_SUBMISSION_LIMIT:
                raise HTTPException(429, "Too many new demo reports. Your details are still available; try again in a few minutes.",
                                    headers={"Retry-After": str(limit["until"] - current)})
            con.execute("""INSERT INTO submission_limits VALUES (?,1,?)
                ON CONFLICT(client) DO UPDATE SET accepted=accepted+1""",
                (client,current+DEMO_SUBMISSION_WINDOW))
        rid = secrets.token_urlsafe(14)
        con.execute("INSERT INTO requests VALUES (?,?,?,?,?)",
                    (rid, data.category, description, "Submitted", now()))
        if issue_type is not None:
            con.execute("INSERT INTO request_details VALUES (?,?,?)", (rid, issue_type, location or ""))
        if key_hash is not None:
            con.execute("INSERT INTO submission_keys VALUES (?,?,?)", (key_hash, payload_hash, rid))
    return {"id":rid,"status":"Submitted"}
@app.get("/api/requests/{rid}")
def track(rid:str):
    with db() as con: row=con.execute("SELECT id,category,status,created FROM requests WHERE id=?",(rid,)).fetchone()
    if not row: raise HTTPException(404,"Request not found")
    return dict(row)

class Login(BaseModel):
    password: str
    username: str = "admin"
@app.post("/api/admin/login")
def login(data: Login, request: Request, response: Response):
    if not ACCOUNTS:
        raise HTTPException(503, "Staff access is not configured.")
    host = request.client.host if request.client else "unknown"
    client = hashlib.sha256(host.encode()).digest()
    with db() as con:
        # Serialize the check and increment across simultaneous attempts.
        con.execute("BEGIN IMMEDIATE")
        current = int(time.time())
        con.execute("DELETE FROM login_limits WHERE until<=?", (current,))
        con.execute("DELETE FROM account_sessions WHERE expires<=?", (current,))
        limit = con.execute("SELECT failures, until FROM login_limits WHERE client=?", (client,)).fetchone()
        if limit and limit["failures"] >= MAX_FAILURES:
            raise HTTPException(429, "Too many attempts. Try again in a few minutes.",
                                headers={"Retry-After": str(limit["until"] - current)})
        account = ACCOUNTS.get(data.username)
        valid = bool(account) and hmac.compare_digest(data.password.encode(), account["password"].encode())
        if valid:
            con.execute("DELETE FROM login_limits WHERE client=?", (client,))
            previous = request.cookies.get("civic_session")
            if previous:
                con.execute("DELETE FROM account_sessions WHERE token_hash=?", (token_hash(previous),))
            token = secrets.token_urlsafe(32)
            con.execute("INSERT INTO account_sessions VALUES (?,?,?,?)",
                        (token_hash(token), data.username, credential_binding(data.username, account, token), current + SESSION_SECONDS))
        else:
            con.execute("""INSERT INTO login_limits VALUES (?, 1, ?)
                           ON CONFLICT(client) DO UPDATE SET failures=failures+1""",
                        (client, current + LOGIN_WINDOW))
    # Commit the failure count before returning the error.
    if not valid:
        raise HTTPException(401, "Incorrect username or password")
    response.set_cookie("civic_session", token, httponly=True, samesite="strict",
                        secure=os.getenv("CIVIC_SECURE_COOKIE") == "1", max_age=SESSION_SECONDS)
    return {"ok": True}

@app.post("/api/admin/logout")
def logout(request: Request, response: Response):
    token = request.cookies.get("civic_session")
    if token:
        with db() as con:
            con.execute("DELETE FROM account_sessions WHERE token_hash=?", (token_hash(token),))
    response.delete_cookie("civic_session")
    return {"ok":True}
@app.get("/api/admin/session")
def current_session(request: Request):
    return authorized(request)

@app.get("/api/admin/requests")
def admin_requests(request: Request, before: int | None = Query(None, ge=1, le=2**63 - 1),
                   limit: int = Query(50, ge=1, le=100),
                   snapshot: int | None = Query(None, ge=0, le=2**63 - 1)):
    identity = authorized(request)
    where, params = [], []
    if identity["role"] == "staff":
        where.append("requests.category=?")
        params.append(identity["department"])
    with db() as con:
        # Freeze the newest visible row for this traversal, including Previous.
        # Scope the initial snapshot to the authenticated account.
        if snapshot is None:
            initial = "SELECT COALESCE(MAX(rowid),0) FROM requests"
            if where:
                initial += " WHERE " + " AND ".join(where)
            snapshot = con.execute(initial, params).fetchone()[0]
        where.append("rowid<=?")
        params.append(snapshot)
        if before is not None:
            where.append("rowid<?")
            params.append(before)
        query = """SELECT requests.rowid AS sequence, id, category, description, status, created,
                                                    w.assignee, COALESCE(w.revision,0) AS revision,
                          d.issue_type, NULLIF(d.incident_location, '') AS incident_location
                   FROM requests LEFT JOIN request_workflow w ON w.request_id=requests.id
                   LEFT JOIN request_details d ON d.request_id=requests.id"""
        # Qualify rowid because the workflow table also has a rowid.
        where = [clause.replace("rowid", "requests.rowid") for clause in where]
        query += " WHERE " + " AND ".join(where) + " ORDER BY requests.rowid DESC LIMIT ?"
        rows = [dict(r) for r in con.execute(query, (*params, limit + 1))]
    next_before = rows[limit - 1]["sequence"] if len(rows) > limit else None
    items = rows[:limit]
    for item in items:
        del item["sequence"]
    assignees = [{"username": username, "department": account["department"]}
                 for username, account in sorted(ACCOUNTS.items()) if account["role"] == "staff"]
    return {"items": items, "next_before": next_before, "snapshot": snapshot,
            "assignees": assignees if identity["role"] == "admin" else []}

class RevisionUpdate(BaseModel):
    expected_revision: int = Field(ge=0, le=2**63-2)

class StatusUpdate(RevisionUpdate):
    status: str

class AssignmentUpdate(RevisionUpdate):
    assignee: str | None = Field(max_length=64)

def workflow_row(con, rid, identity):
    # Caller holds the write transaction; do not disclose other departments.
    row = con.execute("""SELECT requests.category, w.assignee, COALESCE(w.revision,0) AS revision
                         FROM requests LEFT JOIN request_workflow w ON w.request_id=requests.id
                         WHERE requests.id=?""", (rid,)).fetchone()
    if not row or (identity["role"] == "staff" and row["category"] != identity["department"]):
        raise HTTPException(404, "Request not found")
    return row

def check_revision(row, expected):
    if row["revision"] != expected:
        raise HTTPException(409, "This request changed since you opened it. Refresh and try again.")

def save_workflow(con, rid, assignee, revision):
    con.execute("""INSERT INTO request_workflow VALUES (?,?,?)
                   ON CONFLICT(request_id) DO UPDATE SET assignee=excluded.assignee, revision=excluded.revision""",
                (rid, assignee, revision))

class DepartmentChange(RevisionUpdate):
    category: str
    reason: str = Field(max_length=240)

@app.patch("/api/admin/requests/{rid}/department")
def transfer(rid: str, data: DepartmentChange, request: Request):
    identity = authorized(request, admin_only=True)
    reason = data.reason.strip()
    if not reason:
        raise HTTPException(422, "Enter a reason for this correction.")
    if data.category not in ISSUES:
        raise HTTPException(400, "Choose a valid destination department.")
    with db() as con:
        con.execute("BEGIN IMMEDIATE")
        row = workflow_row(con, rid, identity)
        check_revision(row, data.expected_revision)
        if row["category"] == data.category:
            raise HTTPException(400, "Choose a different department.")
        revision = row["revision"] + 1
        # The original reported issue, submission key and status stay intact.
        con.execute("UPDATE requests SET category=? WHERE id=?", (data.category, rid))
        save_workflow(con, rid, None, revision)
        con.execute("""INSERT INTO department_changes
                       (request_id, revision, previous, destination, actor, reason, changed_at)
                       VALUES (?,?,?,?,?,?,?)""",
                    (rid, revision, row["category"], data.category, identity["username"], reason, now()))
    return {"ok": True, "revision": revision}

@app.get("/api/admin/requests/{rid}/department-history")
def department_history(rid: str, request: Request):
    identity = authorized(request, admin_only=True)
    with db() as con:
        workflow_row(con, rid, identity)
        return [dict(row) for row in con.execute(
            """SELECT revision, previous, destination, actor, reason, changed_at
               FROM department_changes WHERE request_id=? ORDER BY revision DESC""", (rid,))]

@app.patch("/api/admin/requests/{rid}/assignment")
def assign(rid: str, data: AssignmentUpdate, request: Request):
    identity = authorized(request)
    with db() as con:
        con.execute("BEGIN IMMEDIATE")
        row = workflow_row(con, rid, identity)
        check_revision(row, data.expected_revision)
        if identity["role"] == "staff":
            username = identity["username"]
            # Staff can claim an unassigned case or release their own, not
            # assign it to a colleague or take over another person's case.
            if not ((data.assignee == username and row["assignee"] is None)
                    or (data.assignee is None and row["assignee"] == username)):
                raise HTTPException(403, "You can only claim an unassigned case or release your own.")
        if data.assignee is not None:
            account = ACCOUNTS.get(data.assignee)
            if not account or account["role"] != "staff" or account["department"] != row["category"]:
                raise HTTPException(400, "Choose a configured staff account in this department.")
        revision = row["revision"] + 1
        save_workflow(con, rid, data.assignee, revision)
    return {"ok": True, "revision": revision}

@app.patch("/api/admin/requests/{rid}")
def update(rid: str, data: StatusUpdate, request: Request):
    identity = authorized(request)
    if data.status not in ["Submitted", "In progress", "Resolved"]:
        raise HTTPException(400, "Invalid status")
    with db() as con:
        con.execute("BEGIN IMMEDIATE")
        row = workflow_row(con, rid, identity)
        check_revision(row, data.expected_revision)
        if identity["role"] == "staff" and row["assignee"] != identity["username"]:
            raise HTTPException(403, "Claim this request before updating its status.")
        con.execute("UPDATE requests SET status=? WHERE id=?", (data.status, rid))
        revision = row["revision"] + 1
        save_workflow(con, rid, row["assignee"], revision)
    return {"ok": True, "revision": revision}
@app.get("/api/admin/metrics")
def metrics(request:Request):
    authorized(request, admin_only=True)
    with db() as con:
        summary=dict(con.execute("SELECT COUNT(*) AS total, COALESCE(ROUND(AVG(ms),1),0) AS avg_ms, COALESCE(SUM(CASE WHEN status>=500 THEN 1 ELSE 0 END),0) AS errors FROM metrics").fetchone())
        recent=[dict(r) for r in con.execute("SELECT path,status,ms,created FROM metrics ORDER BY id DESC LIMIT 15")]
        # Older databases contain literal paths. Never return those to the dashboard.
        known_paths = {route.path for route in app.routes}
        for row in recent:
            if row["path"].startswith("/api/admin/requests/"):
                row["path"] = "/api/admin/requests/{rid}"
            elif row["path"].startswith("/api/requests/"):
                row["path"] = "/api/requests/{rid}"
            elif row["path"] not in known_paths:
                row["path"] = "/api/(unmatched)"
        counts=[dict(r) for r in con.execute("SELECT status, COUNT(*) AS count FROM requests GROUP BY status")]
        workload = [dict(r) for r in con.execute("""
            SELECT category, COUNT(*) AS open_count,
                   SUM(CASE WHEN w.assignee IS NULL THEN 1 ELSE 0 END) AS unassigned
            FROM requests LEFT JOIN request_workflow w ON requests.id=w.request_id
            WHERE status != 'Resolved' GROUP BY category""")]
        checks = recent_checks(con)
        incidents = recent_incidents(con)
    return {**summary,"disposable_demo":DISPOSABLE_DEMO,"site_checks":checks,"site_incidents":incidents,"workload":workload,"recent":recent,"request_counts":counts,"uptime_seconds":int(time.monotonic()-BOOT_TIME)}


# A single prominent homepage notice, with immutable drafts and publication history.
# Only administrators can edit it; all published content is explicitly fictional.
def notice_state(con):
    row = con.execute("SELECT draft_id, live_id, revision FROM notice_state WHERE singleton=1").fetchone()
    return dict(row) if row else {"draft_id": None, "live_id": None, "revision": 0}

def notice_version(con, version_id):
    row = con.execute("SELECT * FROM notice_versions WHERE id=?", (version_id,)).fetchone()
    return dict(row) if row else None

def check_notice_revision(state, expected_revision):
    if state["revision"] != expected_revision:
        raise HTTPException(409, "The notice changed. Refresh before editing.")

def save_notice_state(con, draft, live, revision):
    con.execute("""INSERT INTO notice_state VALUES (1,?,?,?)
                   ON CONFLICT(singleton) DO UPDATE SET draft_id=excluded.draft_id,
                   live_id=excluded.live_id, revision=excluded.revision""",
                (draft, live, revision))

@app.get("/api/notice")
def public_notice(response: Response):
    response.headers["Cache-Control"] = "no-store"
    with db() as con:
        version = notice_version(con, notice_state(con)["live_id"])
    if not version or version["expires_at"] <= time.time():
        return None
    return {key: version[key] for key in ("title", "body", "expires_at")}

@app.get("/api/admin/notice")
def admin_notice(request: Request):
    authorized(request, admin_only=True)
    with db() as con:
        state = notice_state(con)
        history = [dict(row) for row in con.execute("""
            SELECT p.revision, p.action, p.actor, p.created, p.version_id,
                   v.title, v.body, v.expires_at
            FROM notice_publications p LEFT JOIN notice_versions v ON v.id=p.version_id
            ORDER BY p.revision DESC LIMIT 20""")]
        return {"revision": state["revision"], "draft": notice_version(con,state["draft_id"]),
                "live": notice_version(con,state["live_id"]), "history": history}

class NoticeDraft(BaseModel):
    expected_revision: int = Field(ge=0)
    title: str = Field(max_length=120)
    body: str = Field(max_length=1200)
    expires_at: int

@app.post("/api/admin/notice/draft")
def draft_notice(data: NoticeDraft, request: Request):
    identity = authorized(request, admin_only=True)
    title, body = data.title.strip(), data.body.strip()
    if not title or not body:
        raise HTTPException(422, "Enter a notice title and message.")
    if not time.time() < data.expires_at <= time.time() + 90*86400:
        raise HTTPException(422, "Choose an expiry within the next 90 days.")
    with db() as con:
        con.execute("BEGIN IMMEDIATE")
        state = notice_state(con)
        check_notice_revision(state,data.expected_revision)
        draft = con.execute("INSERT INTO notice_versions(title,body,expires_at,actor,created) VALUES (?,?,?,?,?)",
                            (title,body,data.expires_at,identity["username"],now())).lastrowid
        save_notice_state(con,draft,state["live_id"],state["revision"]+1)
    return {"ok":True}

class NoticeAction(BaseModel):
    expected_revision: int = Field(ge=0)
    version_id: int | None = Field(default=None, ge=1)

@app.post("/api/admin/notice/{action}")
def publish_notice(action: str, data: NoticeAction, request: Request):
    identity = authorized(request, admin_only=True)
    if action not in ("publish", "rollback", "withdraw"):
        raise HTTPException(404,"Unknown notice action.")
    with db() as con:
        con.execute("BEGIN IMMEDIATE")
        state = notice_state(con)
        check_notice_revision(state,data.expected_revision)
        if action == "withdraw":
            if state["live_id"] is None:
                raise HTTPException(409,"There is no published notice.")
            version_id = None
        elif action == "publish":
            version_id = state["draft_id"]
            if version_id is None or version_id != data.version_id:
                raise HTTPException(409,"Save and preview the current draft first.")
        else:
            version_id = data.version_id
            if not con.execute("SELECT 1 FROM notice_publications WHERE version_id=? AND action IN ('publish','rollback')",
                               (version_id,)).fetchone():
                raise HTTPException(400,"Choose a previously published version.")
        if version_id is not None:
            version = notice_version(con,version_id)
            if version["expires_at"] <= time.time():
                raise HTTPException(409,"This version expired. Save a new draft with a future expiry.")
            if version_id == state["live_id"]:
                raise HTTPException(409,"This version is already published.")
        revision = state["revision"]+1
        save_notice_state(con,state["draft_id"],version_id,revision)
        con.execute("INSERT INTO notice_publications VALUES (?,?,?,?,?)",
                    (revision,version_id,action,identity["username"],now()))
    return {"ok":True,"revision":revision}
