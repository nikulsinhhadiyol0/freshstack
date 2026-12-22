import json
import random
import re
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pandas as pd
from jobspy import scrape_jobs

IST = timezone(timedelta(hours=5, minutes=30))
OUTPUT_FILE = Path("jobs.json")
MAX_AGE_DAYS = 14
RESULTS_PER_SITE = 12
HOURS_OLD = 48  # Pull last 48h each run; deduplication keeps data clean

# Broad multi-language, multi-role, multi-location searches
SEARCHES = [
    {"term": "Full Stack Developer", "location": "Ahmedabad, Gujarat", "sites": ["linkedin", "naukri"]},
    {"term": "Node.js React Developer", "location": "Gandhinagar, Gujarat", "sites": ["linkedin", "naukri"]},
    {"term": "Vue.js Angular Frontend Developer", "location": "India", "sites": ["linkedin", "naukri"], "is_remote": True},
    {"term": "Python FastAPI Django Developer", "location": "Bengaluru, Karnataka", "sites": ["linkedin", "naukri"]},
    {"term": "Java Spring Boot Developer", "location": "Pune, Maharashtra", "sites": ["linkedin", "naukri"]},
    {"term": ".NET C# Developer", "location": "Mumbai, Maharashtra", "sites": ["linkedin", "naukri"]},
    {"term": "PHP Laravel Developer", "location": "Ahmedabad, Gujarat", "sites": ["linkedin", "naukri"]},
    {"term": "Golang Backend Developer", "location": "Hyderabad, Telangana", "sites": ["linkedin", "naukri"]},
    {"term": "Flutter Mobile Developer", "location": "India", "sites": ["linkedin", "naukri"], "is_remote": True},
    {"term": "DevOps AWS Engineer", "location": "Bengaluru, Karnataka", "sites": ["linkedin", "naukri"]},
    {"term": "Data Science AI Engineer", "location": "Delhi, India", "sites": ["linkedin", "naukri"]},
    {"term": "QA Automation Engineer", "location": "Chennai, Tamil Nadu", "sites": ["linkedin", "naukri"]},
]

# Keys match STACK_GROUPS in index.html 1-to-1
STACK_PATTERNS = {
    "Full Stack": r"\b(?:full[\s\-]?stack|mern|mean)\b",
    "Frontend": r"\b(?:front[\s\-]?end|ui\s+developer|web\s+designer)\b",
    "Backend": r"\b(?:back[\s\-]?end|api\s+developer|server[\s\-]?side)\b",
    "Mobile": r"\b(?:mobile|android|ios|swift|kotlin|react\s+native|flutter)\b",
    "DevOps & Cloud": r"\b(?:devops|sre|cloud\s+engineer|platform\s+engineer|kubernetes|terraform|ci/cd)\b",
    "Data & AI": r"\b(?:data\s+scien|data\s+engineer|machine\s+learning|\bml\b|\bai\b|llm|gen\s*ai|analytics)\b",
    "QA / Testing": r"\b(?:\bqa\b|quality\s+assurance|sdet|automation\s+test|manual\s+test|selenium|playwright|cypress)\b",
    "JavaScript": r"\b(?:javascript|\bjs\b|mern|mean|node\.?js|react|vue|angular)\b",
    "TypeScript": r"\b(?:typescript|\bts\b)\b",
    "Node.js": r"\b(?:node\.?js|nodejs|express\.?js|nestjs|mern)\b",
    "React": r"\b(?:react\.?js|reactjs|\breact\b|mern)\b",
    "Vue.js": r"\b(?:vue\.?js|vuejs|\bvue\b|nuxt)\b",
    "Angular": r"\b(?:angular|mean)\b",
    "Next.js": r"\b(?:next\.?js|nextjs)\b",
    "Python": r"\b(?:python|django|fastapi|flask)\b",
    "Django / FastAPI": r"\b(?:django|fastapi|flask)\b",
    "Java": r"\bjava\b",
    "Spring Boot": r"\bspring\s*boot\b|\bspring\b",
    ".NET / C#": r"(?:^|[\s,/|(])(?:\.net|dotnet|c#|asp\.net)(?:$|[\s,/|)])",
    "PHP / Laravel": r"\b(?:php|laravel|symfony|wordpress)\b",
    "Go / Golang": r"\b(?:golang|go\s+developer|go\s+engineer|go\s+backend)\b",
    "Flutter": r"\b(?:flutter|dart)\b",
    "AWS / Docker": r"\b(?:aws|amazon\s+web\s+services|docker|kubernetes|k8s|azure|gcp)\b",
    "SQL / Databases": r"\b(?:sql|mysql|postgres(?:ql)?|mongodb|redis|oracle|database)\b",
}


