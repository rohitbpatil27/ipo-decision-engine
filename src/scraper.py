import re
import zlib
import datetime
import requests
from bs4 import BeautifulSoup
from typing import List, Optional, Tuple, Dict, Any

from src.config import (
    IS_VERCEL,
    NSE_HOME_URL,
    NSE_CURRENT_ISSUES_URL,
    NSE_UPCOMING_ISSUES_URL,
    NSE_PAST_ISSUES_URL,
    NSE_IPO_DETAIL_URL,
    CHITTORGARH_BASE_URL,
    HTTP_HEADERS
)
from src.models import (
    IPODetail,
    StatusType,
    FinancialYearItem
)
from src.decision_engine import DecisionEngine
from src.storage import Storage, _normalize_company_name

class IPOScraper:
    def __init__(self, storage: Optional[Storage] = None):
        self.storage = storage or Storage()
        self.session = requests.Session()
        self.session.headers.update(HTTP_HEADERS)
        self._chittorgarh_map: Dict[str, str] = {}

    def _load_chittorgarh_map(self):
        try:
            resp = self.session.get(f"{CHITTORGARH_BASE_URL}/ipo/ipo_list.asp", timeout=12)
            if resp.status_code == 200:
                soup = BeautifulSoup(resp.text, 'html.parser')
                links = soup.find_all('a', href=re.compile(r'/ipo/[a-z0-9-]+-ipo/\d+/'))
                for l in links:
                    name_clean = l.get_text(strip=True).replace(' IPO', '').strip().lower()
                    href = l.get('href')
                    if href and not href.startswith('http'):
                        href = f"{CHITTORGARH_BASE_URL}{href}"
                    self._chittorgarh_map[name_clean] = href
        except Exception as e:
            print(f"Could not preload Chittorgarh map: {e}")

    def run_sync(self) -> List[IPODetail]:
        """
        Executes a complete online update cycle:
        1. Fetches live & upcoming (and recent past in non-serverless mode) Mainboard IPOs from NSE India
        2. Filters strictly for Mainboard Equity IPOs (excludes SMEs)
        3. Enriches each IPO with official NSE bidDetails & DRHP fundamentals (reusing cached financials when available)
        4. Calculates analytical metrics
        5. Persists in DB and returns records
        """
        self._chittorgarh_loaded = False
        raw_ipos = self._fetch_live_ipos()
        existing_by_name = {
            _normalize_company_name(x.name): x for x in self.storage.get_all_ipos()
        }
        processed: List[IPODetail] = []

        for item in raw_ipos:
            try:
                detail = self._process_single_ipo(item, existing_by_name=existing_by_name)
                if detail:
                    processed.append(detail)
            except Exception as e:
                print(f"Error processing IPO {item.get('companyName') or item.get('company')}: {e}")

        # Rank all IPOs in explicit order
        ranked = DecisionEngine.rank_ipos(processed)
        for ipo in ranked:
            self.storage.save_ipo(ipo)

        return ranked

    def _init_nse_session(self):
        """Initializes NSE session cookies required by NSE API endpoints."""
        try:
            self.session.get(NSE_HOME_URL, timeout=6)
        except Exception as e:
            print(f"Warning: NSE session init failed: {e}")

    def _fetch_live_ipos(self) -> List[Dict[str, Any]]:
        self._init_nse_session()
        by_symbol: Dict[str, Dict[str, Any]] = {}

        # 1. Currently Open Mainboard IPOs
        try:
            resp = self.session.get(NSE_CURRENT_ISSUES_URL, timeout=6)
            if resp.status_code == 200:
                for x in resp.json():
                    sym = str(x.get("symbol", "")).strip().upper()
                    series = str(x.get("series", "")).strip().upper()
                    segment = str(x.get("segment", "")).strip().upper()
                    if sym and (series in ("EQUITY", "EQ") or segment == "EQUITY") and series != "SME" and segment != "SME":
                        x["_source_status"] = "O"
                        by_symbol[sym] = x
        except Exception as e:
            print(f"Error fetching NSE current IPOs: {e}")

        # 2. Upcoming Mainboard IPOs
        try:
            resp = self.session.get(NSE_UPCOMING_ISSUES_URL, timeout=6)
            if resp.status_code == 200:
                for x in resp.json():
                    sym = str(x.get("symbol", "")).strip().upper()
                    series = str(x.get("series", "")).strip().upper()
                    segment = str(x.get("segment", "")).strip().upper()
                    if sym and (series in ("EQUITY", "EQ") or segment == "EQUITY") and series != "SME" and segment != "SME" and sym not in by_symbol:
                        x["_source_status"] = "U"
                        by_symbol[sym] = x
        except Exception as e:
            print(f"Error fetching NSE upcoming IPOs: {e}")

        # 3. Recent Past / Closed Mainboard IPOs (skip on Vercel serverless to stay under timeout)
        if not IS_VERCEL:
            try:
                resp = self.session.get(NSE_PAST_ISSUES_URL, timeout=10)
                if resp.status_code == 200:
                    count = 0
                    for x in resp.json():
                        sym = str(x.get("symbol", "")).strip().upper()
                        sec_type = str(x.get("securityType", "")).strip().upper()
                        if sym and sec_type in ("EQUITY", "EQ") and sym not in by_symbol:
                            x["_source_status"] = "C"
                            by_symbol[sym] = x
                            count += 1
                            if count >= 6:
                                break
            except Exception as e:
                print(f"Error fetching NSE past IPOs: {e}")

        return list(by_symbol.values())

    @staticmethod
    def _parse_nse_date(date_str: Optional[str]) -> Optional[str]:
        if not date_str or str(date_str).strip() in ["-", "", "TBD"]:
            return None
        s = str(date_str).strip()
        for fmt in ("%d-%b-%Y", "%Y-%m-%d", "%d-%m-%Y"):
            try:
                return datetime.datetime.strptime(s[:11], fmt).strftime("%Y-%m-%d")
            except ValueError:
                continue
        return s

    @staticmethod
    def _parse_nse_price(price_str: Optional[str]) -> Tuple[Optional[float], str]:
        if not price_str or str(price_str).strip() in ["-", ""]:
            return None, "TBD"
        nums = re.findall(r'(\d+(?:\.\d+)?)', str(price_str).replace(",", ""))
        if not nums:
            return None, "TBD"
        upper = float(nums[-1])
        if len(nums) >= 2 and float(nums[0]) != upper:
            band = f"₹{nums[0]} - ₹{nums[-1]}"
        else:
            band = f"₹{nums[-1]}"
        return upper, band

    def _fetch_nse_detail(self, symbol: str, price_val: Optional[float] = None) -> Dict[str, Any]:
        result: Dict[str, Any] = {
            "total_sub": None,
            "qib_sub": None,
            "nii_sub": None,
            "retail_sub": None,
            "lot_size": None,
            "fresh_cr": None,
            "ofs_cr": None,
            "issue_size_cr": None,
            "rhp_url": None,
        }
        try:
            resp = self.session.get(NSE_IPO_DETAIL_URL.format(symbol=symbol), timeout=6)
            if resp.status_code != 200:
                return result
            data = resp.json()

            # Parse category-wise subscription from bidDetails
            for row in data.get("bidDetails", []):
                cat = str(row.get("category", "")).strip()
                sr = str(row.get("srNo", "") or "").strip()
                val_str = str(row.get("noOfTime", "") or "").strip()
                if not val_str:
                    continue
                try:
                    val = round(float(val_str), 2)
                except ValueError:
                    continue

                if cat.lower() == "total":
                    result["total_sub"] = val
                elif sr == "1" or "Qualified Institutional Buyers" in cat:
                    result["qib_sub"] = val
                elif sr == "2" or cat == "Non Institutional Investors":
                    result["nii_sub"] = val
                elif sr == "3" or "Retail Individual Investors" in cat:
                    result["retail_sub"] = val

            # Parse issueInfo metadata
            for item in data.get("issueInfo", {}).get("dataList", []):
                title = str(item.get("title") or "").strip()
                val = str(item.get("value") or "").strip()
                if title == "Bid Lot":
                    m = re.search(r'(\d+)', val.replace(",", ""))
                    if m:
                        result["lot_size"] = int(m.group(1))
                elif title == "Red Herring Prospectus" and val.startswith("http"):
                    result["rhp_url"] = val
                elif title == "Issue Size":
                    m_fresh_rs = re.search(r'Fresh\s+issue[^0-9]*Rs\.?\s*([0-9.,]+)\s*million', val, re.IGNORECASE)
                    m_fresh_sh = re.search(r'Fresh\s+issue[^0-9]*([0-9.,]+)\s*Equity\s*Shares', val, re.IGNORECASE)
                    m_ofs_rs = re.search(r'Offer\s+(?:for|of)\s+sale[^0-9]*Rs\.?\s*([0-9.,]+)\s*million', val, re.IGNORECASE)
                    m_ofs_sh = re.search(r'Offer\s+(?:for|of)\s+sale[^0-9]*([0-9.,]+)\s*Equity\s*Shares', val, re.IGNORECASE)

                    if m_fresh_rs:
                        result["fresh_cr"] = round(float(m_fresh_rs.group(1).replace(",", "")) / 10.0, 2)
                    elif m_fresh_sh and price_val:
                        shares = float(m_fresh_sh.group(1).replace(",", ""))
                        result["fresh_cr"] = round((shares * price_val) / 10_000_000.0, 2)

                    if m_ofs_rs:
                        result["ofs_cr"] = round(float(m_ofs_rs.group(1).replace(",", "")) / 10.0, 2)
                    elif m_ofs_sh and price_val:
                        shares = float(m_ofs_sh.group(1).replace(",", ""))
                        result["ofs_cr"] = round((shares * price_val) / 10_000_000.0, 2)

                    # If only one component is mentioned in the offering text, the other is 0
                    if result["ofs_cr"] is not None and result["fresh_cr"] is None and not re.search(r'Fresh\s+issue', val, re.IGNORECASE):
                        result["fresh_cr"] = 0.0
                    if result["fresh_cr"] is not None and result["ofs_cr"] is None and not re.search(r'Offer\s+(?:for|of)\s+sale', val, re.IGNORECASE):
                        result["ofs_cr"] = 0.0

                    if result["fresh_cr"] is not None or result["ofs_cr"] is not None:
                        tot_cr = (result["fresh_cr"] or 0.0) + (result["ofs_cr"] or 0.0)
                        if tot_cr > 0:
                            result["issue_size_cr"] = f"₹{tot_cr:,.2f} Cr"

        except Exception as e:
            print(f"Error fetching NSE detail for {symbol}: {e}")
        return result

    def _process_single_ipo(self, raw: Dict[str, Any], existing_by_name: Optional[Dict[str, IPODetail]] = None) -> Optional[IPODetail]:
        symbol = str(raw.get("symbol", "")).strip().upper()
        if not symbol:
            return None

        raw_name = str(raw.get("companyName") or raw.get("company") or symbol).strip()
        ipo_id = zlib.crc32(symbol.encode("utf-8")) & 0x7FFFFFFF
        slug = f"/ipo/{symbol.lower()}/"

        # Price parsing
        price_raw = raw.get("issuePrice") or raw.get("priceRange")
        if price_raw == "-" and raw.get("priceRange"):
            price_raw = raw.get("priceRange")
        price_val, price_band = self._parse_nse_price(price_raw)

        # Dates & Status
        open_date_str = self._parse_nse_date(raw.get("issueStartDate") or raw.get("ipoStartDate"))
        close_date_str = self._parse_nse_date(raw.get("issueEndDate") or raw.get("ipoEndDate"))
        listing_date = self._parse_nse_date(raw.get("listingDate"))

        status_code = str(raw.get("_source_status", "U")).strip().upper()
        status = self._derive_status(status_code, open_date_str, close_date_str)
        if listing_date and listing_date != "-":
            status = StatusType.LISTED

        # Fetch official NSE detail (subscription breakdown, lot size, fresh/OFS, RHP)
        nse_detail = self._fetch_nse_detail(symbol, price_val)

        # Prefer consolidated NSE+BSE subscription if present on current-issue feed
        total_sub = nse_detail["total_sub"]
        for k in ("noOfTotalMeantcons", "noOfTime"):
            val_str = str(raw.get(k, "") or "").strip()
            if val_str:
                try:
                    parsed = round(float(val_str), 2)
                    if parsed > 0:
                        total_sub = parsed
                        break
                except ValueError:
                    pass

        # Reuse cached Chittorgarh DRHP financials if already stored (avoids slow re-scraping on serverless)
        existing = self.storage.get_ipo_by_id(ipo_id)
        if not existing and existing_by_name:
            existing = existing_by_name.get(_normalize_company_name(raw_name))

        if existing and existing.financials:
            financials = existing.financials
            kpis = {
                "roe": existing.fundamentals.roe,
                "roce": existing.fundamentals.roce,
                "debt_to_equity": existing.fundamentals.debt_to_equity,
            }
            pe_val = existing.fundamentals.pe
            eps_val = existing.fundamentals.eps
            chit_fresh_cr = existing.fresh_issue_cr
            chit_ofs_cr = existing.ofs_cr
        else:
            if not getattr(self, "_chittorgarh_loaded", False):
                self._load_chittorgarh_map()
                self._chittorgarh_loaded = True
            financials, kpis, pe_val, eps_val, chit_fresh_cr, chit_ofs_cr = self._scrape_chittorgarh_details(raw_name, slug)

        fresh_cr = nse_detail["fresh_cr"] if nse_detail["fresh_cr"] is not None else chit_fresh_cr
        ofs_cr = nse_detail["ofs_cr"] if nse_detail["ofs_cr"] is not None else chit_ofs_cr
        lot_val = nse_detail["lot_size"]
        issue_size_clean = nse_detail["issue_size_cr"] or "TBD"

        roe_val = kpis.get("roe")
        roce_val = kpis.get("roce")
        de_val = kpis.get("debt_to_equity")

        # Compute OFS Ratio
        ofs_ratio_val = None
        if fresh_cr is not None and ofs_cr is not None:
            tot = fresh_cr + ofs_cr
            if tot > 0:
                ofs_ratio_val = round((ofs_cr / tot) * 100, 1)
        elif ofs_cr is not None and fresh_cr == 0:
            ofs_ratio_val = 100.0

        # Evaluate Fundamentals
        fundamentals = DecisionEngine.evaluate_fundamentals(
            roe=roe_val,
            roce=roce_val,
            debt_to_equity=de_val,
            pe=pe_val,
            eps=eps_val,
            financials=financials
        )

        # Evaluate Official NSE Subscription Demand
        hype = DecisionEngine.evaluate_hype(
            subscription=total_sub,
            price=price_val,
            qib_sub=nse_detail["qib_sub"],
            nii_sub=nse_detail["nii_sub"],
            retail_sub=nse_detail["retail_sub"]
        )

        # Resolve Final Decision with Book Wisdom
        decision = DecisionEngine.resolve_decision(
            fundamentals=fundamentals,
            hype=hype,
            company_name=raw_name,
            fresh_issue_cr=fresh_cr,
            ofs_cr=ofs_cr,
            ofs_ratio_pct=ofs_ratio_val
        )

        now_str = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        return IPODetail(
            id=ipo_id,
            name=raw_name,
            slug=slug,
            category="IPO",
            status=status,
            price=price_val,
            price_band=price_band,
            lot_size=lot_val,
            issue_size_cr=issue_size_clean,
            fresh_issue_cr=fresh_cr,
            ofs_cr=ofs_cr,
            ofs_ratio_pct=ofs_ratio_val,
            open_date=open_date_str if open_date_str else "TBD",
            close_date=close_date_str if close_date_str else "TBD",
            allotment_date="TBD",
            listing_date=listing_date if listing_date else "TBD",
            fundamentals=fundamentals,
            financials=financials,
            hype=hype,
            decision=decision,
            book_wisdom=decision.book_wisdom,
            updated_at=now_str,
            source_url=nse_detail["rhp_url"]
        )

    def _derive_status(
        self,
        status_code: str,
        open_dt: Optional[str],
        close_dt: Optional[str]
    ) -> StatusType:
        # Check explicit code first
        if status_code in ["O", "CT"]:
            return StatusType.OPEN
        elif status_code in ["C", "LT"]:
            return StatusType.CLOSED
        elif status_code in ["LP", "LN", "L"]:
            return StatusType.LISTED
        elif status_code == "U":
            # Cross-verify with date if available
            today = datetime.date.today()
            if open_dt and close_dt:
                try:
                    o_date = datetime.datetime.strptime(open_dt[:10], "%Y-%m-%d").date()
                    c_date = datetime.datetime.strptime(close_dt[:10], "%Y-%m-%d").date()
                    if o_date <= today <= c_date:
                        return StatusType.OPEN
                    elif today > c_date:
                        return StatusType.CLOSED
                    elif today < o_date:
                        return StatusType.UPCOMING
                except Exception:
                    pass
            return StatusType.UPCOMING

        return StatusType.UPCOMING

    def _scrape_chittorgarh_details(
        self,
        company_name: str,
        investorgain_slug: str
    ) -> Tuple[List[FinancialYearItem], Dict[str, Optional[float]], Optional[float], Optional[float], Optional[float], Optional[float]]:
        financials: List[FinancialYearItem] = []
        kpis: Dict[str, Optional[float]] = {"roe": None, "roce": None, "debt_to_equity": None}
        pe_val = None
        eps_val = None
        fresh_cr = None
        ofs_cr = None

        clean_name = re.sub(r'[^a-zA-Z0-9\s]', '', company_name).strip().lower()
        slug_tokens = clean_name.replace(" ", "-")

        urls_to_try = []

        # 1. Check exact or partial match in preloaded Chittorgarh map
        for k, v in self._chittorgarh_map.items():
            if k in clean_name or clean_name in k or (len(k) > 4 and k[:6] in clean_name):
                urls_to_try.append(v)
                break

        # 2. Add fallback slug heuristics
        urls_to_try.append(f"{CHITTORGARH_BASE_URL}/ipo/{slug_tokens}-ipo/")
        if investorgain_slug.startswith("/ipo/"):
            urls_to_try.append(f"{CHITTORGARH_BASE_URL}{investorgain_slug}")

        for url in filter(None, urls_to_try):
            try:
                resp = self.session.get(url, timeout=10)
                if resp.status_code != 200:
                    continue

                soup = BeautifulSoup(resp.text, 'html.parser')
                
                # 0. Scrape Fresh Issue vs OFS
                for row in soup.find_all('tr'):
                    txt = row.get_text()
                    if "Fresh Issue" in txt:
                        m = re.search(r'₹\s*([0-9.,]+)\s*Cr', txt, re.IGNORECASE)
                        if m:
                            try:
                                fresh_cr = float(m.group(1).replace(',', ''))
                            except ValueError:
                                pass
                    if "Offer for Sale" in txt or "OFS" in txt:
                        m = re.search(r'₹\s*([0-9.,]+)\s*Cr', txt, re.IGNORECASE)
                        if m:
                            try:
                                ofs_cr = float(m.group(1).replace(',', ''))
                            except ValueError:
                                pass

                # 1. Scrape Financials Table
                fin_table = None
                for t in soup.find_all('table'):
                    txt = t.get_text()
                    if "Period Ended" in txt and ("Assets" in txt or "Total Income" in txt or "Profit After Tax" in txt):
                        fin_table = t
                        break

                if fin_table:
                    financials = self._parse_financial_table(fin_table)

                # 2. Scrape KPI Table
                for t in soup.find_all('table'):
                    txt = t.get_text()
                    if "KPI" in txt or "ROE" in txt:
                        for row in t.find_all('tr'):
                            cells = [td.get_text(strip=True) for td in row.find_all(['td', 'th'])]
                            if len(cells) >= 2:
                                metric = cells[0].upper()
                                val_clean = cells[1].replace('%', '').replace(',', '').strip()
                                try:
                                    num = float(val_clean)
                                    if "ROE" in metric and kpis["roe"] is None:
                                        kpis["roe"] = num
                                    elif "ROCE" in metric and kpis["roce"] is None:
                                        kpis["roce"] = num
                                    elif ("DEBT/EQUITY" in metric or "DEBT TO EQUITY" in metric) and kpis["debt_to_equity"] is None:
                                        kpis["debt_to_equity"] = num
                                except ValueError:
                                    pass

                # 3. Scrape Valuation Table
                for t in soup.find_all('table'):
                    txt = t.get_text()
                    if "Valuation Metric" in txt or "P/E" in txt:
                        for row in t.find_all('tr'):
                            cells = [td.get_text(strip=True) for td in row.find_all(['td', 'th'])]
                            if len(cells) >= 2:
                                metric = cells[0].upper()
                                target_val = cells[-1] if len(cells) > 2 else cells[1]
                                val_clean = target_val.replace(',', '').strip()
                                try:
                                    num = float(val_clean)
                                    if "P/E" in metric and pe_val is None:
                                        pe_val = num
                                    elif "EPS" in metric and eps_val is None:
                                        eps_val = num
                                except ValueError:
                                    pass

                if financials or kpis["roe"] is not None:
                    break

            except Exception as e:
                pass

        return financials, kpis, pe_val, eps_val, fresh_cr, ofs_cr

    def _parse_financial_table(self, table) -> List[FinancialYearItem]:
        rows = table.find_all('tr')
        if not rows:
            return []

        header_cells = [th.get_text(strip=True) for th in rows[0].find_all(['th', 'td'])]
        periods = header_cells[1:]
        if not periods:
            return []

        # Map metric rows
        metrics: Dict[str, List[Optional[float]]] = {}
        for r in rows[1:]:
            cells = [td.get_text(strip=True) for td in r.find_all(['td', 'th'])]
            if len(cells) < 2:
                continue
            name = cells[0].lower()
            vals = []
            for c in cells[1:]:
                clean_num = c.replace(',', '').replace('₹', '').strip()
                try:
                    vals.append(float(clean_num))
                except ValueError:
                    vals.append(None)
            
            if "asset" in name:
                metrics["assets"] = vals
            elif "total income" in name or "revenue" in name:
                metrics["revenue"] = vals
            elif "profit after tax" in name or "pat" in name:
                metrics["pat"] = vals
            elif "net worth" in name:
                metrics["net_worth"] = vals
            elif "borrowing" in name:
                metrics["borrowing"] = vals

        items: List[FinancialYearItem] = []
        for idx, period in enumerate(periods):
            items.append(FinancialYearItem(
                period=period,
                assets_cr=metrics.get("assets", [None]*len(periods))[idx] if idx < len(metrics.get("assets", [])) else None,
                revenue_cr=metrics.get("revenue", [None]*len(periods))[idx] if idx < len(metrics.get("revenue", [])) else None,
                pat_cr=metrics.get("pat", [None]*len(periods))[idx] if idx < len(metrics.get("pat", [])) else None,
                net_worth_cr=metrics.get("net_worth", [None]*len(periods))[idx] if idx < len(metrics.get("net_worth", [])) else None,
                borrowing_cr=metrics.get("borrowing", [None]*len(periods))[idx] if idx < len(metrics.get("borrowing", [])) else None
            ))

        return items
