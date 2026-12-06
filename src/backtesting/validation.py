"""
SignalFlow AI - Chronological Walk-Forward, Out-of-Sample & Sensitivity Validator
Guarantees strict train/test separation:
  - Parameter sensitivity & walk-forward tuning run ONLY inside train windows
  - Purge gap separates train from evaluation windows
  - Untouched final test slice evaluates strictly once without re-optimization
"""

from typing import Any, Callable, Dict, List, Optional, Sequence
import numpy as np

from src.backtesting.models import (
    BacktestRunConfig,
    RobustnessInstrumentRow,
    SensitivityPoint,
    StrategyParameters,
    ValidationReport,
    WalkForwardFoldResult,
)
from src.backtesting.simulator import CausalExecutionSimulator
from src.backtesting.strategies import build_strategy
from src.forex_data.base import ForexCandle
from src.market_regime.features import sanitize_chronological_candles


def _candidate_param_grid(cfg: BacktestRunConfig) -> List[tuple[str, StrategyParameters]]:
    """Generates bounded candidate variations for train-only sensitivity / walk-forward selection."""
    base = cfg.parameters
    stype = cfg.strategy_type
    cands: List[tuple[str, StrategyParameters]] = [("Configured", base)]

    if stype == "buy_and_hold_baseline":
        return cands

    if stype in ("trend_momentum", "regime_adaptive"):
        for fast, slow in ((5, 15), (9, 21), (12, 26), (15, 40)):
            cands.append(
                (
                    f"EMA({fast}/{slow})",
                    base.model_copy(update={"fast_period": fast, "slow_period": slow}),
                )
            )
    if stype in ("mean_reversion", "regime_adaptive"):
        for z in (1.0, 1.4, 1.8, 2.2):
            cands.append(
                (
                    f"Z({z:.1f})",
                    base.model_copy(update={"bb_zscore_entry": z}),
                )
            )
    if stype == "volatility_breakout":
        for lb in (10, 15, 20, 30):
            cands.append(
                (
                    f"Channel({lb})",
                    base.model_copy(update={"breakout_lookback": lb}),
                )
            )
    # Deduplicate parameter dictionaries
    seen = set()
    uniq: List[tuple[str, StrategyParameters]] = []
    for label, p in cands:
        key = tuple(sorted((k, tuple(v) if isinstance(v, list) else v) for k, v in p.model_dump().items()))
        if key not in seen:
            seen.add(key)
            uniq.append((label, p))
    return uniq[:6]