def clean(value, fallback: str = "") -> str:
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return fallback
    text = str(value).strip()
    return text if text and text.lower() != "nan" else fallback


def normalize_date(value) -> str:
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return ""
    if isinstance(value, (datetime, pd.Timestamp)):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    text = str(value).strip()
    match = re.match(r"^(\d{4}-\d{2}-\d{2})", text)
    return match.group(1) if match else ""


def normalize_location(raw: str, is_remote: bool) -> str:
    loc = clean(raw, "")
    loc = re.sub(r",\s*India\s*$", "", loc, flags=re.IGNORECASE).strip(" ,")
    loc = re.sub(r"\s+", " ", loc)
    if not loc:
        return "Remote, India" if is_remote else "India"
    if loc.lower() in ("remote", "work from home", "wfh"):
        return "Remote, India"
    return loc


def detect_tags(title: str, search_term: str) -> list[str]:
    text = f"{title} {search_term}".lower()
    tags: list[str] = []
    for label, pattern in STACK_PATTERNS.items():
        if re.search(pattern, text, flags=re.IGNORECASE):
            tags.append(label)
    return tags


def load_existing_jobs() -> dict[str, dict]:
    if not OUTPUT_FILE.is_file():
        return {}
    try:
        payload = json.loads(OUTPUT_FILE.read_text(encoding="utf-8"))
        items = payload.get("jobs", [])
        return {item["url"]: item for item in items if isinstance(item, dict) and item.get("url")}
    except Exception:
        return {}


def main() -> None:
    jobs_by_url = load_existing_jobs()
    before_count = len(jobs_by_url)
    fetched_count = 0
    cutoff_date = (datetime.now(IST).date() - timedelta(days=MAX_AGE_DAYS)).isoformat()

    for cfg in SEARCHES:
        print(f"Scraping '{cfg['term']}' in '{cfg['location']}'...")
        try:
            df = scrape_jobs(
                site_name=cfg["sites"],
                search_term=cfg["term"],
                location=cfg["location"],
                results_wanted=RESULTS_PER_SITE,
                hours_old=HOURS_OLD,
                is_remote=cfg.get("is_remote", False),
                country_indeed="India",
                verbose=0,
            )
        except Exception as exc:
            print(f"  [Warn] Skipped due to error: {exc}")
            time.sleep(random.uniform(4, 7))
            continue

        if df is None or df.empty:
            print("  No rows returned.")
            time.sleep(random.uniform(2, 5))
            continue

        for _, row in df.iterrows():
            url = clean(row.get("job_url"), "")
            if not url or not url.startswith(("https://", "http://")):
                continue

            title = clean(row.get("title"), "Untitled Role")
            company = clean(row.get("company"), "Company not listed")
            raw_loc = clean(row.get("location"), "")
            row_remote = bool(row.get("is_remote")) if not pd.isna(row.get("is_remote", False)) else False
            is_remote = row_remote or bool(cfg.get("is_remote", False)) or ("remote" in f"{title} {raw_loc}".lower())
            posted = normalize_date(row.get("date_posted"))
            source = clean(row.get("site"), "Job Board").capitalize()

            jobs_by_url[url] = {
                "title": title,
                "company": company,
                "location": normalize_location(raw_loc, is_remote),
                "is_remote": is_remote,
                "source": source,
                "date_posted": posted,
                "tags": detect_tags(title, cfg["term"]),
                "url": url,
            }
            fetched_count += 1

        time.sleep(random.uniform(4, 8))

    # Drop jobs older than MAX_AGE_DAYS (keep items with blank date_posted briefly if newly fetched)
    final_jobs = [
        job for job in jobs_by_url.values()
        if not job.get("date_posted") or job["date_posted"] >= cutoff_date
    ]
    final_jobs.sort(key=lambda j: j.get("date_posted") or "0000-00-00", reverse=True)

    # Safety net: if scrape failed completely and returned nothing, keep old file untouched
    if fetched_count == 0 and before_count > 0:
        print("No new rows scraped; preserving existing jobs.json.")
        return

    now_ist = datetime.now(IST).strftime("%d %b %Y, %I:%M %p IST")
    output = {
        "meta": {
            "updated_at_ist": now_ist,
            "schedule_note": "Updated 2 times daily at 11:00 AM and 7:00 PM IST.",
            "total_jobs": len(final_jobs),
        },
        "jobs": final_jobs,
    }
    OUTPUT_FILE.write_text(json.dumps(output, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"Saved {len(final_jobs)} jobs (fetched {fetched_count} rows this run) -> {OUTPUT_FILE}")


if __name__ == "__main__":
    main()