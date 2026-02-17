#!/usr/bin/env python3

import argparse
import csv
import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from statistics import median
from typing import Dict, List, Optional, Sequence, Tuple


@dataclass
class PositionLeg:
    account: str
    symbol: str
    description: str
    underlying: str
    pnl: float
    cost_basis: float
    proceeds: float
    gross_cash: float
    instrument: str
    assignment_related: bool
    has_open_buy: bool
    has_open_sell: bool
    has_close_buy: bool
    has_close_sell: bool
    option_kind: str
    option_expiry: Optional[date]
    start_date: date
    end_date: date
    date_mode: str


@dataclass
class TradeCampaign:
    account: str
    underlying: str
    start_date: date
    end_date: date
    legs: List[PositionLeg]

    @property
    def pnl(self) -> float:
        return sum(leg.pnl for leg in self.legs)

    @property
    def max_leg_cash(self) -> float:
        return max((leg.gross_cash for leg in self.legs), default=0.0)


def parse_money(value: str) -> float:
    text = (value or "").strip().replace("$", "").replace(",", "").replace("+", "").replace(" ", "")
    if not text or text == "--":
        return 0.0
    negative = False
    if text.startswith("-"):
        negative = True
        text = text[1:]
    if text.startswith("(") and text.endswith(")"):
        negative = True
        text = text[1:-1]
    if not text:
        return 0.0
    amount = float(text)
    return -amount if negative else amount


def normalize_symbol(symbol: str) -> str:
    return (symbol or "").replace(" ", "").strip()


def extract_underlying(symbol: str, description: str) -> str:
    match = re.search(r"\(([A-Z.]+)\)", description or "")
    if match:
        return match.group(1)
    stripped = normalize_symbol(symbol).lstrip("+-")
    token = re.match(r"[A-Z.]+", stripped)
    return token.group(0) if token else stripped


def infer_instrument(symbol: str, description: str) -> str:
    desc = (description or "").upper()
    sym = normalize_symbol(symbol).upper()
    if "CALL" in desc or re.search(r"[A-Z.]+\d{6}C\d+$", sym):
        return "CALL"
    if "PUT" in desc or re.search(r"[A-Z.]+\d{6}P\d+$", sym):
        return "PUT"
    return "STOCK"


def parse_option_contract(symbol: str) -> Tuple[str, Optional[date]]:
    sym = normalize_symbol(symbol).lstrip("+-").upper()
    match = re.match(r"^[A-Z.]+(\d{6})([CP])\d+$", sym)
    if not match:
        return "", None
    expiry_token = match.group(1)
    option_kind = "CALL" if match.group(2) == "C" else "PUT"
    try:
        expiry_date = datetime.strptime(expiry_token, "%y%m%d").date()
    except ValueError:
        expiry_date = None
    return option_kind, expiry_date


def parse_us_date(value: str) -> Optional[date]:
    raw = (value or "").strip()
    if not raw:
        return None
    try:
        return datetime.strptime(raw, "%m/%d/%Y").date()
    except ValueError:
        return None


def parse_action_flags(action: str) -> Tuple[bool, bool, bool, bool]:
    text = (action or "").upper()
    has_open_buy = "BOUGHT OPENING TRANSACTION" in text
    has_open_sell = "SOLD OPENING TRANSACTION" in text
    has_close_buy = "BOUGHT CLOSING TRANSACTION" in text
    has_close_sell = "SOLD CLOSING TRANSACTION" in text
    return has_open_buy, has_open_sell, has_close_buy, has_close_sell


def read_non_empty_csv_rows(path: str) -> List[Dict[str, str]]:
    with open(path, "r", encoding="utf-8-sig", newline="") as fh:
        lines = [line for line in fh if line.strip()]
    return list(csv.DictReader(lines))