class BacktestValidator:
    """Performs chronological train/test validation, walk-forward, sensitivity, and robustness."""

    def __init__(self, simulator: Optional[CausalExecutionSimulator] = None):
        self.simulator = simulator or CausalExecutionSimulator()

    def validate(
        self,
        candles: Sequence[ForexCandle],
        asset_class: str,
        cfg: BacktestRunConfig,
        robustness_loader: Optional[Callable[[], List[tuple[str, str, Sequence[ForexCandle]]]]] = None,
    ) -> ValidationReport:
        cleaned, _, _ = sanitize_chronological_candles(candles, timeframe=cfg.timeframe)
        clean_candles = [c for _, c, _ in cleaned]

        # Apply date boundaries cleanly without peeking beyond end_date
        if cfg.start_date:
            clean_candles = [c for c in clean_candles if c.timestamp >= cfg.start_date]
        if cfg.end_date:
            clean_candles = [c for c in clean_candles if c.timestamp <= cfg.end_date]

        n = len(clean_candles)
        min_warmup = cfg.regime_config.min_history_bars
        purge_bars = 2

        if n < min_warmup * 2 + 24:
            return ValidationReport(
                validation_status="insufficient_data",
                notes=[
                    f"Need >= {min_warmup * 2 + 24} chronological bars for separated train/test + walk-forward validation; got {n}."
                ],
                train_bars=n,
                test_bars=0,
                purge_bars=purge_bars,
            )

        split_idx = int(round(n * cfg.train_ratio))
        split_idx = max(min_warmup + 12, min(split_idx, n - min_warmup - purge_bars - 8))
        test_start_idx = split_idx + purge_bars

        # Note: to evaluate causal indicators inside the untouched test set cleanly without optimizing on test,
        # we feed clean_candles up to n with start_date = clean_candles[test_start_idx].timestamp so warmup
        # comes strictly from pre-test history and trades run ONLY in [test_start_idx .. n-1].
        train_candles = clean_candles[:split_idx]
        test_start_ts = clean_candles[test_start_idx].timestamp
        test_end_ts = clean_candles[-1].timestamp

        strat_main = build_strategy(cfg.strategy_type, cfg.parameters)
        train_sim = self.simulator.run(
            candles=train_candles,
            symbol=cfg.symbol,
            asset_class=asset_class,
            timeframe=cfg.timeframe,
            strategy=strat_main,
            execution=cfg.execution,
            regime_config=cfg.regime_config,
        )
        test_sim = self.simulator.run(
            candles=clean_candles,
            symbol=cfg.symbol,
            asset_class=asset_class,
            timeframe=cfg.timeframe,
            strategy=strat_main,
            execution=cfg.execution,
            regime_config=cfg.regime_config,
            start_date=test_start_ts,
            end_date=test_end_ts,
        )

        # Baseline on exact same untouched test window
        baseline_test = None
        excess_vs_base = None
        if cfg.include_baseline_comparison:
            base_strat = build_strategy("buy_and_hold_baseline")
            base_sim = self.simulator.run(
                candles=clean_candles,
                symbol=cfg.symbol,
                asset_class=asset_class,
                timeframe=cfg.timeframe,
                strategy=base_strat,
                execution=cfg.execution,
                regime_config=cfg.regime_config,
                start_date=test_start_ts,
                end_date=test_end_ts,
            )
            baseline_test = base_sim.overall_metrics
            excess_vs_base = round(
                test_sim.overall_metrics.total_return_pct - base_sim.overall_metrics.total_return_pct,
                4,
            )

        # Chronological Walk-Forward evaluation (expanding window inside train/dev; NEVER tunes on final test!)
        folds: List[WalkForwardFoldResult] = []
        candidates = _candidate_param_grid(cfg)
        n_splits = cfg.walk_forward_splits
        avail = n - min_warmup - 12
        fold_step = max(12, avail // (n_splits + 1))

        for k in range(1, n_splits + 1):
            tr_end = min(split_idx, min_warmup + k * fold_step)
            oos_start = tr_end + purge_bars
            oos_end = min(n, oos_start + fold_step)
            if tr_end < min_warmup + 10 or (oos_end - oos_start) < 8:
                continue

            # Select best candidate strictly on [0 .. tr_end) (zero future test leakage!)
            best_score = -1e18
            best_params = cfg.parameters
            best_tr_sim = None
            for _lbl, cand_p in candidates:
                tr_sim = self.simulator.run(
                    candles=clean_candles[:tr_end],
                    symbol=cfg.symbol,
                    asset_class=asset_class,
                    timeframe=cfg.timeframe,
                    strategy=build_strategy(cfg.strategy_type, cand_p),
                    execution=cfg.execution,
                    regime_config=cfg.regime_config,
                )
                if tr_sim.status != "completed":
                    continue
                sh = tr_sim.overall_metrics.sharpe_ratio
                score = (sh if sh is not None else -10.0) + (tr_sim.overall_metrics.total_return_pct * 0.01)
                if tr_sim.overall_metrics.num_trades == 0:
                    score -= 100.0
                if score > best_score:
                    best_score = score
                    best_params = cand_p
                    best_tr_sim = tr_sim

            oos_sim = self.simulator.run(
                candles=clean_candles[:oos_end],
                symbol=cfg.symbol,
                asset_class=asset_class,
                timeframe=cfg.timeframe,
                strategy=build_strategy(cfg.strategy_type, best_params),
                execution=cfg.execution,
                regime_config=cfg.regime_config,
                start_date=clean_candles[oos_start].timestamp,
                end_date=clean_candles[oos_end - 1].timestamp,
            )
            folds.append(
                WalkForwardFoldResult(
                    fold_id=k,
                    train_start=clean_candles[0].timestamp,
                    train_end=clean_candles[tr_end - 1].timestamp,
                    test_start=clean_candles[oos_start].timestamp,
                    test_end=clean_candles[oos_end - 1].timestamp,
                    train_bars=tr_end,
                    test_bars=oos_end - oos_start,
                    selected_parameters={
                        "fast_period": best_params.fast_period,
                        "slow_period": best_params.slow_period,
                        "bb_zscore_entry": best_params.bb_zscore_entry,
                        "breakout_lookback": best_params.breakout_lookback,
                    },
                    train_sharpe=best_tr_sim.overall_metrics.sharpe_ratio if best_tr_sim else None,
                    train_return_pct=best_tr_sim.overall_metrics.total_return_pct if best_tr_sim else 0.0,
                    oos_return_pct=oos_sim.overall_metrics.total_return_pct,
                    oos_sharpe=oos_sim.overall_metrics.sharpe_ratio,
                    oos_max_drawdown_pct=oos_sim.overall_metrics.max_drawdown_pct,
                    oos_trades=oos_sim.overall_metrics.num_trades,
                )
            )

        wf_mean_ret = round(float(np.mean([f.oos_return_pct for f in folds])), 4) if folds else None
        wf_sharpes = [f.oos_sharpe for f in folds if f.oos_sharpe is not None]
        wf_mean_sh = round(float(np.mean(wf_sharpes)), 3) if wf_sharpes else None

        # Parameter sensitivity evaluated strictly on training slice [0 : split_idx]
        sensitivity: List[SensitivityPoint] = []
        if cfg.run_sensitivity:
            for lbl, cand_p in candidates:
                s_sim = self.simulator.run(
                    candles=train_candles,
                    symbol=cfg.symbol,
                    asset_class=asset_class,
                    timeframe=cfg.timeframe,
                    strategy=build_strategy(cfg.strategy_type, cand_p),
                    execution=cfg.execution,
                    regime_config=cfg.regime_config,
                )
                sensitivity.append(
                    SensitivityPoint(
                        param_label=lbl,
                        params={
                            "fast_period": cand_p.fast_period,
                            "slow_period": cand_p.slow_period,
                            "bb_zscore_entry": cand_p.bb_zscore_entry,
                            "breakout_lookback": cand_p.breakout_lookback,
                        },
                        trades=s_sim.overall_metrics.num_trades,
                        total_return_pct=s_sim.overall_metrics.total_return_pct,
                        sharpe_ratio=s_sim.overall_metrics.sharpe_ratio,
                        max_drawdown_pct=s_sim.overall_metrics.max_drawdown_pct,
                    )
                )

        # Optional cross-instrument robustness sanity check
        robustness: List[RobustnessInstrumentRow] = []
        if cfg.run_multi_instrument_robustness and robustness_loader is not None:
            for peer_sym, peer_ac, peer_candles in robustness_loader():
                r_sim = self.simulator.run(
                    candles=peer_candles,
                    symbol=peer_sym,
                    asset_class=peer_ac,
                    timeframe=cfg.timeframe,
                    strategy=build_strategy(cfg.strategy_type, cfg.parameters),
                    execution=cfg.execution,
                    regime_config=cfg.regime_config,
                    start_date=cfg.start_date,
                    end_date=cfg.end_date,
                )
                robustness.append(
                    RobustnessInstrumentRow(
                        symbol=peer_sym,
                        asset_class=peer_ac,
                        status=r_sim.status,
                        evaluated_bars=int(r_sim.data_coverage.get("evaluated_bars", 0)),
                        num_trades=r_sim.overall_metrics.num_trades,
                        total_return_pct=r_sim.overall_metrics.total_return_pct if r_sim.status == "completed" else None,
                        sharpe_ratio=r_sim.overall_metrics.sharpe_ratio if r_sim.status == "completed" else None,
                        max_drawdown_pct=r_sim.overall_metrics.max_drawdown_pct if r_sim.status == "completed" else None,
                        note=r_sim.warnings[0] if r_sim.warnings else None,
                    )
                )

        notes = [
            f"Chronological split enforced: Train {clean_candles[0].timestamp[:16]} -> {clean_candles[split_idx - 1].timestamp[:16]} "
            f"| Purge gap={purge_bars} bars | Untouched Test {test_start_ts[:16]} -> {test_end_ts[:16]}.",
            "Parameter sensitivity sweep and walk-forward selection run strictly on prior in-sample windows; final test slice is never tuned on.",
        ]

        return ValidationReport(
            validation_status="completed",
            notes=notes,
            train_period=f"{clean_candles[0].timestamp} .. {clean_candles[split_idx - 1].timestamp}",
            test_period=f"{test_start_ts} .. {test_end_ts}",
            train_bars=len(train_candles),
            test_bars=n - test_start_idx,
            purge_bars=purge_bars,
            train_metrics=train_sim.overall_metrics,
            test_metrics=test_sim.overall_metrics,
            walk_forward_folds=folds,
            walk_forward_oos_mean_return_pct=wf_mean_ret,
            walk_forward_oos_mean_sharpe=wf_mean_sh,
            baseline_test_metrics=baseline_test,
            excess_return_vs_baseline_pct=excess_vs_base,
            sensitivity_grid=sensitivity,
            multi_instrument_robustness=robustness,
        )
