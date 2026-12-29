import datetime
from typing import List, Optional
from src.config import (
    FUNDAMENTAL_STRONG_THRESHOLD,
    SUB_HIGH_THRESHOLD,
    SUB_VERY_HIGH_THRESHOLD,
    SUB_MODERATE_THRESHOLD,
    IDEAL_ROE,
    IDEAL_ROCE,
    IDEAL_DEBT_TO_EQUITY,
    IDEAL_PE_BENCHMARK
)
from src.models import (
    DecisionType,
    DecisionBadgeColor,
    FundamentalAnalysis,
    HypeAnalysis,
    BookWisdomAnalysis,
    IPODecision,
    FinancialYearItem
)

class DecisionEngine:
    """
    Dual-Pillar IPO Quantitative Research Engine with Canonical Investing Frameworks:
    Integrates audited SEBI DRHP corporate fundamentals, Live NSE Subscription Demand,
    and empirical principles from Benjamin Graham, Peter Lynch, Prof. Jay Ritter,
    Warren Buffett, Charlie Munger, and Philip Fisher.
    """

    @staticmethod
    def evaluate_fundamentals(
        roe: Optional[float] = None,
        roce: Optional[float] = None,
        debt_to_equity: Optional[float] = None,
        pe: Optional[float] = None,
        eps: Optional[float] = None,
        financials: Optional[List[FinancialYearItem]] = None
    ) -> FundamentalAnalysis:
        analysis = FundamentalAnalysis()
        analysis.roe = roe
        analysis.roce = roce
        analysis.debt_to_equity = debt_to_equity
        analysis.pe = pe
        analysis.eps = eps

        rev_growth: Optional[float] = None
        pat_growth: Optional[float] = None
        pat_margin: Optional[float] = None

        if financials and len(financials) >= 2:
            latest = financials[0]
            prev = financials[1]
            if latest.revenue_cr and prev.revenue_cr and prev.revenue_cr > 0:
                rev_growth = ((latest.revenue_cr - prev.revenue_cr) / prev.revenue_cr) * 100
            if latest.pat_cr and prev.pat_cr and prev.pat_cr > 0:
                pat_growth = ((latest.pat_cr - prev.pat_cr) / prev.pat_cr) * 100
            if latest.revenue_cr and latest.revenue_cr > 0 and latest.pat_cr is not None:
                pat_margin = (latest.pat_cr / latest.revenue_cr) * 100

        analysis.revenue_growth_yoy = rev_growth
        analysis.pat_growth_yoy = pat_growth
        analysis.pat_margin_pct = pat_margin

        # 1. Growth Score (Max 25 pts)
        growth_pts = 0.0
        if rev_growth is not None:
            if rev_growth >= 20.0:
                growth_pts = 25.0
            elif rev_growth >= 10.0:
                growth_pts = 18.0
            elif rev_growth > 0.0:
                growth_pts = 10.0
            else:
                growth_pts = 0.0
        else:
            growth_pts = 12.5

        # 2. Profitability & PAT Margins (Max 25 pts)
        prof_pts = 0.0
        if pat_growth is not None and pat_margin is not None:
            if pat_margin > 12.0 and pat_growth >= 15.0:
                prof_pts = 25.0
            elif pat_margin > 6.0 and pat_growth > 0.0:
                prof_pts = 18.0
            elif pat_margin > 0.0:
                prof_pts = 10.0
            else:
                prof_pts = 0.0
        elif pat_margin is not None:
            if pat_margin > 10.0:
                prof_pts = 20.0
            elif pat_margin > 0.0:
                prof_pts = 12.0
            else:
                prof_pts = 0.0
        else:
            prof_pts = 12.5

        # 3. Capital Efficiency (ROE & ROCE) (Max 25 pts)
        eff_pts = 0.0
        valid_roe = roe if roe is not None else 0.0
        valid_roce = roce if roce is not None else 0.0

        if valid_roe >= IDEAL_ROE and valid_roce >= IDEAL_ROCE:
            eff_pts = 25.0
        elif valid_roe >= 12.0 or valid_roce >= 12.0:
            eff_pts = 18.0
        elif valid_roe >= 8.0 or valid_roce >= 8.0:
            eff_pts = 10.0
        elif valid_roe > 0.0:
            eff_pts = 5.0
        else:
            eff_pts = 0.0

        # 4. Balance Sheet Leverage (Debt-to-Equity) (Max 15 pts)
        lev_pts = 0.0
        if debt_to_equity is not None:
            if debt_to_equity <= 0.4:
                lev_pts = 15.0
            elif debt_to_equity <= IDEAL_DEBT_TO_EQUITY:
                lev_pts = 11.0
            elif debt_to_equity <= 1.5:
                lev_pts = 6.0
            else:
                lev_pts = 0.0
        else:
            lev_pts = 8.0

        # 5. Valuation Fairness (P/E Ratio) (Max 10 pts)
        val_pts = 0.0
        if pe is not None and pe > 0:
            if pe <= 22.0:
                val_pts = 10.0
            elif pe <= IDEAL_PE_BENCHMARK:
                val_pts = 7.0
            elif pe <= 55.0:
                val_pts = 4.0
            else:
                val_pts = 0.0
        else:
            val_pts = 5.0

        total = growth_pts + prof_pts + eff_pts + lev_pts + val_pts
        analysis.growth_score = round(growth_pts, 1)
        analysis.profitability_score = round(prof_pts, 1)
        analysis.capital_efficiency_score = round(eff_pts, 1)
        analysis.leverage_score = round(lev_pts, 1)
        analysis.valuation_score = round(val_pts, 1)
        analysis.total_score = round(total, 1)
        analysis.is_strong = (total >= FUNDAMENTAL_STRONG_THRESHOLD)

        return analysis

    @staticmethod
    def evaluate_hype(
        subscription: Optional[float] = None,
        price: Optional[float] = None,
        qib_sub: Optional[float] = None,
        nii_sub: Optional[float] = None,
        retail_sub: Optional[float] = None
    ) -> HypeAnalysis:
        hype = HypeAnalysis()
        hype.price = price
        hype.subscription_times = subscription
        hype.qib_sub = qib_sub
        hype.nii_sub = nii_sub
        hype.retail_sub = retail_sub

        if subscription is None or subscription <= 0:
            hype.hype_score = 0.0
            hype.demand_level = "Awaiting Bids"
            return hype

        if subscription >= 50.0:
            score = 100.0
            demand = "Frenzied"
        elif subscription >= SUB_VERY_HIGH_THRESHOLD:
            score = 85.0
            demand = "Very High"
        elif subscription >= SUB_HIGH_THRESHOLD:
            score = 70.0
            demand = "High"
        elif subscription >= SUB_MODERATE_THRESHOLD:
            score = 50.0
            demand = "Moderate"
        elif subscription >= 1.0:
            score = 30.0
            demand = "Low"
        else:
            score = 15.0
            demand = "Weak"

        hype.hype_score = round(score, 1)
        hype.demand_level = demand
        return hype

    @staticmethod
    def evaluate_book_wisdom(
        fundamentals: FundamentalAnalysis,
        hype: HypeAnalysis,
        fresh_issue_cr: Optional[float] = None,
        ofs_cr: Optional[float] = None,
        ofs_ratio_pct: Optional[float] = None
    ) -> BookWisdomAnalysis:
        wisdom = BookWisdomAnalysis()
        wisdom.fresh_issue_cr = fresh_issue_cr
        wisdom.ofs_cr = ofs_cr
        wisdom.ofs_ratio_pct = ofs_ratio_pct

        # 1. Peter Lynch Issue Structure Test (Fresh Issue vs OFS)
        if ofs_ratio_pct is not None:
            if ofs_ratio_pct >= 70.0:
                wisdom.lynch_verdict = "High Secondary Exit (OFS ≥ 70%)"
                wisdom.lynch_rationale = (
                    f"{ofs_ratio_pct:.0f}% of the issue is Offer For Sale (OFS). Per Peter Lynch's framework in "
                    "'One Up On Wall Street', heavy secondary selling means most proceeds go to exiting shareholders rather than business expansion."
                )
            elif ofs_ratio_pct <= 35.0:
                wisdom.lynch_verdict = "Growth-Focused Fresh Capital"
                wisdom.lynch_rationale = (
                    f"{100 - ofs_ratio_pct:.0f}% is Fresh Capital entering company reserves for capex, working capital, or debt reduction, "
                    "aligning with Lynch's preference for productive capital deployment."
                )
            else:
                wisdom.lynch_verdict = "Balanced Fresh + OFS Mix"
                wisdom.lynch_rationale = "Proceeds balance secondary shareholder liquidity with fresh growth equity."
        else:
            wisdom.lynch_verdict = "Issue Mix Pending"
            wisdom.lynch_rationale = "Fresh vs. OFS apportionment not yet parsed."

        # 2. Benjamin Graham Margin of Safety Test (The Intelligent Investor)
        pe = fundamentals.pe
        roe = fundamentals.roe or 0.0
        de = fundamentals.debt_to_equity or 0.0
        pat_margin = fundamentals.pat_margin_pct

        if (pe is not None and pe <= 0) or (pat_margin is not None and pat_margin < 0):
            wisdom.graham_verdict = "Loss-Making / No Earnings Margin"
            wisdom.graham_rationale = (
                f"Negative trailing earnings (P/E: {pe or 'N/A'}x) provide no earnings-based Margin of Safety under Benjamin Graham's defensive criteria."
            )
        elif pe and pe > 45.0:
            wisdom.graham_verdict = "Rich Valuation (Low Margin of Safety)"
            wisdom.graham_rationale = (
                f"P/E multiple of {pe}x leaves a thin Benjamin Graham margin of safety, pricing in sustained high earnings growth."
            )
        elif pe and 0 < pe <= 22.0 and de <= 0.8:
            wisdom.graham_verdict = "Attractive Valuation & Low Leverage"
            wisdom.graham_rationale = (
                f"Priced at {pe}x P/E with conservative balance sheet leverage (D/E: {de}), aligning with Graham's defensive value criteria."
            )
        else:
            wisdom.graham_verdict = "Fair / Sector-Inline Valuation"
            wisdom.graham_rationale = f"Valuation ({pe or 'N/A'}x P/E) sits near broad market and sector medians."

        # 3. Prof. Jay Ritter Empirical Performance & Horizon Research
        sub = hype.subscription_times or 0.0
        if sub >= SUB_VERY_HIGH_THRESHOLD and not fundamentals.is_strong:
            wisdom.ritter_verdict = "Short-Term Momentum Skew"
            wisdom.ritter_rationale = (
                "Prof. Jay Ritter's empirical IPO studies show heavily oversubscribed issues with weak underlying financials historically "
                "underperform broad market indices by 15-20% over 3-year holding periods."
            )
        elif fundamentals.is_strong and sub >= SUB_HIGH_THRESHOLD:
            wisdom.ritter_verdict = "Strong Quality + Liquidity"
            wisdom.ritter_rationale = (
                "Combines above-threshold capital efficiency with strong exchange subscription demand—empirically stronger across both short and multi-year horizons."
            )
        else:
            wisdom.ritter_verdict = "Muted Short-Term Momentum"
            wisdom.ritter_rationale = (
                "Empirical IPO data indicates issues with modest subscription demand rarely generate sharp initial listing pops."
            )

        # 4. Warren Buffett & Charlie Munger Capital Efficiency Test
        roce = fundamentals.roce or 0.0
        if roce >= 15.0 and roe >= 15.0 and de <= 0.6:
            wisdom.buffett_verdict = "High Capital Efficiency Moat"
            wisdom.buffett_rationale = (
                f"Generates strong returns on capital (ROCE: {roce}%, ROE: {roe}%) with low debt (D/E: {de}), "
                "consistent with Buffett & Munger's economic moat criteria."
            )
        elif (roce > 0 and roce < 10.0) or de > 1.2:
            wisdom.buffett_verdict = "Capital-Intensive / Leveraged"
            wisdom.buffett_rationale = (
                "Sub-10% ROCE or elevated leverage (D/E > 1.2) falls short of Berkshire-style capital efficiency benchmarks."
            )
        else:
            wisdom.buffett_verdict = "Moderate Capital Efficiency"
            wisdom.buffett_rationale = "Return ratios are satisfactory and consistent with standard industry cycles."

        # 5. Philip Fisher Earnings Quality Check
        if fundamentals.pat_growth_yoy and fundamentals.pat_growth_yoy > 15.0 and fundamentals.pat_margin_pct and fundamentals.pat_margin_pct > 10.0:
            wisdom.fisher_verdict = "Expanding High-Margin Earnings"
            wisdom.fisher_rationale = "Double-digit PAT margins alongside >15% earnings growth reflect Fisher-grade earnings durability."
        elif fundamentals.pat_margin_pct is not None and fundamentals.pat_margin_pct < 0:
            wisdom.fisher_verdict = "Negative Operating Margins"
            wisdom.fisher_rationale = "Current bottom-line losses require a clear path to operating profitability."
        else:
            wisdom.fisher_verdict = "Moderate Earnings Consistency"
            wisdom.fisher_rationale = "Earnings trajectory warrants ongoing quarterly margin tracking."

        return wisdom

    @staticmethod
    def calculate_allotment_chance(
        subscription_times: Optional[float],
        open_date: Optional[str] = None,
        close_date: Optional[str] = None,
        status: Optional[str] = None
    ) -> str:
        """
        Derives retail allotment probability directly from how much the IPO is subscribed.
        If subscription <= 1.0x -> 100% Guaranteed allotment.
        If subscription > 1.0x -> Probability = (100 / subscription)%, converted to odds.
        """
        if subscription_times is not None and subscription_times > 0:
            if subscription_times <= 1.0:
                return f"100% Guaranteed ({subscription_times:.2f}x subscribed)"
            
            prob = min(100.0, 100.0 / subscription_times)
            if prob >= 50.0:
                return f"~{prob:.0f}% chance (~{int(round(prob/10))} in 10 • {subscription_times:.2f}x subscribed)"
            elif prob >= 10.0:
                odds = round(subscription_times, 1)
                return f"~{prob:.0f}% chance (~1 in {odds:g} • {subscription_times:.2f}x subscribed)"
            elif prob >= 1.0:
                odds = int(round(subscription_times))
                return f"~{prob:.1f}% lottery (~1 in {odds} • {subscription_times:.1f}x subscribed)"
            else:
                odds = int(round(subscription_times))
                return f"< 1% lottery (~1 in {odds} • {subscription_times:.1f}x subscribed)"

        # When subscription is not yet recorded or '-'
        today_str = datetime.date.today().strftime("%Y-%m-%d")
        if status == "UPCOMING" or (open_date and open_date > today_str):
            open_display = open_date[5:] if (open_date and len(open_date) >= 10) else (open_date or "soon")
            return f"Bidding not open yet (Opens {open_display})"
        elif open_date and open_date == today_str:
            return "Bidding opened today (Awaiting Day 1 tally)"
        else:
            return "Awaiting subscription tally"

    @classmethod
    def resolve_decision(
        cls,
        fundamentals: FundamentalAnalysis,
        hype: HypeAnalysis,
        company_name: str,
        fresh_issue_cr: Optional[float] = None,
        ofs_cr: Optional[float] = None,
        ofs_ratio_pct: Optional[float] = None
    ) -> IPODecision:
        f_score = fundamentals.total_score
        is_strong = fundamentals.is_strong
        sub = hype.subscription_times if hype.subscription_times is not None else 0.0
        sub_label = f"{sub:.1f}x" if hype.subscription_times is not None else "0.0x"

        # Run Book Wisdom Engine
        wisdom = cls.evaluate_book_wisdom(
            fundamentals=fundamentals,
            hype=hype,
            fresh_issue_cr=fresh_issue_cr,
            ofs_cr=ofs_cr,
            ofs_ratio_pct=ofs_ratio_pct
        )

        f_summary = (
            f"Fundamental Health Score: {f_score}/100. "
            f"ROE: {fundamentals.roe or 'N/A'}%, ROCE: {fundamentals.roce or 'N/A'}%, "
            f"D/E: {fundamentals.debt_to_equity or 'N/A'}, P/E: {fundamentals.pe or 'N/A'}x."
        )
        h_summary = (
            f"Market Demand Score: {hype.hype_score}/100. "
            f"Subscription: {sub_label}, Demand: {hype.demand_level}."
        )

        allotment_chance = DecisionEngine.calculate_allotment_chance(
            subscription_times=hype.retail_sub if hype.retail_sub is not None else hype.subscription_times
        )

        top_3 = []

        # 1. Strong Fundamentals & High Demand
        if is_strong and sub >= SUB_HIGH_THRESHOLD:
            verdict = DecisionType.APPLY_BOTH
            color = DecisionBadgeColor.GREEN
            headline = f"Strong Fundamentals ({f_score:.0f}/100) paired with High Exchange Demand ({sub_label} subscribed)."
            
            top_3 = [
                f"Strong Financial Health: Scored {f_score:.0f}/100 with {fundamentals.roe or 'N/A'}% ROE and healthy balance sheet ratios.",
                f"High Exchange Demand: {sub_label} subscription reflects broad institutional and retail participation.",
                f"Framework Alignment: {wisdom.buffett_verdict} · {wisdom.lynch_verdict}."
            ]

        # 2. Strong Fundamentals · Moderate Demand
        elif is_strong and sub < SUB_HIGH_THRESHOLD:
            verdict = DecisionType.APPLY_LONG_TERM
            color = DecisionBadgeColor.PURPLE
            headline = f"Strong Corporate Fundamentals ({f_score:.0f}/100) with Early or Moderate Subscription ({sub_label})."
            
            top_3 = [
                f"Resilient Fundamentals: Scored {f_score:.0f}/100 with solid return on capital (ROE {fundamentals.roe or 'N/A'}%).",
                f"Valuation Profile: Priced at {fundamentals.pe or 'N/A'}x P/E ({wisdom.graham_verdict}).",
                f"Moderate Subscription ({sub_label}): Empirical listing pop is muted; fundamental thesis outweighs short-term buzz."
            ]

        # 3. High Demand · Weak Fundamentals
        elif (not is_strong) and sub >= SUB_VERY_HIGH_THRESHOLD:
            verdict = DecisionType.APPLY_LISTING_GAINS
            color = DecisionBadgeColor.AMBER
            headline = f"Heavy Subscription ({sub_label}) despite Below-Threshold Fundamentals ({f_score:.0f}/100)."
            
            top_3 = [
                f"Elevated Bidding Demand: {sub_label} subscription signals strong short-term market interest.",
                f"Jay Ritter Empirical Note: High-demand issues with weak financials historically lag over 3-year horizons.",
                f"Fundamental Gaps: Scored {f_score:.0f}/100 due to leverage, margin pressure, or rich valuation."
            ]

        # 4. Weak Fundamentals & Low Demand
        else:
            verdict = DecisionType.AVOID
            color = DecisionBadgeColor.RED
            headline = f"Below-Threshold Fundamentals ({f_score:.0f}/100) and Muted Subscription Demand ({sub_label})."
            
            top_3 = [
                f"Sub-Par Financial Score: Scored {f_score:.0f}/100 across growth, margins, capital efficiency, and leverage.",
                f"Limited Demand Cushion: {sub_label} subscription indicates muted institutional and retail appetite.",
                f"Key Risk Factor: {wisdom.graham_verdict} · {wisdom.lynch_verdict}."
            ]

        return IPODecision(
            verdict=verdict,
            badge_color=color,
            headline=headline,
            key_points=top_3,
            top_3_reasons=top_3,
            allotment_chance=allotment_chance,
            fundamental_summary=f_summary,
            sentiment_summary=h_summary,
            book_wisdom=wisdom
        )

    @staticmethod
    def rank_ipos(ipos: List) -> List:
        """
        Ranks IPOs into an explicit 1-2-3-4-5 priority order based on composite attractiveness:
        Priority #1 is the highest return/safety opportunity, down to Avoids at the bottom.
        """
        def get_priority_weight(ipo):
            v = ipo.decision.verdict
            f_score = ipo.fundamentals.total_score or 0.0
            sub_score = ipo.hype.hype_score or 0.0
            
            if v == DecisionType.APPLY_BOTH:
                return 1000.0 + (f_score * 0.5) + (sub_score * 0.5)
            elif v == DecisionType.APPLY_LONG_TERM:
                return 700.0 + (f_score * 0.7) + (sub_score * 0.3)
            elif v == DecisionType.APPLY_LISTING_GAINS:
                return 500.0 + (sub_score * 0.8) + (f_score * 0.2)
            else:
                return 100.0 + f_score

        # Sort all by priority weight
        sorted_ipos = sorted(ipos, key=get_priority_weight, reverse=True)
        
        # Assign explicit 1-based ranks
        for idx, ipo in enumerate(sorted_ipos, start=1):
            ipo.priority_rank = idx
            ipo.decision.priority_rank = idx
            ipo.top_3_reasons = ipo.decision.top_3_reasons
            status_str = ipo.status.value if hasattr(ipo.status, 'value') else str(ipo.status)
            chance = DecisionEngine.calculate_allotment_chance(
                subscription_times=ipo.hype.retail_sub if ipo.hype.retail_sub is not None else ipo.hype.subscription_times,
                open_date=ipo.open_date,
                close_date=ipo.close_date,
                status=status_str
            )
            ipo.allotment_chance = chance
            ipo.decision.allotment_chance = chance

        return sorted_ipos

