# Kamurai Macro Sentiment Tracker

Automated macro sentiment and market index dashboard built for **GitHub Pages** + **GitHub Actions**.

## Features
- **Stats & Growth Only** (no scoring): displays latest readings, WoW / MTD changes, and direction.
- **Weekly & Monthly Views**: switch between Weekly View (week-by-week path + WoW growth) and Monthly View (Previous → Latest + 6-month closes), plus expandable **Daily Path** tables with Friday closes bolded.
- **100% Automated Data Pipeline**:
  - **FRED** (`BAMLH0A0HYM2`, `IC4WSA`, `ICSA`, `DFII10`, `T10YIE`, `DGS10`)
  - **Yahoo Finance** (`HG=F`, `GC=F`, `^GSPC`, `^NDX`, `^DJI`, `^RUT`)
  - **Automated Releases**: ISM Manufacturing PMI (TradingEconomics), S&P 500 Forward EPS Growth (FactSet Earnings Insight RSS), Consumer Confidence (The Conference Board)

## Launching on GitHub
1. Push this repository to GitHub.
2. Go to **Settings → Pages** and set Source to **Deploy from a branch** → `main` / `/ (root)`.
3. *(Optional, recommended)* Go to **Settings → Secrets and variables → Actions** and add `FRED_API_KEY` (free from fred.stlouisfed.org). If omitted, the script automatically falls back to FRED's public CSV endpoint.
4. Go to **Actions → Update Macro Sentiment Data → Run workflow** to verify the scheduled updater.
