import os
import shutil
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent

# Detect Vercel serverless environment (read-only filesystem except /tmp)
IS_VERCEL = bool(os.environ.get("VERCEL"))

if IS_VERCEL:
    DATA_DIR = Path("/tmp")
    DB_PATH = DATA_DIR / "ipo_advisor.db"
    
    # Seed /tmp/ipo_advisor.db from bundled data/ipo_advisor.db on cold start
    bundled_db = BASE_DIR / "data" / "ipo_advisor.db"
    if not DB_PATH.exists() and bundled_db.exists():
        try:
            shutil.copy2(bundled_db, DB_PATH)
        except Exception as e:
            print(f"Warning: Could not seed /tmp DB: {e}")
else:
    DATA_DIR = BASE_DIR / "data"
    try:
        DATA_DIR.mkdir(exist_ok=True)
    except Exception:
        pass
    DB_PATH = DATA_DIR / "ipo_advisor.db"

FRONTEND_DIR = BASE_DIR / "frontend"

# Scraper Endpoints & Headers
NSE_HOME_URL = "https://www.nseindia.com/market-data/all-upcoming-issues-ipo"
NSE_CURRENT_ISSUES_URL = "https://www.nseindia.com/api/ipo-current-issue"
NSE_UPCOMING_ISSUES_URL = "https://www.nseindia.com/api/all-upcoming-issues?category=ipo"
NSE_PAST_ISSUES_URL = "https://www.nseindia.com/api/public-past-issues"
NSE_IPO_DETAIL_URL = "https://www.nseindia.com/api/ipo-detail?symbol={symbol}"
CHITTORGARH_BASE_URL = "https://www.chittorgarh.com"

HTTP_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "en-US,en;q=0.9",
    "Referer": "https://www.nseindia.com/market-data/all-upcoming-issues-ipo"
}

# Decision Engine Thresholds
FUNDAMENTAL_STRONG_THRESHOLD = 60.0    # Score >= 60 indicates solid fundamental base
SUB_HIGH_THRESHOLD = 10.0             # Subscription >= 10x indicates strong demand
SUB_VERY_HIGH_THRESHOLD = 25.0        # Subscription >= 25x indicates frenzied listing demand
SUB_MODERATE_THRESHOLD = 3.0          # Subscription >= 3x indicates moderate demand

# Return and Leverage Ratios
IDEAL_ROE = 15.0                      # ROE >= 15% is healthy
IDEAL_ROCE = 15.0                     # ROCE >= 15% is healthy
IDEAL_DEBT_TO_EQUITY = 1.0            # D/E <= 1.0 is healthy, > 1.5 is risky
IDEAL_PE_BENCHMARK = 35.0             # Fair P/E reference point for broad market offerings

# Update Settings
AUTO_UPDATE_INTERVAL_HOURS = 24       # Daily auto-refresh frequency
