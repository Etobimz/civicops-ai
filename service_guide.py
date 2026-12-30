"""Versioned fictional service guide and conservative extractive lookup."""
from html import escape
import re

VERSION = "2026-12-29"
ARTICLES = (
    ("roads", "Roads and sidewalks", ("pothole", "potholes", "streetlight", "street light", "sidewalk"),
     "Choose Roads and sidewalks for a pothole or streetlight outage. Select the relevant issue type, describe the problem and enter a fictional intersection or landmark. This demo does not dispatch crews."),
    ("waste", "Waste and recycling", ("missed collection", "missed pickup", "missed recycling", "garbage pickup", "garbage was not collected", "garbage hasn t been collected", "recycling hasn t been collected", "compost hasn t been collected", "missed garbage", "recycling was not collected", "collection schedule", "recycling schedule"),
     "Choose Waste and recycling. For missed collection, enter a fictional collection block or nearby landmark. For a collection schedule question, location is not required. This fictional guide has no actual collection dates."),
    ("parks", "Parks and recreation", ("damaged playground", "broken swing", "playground", "park maintenance"),
     "Choose Parks and recreation for a damaged playground or park maintenance report. Provide the fictional park name and play area or nearest landmark. Do not identify people in the report."),
    ("water", "Water and drainage", ("blocked drain", "storm drain", "water leak", "drainage"),
     "Choose Water and drainage for a blocked storm drain or water leak. Provide a fictional intersection or landmark. Do not use this demo to report an emergency."),
    ("permits", "Permits and planning", ("renovation permit", "building permit", "zoning", "permit question"),
     "Choose Permits and planning for a renovation permit or zoning question. No incident location is required. This fictional guide does not establish actual permit requirements, fees, legal eligibility or processing times."),
    ("general", "General inquiries", ("office hours", "contact city", "find a service", "general inquiry", "general inquiries"),
     "Choose General inquiries for office hours or help finding a service. No location is required. This fictional municipality does not publish real contact details or office hours."),
    ("tracking", "Private tracking", ("tracking reference", "track my request", "track a request", "request status", "lost reference"),
     "Keep the private reference provided after submission. Use Track a request to view the department and current status. Clear the private reference when finished on a shared device. The demo cannot recover a lost reference and reports may disappear after a restart."),
    ("emergency", "Emergency guidance", ("emergency", "immediate danger", "life threatening", "immediate threat"),
     "For an immediate threat to life or safety, call 911. This fictional demo does not dispatch emergency responders.")
)


def matching_articles(question):
    # Exact normalized topic phrases, not a generative answer or a confidence score.
    normalized = " " + " ".join(re.findall(r"[a-z0-9]+", question.lower())) + " "
    extra = set()
    # Match an action and an object together. "What happened" by itself
    # is not enough to infer an existing private request.
    if re.search(r" (?:what happened to|updates? (?:on|about)|status of|check on|follow up on) "
                 r"(?:my|our|the) (?:[a-z]+ ){0,3}(?:case|request|report|complaint) ", normalized):
        extra.add("tracking")
    if (re.search(r" (?:what day|which day|when) ", normalized)
            and re.search(r" (?:bins?|trash|garbage|compost|recycling) ", normalized)
            and re.search(r" (?:pick up|picked up|pickup|collected|collection|take|out) ", normalized)):
        extra.add("waste")
    return [article for article in ARTICLES
            if article[0] in extra or any(" " + phrase + " " in normalized for phrase in article[2])]


def find_excerpt(question):
    matches = matching_articles(question)
    if len(matches) != 1:
        return {"found": False, "message": "No single supported guide section matched. Browse the service guide or choose a department manually.", "source": None}
    key, title, _, excerpt = matches[0]
    return {"found": True, "message": excerpt,
            "source": {"title": title, "url": "/guide#" + key, "version": VERSION}}


def guide_html():
    sections = "".join(
        f'<section id="{escape(key)}"><h2>{escape(title)}</h2><p>{escape(excerpt)}</p></section>'
        for key, title, _, excerpt in ARTICLES
    )
    return ('<!doctype html><html lang="en"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width,initial-scale=1">'
            '<title>Service guide · City of Northhaven</title><link rel="stylesheet" href="/static/style.css">'
            '</head><body><a class="skip" href="#main">Skip to content</a>'
            '<main id="main" class="container section"><a href="/">Return to services</a>'
            '<h1>Northhaven service guide</h1><p>Fictional portfolio documentation, not real municipal advice. '
            f'Guide version: {VERSION}. Powered by CivicOps AI.</p>{sections}</main>'
            '<a class="haven-bubble" href="/#service-assistant" aria-label="Ask Haven"><span>Ask Haven</span></a>'
            '</body></html>')
