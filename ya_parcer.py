import streamlit as st
import pandas as pd
import requests
from datetime import datetime
import time
import matplotlib.pyplot as plt
import re

# ============================ CONFIG ============================

st.set_page_config(page_title="Diagnostics", layout="wide")
st.title("🩺 Анализ отзывов Яндекс (Diagnostics v6.1)")

headers = {"User-Agent": "Mozilla/5.0"}
URL = "https://ya.ru/ugcpub/digest"

keywords_admin = [
    "регистрат", "администрат", "ресепш", "записал", "запись не", "не приняли", "не дозвон",
    "не дозвониться", "ошибка при записи", "в регистратуре", "в регистратуру", "кассир", "касса"
]

keywords_wait = [
    "очеред", "ожидан", "ждать", "задерж", "поздно", "долго", "задержка", "задержали",
    "дозвон", "не отвеч", "звоню", "долго отвечали", "долго не"
]

plt.rcParams.update({
    "axes.titlesize": 7,
    "axes.labelsize": 7,
    "xtick.labelsize": 7,
    "ytick.labelsize": 7,
    "legend.fontsize": 7,
})

# ============================ FUNCTIONS ============================

def collect_reviews(org_id: str, limit: int = 100):
    base_params = {
        "ranking": "by_time",
        "fixTokens": "true",
        "objectId": org_id,
        "appId": "1org-viewer",
        "otype": "Org",
        "limit": "10",
        "withNpsScore": "1",
        "add_top_photos": "true",
        "use_export_rating_stats": "0",
        "add_geosearch_snippets": "true",
        "isSiteShop": "undefined",
        "add_rating_dynamics": "1",
        "add_rating_stats": "1"
    }

    all_reviews, all_aspects = [], []

    for offset in range(0, limit, 10):
        params = base_params.copy()
        params["offset"] = str(offset)

        r = requests.get(URL, headers=headers, params=params)
        if r.status_code != 200:
            break

        try:
            data = r.json()
        except Exception:
            break

        views = data.get("view", {}).get("views", [])
        if not views:
            break

        for v in views:
            if v.get("type") == "/ugc/review":

                # ====== безопасное извлечение рейтинга ======
                rating_block = v.get("rating")
                if isinstance(rating_block, dict):
                    rating = rating_block.get("val")
                else:
                    rating = None   # или NaN — как хочешь

                all_reviews.append({
                    "id": v.get("id"),
                    "time": datetime.fromtimestamp(v.get("time", 0) / 1000) if v.get("time") else None,
                    "author": v.get("author", {}).get("name", "—"),
                    "text": v.get("text", ""),
                    "rating": rating,
                    "likes": v.get("reactions", {}).get("likesCount", 0),
                    "dislikes": v.get("reactions", {}).get("dislikesCount", 0),
                })

        aspects = data.get("categoryAspectStats", [])
        for a in aspects:
            asp = {
                "aspect": a.get("key"),
                "reviews_total": a.get("reviewsCount"),
                "positive": a.get("positiveReviewsCount"),
                "negative": a.get("negativeReviewsCount")
            }
            if asp not in all_aspects:
                all_aspects.append(asp)

        time.sleep(0.5)

    return pd.DataFrame(all_reviews), pd.DataFrame(all_aspects)


def analyze_keywords(df, keyword_groups):
    df["text"] = df["text"].astype(str)
    for label, keywords in keyword_groups.items():
        df[label] = df["text"].apply(lambda t: any(re.search(kw, t.lower()) for kw in keywords))
    return df

# ============================ UI ============================

st.sidebar.header("Настройки")
org_id = st.sidebar.text_input("ID организации", "/sprav/1118453927")
max_reviews = st.sidebar.slider("Количество отзывов", 20, 500, 100, step=10)
chart_size = st.sidebar.slider("Размер графиков", 3.0, 5.0, 8.0, 0.5)
start = st.sidebar.button("🔄 Собрать отзывы")

