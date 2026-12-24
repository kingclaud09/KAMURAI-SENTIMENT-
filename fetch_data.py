#!/usr/bin/env python3
"""Fetch macro sentiment indicators and market indices for the GitHub Pages dashboard.

Outputs data/sentiment.json with weekly, monthly, and daily path views.
Uses FRED (API key if set, otherwise public CSV), Yahoo Finance, and public
macro releases with automatic fallback to previously cached values.
"""

from __future__ import annotations

import csv
import io
import json
import os
import re
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from pathlib import Path
import time
from typing import Any

import requests
import yfinance as yf
from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parent.parent
DATA_PATH = ROOT / "data" / "sentiment.json"

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    )
}


def load_existing_cache() -> dict[str, Any]:
    """Load previous sentiment.json if present so failed scrapes fall back cleanly."""
    if DATA_PATH.exists():
        try:
            return json.loads(DATA_PATH.read_text(encoding="utf-8"))
        except Exception:
            return {}
    return {}


def fetch_fred_series(series_id: str, limit: int = 260) -> list[dict[str, Any]]:
    """Fetch a FRED series via official API (if FRED_API_KEY is set) or public CSV."""
    api_key = os.environ.get("FRED_API_KEY", "").strip()
    start_date = (datetime.now(timezone.utc) - timedelta(days=370)).strftime("%Y-%m-%d")

    for attempt in range(3):
        try:
            if api_key:
                url = (
                    "https://api.stlouisfed.org/fred/series/observations"
                    f"?series_id={series_id}&api_key={api_key}&file_type=json"
                    f"&observation_start={start_date}&sort_order=asc"
                )
                resp = requests.get(url, headers=HEADERS, timeout=20)
                resp.raise_for_status()
                obs = resp.json().get("observations", [])
                rows = []
                for item in obs:
                    val_str = item.get("value", ".")
                    if val_str in (".", "", None):
                        continue
                    rows.append({"date": item["date"], "value": float(val_str)})
                return rows[-limit:]

            url = f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={series_id}&cosd={start_date}"
            resp = requests.get(url, timeout=30)
            resp.raise_for_status()
            reader = csv.reader(io.StringIO(resp.text))
            next(reader, None)  # skip header
            rows = []
            for row in reader:
                if len(row) < 2 or row[1] in (".", "", None):
                    continue
                rows.append({"date": row[0], "value": float(row[1])})
            return rows[-limit:]
        except Exception:
            if attempt == 2:
                raise
            time.sleep(2 * (attempt + 1))
    return []


def fetch_yahoo_series(ticker: str, period: str = "9mo") -> list[dict[str, Any]]:
    """Fetch daily closes from Yahoo Finance."""
    hist = yf.Ticker(ticker).history(period=period, auto_adjust=False)
    if hist.empty:
        raise ValueError(f"No Yahoo Finance data for {ticker}")
    rows = []
    for idx, row in hist.iterrows():
        close_val = row.get("Close")
        if close_val is None:
            continue
        date_str = idx.strftime("%Y-%m-%d")
        rows.append({"date": date_str, "value": float(close_val)})
    return rows