def build_history_indexes(
    history_rows: Sequence[Dict[str, str]]
) -> Tuple[
    Dict[Tuple[str, str], List[date]],
    Dict[Tuple[str, str], List[date]],
    Dict[Tuple[str, str], List[date]],
    Dict[Tuple[str, str], List[date]],
    Dict[Tuple[str, str], Tuple[bool, bool, bool, bool]],
]:
    by_symbol: Dict[Tuple[str, str], List[date]] = {}
    by_underlying: Dict[Tuple[str, str], List[date]] = {}
    by_symbol_assignment_dates: Dict[Tuple[str, str], List[date]] = {}
    by_underlying_assignment_dates: Dict[Tuple[str, str], List[date]] = {}
    by_symbol_action_flags: Dict[Tuple[str, str], Tuple[bool, bool, bool, bool]] = {}
    for row in history_rows:
        account = (row.get("Account Number") or "").strip()
        symbol = normalize_symbol(row.get("Symbol", ""))
        description = (row.get("Description") or "").strip()
        action = (row.get("Action") or "").upper()
        run_date = parse_us_date(row.get("Run Date", ""))
        if not account or not symbol or run_date is None:
            continue

        key_symbol = (account, symbol)
        by_symbol.setdefault(key_symbol, []).append(run_date)
        open_buy, open_sell, close_buy, close_sell = parse_action_flags(action)
        prev_flags = by_symbol_action_flags.get(key_symbol, (False, False, False, False))
        by_symbol_action_flags[key_symbol] = (
            prev_flags[0] or open_buy,
            prev_flags[1] or open_sell,
            prev_flags[2] or close_buy,
            prev_flags[3] or close_sell,
        )
        is_assignment = ("ASSIGNED" in action) or ("EXERCISED" in action) or ("EXERCISE" in action)
        if is_assignment:
            by_symbol_assignment_dates.setdefault(key_symbol, []).append(run_date)

        underlying = extract_underlying(symbol, description)
        key_underlying = (account, underlying)
        by_underlying.setdefault(key_underlying, []).append(run_date)
        if is_assignment:
            by_underlying_assignment_dates.setdefault(key_underlying, []).append(run_date)

    return (
        by_symbol,
        by_underlying,
        by_symbol_assignment_dates,
        by_underlying_assignment_dates,
        by_symbol_action_flags,
    )


def build_position_legs(
    positions_rows: Sequence[Dict[str, str]],
    by_symbol_dates: Dict[Tuple[str, str], List[date]],
    by_underlying_dates: Dict[Tuple[str, str], List[date]],
    by_symbol_assignment_dates: Dict[Tuple[str, str], List[date]],
    by_underlying_assignment_dates: Dict[Tuple[str, str], List[date]],
    by_symbol_action_flags: Dict[Tuple[str, str], Tuple[bool, bool, bool, bool]],
    fallback_date: date,
) -> List[PositionLeg]:
    legs: List[PositionLeg] = []
    for row in positions_rows:
        raw_symbol = (row.get("Symbol") or "").strip()
        if not raw_symbol:
            continue
        account = (row.get("Account Number") or "").strip()
        symbol = normalize_symbol(raw_symbol)
        description = (row.get("Description") or "").strip()
        underlying = extract_underlying(symbol, description)
        instrument = infer_instrument(symbol, description)
        option_kind, option_expiry = parse_option_contract(symbol)

        pnl = parse_money(row.get("Total Term Gain/Loss", ""))
        cost_basis = parse_money(row.get("Cost Basis", ""))
        proceeds = parse_money(row.get("Proceeds", ""))
        gross_cash = max(abs(cost_basis), abs(proceeds))

        symbol_key = (account, symbol)
        under_key = (account, underlying)
        open_buy, open_sell, close_buy, close_sell = by_symbol_action_flags.get(
            symbol_key, (False, False, False, False)
        )
        symbol_dates = by_symbol_dates.get(symbol_key, [])
        if symbol_dates:
            start_date = min(symbol_dates)
            end_date = max(symbol_dates)
            date_mode = "symbol_dates"
            assignment_related = any(
                start_date <= assignment_date <= end_date
                for assignment_date in by_symbol_assignment_dates.get(symbol_key, [])
            )
        else:
            underlying_dates = by_underlying_dates.get(under_key, [])
            if underlying_dates:
                start_date = min(underlying_dates)
                end_date = max(underlying_dates)
                date_mode = "underlying_fallback"
                assignment_related = any(
                    start_date <= assignment_date <= end_date
                    for assignment_date in by_underlying_assignment_dates.get(under_key, [])
                )
            else:
                start_date = fallback_date
                end_date = fallback_date
                date_mode = "imputed"
                assignment_related = False

        legs.append(
            PositionLeg(
                account=account,
                symbol=symbol,
                description=description,
                underlying=underlying,
                pnl=pnl,
                cost_basis=cost_basis,
                proceeds=proceeds,
                gross_cash=gross_cash,
                instrument=instrument,
                assignment_related=assignment_related,
                has_open_buy=open_buy,
                has_open_sell=open_sell,
                has_close_buy=close_buy,
                has_close_sell=close_sell,
                option_kind=option_kind,
                option_expiry=option_expiry,
                start_date=start_date,
                end_date=end_date,
                date_mode=date_mode,
            )
        )

    return legs