if start:
    with st.spinner("Собираем данные с Яндекса..."):
        df, df_aspects = collect_reviews(org_id, max_reviews)

    if df.empty:
        st.error("Отзывы не найдены.")
    else:
        st.success(f"Собрано {len(df)} отзывов и {len(df_aspects)} аспектов.")
        # ============================ KPI + DOWNLOAD ============================

        st.subheader("📈 Сводка по отзывам")
        col_a, col_b, col_c = st.columns(3)
        with col_a:
            st.metric("Средняя оценка", f"{df['rating'].mean():.2f}")
        with col_b:
            neg_share = (len(df[df['rating'] <= 3]) / len(df) * 100)
            st.metric("Доля негативных", f"{neg_share:.1f}%")
        with col_c:
            st.metric("Всего отзывов", len(df))

        st.download_button(
            "⬇️ Скачать отзывы (CSV)",
            data=df.to_csv(index=False, encoding="utf-8-sig"),
            file_name="reviews.csv",
            mime="text/csv",
        )
        df["year"] = df["time"].dt.year
        df["month"] = df["time"].dt.to_period("M").astype(str)
        df["sentiment"] = df["rating"].apply(lambda x: "положительный" if x >= 4 else ("отрицательный" if x <= 3 else "нейтральный"))
        df = analyze_keywords(df, {"admin": keywords_admin, "wait": keywords_wait})

        years = sorted(df["year"].unique())
        year_selected = st.selectbox("Выберите год:", years, index=len(years)-1)
        df_year = df[df["year"] == year_selected]

        # =================== ТОНАЛЬНОСТЬ ===================
        st.header("📊 Тональность и динамика отзывов")

        monthly_sentiment = (
            df_year.groupby(["month", "sentiment"])["id"]
            .count()
            .unstack(fill_value=0)
            .sort_index()
        )
        monthly_sentiment["негатив_%"] = (
            monthly_sentiment["отрицательный"] / (monthly_sentiment["положительный"] + monthly_sentiment["отрицательный"])
        ) * 100

        col1, col2 = st.columns(2)
        with col1:
            st.subheader("Позитив vs Негатив")
            fig, ax = plt.subplots(figsize=(chart_size, chart_size / 2))
            monthly_sentiment[["положительный", "отрицательный"]].plot(
                kind="bar", stacked=True, color=["#4CAF50", "#E74C3C"], ax=ax
            )
            ax.set_title("Количество отзывов по месяцам", pad=5)
            ax.set_xlabel("Месяц")
            ax.set_ylabel("Количество")
            ax.legend(["Положительные", "Отрицательные"], fontsize=8)
            ax.grid(axis="y", linestyle="--", alpha=0.5)
            plt.xticks(rotation=45)
            st.pyplot(fig, use_container_width=True)

        with col2:
            st.subheader("Доля негатива (%)")
            fig2, ax2 = plt.subplots(figsize=(chart_size, chart_size / 2))
            ax2.plot(monthly_sentiment.index, monthly_sentiment["негатив_%"], color="#E74C3C", marker="o", linewidth=1.5)
            ax2.fill_between(monthly_sentiment.index, monthly_sentiment["негатив_%"], color="#E74C3C", alpha=0.2)
            ax2.set_ylabel("% негатива")
            ax2.set_xlabel("Месяц")
            ax2.set_title("Динамика доли негативных отзывов", pad=5)
            ax2.tick_params(axis="x", rotation=45)
            ax2.legend(["% негативных"], fontsize=8)
            ax2.grid(axis="y", linestyle="--", alpha=0.5)
            st.pyplot(fig2, use_container_width=True)

        # =================== ПРОБЛЕМНЫЕ ТЕМЫ ===================
        st.header("🔍 Темы и ключевые слова")
        theme_counts = {
            "Администраторы / регистратура": df_year["admin"].sum(),
            "Ожидание / задержки": df_year["wait"].sum()
        }
        st.bar_chart(pd.Series(theme_counts))

        # =================== АСПЕКТЫ ===================
        if not df_aspects.empty:
            st.header("🧩 Категории (аспекты) Яндекса")

            df_aspects["positive_%"] = (df_aspects["positive"] / df_aspects["reviews_total"] * 100).round(1)
            df_aspects["negative_%"] = (df_aspects["negative"] / df_aspects["reviews_total"] * 100).round(1)

            st.dataframe(df_aspects.rename(columns={
                "aspect": "Категория", "reviews_total": "Всего", 
                "positive": "Положительных", "negative": "Отрицательных",
                "positive_%": "% Положительных", "negative_%": "% Отрицательных"
            }))

            fig3, ax3 = plt.subplots(figsize=(chart_size + 1, chart_size / 2))
            df_aspects.plot(
                x="aspect", y=["positive_%", "negative_%"],
                kind="bar", color=["#4CAF50", "#E74C3C"], ax=ax3
            )
            ax3.set_title("Положительные / отрицательные отзывы по категориям", pad=5)
            ax3.set_xlabel("Категория")
            ax3.set_ylabel("% отзывов")
            ax3.legend(["Положительные", "Отрицательные"], fontsize=8)
            ax3.tick_params(axis="x", rotation=45)
            ax3.grid(axis="y", linestyle="--", alpha=0.5)
            st.pyplot(fig3, use_container_width=True)

        # =================== ВСЕ ОТЗЫВЫ ===================
        st.header("📋 Все отзывы")
        df_disp = df_year[["time", "author", "rating", "sentiment", "text", "admin", "wait"]].sort_values(by="time", ascending=False)
        st.dataframe(df_disp.rename(columns={
            "time": "Дата", "rating": "Оценка", "sentiment": "Тональность", "text": "Текст", 
            "admin": "Регистратура", "wait": "Ожидание"
        }))

        st.caption("BlackQuant Diagnostics — версия v6.1 с адаптированными шрифтами")

else:
    st.info("Введите ID организации и нажмите 'Собрать отзывы'.")
