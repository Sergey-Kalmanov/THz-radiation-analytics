"""
Интерактивный дашборд по публикациям о терагерцовом излучении (OpenAlex).

Запуск:
    pip install streamlit plotly pandas pycountry
    streamlit run dashboard.py

Ожидает thz_works.db в той же папке .
"""
from __future__ import annotations

import sqlite3

import pandas as pd
import plotly.express as px
import streamlit as st

try:
    import pycountry

    def country_name(code: str) -> str:
        try:
            return pycountry.countries.get(alpha_2=code).name
        except AttributeError:
            return code
except ImportError:
    def country_name(code: str) -> str:  # pycountry не установлен — показываем код как есть
        return code


DB_PATH = "thz_works.db"


TOPIC_GROUPS: dict[str, list[str]] = {
    "Ядро ТГц-технологий": [
        "Terahertz technology and applications",
        "Superconducting and THz Device Technology",
        "Gyrotron and Vacuum Electronics Research",
    ],
    "Метаматериалы": [
        "Metamaterials and Metasurfaces Applications",
        "Advanced Antenna and Metasurface Technologies",
    ],
    "Фотоника и плазмоника": [
        "Plasmonic and Surface Plasmon Research",
        "Photonic and Optical Devices",
        "Photonic Crystals and Applications",
        "Orbital Angular Momentum in Optics",
        "Advanced Fiber Laser Technologies",
    ],
    "Спектроскопия и лазеры": [
        "Spectroscopy and Laser Applications",
        "Spectroscopy and Quantum Chemical Studies",
        "Laser-Matter Interactions and Applications",
        "Strong Light-Matter Interactions",
    ],
    "Беспроводная связь": [
        "Millimeter-Wave Propagation and Modeling",
        "Microwave Engineering and Waveguides",
        "Molecular Communication and Nanonetworks",
        "Advanced Wireless Communication Technologies",
        "Radio Frequency Integrated Circuit Design",
        "Antenna Design and Analysis",
    ],
    "Полупроводники и наноматериалы": [
        "Semiconductor Quantum Structures and Devices",
        "GaN-based semiconductor devices and materials",
        "Graphene research and applications",
        "2D Materials and Applications",
        "Topological Materials and Phenomena",
    ],
    "Физика конденсированного состояния": [
        "Physics of Superconductivity and Magnetism",
        "Magnetic properties of thin films",
        "Quantum and electron transport phenomena",
    ],
}
TOPIC_TO_GROUP = {t: g for g, topics in TOPIC_GROUPS.items() for t in topics}
OTHER_GROUP = "Другое"


SPLIT_COUNTRIES_SQL = """
WITH RECURSIVE split(openalex_id, country, rest) AS (
    SELECT openalex_id,
           CASE WHEN instr(countries, ';') = 0 THEN countries
                ELSE substr(countries, 1, instr(countries, ';') - 1) END,
           CASE WHEN instr(countries, ';') = 0 THEN ''
                ELSE substr(countries, instr(countries, ';') + 1) END
    FROM thz_works
    WHERE countries IS NOT NULL AND countries != ''
    UNION ALL
    SELECT openalex_id,
           CASE WHEN instr(rest, ';') = 0 THEN rest
                ELSE substr(rest, 1, instr(rest, ';') - 1) END,
           CASE WHEN instr(rest, ';') = 0 THEN ''
                ELSE substr(rest, instr(rest, ';') + 1) END
    FROM split
    WHERE rest != ''
)
SELECT openalex_id, country FROM split WHERE country != ''
"""


@st.cache_data
def load_works(db_path: str) -> pd.DataFrame:
    conn = sqlite3.connect(db_path)
    df = pd.read_sql_query("SELECT * FROM thz_works", conn)
    conn.close()
    df["topic_group"] = df["topic"].map(TOPIC_TO_GROUP).fillna(OTHER_GROUP)
    return df


@st.cache_data
def load_country_split(db_path: str) -> pd.DataFrame:
    conn = sqlite3.connect(db_path)
    df = pd.read_sql_query(SPLIT_COUNTRIES_SQL, conn)
    conn.close()
    df["country_name"] = df["country"].apply(country_name)
    return df