def campaign_has_instrument(campaign: TradeCampaign, instrument: str) -> bool:
    return any(leg.instrument == instrument for leg in campaign.legs)


def campaign_has_assigned_put(campaign: TradeCampaign) -> bool:
    return any(leg.instrument == "PUT" and leg.assignment_related for leg in campaign.legs)


def is_option_leg(leg: PositionLeg) -> bool:
    return leg.instrument in {"CALL", "PUT"}


def is_long_option_leg(leg: PositionLeg) -> bool:
    return is_option_leg(leg) and leg.has_open_buy and leg.has_close_sell


def is_short_option_leg(leg: PositionLeg) -> bool:
    return is_option_leg(leg) and leg.has_open_sell and leg.has_close_buy


def is_short_call_leg(leg: PositionLeg) -> bool:
    return leg.instrument == "CALL" and leg.has_open_sell


def windows_overlap_with_gap(a: PositionLeg, b: PositionLeg, gap: timedelta) -> bool:
    return (a.start_date <= b.end_date + gap) and (b.start_date <= a.end_date + gap)


def option_spread_pair_exists(campaign: TradeCampaign, new_leg: PositionLeg, gap: timedelta) -> bool:
    new_is_long = is_long_option_leg(new_leg)
    new_is_short = is_short_option_leg(new_leg)
    if not (new_is_long or new_is_short):
        return False
    if not new_leg.option_kind or new_leg.option_expiry is None:
        return False

    for existing in campaign.legs:
        if not is_option_leg(existing):
            continue
        if existing.option_kind != new_leg.option_kind:
            continue
        if existing.option_expiry != new_leg.option_expiry:
            continue
        if not windows_overlap_with_gap(existing, new_leg, gap):
            continue
        if new_is_long and is_short_option_leg(existing):
            return True
        if new_is_short and is_long_option_leg(existing):
            return True
    return False


def option_same_window_same_expiry(campaign: TradeCampaign, new_leg: PositionLeg) -> bool:
    if not is_option_leg(new_leg):
        return False
    if not new_leg.option_kind or new_leg.option_expiry is None:
        return False

    for existing in campaign.legs:
        if not is_option_leg(existing):
            return False
        if existing.option_kind != new_leg.option_kind:
            return False
        if existing.option_expiry != new_leg.option_expiry:
            return False
        if existing.start_date != new_leg.start_date:
            return False
        if existing.end_date != new_leg.end_date:
            return False
    return True


