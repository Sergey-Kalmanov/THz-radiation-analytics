"""
Анализ собранных данных о публикациях по терагерцовому излучению (thz_works.db).
Базовая динамика, разбивка по темам и странам, визуализация. 
Вход — thz_works.db, полученный ранее через collect_thz_data.py.

Использование:
    python analyze_thz_data.py
"""
from __future__ import annotations

import sqlite3
from pathlib import Path

import matplotlib.pyplot as plt

DB_PATH = "thz_works.db"
OUT_DIR = Path.cwd() / "analysis_output"

# Рекурсивный CTE разбивает поле countries вида "CN;US" на отдельные строки —
# один приём переиспользуется и для подсчёта публикаций, и для суммы цитирований по странам.
SPLIT_COUNTRIES_CTE = """
WITH RECURSIVE split(openalex_id, cited_by_count, country, rest) AS (
    SELECT openalex_id, cited_by_count,
           CASE WHEN instr(countries, ';') = 0 THEN countries
                ELSE substr(countries, 1, instr(countries, ';') - 1) END,
           CASE WHEN instr(countries, ';') = 0 THEN ''
                ELSE substr(countries, instr(countries, ';') + 1) END
    FROM thz_works
    WHERE countries IS NOT NULL AND countries != ''
    UNION ALL
    SELECT openalex_id, cited_by_count,
           CASE WHEN instr(rest, ';') = 0 THEN rest
                ELSE substr(rest, 1, instr(rest, ';') - 1) END,
           CASE WHEN instr(rest, ';') = 0 THEN ''
                ELSE substr(rest, instr(rest, ';') + 1) END
    FROM split
    WHERE rest != ''
)
"""


def get_publications_by_year(conn: sqlite3.Connection, year_from=1995, year_to=2025):
    q = """SELECT publication_year, COUNT(*) FROM thz_works
           WHERE publication_year BETWEEN ? AND ?
           GROUP BY publication_year ORDER BY publication_year"""
    return conn.execute(q, (year_from, year_to)).fetchall()


def get_top_countries_by_count(conn: sqlite3.Connection, limit=10):
    q = SPLIT_COUNTRIES_CTE + """
        SELECT country, COUNT(DISTINCT openalex_id) AS n
        FROM split GROUP BY country ORDER BY n DESC LIMIT ?"""
    return conn.execute(q, (limit,)).fetchall()


def get_top_countries_by_citations(conn: sqlite3.Connection, limit=10):
    q = SPLIT_COUNTRIES_CTE + """
        SELECT country, SUM(cited_by_count) AS total_citations
        FROM split GROUP BY country ORDER BY total_citations DESC LIMIT ?"""
    return conn.execute(q, (limit,)).fetchall()


def get_topic_growth(conn: sqlite3.Connection, early=(2005, 2009), recent=(2020, 2024), top_n=6):
    q = f"""
        SELECT topic,
               SUM(CASE WHEN publication_year BETWEEN ? AND ? THEN 1 ELSE 0 END) AS n_early,
               SUM(CASE WHEN publication_year BETWEEN ? AND ? THEN 1 ELSE 0 END) AS n_recent
        FROM thz_works
        WHERE topic IN (SELECT topic FROM thz_works GROUP BY topic ORDER BY COUNT(*) DESC LIMIT {top_n})
        GROUP BY topic ORDER BY n_recent DESC"""
    return conn.execute(q, (*early, *recent)).fetchall()


def get_oa_share_by_year(conn: sqlite3.Connection, year_from=1995, year_to=2025):
    q = """SELECT publication_year, ROUND(100.0 * SUM(is_oa) / COUNT(*), 1), COUNT(*)
           FROM thz_works WHERE publication_year BETWEEN ? AND ?
           GROUP BY publication_year ORDER BY publication_year"""
    return conn.execute(q, (year_from, year_to)).fetchall()


def chart_publications_by_year(data, path: Path) -> None:
    years = [r[0] for r in data]
    counts = [r[1] for r in data]
    fig, ax = plt.subplots(figsize=(9, 5))
    ax.plot(years, counts, marker="o", markersize=3, linewidth=2, color="#2563eb")
    ax.fill_between(years, counts, alpha=0.12, color="#2563eb")
    ax.set_title("Публикации о терагерцовом излучении по годам", fontsize=13)
    ax.set_xlabel("Год")
    ax.set_ylabel("Число публикаций")
    ax.grid(alpha=0.3)
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)


def chart_top_countries(by_count, by_citations, path: Path) -> None:
    fig, axes = plt.subplots(1, 2, figsize=(11, 5))

    c_names = [r[0] for r in by_count][::-1]
    c_vals = [r[1] for r in by_count][::-1]
    axes[0].barh(c_names, c_vals, color="#2563eb")
    axes[0].set_title("Топ-10 стран: число публикаций")
    axes[0].set_xlabel("Публикаций")

    ci_names = [r[0] for r in by_citations][::-1]
    ci_vals = [r[1] for r in by_citations][::-1]
    axes[1].barh(ci_names, ci_vals, color="#dc2626")
    axes[1].set_title("Топ-10 стран: сумма цитирований")
    axes[1].set_xlabel("Цитирований")

    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)


def chart_topic_growth(data, path: Path, early_label: str, recent_label: str) -> None:
    topics = [r[0] for r in data]
    n_early = [r[1] for r in data]
    n_recent = [r[2] for r in data]

    y = list(range(len(topics)))
    height = 0.35
    fig, ax = plt.subplots(figsize=(10, 5.5))
    ax.barh([i + height / 2 for i in y], n_early, height=height, label=early_label, color="#93c5fd")
    ax.barh([i - height / 2 for i in y], n_recent, height=height, label=recent_label, color="#2563eb")
    ax.set_yticks(y)
    ax.set_yticklabels(topics)
    ax.invert_yaxis()
    ax.set_xlabel("Число публикаций")
    ax.set_title("Рост подтем: ранний период vs недавний")
    ax.legend()
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)


def chart_oa_share(data, path: Path) -> None:
    years = [r[0] for r in data]
    pct = [r[1] for r in data]
    fig, ax = plt.subplots(figsize=(9, 4.5))
    ax.plot(years, pct, marker="o", markersize=3, linewidth=2, color="#16a34a")
    ax.set_title("Доля публикаций в открытом доступе по годам")
    ax.set_xlabel("Год")
    ax.set_ylabel("% Open Access")
    ax.set_ylim(0, 100)
    ax.grid(alpha=0.3)
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)


def main() -> None:
    OUT_DIR.mkdir(exist_ok=True)
    conn = sqlite3.connect(DB_PATH)

    pubs = get_publications_by_year(conn)
    chart_publications_by_year(pubs, OUT_DIR / "01_publications_by_year.png")

    by_count = get_top_countries_by_count(conn)
    by_cit = get_top_countries_by_citations(conn)
    chart_top_countries(by_count, by_cit, OUT_DIR / "02_top_countries.png")

    topic_growth = get_topic_growth(conn)
    chart_topic_growth(topic_growth, OUT_DIR / "03_topic_growth.png", "2005-2009", "2020-2024")

    oa = get_oa_share_by_year(conn)
    chart_oa_share(oa, OUT_DIR / "04_open_access_share.png")

    print("Графики сохранены в", OUT_DIR)
    print()
    print("Пиковый год по публикациям:", max(pubs, key=lambda r: r[1]))
    print("Топ-3 страны по числу публикаций:", by_count[:3])
    print("Топ-3 страны по цитированиям:", by_cit[:3])

    conn.close()


if __name__ == "__main__":
    main()
