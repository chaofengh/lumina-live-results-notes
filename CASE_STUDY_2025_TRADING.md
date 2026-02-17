# 2025 Trading Performance Case Study (1 Page)
**Goal:** Demonstrate measurable trading performance and a data-science evaluation workflow using broker exports.

## Strategy (High Level)
I traded a **hybrid options + equity** approach focused on liquid underlyings (e.g., QQQ/TQQQ, TSLA, META, NFLX):
- **Income / premium harvesting:** cash-secured puts and covered calls.
- **Defined-risk spreads:** vertical option spreads when directional conviction existed.
- **Equity legs:** stock positions sometimes created via put assignment, then managed with covered calls.

The key “unit of analysis” is a **strategy/campaign**, not a single fill or a single contract: one campaign can include multiple legs (stock + calls, vertical spread legs, rolling calls).

## How I Evaluated It (Data + Method)
**Data sources (raw broker exports):**
- `Accounts_History.csv` (actions like *sold opening*, *bought closing*, assignment/exercise).
- `Portfolio_Positions_Feb-09-2026.csv` (realized PnL by symbol/position line items).

**Trade grouping (to avoid misleading leg-level PnL):**
- Group legs into one **campaign** by `(account, underlying)` with a time-gap rule (`--group-gap-days 3`).
- Only group option legs as one strategy when there is evidence they belong together:
  - **Spread evidence:** matching long/short calls or puts with same expiry and overlapping windows; or
  - **Same-window evidence:** same expiry + same start/end window (common for same-day multi-leg structures).
- **Avoid false positives:** don’t merge stock with puts unless there is assignment/exercise evidence.
- **Covered-call reconciliation:** if there is a single-leg *sell-to-open call* that is **not** a vertical spread leg, attach it to the overlapping stock campaign (covered call).

Reproducible command:
```bash
python3 grouped_trade_metrics.py \
  --positions-csv Portfolio_Positions_Feb-09-2026.csv \
  --history-csv Accounts_History.csv \
  --starting-capital 50025.75 \
  --group-gap-days 3 \
  --grouped-output-csv grouped_campaigns.csv
```

## What the 2025 Snapshot Shows (Grouped Strategy-Level)
Starting capital: **$50,025.75**

**Core results (grouped campaigns):**
- **Total return:** **+24.86%** (**+$12,436.44**)
- **# strategies (campaigns):** **139**
- **Win rate:** **65.47%** (91 wins / 48 losses)
- **Typical risk per strategy:** **$891.51** (median losing campaign)
- **Worst single strategy:** **-$15,334.56** (TSLA campaign; 11 legs)
- **Max drawdown (realized campaign equity curve):** **-$30,520.69 (56.64%)**

**Professional quality metrics:**
- **Profit factor:** **1.140** (gross profit / gross loss)
- **Payoff ratio:** **0.601** (avg win / avg loss)
- **Expectancy:** **+$89.47 per strategy**
- **Risk-adjusted (realized-daily):** Sharpe **1.222**, Sortino **1.250**
- **Tail risk (per strategy):** VaR(95) **-$3,180**, CVaR(95) **-$6,527**

**Where PnL came from (concentration / diagnostics):**
- Top contributors by net PnL:
  - **TQQQ:** +$22,114 (26 campaigns, 80.8% win rate)
  - **NVDL:** +$11,255 (13 campaigns, 100% win rate)
  - **NFLX:** +$6,548 (15 campaigns, 60.0% win rate)
- Biggest drags:
  - **TSLA:** -$14,689 (6 campaigns)
  - **QQQ:** -$10,227 (33 campaigns)
  - **META:** -$5,763 (28 campaigns)

## What I Changed Based on the Data (Actionable Improvements)
The analysis surfaced that outcomes were dominated by a few underlyings and a small number of large adverse campaigns.

Changes I made (and would continue to enforce) based on the diagnostics:
- **Risk budget per underlying:** cap total exposure and max loss per name (e.g., TSLA/QQQ) to prevent single-name drawdown drivers.
- **Structure-aware sizing:** size spreads by **max loss** and covered calls by **shares-at-risk**, not by premium received.
- **Loss containment rule:** define a campaign-level stop (or adjustment rule) when losses exceed a multiple of typical risk (e.g., 3x median loser).
- **Post-trade review by bucket:** track performance separately for (1) covered calls, (2) cash-secured puts, (3) defined-risk spreads, then allocate risk to the best bucket.

## Notes / Limitations
- Metrics are computed on **realized PnL** from exported records. Intraday mark-to-market swings while positions were open are not captured unless realized.
- Grouping is rule-based (auditable in `grouped_trade_metrics.py`) and intended to reflect trading “strategies”, not broker line items.