def is_compatible_to_merge(campaign: TradeCampaign, leg: PositionLeg, gap: timedelta) -> bool:
    has_stock = campaign_has_instrument(campaign, "STOCK")
    has_put = campaign_has_instrument(campaign, "PUT")
    has_assigned_put = campaign_has_assigned_put(campaign)

    # User constraint: do not merge stock with short/long puts unless there is assignment/exercise evidence.
    if leg.instrument == "PUT" and has_stock and not leg.assignment_related:
        return False
    if leg.instrument == "STOCK" and has_put and not has_assigned_put:
        return False

    # Option-only rule:
    # 1) merge explicit long+short spread pairs (open/close actions)
    # 2) also merge same-window, same-expiry, same-type option legs
    #    to capture same-day same-expiry strategy structures.
    if (not has_stock) and is_option_leg(leg) and all(is_option_leg(existing) for existing in campaign.legs):
        if not option_spread_pair_exists(campaign, leg, gap) and not option_same_window_same_expiry(campaign, leg):
            return False
    return True


def short_call_is_vertical_spread_leg(
    leg: PositionLeg,
    sibling_legs: Sequence[PositionLeg],
    gap: timedelta,
) -> bool:
    if not is_short_call_leg(leg):
        return False
    if leg.option_expiry is None:
        return False

    for other in sibling_legs:
        if other is leg:
            continue
        if other.instrument != "CALL":
            continue
        if other.option_expiry != leg.option_expiry:
            continue
        if not windows_overlap_with_gap(other, leg, gap):
            continue
        if is_long_option_leg(other):
            return True
    return False


def merge_covered_calls_into_stock_campaigns(
    campaigns: Sequence[TradeCampaign], gap_days: int
) -> List[TradeCampaign]:
    gap = timedelta(days=gap_days)
    mutable_campaigns = list(campaigns)
    legs_by_key: Dict[Tuple[str, str], List[PositionLeg]] = {}
    for campaign in mutable_campaigns:
        for leg in campaign.legs:
            legs_by_key.setdefault((leg.account, leg.underlying), []).append(leg)

    source_to_target: Dict[int, int] = {}

    for source_idx, source in enumerate(mutable_campaigns):
        if len(source.legs) != 1:
            continue
        source_leg = source.legs[0]
        if not is_short_call_leg(source_leg):
            continue

        sibling_legs = legs_by_key.get((source_leg.account, source_leg.underlying), [])
        if short_call_is_vertical_spread_leg(source_leg, sibling_legs, gap):
            continue

        best_target_idx: Optional[int] = None
        best_overlap_days = -1
        for target_idx, target in enumerate(mutable_campaigns):
            if target_idx == source_idx:
                continue
            if target.account != source.account or target.underlying != source.underlying:
                continue
            if not campaign_has_instrument(target, "STOCK"):
                continue
            if not (target.start_date <= source_leg.end_date + gap and source_leg.start_date <= target.end_date + gap):
                continue

            overlap_start = max(target.start_date, source_leg.start_date)
            overlap_end = min(target.end_date, source_leg.end_date)
            overlap_days = (overlap_end - overlap_start).days + 1 if overlap_start <= overlap_end else 0
            if overlap_days > best_overlap_days:
                best_overlap_days = overlap_days
                best_target_idx = target_idx

        if best_target_idx is not None:
            source_to_target[source_idx] = best_target_idx

    if not source_to_target:
        return sorted(
            mutable_campaigns,
            key=lambda camp: (camp.end_date, camp.start_date, camp.account, camp.underlying),
        )

    for source_idx, target_idx in source_to_target.items():
        source = mutable_campaigns[source_idx]
        target = mutable_campaigns[target_idx]
        target.legs.extend(source.legs)
        if source.start_date < target.start_date:
            target.start_date = source.start_date
        if source.end_date > target.end_date:
            target.end_date = source.end_date

    merged_campaigns = [camp for idx, camp in enumerate(mutable_campaigns) if idx not in source_to_target]
    return sorted(
        merged_campaigns,
        key=lambda camp: (camp.end_date, camp.start_date, camp.account, camp.underlying),
    )