def build_time_views(series: list[dict[str, Any]], decimals: int = 2) -> dict[str, Any]:
    """Compute weekly path, monthly history, MTD/WoW changes, and daily trail."""
    if not series:
        return {}

    latest = series[-1]
    latest_dt = datetime.strptime(latest["date"], "%Y-%m-%d")
    curr_ym = latest_dt.strftime("%Y-%m")

    prev_month_rows = [r for r in series if r["date"][:7] < curr_ym]
    curr_month_rows = [r for r in series if r["date"][:7] == curr_ym]

    prev_month_close = prev_month_rows[-1] if prev_month_rows else series[0]

    # Build weekly snapshots for current month (Week 1..4) + Prev Month Close
    weekly_points: list[dict[str, Any]] = [
        {
            "label": "Prev Month",
            "date": prev_month_close["date"],
            "value": round(prev_month_close["value"], decimals),
        }
    ]
    buckets: dict[int, dict[str, Any]] = {}
    for r in curr_month_rows:
        day_num = int(r["date"][8:10])
        week_idx = min(4, (day_num - 1) // 7 + 1)
        buckets[week_idx] = r  # keep last trading day in that week bucket

    for w in sorted(buckets.keys()):
        pt = buckets[w]
        weekly_points.append(
            {
                "label": f"Week {w}",
                "date": pt["date"],
                "value": round(pt["value"], decimals),
            }
        )

    if weekly_points[-1]["date"] != latest["date"]:
        weekly_points.append(
            {
                "label": "Latest",
                "date": latest["date"],
                "value": round(latest["value"], decimals),
            }
        )
    else:
        weekly_points[-1]["label"] = "Latest"

    # WoW reference (~5 trading days back or previous weekly observation)
    prev_week_row = series[-6] if len(series) >= 6 else series[0]
    wow_abs = latest["value"] - prev_week_row["value"]
    wow_pct = (wow_abs / prev_week_row["value"] * 100) if prev_week_row["value"] else 0.0

    mtd_abs = latest["value"] - prev_month_close["value"]
    mtd_pct = (mtd_abs / prev_month_close["value"] * 100) if prev_month_close["value"] else 0.0

    # Monthly closes (last 6 months)
    by_month: dict[str, dict[str, Any]] = {}
    for r in series:
        by_month[r["date"][:7]] = r
    monthly_keys = sorted(by_month.keys())[-6:]
    monthly_history = [
        {
            "month": m,
            "date": by_month[m]["date"],
            "value": round(by_month[m]["value"], decimals),
        }
        for m in monthly_keys
    ]

    # Daily path from prev month close to latest (with Friday flag)
    daily_rows = [prev_month_close] + curr_month_rows
    daily_path = []
    for r in daily_rows:
        dt = datetime.strptime(r["date"], "%Y-%m-%d")
        daily_path.append(
            {
                "date": r["date"],
                "value": round(r["value"], decimals),
                "is_friday": dt.weekday() == 4,
            }
        )

    return {
        "latest": round(latest["value"], decimals),
        "latest_date": latest["date"],
        "prev_month_close": round(prev_month_close["value"], decimals),
        "prev_month_date": prev_month_close["date"],
        "prev_week": round(prev_week_row["value"], decimals),
        "prev_week_date": prev_week_row["date"],
        "wow_abs": round(wow_abs, decimals),
        "wow_pct": round(wow_pct, 2),
        "mtd_abs": round(mtd_abs, decimals),
        "mtd_pct": round(mtd_pct, 2),
        "weekly_path": weekly_points,
        "monthly_history": monthly_history,
        "daily_path": daily_path,
    }


def fetch_ism_pmi(cache: dict[str, Any]) -> dict[str, Any]:
    """Fetch ISM Manufacturing PMI from TradingEconomics public page."""
    try:
        url = "https://tradingeconomics.com/united-states/business-confidence"
        resp = requests.get(url, headers=HEADERS, timeout=20)
        resp.raise_for_status()
        soup = BeautifulSoup(resp.text, "lxml")

        meta = soup.find("meta", {"name": "description"})
        desc = meta["content"] if meta and meta.get("content") else ""

        # Parse calendar/table rows for exact actual & previous ISM Manufacturing PMI
        readings = []
        for tr in soup.select("table tr"):
            cols = [td.get_text(" ", strip=True) for td in tr.find_all(["th", "td"])]
            if len(cols) >= 6 and "ISM Manufacturing PMI" in cols[2]:
                date_str = cols[0]
                month_label = cols[3]
                actual_str = cols[4]
                prev_str = cols[5]
                if actual_str:
                    try:
                        readings.append(
                            {
                                "date": date_str,
                                "month": month_label,
                                "actual": float(actual_str),
                                "previous": float(prev_str) if prev_str else None,
                            }
                        )
                    except ValueError:
                        pass

        if readings:
            latest_r = readings[-1]
            latest_val = latest_r["actual"]
            prev_val = (
                latest_r["previous"]
                if latest_r["previous"] is not None
                else (readings[-2]["actual"] if len(readings) >= 2 else latest_val)
            )
            diff = round(latest_val - prev_val, 2)
            direction = "up" if diff > 0 else ("down" if diff < 0 else "flat")
            regime = "Expanding (>50)" if latest_val >= 50 else "Contracting (<50)"
            return {
                "name": "ISM Manufacturing PMI",
                "frequency": "Monthly (1st business day)",
                "source": "ISM / TradingEconomics",
                "status": "live",
                "latest": latest_val,
                "previous": prev_val,
                "change": diff,
                "unit": "pts",
                "direction": direction,
                "latest_date": latest_r["date"],
                "period_label": latest_r["month"],
                "note": f"{regime}. {'Improving' if diff > 0 else 'Softening' if diff < 0 else 'Unchanged'} MoM ({prev_val} -> {latest_val}).",
                "summary_text": desc[:220] if desc else "",
            }
    except Exception as exc:
        cached = cache.get("indicators", {}).get("ism_pmi")
        if cached:
            cached["status"] = f"cached ({exc.__class__.__name__})"
            return cached
        raise RuntimeError(f"ISM PMI fetch failed: {exc}") from exc

    cached = cache.get("indicators", {}).get("ism_pmi")
    if cached:
        cached["status"] = "cached (parse fallback)"
        return cached
    raise RuntimeError("ISM PMI could not be parsed")


def fetch_consumer_confidence(cache: dict[str, Any]) -> dict[str, Any]:
    """Fetch Conference Board Consumer Confidence (Headline + Expectations)."""
    try:
        url = "https://www.conference-board.org/topics/consumer-confidence"
        resp = requests.get(url, headers=HEADERS, timeout=20)
        resp.raise_for_status()
        txt = BeautifulSoup(resp.text, "lxml").get_text(" ", strip=True)

        headline_m = re.search(
            r"Consumer Confidence Index\s*®?\s*(?:declined|fell|rose|increased|edged|was unchanged).*?to\s+(\d+\.\d+).*?from\s+(\d+\.\d+)",
            txt,
            re.IGNORECASE,
        )
        if not headline_m:
            headline_m = re.search(
                r"Consumer Confidence Index\s*®?.*?(\d+\.\d+)\s*\(1985=100\).*?from\s+(\d+\.\d+)",
                txt,
                re.IGNORECASE,
            )

        exp_m = re.search(
            r"Expectations Index[^.]{0,160}?(?:fell|declined|rose|increased|edged)[^.]{0,60}?to\s+(\d+\.\d+)",
            txt,
            re.IGNORECASE,
        )

        if headline_m:
            latest_val = float(headline_m.group(1))
            prev_val = float(headline_m.group(2))
            exp_val = float(exp_m.group(1)) if exp_m else None
            diff = round(latest_val - prev_val, 1)
            direction = "up" if diff > 0 else ("down" if diff < 0 else "flat")

            warnings = []
            if exp_val is not None and exp_val < 80:
                warnings.append(f"Expectations {exp_val} (<80 recession watch)")
            if latest_val < 90:
                warnings.append("Headline <90 (worried)")
            elif latest_val > 100:
                warnings.append("Headline >100 (confident)")

            return {
                "name": "Consumer Confidence",
                "frequency": "Monthly (Last Tuesday)",
                "source": "The Conference Board",
                "status": "live",
                "latest": latest_val,
                "previous": prev_val,
                "change": diff,
                "unit": "pts",
                "direction": direction,
                "expectations": exp_val,
                "latest_date": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
                "note": " | ".join(warnings) if warnings else "Stable household sentiment.",
            }
    except Exception as exc:
        cached = cache.get("indicators", {}).get("consumer_confidence")
        if cached:
            cached["status"] = f"cached ({exc.__class__.__name__})"
            return cached
        raise RuntimeError(f"Consumer Confidence fetch failed: {exc}") from exc

    cached = cache.get("indicators", {}).get("consumer_confidence")
    if cached:
        cached["status"] = "cached (parse fallback)"
        return cached
    raise RuntimeError("Consumer Confidence could not be parsed")


def fetch_sp500_eps(cache: dict[str, Any]) -> dict[str, Any]:
    """Fetch S&P 500 forward earnings growth from FactSet Earnings Insight RSS."""
    try:
        url = "https://insight.factset.com/topic/earnings/rss.xml"
        resp = requests.get(url, headers=HEADERS, timeout=20)
        resp.raise_for_status()
        root = ET.fromstring(resp.text)

        growth_items = []
        for item in root.findall(".//item"):
            title = item.findtext("title") or ""
            pub_date = item.findtext("pubDate") or ""
            m = re.search(r"Earnings Growth of\s+(-?\d+\.\d+)%", title, re.IGNORECASE)
            if m:
                growth_items.append(
                    {
                        "title": title.strip(),
                        "pub_date": pub_date.strip(),
                        "growth_pct": float(m.group(1)),
                    }
                )

        if growth_items:
            latest_item = growth_items[0]
            prev_item = growth_items[1] if len(growth_items) > 1 else latest_item
            latest_val = latest_item["growth_pct"]
            prev_val = prev_item["growth_pct"]
            diff = round(latest_val - prev_val, 2)
            direction = "up" if latest_val > 0 else ("down" if latest_val < 0 else "flat")
            return {
                "name": "S&P 500 EPS Growth",
                "frequency": "Weekly / Quarterly",
                "source": "FactSet Earnings Insight",
                "status": "live",
                "latest": latest_val,
                "previous": prev_val,
                "change": diff,
                "unit": "%",
                "direction": direction,
                "latest_date": latest_item["pub_date"][:16],
                "headline": latest_item["title"],
                "note": "Positive forward earnings growth supports equity valuations."
                if latest_val > 0
                else "Negative earnings growth — valuation support weakened.",
            }
    except Exception as exc:
        cached = cache.get("indicators", {}).get("sp500_eps")
        if cached:
            cached["status"] = f"cached ({exc.__class__.__name__})"
            return cached
        raise RuntimeError(f"S&P 500 EPS fetch failed: {exc}") from exc

    cached = cache.get("indicators", {}).get("sp500_eps")
    if cached:
        cached["status"] = "cached (parse fallback)"
        return cached
    raise RuntimeError("S&P 500 EPS could not be parsed")


def main() -> None:
    cache = load_existing_cache()

    # 1. FRED Daily & Weekly Series
    hy_series = fetch_fred_series("BAMLH0A0HYM2", limit=220)
    hy_views = build_time_views(hy_series, decimals=2)
    hy_mtd_bps = round(hy_views["mtd_abs"] * 100, 1)
    hy_wow_bps = round(hy_views["wow_abs"] * 100, 1)
    hy_dir = "down" if hy_mtd_bps < 0 else ("up" if hy_mtd_bps > 0 else "flat")

    claims_4wk = fetch_fred_series("IC4WSA", limit=60)
    claims_1wk = fetch_fred_series("ICSA", limit=60)
    claims_views = build_time_views(claims_4wk, decimals=0)
    claims_latest_1wk = int(claims_1wk[-1]["value"]) if claims_1wk else None
    claims_prev_4wk = int(claims_4wk[-2]["value"]) if len(claims_4wk) >= 2 else int(claims_views["latest"])
    claims_wow_diff = int(claims_views["latest"] - claims_prev_4wk)
    claims_dir = "up" if claims_wow_diff > 0 else ("down" if claims_wow_diff < 0 else "flat")

    real_series = fetch_fred_series("DFII10", limit=220)
    exp_series = fetch_fred_series("T10YIE", limit=220)
    nom_series = fetch_fred_series("DGS10", limit=220)

    real_views = build_time_views(real_series, decimals=2)
    exp_views = build_time_views(exp_series, decimals=2)
    nom_latest = round(nom_series[-1]["value"], 2) if nom_series else None

    real_mtd_bps = round(real_views["mtd_abs"] * 100, 1)
    real_wow_bps = round(real_views["wow_abs"] * 100, 1)
    exp_mtd_bps = round(exp_views["mtd_abs"] * 100, 1)
    real_dir = "up" if real_mtd_bps > 0 else ("down" if real_mtd_bps < 0 else "flat")

    # 2. Copper / Gold Ratio (Yahoo Finance)
    cu_series = fetch_yahoo_series("HG=F", period="9mo")
    au_series = fetch_yahoo_series("GC=F", period="9mo")
    au_map = {r["date"]: r["value"] for r in au_series}
    cu_au_series = [
        {"date": r["date"], "value": (r["value"] / au_map[r["date"]]) * 1000}
        for r in cu_series
        if r["date"] in au_map and au_map[r["date"]] > 0
    ]
    cu_au_views = build_time_views(cu_au_series, decimals=3)
    ma20 = sum(r["value"] for r in cu_au_series[-20:]) / min(20, len(cu_au_series))
    vs_ma20_pct = round((cu_au_views["latest"] - ma20) / ma20 * 100, 2) if ma20 else 0.0
    cu_au_dir = "up" if cu_au_views["mtd_pct"] > 0 else ("down" if cu_au_views["mtd_pct"] < 0 else "flat")

    # 3. 3 Non-FRED Automated Series
    ism = fetch_ism_pmi(cache)
    confidence = fetch_consumer_confidence(cache)
    sp500_eps = fetch_sp500_eps(cache)

    # 4. 4 Indices (Yahoo Finance)
    index_defs = [
        ("spx500", "SPX500", "^GSPC"),
        ("nas100", "NAS100", "^NDX"),
        ("us30", "US30 Dow", "^DJI"),
        ("russell2000", "Russell 2000", "^RUT"),
    ]
    indices: dict[str, Any] = {}
    for key, label, ticker in index_defs:
        s = fetch_yahoo_series(ticker, period="9mo")
        v = build_time_views(s, decimals=2)
        prev_day = s[-2]["value"] if len(s) >= 2 else v["latest"]
        day_pct = round((v["latest"] - prev_day) / prev_day * 100, 2) if prev_day else 0.0
        indices[key] = {
            "name": label,
            "ticker": ticker,
            "day_pct": day_pct,
            "direction": "up" if v["mtd_pct"] > 0 else ("down" if v["mtd_pct"] < 0 else "flat"),
            **v,
        }

    payload = {
        "updated_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        "indices": indices,
        "indicators": {
            "ism_pmi": ism,
            "hy_spread": {
                "name": "HY Credit Spread",
                "frequency": "Daily",
                "source": "FRED (BAMLH0A0HYM2)",
                "status": "live",
                "unit": "%",
                "mtd_bps": hy_mtd_bps,
                "wow_bps": hy_wow_bps,
                "direction": hy_dir,
                "warning_50bps": hy_wow_bps >= 50 or hy_mtd_bps >= 50,
                "note": (
                    "Warning: +50bps widening (credit stress)."
                    if (hy_wow_bps >= 50 or hy_mtd_bps >= 50)
                    else ("Tightening spread = relaxed credit." if hy_mtd_bps < 0 else "Widening spread = caution.")
                ),
                **hy_views,
            },
            "sp500_eps": sp500_eps,
            "jobless_claims": {
                "name": "Initial Jobless Claims (4-Wk Avg)",
                "frequency": "Weekly (Thursday)",
                "source": "FRED (IC4WSA / ICSA)",
                "status": "live",
                "unit": "claims",
                "latest_1wk": claims_latest_1wk,
                "prev_4wk": claims_prev_4wk,
                "wow_diff": claims_wow_diff,
                "direction": claims_dir,
                "note": (
                    "4-week average falling = labor market healthy."
                    if claims_wow_diff < 0
                    else "4-week average rising = watch for layoffs."
                ),
                **claims_views,
            },
            "copper_gold": {
                "name": "Copper / Gold Ratio",
                "frequency": "Daily Close (x1000)",
                "source": "Yahoo Finance (HG=F / GC=F)",
                "status": "live",
                "unit": "ratio",
                "ma20": round(ma20, 3),
                "vs_ma20_pct": vs_ma20_pct,
                "direction": cu_au_dir,
                "note": (
                    f"Above 20-day avg ({round(ma20, 3)}) = growth beating fear."
                    if vs_ma20_pct >= 0
                    else f"Below 20-day avg ({round(ma20, 3)}) = fear beating growth."
                ),
                **cu_au_views,
            },
            "consumer_confidence": confidence,
            "real_rate": {
                "name": "Real Rate (10Y TIPS)",
                "frequency": "Daily",
                "source": "FRED (DFII10 / T10YIE / DGS10)",
                "status": "live",
                "unit": "%",
                "nominal_10y": nom_latest,
                "expectations_10y": exp_views["latest"],
                "expectations_mtd_bps": exp_mtd_bps,
                "mtd_bps": real_mtd_bps,
                "wow_bps": real_wow_bps,
                "direction": real_dir,
                "expectations_warning": exp_views["latest"] < 2.0,
                "note": (
                    f"Nominal {nom_latest}% - Real {real_views['latest']}% | "
                    f"Expectations {exp_views['latest']}% ({exp_mtd_bps:+}bps MTD)."
                ),
                **real_views,
            },
        },
    }

    DATA_PATH.parent.mkdir(parents=True, exist_ok=True)
    DATA_PATH.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(f"Wrote {DATA_PATH} successfully at {payload['updated_at_utc']}")


if __name__ == "__main__":
    main()
