# Lumina Live Results Notes

This repo contains a compact, reproducible case study of my **2025 trading performance**, built from broker CSV exports and a strategy-aware trade grouping script.

## What’s In Here

- `CASE_STUDY_2025_TRADING.md`: 1-page write-up (portfolio-friendly)
- `CASE_STUDY_2025_TRADING.html`: print-friendly version (easy “Print to PDF”)
- `grouped_trade_metrics.py`: groups legs into strategy-level “campaigns” and computes performance metrics

## What’s Not In Here (On Purpose)

My raw broker exports can contain sensitive account information, so they are **not meant to be committed**.

The `.gitignore` excludes:
- `Accounts_History.csv`
- `Portfolio_Positions_Feb-09-2026.csv`
- generated outputs like `grouped_campaigns.csv`, `underlying_metrics.csv`

To reproduce results, you provide your own CSV exports locally.

## Quick Start (Reproduce Metrics)

1. Place these two CSVs next to the script:
   - `Accounts_History.csv`
   - `Portfolio_Positions_Feb-09-2026.csv`

2. Run:
```bash
python3 grouped_trade_metrics.py \
  --positions-csv Portfolio_Positions_Feb-09-2026.csv \
  --history-csv Accounts_History.csv \
  --starting-capital 50025.75 \
  --group-gap-days 3 \
  --grouped-output-csv grouped_campaigns.csv
```

This prints a metrics summary and writes `grouped_campaigns.csv` (strategy-level grouped trades).

## Notes On Trade Grouping

Broker exports list trades as many line-items (each option contract / stock leg separately). This project groups those legs into a more realistic unit: a **strategy/campaign**.

Examples the logic aims to handle:
- multi-leg option structures (vertical spreads)
- rolling calls/puts across time (within a short gap window)
- covered calls grouped with underlying stock
- avoid merging stock with puts unless assignment/exercise evidence exists

All grouping rules are auditable in `grouped_trade_metrics.py`.

## License / Disclaimer

This repo is for demonstration and analysis only. It is not investment advice.

