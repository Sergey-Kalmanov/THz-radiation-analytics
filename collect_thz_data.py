
from __future__ import annotations 
import csv
import json
import sqlite3
import time
from pathlib import Path

import requests

# ── Настройки ────────────────────────────────────────────────────────────
API_KEY = "7QoHqnEa4HH6jymvBJ9Bx3"          
SEARCH_TERM = "terahertz"                   # используется, если TOPIC_ID не задан
TOPIC_ID = None                             # например "T10321" 
PER_PAGE = 200
OUT_DIR = Path.cwd() / "output"            
BASE_URL = "https://api.openalex.org/works"
TOPICS_URL = "https://api.openalex.org/topics"


def list_matching_topics(term: str, api_key: str) -> None:
    """Печатает Topics, подходящие под ключевое слово, с их id и числом работ.

    Помогает выбрать точный TOPIC_ID вместо расплывчатого текстового поиска.
    Стоит 10 кредитов (это search-запрос) — вызывается один раз вручную.
    """
    r = requests.get(TOPICS_URL, params={"search": term, "api_key": api_key}, timeout=30)
    r.raise_for_status()
    results = r.json().get("results", [])
    if not results:
        print(f"Ничего не нашлось по '{term}'")
        return
    print(f"Topics по запросу '{term}':")
    for t in results:
        short_id = t["id"].rsplit("/", 1)[-1]
        print(f"  {short_id:8s}  works_count={t.get('works_count', 0):>7}  {t['display_name']}")


def fetch_all_works(api_key: str, search_term: str | None = None,
                     topic_id: str | None = None, per_page: int = 200) -> list[dict]:
    """Собирает ВСЕ работы по поисковому слову или по id темы, с пагинацией по cursor."""
    assert search_term or topic_id, "нужен либо search_term, либо topic_id"

    works: list[dict] = []
    cursor = "*"
    page = 0

    while cursor:
        params = {"per-page": per_page, "cursor": cursor, "api_key": api_key}
        if topic_id:
            params["filter"] = f"primary_topic.id:{topic_id}"
        else:
            params["search"] = search_term

        resp = requests.get(BASE_URL, params=params, timeout=30)
        if resp.status_code != 200:
            print(f"Остановка: HTTP {resp.status_code} — {resp.text[:300]}")
            break

        data = resp.json()
        results = data.get("results", [])
        works.extend(results)
        page += 1
        total = data.get("meta", {}).get("count")
        print(f"  страница {page}: +{len(results)} (всего {len(works)} из ~{total})")

        cursor = data.get("meta", {}).get("next_cursor")
        if not results:
            break
        time.sleep(0.15)  # без лишней спешки

    return works


def extract_fields(work: dict) -> dict:
    authorships = work.get("authorships") or []
    countries: set[str] = set()
    institutions: set[str] = set()
    for a in authorships:
        for c in a.get("countries") or []:
            countries.add(c)
        for inst in a.get("institutions") or []:
            name = inst.get("display_name")
            if name:
                institutions.add(name)

    topic = work.get("primary_topic") or {}
    oa = work.get("open_access") or {}
    loc = work.get("primary_location") or {}
    source = loc.get("source") or {}

    return {
        "openalex_id": (work.get("id") or "").rsplit("/", 1)[-1],
        "title": work.get("title"),
        "publication_year": work.get("publication_year"),
        "cited_by_count": work.get("cited_by_count"),
        "is_oa": bool(oa.get("is_oa")),
        "topic": topic.get("display_name"),
        "field": (topic.get("field") or {}).get("display_name"),
        "domain": (topic.get("domain") or {}).get("display_name"),
        "countries": ";".join(sorted(countries)),
        "institutions": ";".join(sorted(institutions)),
        "source_name": source.get("display_name"),
        "doi": work.get("doi"),
    }


def save_raw_jsonl(raw_works: list[dict], path: Path) -> None:
    with open(path, "w", encoding="utf-8") as f:
        for w in raw_works:
            f.write(json.dumps(w, ensure_ascii=False) + "\n")


def save_csv(rows: list[dict], path: Path) -> None:
    if not rows:
        print("Нечего сохранять в CSV")
        return
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)


def save_sqlite(rows: list[dict], path: Path, table: str = "thz_works") -> None:
    conn = sqlite3.connect(path)
    cur = conn.cursor()
    cur.execute(f"""
        CREATE TABLE IF NOT EXISTS {table} (
            openalex_id       TEXT PRIMARY KEY,
            title             TEXT,
            publication_year  INTEGER,
            cited_by_count    INTEGER,
            is_oa             INTEGER,
            topic             TEXT,
            field             TEXT,
            domain            TEXT,
            countries         TEXT,
            institutions      TEXT,
            source_name       TEXT,
            doi               TEXT
        )
    """)
    for row in rows:
        cur.execute(
            f"""INSERT OR REPLACE INTO {table}
                (openalex_id, title, publication_year, cited_by_count, is_oa,
                 topic, field, domain, countries, institutions, source_name, doi)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                row["openalex_id"], row["title"], row["publication_year"],
                row["cited_by_count"], int(row["is_oa"]), row["topic"],
                row["field"], row["domain"], row["countries"],
                row["institutions"], row["source_name"], row["doi"],
            ),
        )
    conn.commit()
    conn.close()


def main() -> None:

    OUT_DIR.mkdir(exist_ok=True)

    print("Похожие Topics в OpenAlex:")
    list_matching_topics(SEARCH_TERM, API_KEY)
    print()

    print(f"Собираю работы: {'topic ' + TOPIC_ID if TOPIC_ID else 'search=' + SEARCH_TERM}")
    raw_works = fetch_all_works(API_KEY, search_term=None if TOPIC_ID else SEARCH_TERM,
                                 topic_id=TOPIC_ID, per_page=PER_PAGE)
    print(f"Итого собрано: {len(raw_works)} работ")

    save_raw_jsonl(raw_works, OUT_DIR / "thz_works_raw.jsonl")
    rows = [extract_fields(w) for w in raw_works]
    save_csv(rows, OUT_DIR / "thz_works.csv")
    save_sqlite(rows, OUT_DIR / "thz_works.db")

    print(f"Готово. Файлы в {OUT_DIR}/:")
    print("  thz_works_raw.jsonl  — сырые ответы API")
    print("  thz_works.csv        — таблица для pandas/Excel")
    print("  thz_works.db         — та же таблица в SQLite (таблица thz_works)")


if __name__ == "__main__":
    main()
