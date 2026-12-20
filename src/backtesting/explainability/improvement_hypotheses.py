"""
SignalFlow AI - Research Improvement Hypothesis Generator
Translates detected strategy weaknesses into testable out-of-sample research experiments
with explicit metrics to monitor, trade-offs, and disclaimers (never auto-tunes parameters).
"""

from typing import Dict, List, Sequence

from src.backtesting.explainability.models import ImprovementHypothesis, StrategyWeakness


_HYPOTHESIS_TEMPLATES: Dict[str, Dict[str, str]] = {
    "excessive_trading_costs": {
        "proposed_experiment": (
            "Run a spread/commission sensitivity grid and evaluate higher signal-threshold filtering "
            "or shifting from lower intraday timeframes to higher timeframes (e.g., 1h vs 15m)."
        ),
        "metric_to_monitor": "Out-of-sample cost share of gross profit & net Sharpe ratio across walk-forward folds",
        "potential_trade_off": "Fewer total trades, slower signal responsiveness, and smaller sample size.",
    },
    "high_volatility_vulnerability": {
        "proposed_experiment": (
            "Evaluate adding an allowed_regimes exclusion for HIGH_VOLATILITY or tightening volatility-scaled "
            "position sizing during extreme ATR percentile spikes."
        ),
        "metric_to_monitor": "Out-of-sample maximum drawdown %, Sortino ratio, and net PnL excluding HIGH_VOLATILITY bars",
        "potential_trade_off": "May miss rapid post-news breakout expansions and increase exposure variance across months.",
    },
    "ranging_chop_vulnerability": {
        "proposed_experiment": (
            "Test enforcing minimum ADX or efficiency-ratio trend gating so momentum entries pause inside RANGING bars."
        ),
        "metric_to_monitor": "OOS Profit Factor and whipsaw stop-out count in RANGING vs TRENDING regimes",
        "potential_trade_off": "Missed early trend reversals emerging out of tight consolidation.",
    },
    "weak_short_side": {
        "proposed_experiment": (
            "Evaluate asymmetric short entry thresholds or allow_short=False baseline comparison on structurally trending assets."
        ),
        "metric_to_monitor": "Walk-forward directional Sharpe, net return vs buy-and-hold, and short-only expectancy",
        "potential_trade_off": "Eliminates downside hedge participation during sustained bear phases.",
    },
    "weak_long_side": {
        "proposed_experiment": (
            "Compare stricter causal trend confirmation on long entries against symmetric parameter rules."
        ),
        "metric_to_monitor": "Long-side OOS win rate, payoff ratio, and drawdown recovery speed",
        "potential_trade_off": "Reduces upside capture during V-shaped recoveries.",
    },
    "poor_trend_entries": {
        "proposed_experiment": (
            "Investigate adding causal EMA/slope direction agreement as a mandatory pre-trade filter."
        ),
        "metric_to_monitor": "Expectancy difference between trend-aligned and counter-trend cohorts on held-out folds",
        "potential_trade_off": "Converts mean-reversion signals into pure trend continuation, cutting trade frequency.",
    },
    "frequent_stop_outs": {
        "proposed_experiment": (
            "Test wider ATR stop-loss multiples paired with proportionally scaled take-profit or volatility-normalized sizing."
        ),
        "metric_to_monitor": "Median MAE-to-initial-SL ratio, stop-out percentage, and risk-adjusted Calmar ratio",
        "potential_trade_off": "Larger per-trade dollar loss when adverse moves follow through.",
    },
    "profit_giveback": {
        "proposed_experiment": (
            "Evaluate calibrated trailing-stop activation or partial profit-target exits after MFE exceeds 1.5x ATR."
        ),
        "metric_to_monitor": "Winning median MFE capture percentage alongside OOS net return and left-tail exposure",
        "potential_trade_off": "Tighter profit protection can exit major trend winners prematurely.",
    },
    "low_reward_to_risk": {
        "proposed_experiment": (
            "Investigate increasing take-profit distance relative to ATR stop-loss or requiring higher signal conviction."
        ),
        "metric_to_monitor": "Avg win / avg loss payoff ratio combined with OOS profit factor",
        "potential_trade_off": "Higher target distances typically reduce hit win rate.",
    },
    "excessive_holding_period": {
        "proposed_experiment": (
            "Evaluate a causal maximum holding-bar exit rule for stalled positions that fail to reach positive excursion."
        ),
        "metric_to_monitor": "Capital turnover, overnight swap drag, and expectancy across holding-duration buckets",
        "potential_trade_off": "May cut slow-developing multi-day swings right before continuation.",
    },
    "consecutive_loss_clusters": {
        "proposed_experiment": (
            "Test cooldown periods after consecutive stop-outs or stricter max_drawdown_limit_pct circuit breakers."
        ),
        "metric_to_monitor": "Max drawdown depth, streak lengths, and OOS Ulcer index",
        "potential_trade_off": "Cooldown rules risk sitting out high-expectancy rebound trades.",
    },
}


def generate_improvement_hypotheses(
    weaknesses: Sequence[StrategyWeakness],
) -> List[ImprovementHypothesis]:
    """Builds research-only hypotheses mapped 1-to-1 from measured weaknesses."""
    hypotheses: List[ImprovementHypothesis] = []
    for idx, w in enumerate(weaknesses, start=1):
        tmpl = _HYPOTHESIS_TEMPLATES.get(w.diagnostic_id)
        if tmpl is None:
            continue
        hypotheses.append(
            ImprovementHypothesis(
                hypothesis_id=f"hyp_{idx}_{w.diagnostic_id}",
                weakness_id=w.diagnostic_id,
                identified_problem=f"{w.name}: {w.measured_result}",
                supporting_evidence=f"{w.explanation} ({w.evidence_quality}; n={w.supporting_trade_count}).",
                proposed_experiment=tmpl["proposed_experiment"],
                metric_to_monitor=tmpl["metric_to_monitor"],
                potential_trade_off=tmpl["potential_trade_off"],
                sample_size=w.supporting_trade_count,
            )
        )
    return hypotheses
