"""
SignalFlow AI - Trading Journal Analytics Service
Computes realized performance statistics, strategy/instrument breakdowns, and
calendar-grouped PnL over auto-linked paper executions and manual journal entries.
"""

from collections import defaultdict
from datetime import datetime, timezone
from typing import Any, Dict, List
import numpy as np

from src.trading_platform.models import TradingJournalEntry


def _duration_minutes(entry: TradingJournalEntry) -> float | None:
    if not entry.opened_at or not entry.closed_at:
        return None
    try:
        t0 = datetime.fromisoformat(entry.opened_at.replace("Z", "+00:00"))
        t1 = datetime.fromisoformat(entry.closed_at.replace("Z", "+00:00"))
        return max(0.0, (t1 - t0).total_seconds() / 60.0)
    except Exception:
        return None


def compute_journal_analytics(entries: List[TradingJournalEntry]) -> Dict[str, Any]:
    closed = [e for e in entries if e.realized_pnl is not None]
    wins = [float(e.realized_pnl) for e in closed if float(e.realized_pnl) > 0]
    losses = [float(e.realized_pnl) for e in closed if float(e.realized_pnl) < 0]
    total_closed = len(closed)

    sum_wins = sum(wins)
    sum_losses_abs = abs(sum(losses))
    pf = round(sum_wins / sum_losses_abs, 2) if sum_losses_abs > 1e-9 else None
    durations = [d for d in (_duration_minutes(e) for e in closed) if d is not None]

    by_strategy: Dict[str, Dict[str, Any]] = defaultdict(lambda: {"trades": 0, "wins": 0, "net_pnl": 0.0})
    by_symbol: Dict[str, Dict[str, Any]] = defaultdict(lambda: {"trades": 0, "wins": 0, "net_pnl": 0.0})
    calendar: Dict[str, float] = defaultdict(float)

    for e in closed:
        pnl = float(e.realized_pnl or 0.0)
        st = e.strategy_id or "manual"
        by_strategy[st]["trades"] += 1
        by_strategy[st]["net_pnl"] = round(by_strategy[st]["net_pnl"] + pnl, 2)
        if pnl > 0:
            by_strategy[st]["wins"] += 1

        by_symbol[e.symbol]["trades"] += 1
        by_symbol[e.symbol]["net_pnl"] = round(by_symbol[e.symbol]["net_pnl"] + pnl, 2)
        if pnl > 0:
            by_symbol[e.symbol]["wins"] += 1

        day = (e.closed_at or e.created_at)[:10]
        calendar[day] = round(calendar[day] + pnl, 2)

    return {
        "total_entries": len(entries),
        "closed_trades": total_closed,
        "win_rate_pct": round((len(wins) / total_closed) * 100.0, 2) if total_closed > 0 else None,
        "avg_win": round(float(np.mean(wins)), 2) if wins else None,
        "avg_loss": round(float(np.mean(losses)), 2) if losses else None,
        "profit_factor": pf,
        "net_realized_pnl": round(sum(float(e.realized_pnl or 0.0) for e in closed), 2),
        "avg_holding_minutes": round(float(np.mean(durations)), 1) if durations else None,
        "by_strategy": [
            {"strategy_id": k, **v, "win_rate_pct": round((v["wins"] / v["trades"]) * 100.0, 1)}
            for k, v in sorted(by_strategy.items())
        ],
        "by_instrument": [
            {"symbol": k, **v, "win_rate_pct": round((v["wins"] / v["trades"]) * 100.0, 1)}
            for k, v in sorted(by_symbol.items())
        ],
        "trading_calendar": [
            {"date": d, "net_pnl": p} for d, p in sorted(calendar.items(), reverse=True)
        ],
    }