def main() -> None:
    st.set_page_config(page_title="ТГц-излучение: наукометрия", layout="wide")
    st.title("🔬 Терагерцовое излучение — анализ публикаций")
    st.caption("Данные: OpenAlex API · full counting по странам")

    works = load_works(DB_PATH)
    countries = load_country_split(DB_PATH)

    # ── Сайдбар с фильтрами ──────────────────────────────────────────
    st.sidebar.header("Фильтры")

    year_min, year_max = int(works["publication_year"].min()), int(works["publication_year"].max())
    year_range = st.sidebar.slider("Годы", year_min, year_max, (1995, 2025))

    country_order = (
        countries.groupby("country_name")["openalex_id"].nunique().sort_values(ascending=False).index.tolist()
    )
    selected_countries = st.sidebar.multiselect("Страны (пусто = все)", country_order)

    group_order = works["topic_group"].value_counts().index.tolist()
    selected_groups = st.sidebar.multiselect("Темы (пусто = все)", group_order)
    with st.sidebar.expander("Что входит в группы тем?"):
        for g, topics in TOPIC_GROUPS.items():
            st.caption(f"**{g}**: {', '.join(topics)}")
        st.caption(f"**{OTHER_GROUP}**: остальные ~635 узких тем OpenAlex с малым числом статей")

    oa_only = st.sidebar.checkbox("Только открытый доступ (Open Access)")

    # ── Применяем фильтры ────────────────────────────────────────────
    mask = works["publication_year"].between(*year_range)
    if selected_groups:
        mask &= works["topic_group"].isin(selected_groups)
    if oa_only:
        mask &= works["is_oa"] == 1
    if selected_countries:
        ids_in_countries = set(countries.loc[countries["country_name"].isin(selected_countries), "openalex_id"])
        mask &= works["openalex_id"].isin(ids_in_countries)

    fdf = works[mask]
    fdf_ids = set(fdf["openalex_id"])
    fcountries = countries[countries["openalex_id"].isin(fdf_ids)]

    if fdf.empty:
        st.warning("Под эти фильтры не попало ни одной работы — ослабь фильтры.")
        return

    # ── KPI-плашки ───────────────────────────────────────────────────
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Публикаций", f"{len(fdf):,}".replace(",", " "))
    c2.metric("Сумма цитирований", f"{int(fdf['cited_by_count'].sum()):,}".replace(",", " "))
    c3.metric("Средняя цитируемость", f"{fdf['cited_by_count'].mean():.1f}")
    c4.metric("Open Access", f"{100 * fdf['is_oa'].mean():.0f}%")

    # ── Публикации по годам ──────────────────────────────────────────

    if len(selected_countries) >= 2:
        sub = fcountries[fcountries["country_name"].isin(selected_countries)].merge(
            fdf[["openalex_id", "publication_year"]], on="openalex_id", how="inner"
        )
        by_year = sub.groupby(["publication_year", "country_name"]).size().reset_index(name="n")
        fig_year = px.line(by_year, x="publication_year", y="n", color="country_name", markers=True,
                            title="Публикации по годам — по странам",
                            labels={"publication_year": "Год", "n": "Публикаций", "country_name": "Страна"})
    elif len(selected_groups) >= 2:
        by_year = fdf.groupby(["publication_year", "topic_group"]).size().reset_index(name="n")
        fig_year = px.line(by_year, x="publication_year", y="n", color="topic_group", markers=True,
                            title="Публикации по годам — по темам",
                            labels={"publication_year": "Год", "n": "Публикаций", "topic_group": "Тема"})
    else:
        by_year = fdf.groupby("publication_year").size().reset_index(name="n")
        fig_year = px.line(by_year, x="publication_year", y="n", markers=True,
                            title="Публикации по годам", labels={"publication_year": "Год", "n": "Публикаций"})
    st.plotly_chart(fig_year, use_container_width=True)

    # ── Страны и темы бок о бок ──────────────────────────────────────
    col_a, col_b = st.columns(2)
    with col_a:
        top_c = (
            fcountries.groupby("country_name")["openalex_id"].nunique()
            .sort_values(ascending=False).head(10).reset_index(name="n")
        )
        fig_c = px.bar(top_c, x="n", y="country_name", orientation="h", title="Топ-10 стран",
                        color="country_name", color_discrete_sequence=px.colors.qualitative.Bold)
        fig_c.update_yaxes(categoryorder="total ascending", title="")
        fig_c.update_xaxes(title="Публикаций")
        fig_c.update_layout(showlegend=False)
        st.plotly_chart(fig_c, use_container_width=True)
    with col_b:
        top_g = fdf["topic_group"].value_counts().reset_index()
        top_g.columns = ["topic_group", "n"]
        fig_t = px.bar(top_g, x="n", y="topic_group", orientation="h", title="Темы",
                        color="topic_group", color_discrete_sequence=px.colors.qualitative.Bold)
        fig_t.update_yaxes(categoryorder="total ascending", title="")
        fig_t.update_xaxes(title="Публикаций")
        fig_t.update_layout(showlegend=False)
        st.plotly_chart(fig_t, use_container_width=True)

    # ── Open Access по годам ───────────
    if len(selected_countries) >= 2:
        sub = fcountries[fcountries["country_name"].isin(selected_countries)].merge(
            fdf[["openalex_id", "publication_year", "is_oa"]], on="openalex_id", how="inner"
        )
        oa_year = sub.groupby(["publication_year", "country_name"])["is_oa"].mean().mul(100).reset_index()
        fig_oa = px.line(oa_year, x="publication_year", y="is_oa", color="country_name", markers=True,
                          title="Доля Open Access по годам — по странам",
                          labels={"publication_year": "Год", "is_oa": "% Open Access", "country_name": "Страна"})
    elif len(selected_groups) >= 2:
        oa_year = fdf.groupby(["publication_year", "topic_group"])["is_oa"].mean().mul(100).reset_index()
        fig_oa = px.line(oa_year, x="publication_year", y="is_oa", color="topic_group", markers=True,
                          title="Доля Open Access по годам — по темам",
                          labels={"publication_year": "Год", "is_oa": "% Open Access", "topic_group": "Тема"})
    else:
        oa_year = fdf.groupby("publication_year")["is_oa"].mean().mul(100).reset_index()
        fig_oa = px.line(oa_year, x="publication_year", y="is_oa", markers=True,
                          title="Доля Open Access по годам",
                          labels={"publication_year": "Год", "is_oa": "% Open Access"})
    fig_oa.update_yaxes(range=[0, 100])
    st.plotly_chart(fig_oa, use_container_width=True)

    # ── Таблица конкретных работ ─────────────────────────────────────
    with st.expander(f"Таблица работ ({len(fdf):,})".replace(",", " ")):
        show_cols = ["title", "publication_year", "cited_by_count", "topic_group", "topic", "countries", "source_name"]
        st.dataframe(
            fdf[show_cols].sort_values("cited_by_count", ascending=False),
            use_container_width=True, hide_index=True,
        )


if __name__ == "__main__":
    main()