def group_campaigns(legs: Sequence[PositionLeg], gap_days: int) -> List[TradeCampaign]:
    by_key: Dict[Tuple[str, str], List[PositionLeg]] = {}
    for leg in legs:
        by_key.setdefault((leg.account, leg.underlying), []).append(leg)

    gap = timedelta(days=gap_days)
    campaigns: List[TradeCampaign] = []

    for (account, underlying), grouped_legs in sorted(by_key.items()):
        ordered = sorted(grouped_legs, key=lambda leg: (leg.start_date, leg.end_date, leg.symbol))
        current: Optional[TradeCampaign] = None

        for leg in ordered:
            if current is None or leg.start_date > current.end_date + gap:
                if current is not None:
                    campaigns.append(current)
                current = TradeCampaign(
                    account=account,
                    underlying=underlying,
                    start_date=leg.start_date,
                    end_date=leg.end_date,
                    legs=[leg],
                )
                continue

            if not is_compatible_to_merge(current, leg, gap):
                campaigns.append(current)
                current = TradeCampaign(
                    account=account,
                    underlying=underlying,
                    start_date=leg.start_date,
                    end_date=leg.end_date,
                    legs=[leg],
                )
                continue

            current.legs.append(leg)
            if leg.end_date > current.end_date:
                current.end_date = leg.end_date

        if current is not None:
            campaigns.append(current)

    return sorted(campaigns, key=lambda camp: (camp.end_date, camp.start_date, camp.account, camp.underlying))


def fmt_money(value: float) -> str:
    sign = "-" if value < 0 else ""
    return f"{sign}${abs(value):,.2f}"


def fmt_pct(value: float) -> str:
    return f"{value * 100.0:.2f}%"


