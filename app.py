"""CivicOps AI: fictional municipal services and website operations demo."""
import os, secrets, sqlite3, time, hmac, hashlib
from contextlib import contextmanager
from pathlib import Path
from datetime import datetime, timezone
from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline

ROOT = Path(__file__).parent
DB = os.getenv("CIVIC_DB", str(ROOT / "civic.db"))
ADMIN_PASSWORD = os.getenv("CIVIC_ADMIN_PASSWORD", "")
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
app.mount("/static", StaticFiles(directory=ROOT/"static"), name="static")

@contextmanager
def db():
    con=sqlite3.connect(DB, timeout=5)
    con.row_factory=sqlite3.Row
    try:
        con.execute("CREATE TABLE IF NOT EXISTS requests (id TEXT PRIMARY KEY, category TEXT, description TEXT, status TEXT, created TEXT)")
        con.execute("CREATE TABLE IF NOT EXISTS metrics (id INTEGER PRIMARY KEY, path TEXT, status INTEGER, ms REAL, created TEXT)")
        con.execute("CREATE TABLE IF NOT EXISTS admin_sessions (digest BLOB PRIMARY KEY, expires INTEGER NOT NULL)")
        con.execute("CREATE TABLE IF NOT EXISTS login_limits (client BLOB PRIMARY KEY, failures INTEGER NOT NULL, until INTEGER NOT NULL)")
        yield con
        con.commit()
    finally: con.close()

def now(): return datetime.now(timezone.utc).isoformat()
def session_digest(token):
    # Password changes invalidate existing sessions. Only the browser holds the token.
    return hmac.digest(ADMIN_PASSWORD.encode(), token.encode(), "sha256")

def authorized(req):
    token = req.cookies.get("civic_session")
    if ADMIN_PASSWORD and token:
        with db() as con:
            row = con.execute("SELECT expires FROM admin_sessions WHERE digest=?",
                              (session_digest(token),)).fetchone()
            if row and row["expires"] > time.time():
                req.state.session_expiry = row["expires"]
                return
    raise HTTPException(401, "Administrator sign-in required.")

@app.middleware("http")
async def measure(request:Request, call_next):
    start=time.monotonic()
    response=await call_next(request)
    if request.url.path.startswith("/api/admin/"):
        response.headers["Cache-Control"] = "no-store"
        if hasattr(request.state, "session_expiry"):
            response.headers["X-Session-Seconds"] = str(max(0, request.state.session_expiry - time.time()))
    if request.url.path.startswith("/api/") and request.url.path not in ("/api/admin/metrics",):
        route = request.scope.get("route")
        path = getattr(route, "path", None) or "/api/(unmatched)"
        with db() as con:
            con.execute("INSERT INTO metrics(path,status,ms,created) VALUES (?,?,?,?)",
                        (path,response.status_code,round((time.monotonic()-start)*1000,2),now()))
    return response

@app.get("/")
def home(): return FileResponse(ROOT/"static/index.html")
@app.get("/api/health")
def health():
    with db() as con: con.execute("SELECT 1")
    return {"status":"ok","database":"ok","process_uptime_seconds":int(time.monotonic()-BOOT_TIME)}
@app.get("/api/services")
def services(): return SERVICES

class TextInput(BaseModel): text:str=Field(min_length=3,max_length=500)
@app.post("/api/assistant")
def assistant(data:TextInput):
    vector=MODEL[0].transform([data.text])
    if vector.nnz==0:
        return {"category":"general","message":"I couldn't confidently match this to a service. Please choose General inquiries or select a service manually.","method":"TF-IDF + logistic regression"}
    probabilities=MODEL.predict_proba([data.text])[0]
    category=str(MODEL.classes_[probabilities.argmax()])
    s=next(s for s in SERVICES if s["id"]==category)
    return {"category":category,"message":f"Suggested service: {s['name']}. {s['description']} Please verify the category before submitting.","method":"TF-IDF + logistic regression"}

class NewRequest(BaseModel):
    category:str
    description:str=Field(min_length=8,max_length=500)