def write_grouped_csv(path: str, campaigns: Sequence[TradeCampaign]) -> None:
    fieldnames = [
        "account",
        "underlying",
        "start_date",
        "end_date",
        "legs",
        "campaign_pnl",
        "max_leg_cash",
        "instruments",
        "assignment_related",
        "symbols",
    ]
    with open(path, "w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        for camp in campaigns:
            writer.writerow(
                {
                    "account": camp.account,
                    "underlying": camp.underlying,
                    "start_date": camp.start_date.isoformat(),
                    "end_date": camp.end_date.isoformat(),
                    "legs": len(camp.legs),
                    "campaign_pnl": f"{camp.pnl:.2f}",
                    "max_leg_cash": f"{camp.max_leg_cash:.2f}",
                    "instruments": "/".join(sorted({leg.instrument for leg in camp.legs})),
                    "assignment_related": "Y" if any(leg.assignment_related for leg in camp.legs) else "N",
                    "symbols": ";".join(leg.symbol for leg in camp.legs),
                }
            )


def compute_max_drawdown(start_capital: float, campaigns: Sequence[TradeCampaign]) -> Tuple[float, float, Optional[date], Optional[date]]:
    equity = start_capital
    peak_equity = start_capital
    current_peak_date: Optional[date] = None
    drawdown_peak_date: Optional[date] = None
    drawdown_trough_date: Optional[date] = None
    max_drawdown = 0.0
    max_drawdown_pct = 0.0

    for camp in campaigns:
        equity += camp.pnl
        if equity > peak_equity:
            peak_equity = equity
            current_peak_date = camp.end_date
        drawdown = peak_equity - equity
        drawdown_pct = (drawdown / peak_equity) if peak_equity > 0 else 0.0
        if drawdown > max_drawdown:
            max_drawdown = drawdown
            max_drawdown_pct = drawdown_pct
            drawdown_peak_date = current_peak_date
            drawdown_trough_date = camp.end_date

    return max_drawdown, max_drawdown_pct, drawdown_peak_date, drawdown_trough_date


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Compute grouped-trade performance metrics.")
    parser.add_argument("--positions-csv", required=True, help="Path to Portfolio_Positions CSV")
    parser.add_argument("--history-csv", required=True, help="Path to Accounts_History CSV")
    parser.add_argument("--starting-capital", type=float, required=True, help="Starting account value")
    parser.add_argument(
        "--group-gap-days",
        type=int,
        default=3,
        help="Max gap days to merge activity into one campaign (default: 3)",
    )
    parser.add_argument(
        "--fallback-date",
        default="2025-12-31",
        help="Fallback date for unmatched rows (default: 2025-12-31)",
    )
    parser.add_argument(
        "--grouped-output-csv",
        default=None,
        help="Optional path to export grouped campaigns",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    fallback_date = datetime.strptime(args.fallback_date, "%Y-%m-%d").date()

    positions_rows = read_non_empty_csv_rows(args.positions_csv)
    history_rows = read_non_empty_csv_rows(args.history_csv)
    (
        by_symbol_dates,
        by_underlying_dates,
        by_symbol_assignment_dates,
        by_underlying_assignment_dates,
        by_symbol_action_flags,
    ) = build_history_indexes(history_rows)
    legs = build_position_legs(
        positions_rows,
        by_symbol_dates,
        by_underlying_dates,
        by_symbol_assignment_dates,
        by_underlying_assignment_dates,
        by_symbol_action_flags,
        fallback_date,
    )
    campaigns = group_campaigns(legs, args.group_gap_days)
    campaigns = merge_covered_calls_into_stock_campaigns(campaigns, args.group_gap_days)

    campaign_pnls = [camp.pnl for camp in campaigns]
    total_pnl = sum(campaign_pnls)
    total_return = total_pnl / args.starting_capital

    wins = sum(1 for pnl in campaign_pnls if pnl > 0)
    losses = sum(1 for pnl in campaign_pnls if pnl < 0)
    flat = len(campaign_pnls) - wins - losses
    win_rate = (wins / len(campaign_pnls)) if campaigns else 0.0

    losing_abs = [abs(pnl) for pnl in campaign_pnls if pnl < 0]
    typical_risk = median(losing_abs) if losing_abs else 0.0

    worst_campaign = min(campaigns, key=lambda camp: camp.pnl) if campaigns else None
    max_drawdown, max_drawdown_pct, peak_date, trough_date = compute_max_drawdown(
        args.starting_capital, campaigns
    )

    mode_counts: Dict[str, int] = {}
    for leg in legs:
        mode_counts[leg.date_mode] = mode_counts.get(leg.date_mode, 0) + 1

    print("=" * 72)
    print("Grouped Trade Metrics")
    print("=" * 72)
    print(f"Positions CSV: {args.positions_csv}")
    print(f"History CSV:   {args.history_csv}")
    print(f"Starting capital: {fmt_money(args.starting_capital)}")
    print(f"Grouping gap days: {args.group_gap_days}")
    print()

    print(f"Grouped trades (campaigns): {len(campaigns)}")
    print(f"Total return: {fmt_pct(total_return)} ({fmt_money(total_pnl)})")
    print(f"Win rate: {fmt_pct(win_rate)} (wins={wins}, losses={losses}, flat={flat})")
    print(f"Typical risk per trade (median losing campaign): {fmt_money(typical_risk)}")

    if worst_campaign is not None:
        print(
            "Worst single trade (campaign): "
            f"{fmt_money(worst_campaign.pnl)} "
            f"[acct={worst_campaign.account}, under={worst_campaign.underlying}, "
            f"{worst_campaign.start_date}..{worst_campaign.end_date}, legs={len(worst_campaign.legs)}]"
        )

    print(
        "Worst drop (max drawdown on realized campaign curve): "
        f"{fmt_money(max_drawdown)} ({fmt_pct(max_drawdown_pct)}) "
        f"[peak={peak_date}, trough={trough_date}]"
    )
    print()
    print(
        "Date matching quality by leg: "
        + ", ".join(f"{mode}={count}" for mode, count in sorted(mode_counts.items()))
    )

    if args.grouped_output_csv:
        write_grouped_csv(args.grouped_output_csv, campaigns)
        print(f"Grouped campaigns exported: {args.grouped_output_csv}")


if __name__ == "__main__":
    main()