@app.post("/api/requests", status_code=201)
def create(data:NewRequest):
    if data.category not in {s["id"] for s in SERVICES}: raise HTTPException(400,"Unknown category")
    rid=secrets.token_urlsafe(14)
    with db() as con: con.execute("INSERT INTO requests VALUES (?,?,?,?,?)",(rid,data.category,data.description,"Submitted",now()))
    return {"id":rid,"status":"Submitted"}
@app.get("/api/requests/{rid}")
def track(rid:str):
    with db() as con: row=con.execute("SELECT id,category,status,created FROM requests WHERE id=?",(rid,)).fetchone()
    if not row: raise HTTPException(404,"Request not found")
    return dict(row)

class Login(BaseModel): password:str
@app.post("/api/admin/login")
def login(data: Login, request: Request, response: Response):
    if not ADMIN_PASSWORD:
        raise HTTPException(503, "Admin access is not configured.")
    host = request.client.host if request.client else "unknown"
    client = hashlib.sha256(host.encode()).digest()
    with db() as con:
        # Serialize the check and increment across simultaneous attempts.
        con.execute("BEGIN IMMEDIATE")
        current = int(time.time())
        con.execute("DELETE FROM login_limits WHERE until<=?", (current,))
        con.execute("DELETE FROM admin_sessions WHERE expires<=?", (current,))
        limit = con.execute("SELECT failures, until FROM login_limits WHERE client=?", (client,)).fetchone()
        if limit and limit["failures"] >= MAX_FAILURES:
            raise HTTPException(429, "Too many attempts. Try again in a few minutes.",
                                headers={"Retry-After": str(limit["until"] - current)})
        valid = hmac.compare_digest(data.password.encode(), ADMIN_PASSWORD.encode())
        if valid:
            con.execute("DELETE FROM login_limits WHERE client=?", (client,))
            previous = request.cookies.get("civic_session")
            if previous:
                con.execute("DELETE FROM admin_sessions WHERE digest=?", (session_digest(previous),))
            token = secrets.token_urlsafe(32)
            con.execute("INSERT INTO admin_sessions VALUES (?,?)",
                        (session_digest(token), current + SESSION_SECONDS))
        else:
            con.execute("""INSERT INTO login_limits VALUES (?, 1, ?)
                           ON CONFLICT(client) DO UPDATE SET failures=failures+1""",
                        (client, current + LOGIN_WINDOW))
    # Commit the failure count before returning the error.
    if not valid:
        raise HTTPException(401, "Incorrect password")
    response.set_cookie("civic_session", token, httponly=True, samesite="strict",
                        secure=os.getenv("CIVIC_SECURE_COOKIE") == "1", max_age=SESSION_SECONDS)
    return {"ok": True}

@app.post("/api/admin/logout")
def logout(request: Request, response: Response):
    token = request.cookies.get("civic_session")
    if token:
        with db() as con:
            con.execute("DELETE FROM admin_sessions WHERE digest=?", (session_digest(token),))
    response.delete_cookie("civic_session")
    return {"ok":True}
@app.get("/api/admin/requests")
def admin_requests(request:Request):
    authorized(request)
    with db() as con: return [dict(r) for r in con.execute("SELECT * FROM requests ORDER BY created DESC LIMIT 100")]
class StatusUpdate(BaseModel): status:str
@app.patch("/api/admin/requests/{rid}")
def update(rid:str,data:StatusUpdate,request:Request):
    authorized(request)
    if data.status not in ["Submitted","In progress","Resolved"]: raise HTTPException(400,"Invalid status")
    with db() as con:
        if not con.execute("UPDATE requests SET status=? WHERE id=?",(data.status,rid)).rowcount: raise HTTPException(404,"Request not found")
    return {"ok":True}
@app.get("/api/admin/metrics")
def metrics(request:Request):
    authorized(request)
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
    return {**summary,"recent":recent,"request_counts":counts,"uptime_seconds":int(time.monotonic()-BOOT_TIME)}
