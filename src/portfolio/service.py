"""
SignalFlow AI - Portfolio Construction & Risk Analytics Service
Coordinates MarketUniverseRegistry validation, authentic historical OHLCV loading,
strict chronological train/test separation for portfolio optimization, risk decomposition,
correlation diagnostics, causal Market Regime attribution, stress testing, and persistence.
"""

from datetime import datetime, timezone
import logging
import math
import threading
from typing import Any, Dict, List, Optional
import uuid

from config import config
from src.event_study.benchmark import EventStudyBenchmarkProvider
from src.forex_data.base import ForexCandle
from src.forex_data.candle_store import ForexCandleStore
from src.forex_data.yahoo_forex import YahooForexProvider
from src.market_regime.features import parse_utc_timestamp
from src.market_regime.models import VALID_REGIME_TIMEFRAMES
from src.market_universe.registry import MarketUniverseRegistry, market_universe_registry
from src.portfolio.data_loader import (
    align_portfolio_candles,
    load_benchmark_returns_aligned,
)
from src.portfolio.models import (
    OptimizationResultRow,
    PortfolioAnalysisReport,
    PortfolioConfigRequest,
    PortfolioOptimizationMethod,
    PortfolioRunListItem,
    SavedPortfolioConfig,
)
from src.portfolio.optimizer import (
    METHOD_LABELS,
    normalize_custom_weights,
    solve_portfolio_weights,
    validate_simplex_constraints,
)
from src.portfolio.regime import compute_regime_aware_portfolio_performance
from src.portfolio.repository import PortfolioRepository
from src.portfolio.risk import (
    compute_correlation_analytics,
    compute_risk_contributions_and_concentration,
    simulate_portfolio_path,
)
from src.portfolio.stress import run_portfolio_stress_tests
from src.portfolio.validation import run_portfolio_validation

logger = logging.getLogger(__name__)

_TIMEFRAME_YAHOO_RANGES: Dict[str, str] = {
    "5m": "60d",
    "15m": "60d",
    "1h": "3mo",
    "4h": "3mo",
    "1D": "2y",
}

MIN_ALIGNED_PORTFOLIO_BARS = 25


class PortfolioService:
    """Unified quantitative facade for Multi-Asset Portfolio Construction & Risk Analytics."""

    def __init__(
        self,
        candle_store: Optional[ForexCandleStore] = None,
        registry: Optional[MarketUniverseRegistry] = None,
        repository: Optional[PortfolioRepository] = None,
        benchmark_provider: Optional[EventStudyBenchmarkProvider] = None,
        market_provider: Optional[YahooForexProvider] = None,
        allow_network_fetch: bool = True,
        db_path: Optional[str] = None,
    ):
        resolved_db = db_path or config.sqlite_db_path
        self.candle_store = candle_store or ForexCandleStore(db_path=resolved_db)
        self.registry = registry or market_universe_registry
        self.repository = repository or PortfolioRepository(db_path=resolved_db)
        self.benchmark_provider = benchmark_provider or EventStudyBenchmarkProvider(db_path=resolved_db)
        self.market_provider = market_provider or YahooForexProvider()
        self.allow_network_fetch = allow_network_fetch
        self._lock = threading.Lock()

    def validate_config(self, req: PortfolioConfigRequest) -> PortfolioConfigRequest:
        if req.timeframe not in VALID_REGIME_TIMEFRAMES:
            raise ValueError(
                f"Unsupported timeframe '{req.timeframe}'. Must be one of {VALID_REGIME_TIMEFRAMES}."
            )

        norm_symbols: List[str] = []
        seen = set()
        for raw_sym in req.symbols:
            norm = self.registry.normalize_symbol(raw_sym)
            if not norm or not self.registry.is_supported(norm):
                raise ValueError(
                    f"Unsupported instrument '{raw_sym}'. Active universe contains only "
                    f"{self.registry.get_all_supported_symbols()}."
                )
            if norm not in seen:
                seen.add(norm)
                norm_symbols.append(norm)

        if len(norm_symbols) < 2:
            raise ValueError("Portfolio requires at least 2 distinct instruments from the active Market Universe.")
        if len(norm_symbols) > 24:
            raise ValueError("Portfolio cannot exceed the 24-instrument active Market Universe.")

        if not math.isfinite(req.initial_capital) or req.initial_capital <= 0:
            raise ValueError("Initial capital must be a finite positive amount.")
        if not math.isfinite(req.transaction_cost_bps) or req.transaction_cost_bps < 0:
            raise ValueError("Transaction cost bps must be finite and non-negative.")

        start_dt = None
        end_dt = None
        if req.start_date:
            try:
                start_dt = parse_utc_timestamp(req.start_date)
            except Exception as exc:
                raise ValueError(f"Invalid start_date '{req.start_date}': {exc}") from exc
        if req.end_date:
            try:
                end_dt = parse_utc_timestamp(req.end_date)
            except Exception as exc:
                raise ValueError(f"Invalid end_date '{req.end_date}': {exc}") from exc
        if start_dt and end_dt and start_dt > end_dt:
            raise ValueError(f"start_date ({req.start_date}) cannot be after end_date ({req.end_date}).")

        norm_bench = (req.benchmark_symbol or "").strip().upper() or None
        if norm_bench is not None and norm_bench != "SPY":
            norm_b_sym = self.registry.normalize_symbol(norm_bench)
            if not norm_b_sym or not self.registry.is_supported(norm_b_sym):
                raise ValueError(
                    f"Unsupported benchmark_symbol '{req.benchmark_symbol}'. Use 'SPY' or an active Market Universe symbol."
                )
            norm_bench = norm_b_sym

        validate_simplex_constraints(len(norm_symbols), req.constraints)

        norm_weights = req.weights
        if req.optimization_method == "custom" or req.weights is not None:
            # Allow canonicalizing keys if user passed e.g. EUR/USD -> EURUSD
            mapped_weights: Dict[str, float] = {}
            if req.weights:
                for k, v in req.weights.items():
                    nk = self.registry.normalize_symbol(k) or k
                    mapped_weights[nk] = float(v)
            if req.optimization_method == "custom" or mapped_weights:
                norm_weights = normalize_custom_weights(
                    norm_symbols,
                    mapped_weights if mapped_weights else req.weights,
                    constraints=req.constraints if req.optimization_method == "custom" else None,
                )

        return req.model_copy(
            update={
                "symbols": norm_symbols,
                "weights": norm_weights,
                "benchmark_symbol": norm_bench,
            }
        )

    def _load_candles(
        self,
        symbol: str,
        timeframe: str,
        refresh: bool = False,
        min_bars: int = 80,
    ) -> List[ForexCandle]:
        cached = self.candle_store.get_candles(symbol, timeframe, limit=30000)
        if self.allow_network_fetch and (refresh or len(cached) < min_bars):
            try:
                rng = _TIMEFRAME_YAHOO_RANGES.get(timeframe, "60d")
                fetched = self.market_provider.get_historical_candles(
                    symbol=symbol,
                    timeframe=timeframe,
                    outputsize=30000,
                    range_override=rng,
                )
                if fetched:
                    self.candle_store.save_candles(fetched)
                    return self.candle_store.get_candles(symbol, timeframe, limit=30000)
            except Exception as exc:
                logger.warning(f"Portfolio candle fetch failed for {symbol} ({timeframe}): {exc}")
        return cached

    def save_portfolio_config(
        self,
        req: PortfolioConfigRequest,
        resolved_weights: Optional[Dict[str, float]] = None,
    ) -> SavedPortfolioConfig:
        cfg = self.validate_config(req)
        now = datetime.now(timezone.utc).isoformat()
        existing = self.repository.get_config(cfg.portfolio_id) if cfg.portfolio_id else None
        pid = cfg.portfolio_id or f"pf_{uuid.uuid4().hex[:10]}"
        name = (cfg.name or "").strip() or (
            f"{METHOD_LABELS.get(cfg.optimization_method, cfg.optimization_method)} • "
            f"{len(cfg.symbols)} Assets ({cfg.timeframe})"
        )
        n = len(cfg.symbols)
        weights = resolved_weights or cfg.weights or {s: round(1.0 / n, 6) for s in cfg.symbols}
        record = SavedPortfolioConfig(
            portfolio_id=pid,
            name=name,
            symbols=cfg.symbols,
            timeframe=cfg.timeframe,
            optimization_method=cfg.optimization_method,
            weights=weights,
            config=cfg.model_copy(update={"portfolio_id": pid, "name": name}),
            created_at=existing.created_at if existing else now,
            updated_at=now,
        )
        self.repository.save_config(record)
        return record

    def list_configs(self, limit: int = 50) -> List[SavedPortfolioConfig]:
        return self.repository.list_configs(limit=limit)

    def delete_config(self, portfolio_id: str) -> bool:
        return self.repository.delete_config(portfolio_id)

    def list_runs(self, limit: int = 30) -> List[PortfolioRunListItem]:
        return self.repository.list_runs(limit=limit)

    def get_run(self, run_id: str) -> Optional[PortfolioAnalysisReport]:
        return self.repository.get_run(run_id)

    def analyze_portfolio(self, req: PortfolioConfigRequest) -> PortfolioAnalysisReport:
        cfg = self.validate_config(req)
        created_at = datetime.now(timezone.utc).isoformat()
        run_id = f"pfr_{uuid.uuid4().hex[:10]}"
        name = (cfg.name or "").strip() or (
            f"{cfg.optimization_method.replace('_', ' ').title()} • {', '.join(cfg.symbols[:4])}"
            + (f" +{len(cfg.symbols) - 4}" if len(cfg.symbols) > 4 else "")
            + f" ({cfg.timeframe})"
        )

        candles_by_sym: Dict[str, List[ForexCandle]] = {}
        asset_classes: Dict[str, str] = {}
        for sym in cfg.symbols:
            inst = self.registry.get_instrument(sym)
            asset_classes[sym] = inst.asset_class if inst else "FOREX"
            candles_by_sym[sym] = self._load_candles(
                symbol=sym,
                timeframe=cfg.timeframe,
                refresh=cfg.refresh_market_data,
                min_bars=80,
            )

        aligned = align_portfolio_candles(
            candles_by_symbol=candles_by_sym,
            symbols=cfg.symbols,
            asset_classes=asset_classes,
            timeframe=cfg.timeframe,
            start_date=cfg.start_date,
            end_date=cfg.end_date,
        )

        methodology = {
            "weight_estimation": (
                "All portfolio optimizers estimate expected returns and covariance (Ledoit-Wolf shrinkage or "
                "regularized sample covariance) strictly from the chronological training slice; the final test "
                "window is never seen during weight optimization."
            ),
            "alignment_and_annualization": (
                f"Multi-asset closes are aligned via {aligned.coverage.alignment_method} without forward-filling "
                f"missing bars or fabricating prices (annualization factor = {aligned.coverage.annualization_factor})."
            ),
            "regime_causality": (
                "Portfolio returns at bar t are attributed strictly to the prior completed causal market regime "
                "at bar t-1 (zero future look-ahead)."
            ),
            "stress_testing_separation": (
                "Historical stress scenarios reflect actual realized return/drawdown episodes stored locally; "
                "hypothetical price, volatility, and correlation shocks are labeled explicitly as simulations."
            ),
        }
        limitations = [
            aligned.coverage.survivorship_disclosure,
            "Rebalancing transaction costs model proportional bps per dollar traded and omit live market impact or bid-ask depth.",
            "Intraday Yahoo candle history typically spans ~60 days; multi-asset FX/Equity inner joins further restrict common bars to overlapping trading hours.",
            "Strictly research-only: completely isolated from SignalFlow AI production forecasts and live execution.",
        ]

        if aligned.coverage.common_observations < MIN_ALIGNED_PORTFOLIO_BARS:
            n_sym = len(cfg.symbols)
            fallback_w = cfg.weights or {s: round(1.0 / n_sym, 6) for s in cfg.symbols}
            saved_pid = cfg.portfolio_id
            if cfg.save_config:
                saved = self.save_portfolio_config(cfg, resolved_weights=fallback_w)
                saved_pid = saved.portfolio_id
            report = PortfolioAnalysisReport(
                run_id=run_id,
                portfolio_id=saved_pid,
                name=name,
                status="insufficient_data",
                created_at=created_at,
                completed_at=datetime.now(timezone.utc).isoformat(),
                error_message=(
                    f"Aligned history has {aligned.coverage.common_observations} return bars; "
                    f"need >= {MIN_ALIGNED_PORTFOLIO_BARS} common observations across all selected instruments."
                ),
                config=cfg,
                data_coverage=aligned.coverage,
                resolved_weights=fallback_w,
                methodology=methodology,
                limitations=limitations,
                warnings=aligned.coverage.warnings,
            )
            self.repository.save_run(report)
            return report

        r_mat = aligned.return_matrix
        ts_ret = aligned.return_timestamps
        n_obs = len(r_mat)
        ann = aligned.coverage.annualization_factor

        # Chronological train/test split for optimization (prevent look-ahead bias)
        split_idx = max(12, min(n_obs - 8, int(round(n_obs * float(cfg.train_ratio)))))
        r_train = r_mat[:split_idx]
        r_test = r_mat[split_idx:]
        ts_test = ts_ret[split_idx:]

        bench_all, bench_sym, bench_note = load_benchmark_returns_aligned(
            benchmark_symbol=cfg.benchmark_symbol,
            portfolio_asset_classes=[asset_classes[s] for s in cfg.symbols],
            return_timestamps=ts_ret,
            timeframe=cfg.timeframe,
            candle_store=self.candle_store,
            benchmark_provider=self.benchmark_provider,
            registry=self.registry,
            allow_network_fetch=self.allow_network_fetch,
        )
        bench_test = bench_all[split_idx:] if bench_all is not None else None

        # Optimize ALL standard methods strictly on r_train + custom if selected
        methods_to_compare: List[PortfolioOptimizationMethod] = [
            "equal_weight",
            "min_variance",
            "max_sharpe",
            "risk_parity",
        ]
        if cfg.optimization_method == "custom":
            methods_to_compare.append("custom")

        optimization_rows: List[OptimizationResultRow] = []
        solved_by_method: Dict[str, Dict[str, Any]] = {}

        for m_key in methods_to_compare:
            try:
                solved = solve_portfolio_weights(
                    method=m_key,
                    symbols=cfg.symbols,
                    return_matrix_train=r_train,
                    annualization_factor=ann,
                    constraints=cfg.constraints,
                    custom_weights=cfg.weights if m_key == "custom" else None,
                    raise_on_failure=False,
                )
            except ValueError as opt_exc:
                if m_key == cfg.optimization_method:
                    failed_report = PortfolioAnalysisReport(
                        run_id=run_id,
                        portfolio_id=cfg.portfolio_id,
                        name=name,
                        status="failed",
                        created_at=created_at,
                        completed_at=datetime.now(timezone.utc).isoformat(),
                        error_message=str(opt_exc),
                        config=cfg,
                        data_coverage=aligned.coverage,
                        methodology=methodology,
                        limitations=limitations,
                        warnings=aligned.coverage.warnings,
                    )
                    self.repository.save_run(failed_report)
                    return failed_report
                continue

            solved_by_method[m_key] = solved
            w_m = solved["weights"]
            converged = bool(solved["solver_converged"])
            if not converged and m_key == cfg.optimization_method:
                failed_report = PortfolioAnalysisReport(
                    run_id=run_id,
                    portfolio_id=cfg.portfolio_id,
                    name=name,
                    status="failed",
                    created_at=created_at,
                    completed_at=datetime.now(timezone.utc).isoformat(),
                    error_message=str(solved["note"]),
                    config=cfg,
                    data_coverage=aligned.coverage,
                    methodology=methodology,
                    limitations=limitations,
                    warnings=aligned.coverage.warnings,
                )
                self.repository.save_run(failed_report)
                return failed_report

            # Evaluate on untouched test slice only when solver converged cleanly
            oos_metrics_val = None
            if converged:
                oos_sim = simulate_portfolio_path(
                    return_matrix=r_test,
                    return_timestamps=ts_test,
                    symbols=cfg.symbols,
                    target_weights=w_m,
                    initial_capital=cfg.initial_capital,
                    rebalance_frequency=cfg.rebalance_frequency,
                    transaction_cost_bps=cfg.transaction_cost_bps,
                    annualization_factor=ann,
                    risk_free_rate_annual=cfg.constraints.risk_free_rate_annual,
                    benchmark_returns=bench_test,
                    benchmark_symbol=bench_sym,
                    benchmark_note=bench_note,
                    rebalance_every_n_bars=cfg.constraints.rebalance_every_n_bars,
                )
                oos_metrics_val = oos_sim.metrics

            _, conc_m = compute_risk_contributions_and_concentration(
                symbols=cfg.symbols,
                asset_classes=asset_classes,
                weights=w_m,
                return_matrix=r_train,
                annualization_factor=ann,
            )
            optimization_rows.append(
                OptimizationResultRow(
                    method=m_key,
                    label=METHOD_LABELS.get(m_key, m_key),
                    weights=w_m,
                    train_expected_return_pct=solved["train_expected_return_pct"] if converged else None,
                    train_volatility_pct=solved["train_volatility_pct"] if converged else None,
                    train_sharpe=solved["train_sharpe"] if converged else None,
                    oos_metrics=oos_metrics_val,
                    concentration=conc_m,
                    solver_converged=converged,
                    note=str(solved["note"]),
                )
            )

        selected_solved = solved_by_method[cfg.optimization_method]
        resolved_weights: Dict[str, float] = selected_solved["weights"]

        saved_pid = cfg.portfolio_id
        if cfg.save_config:
            saved_cfg = self.save_portfolio_config(
                cfg.model_copy(update={"name": cfg.name or name}),
                resolved_weights=resolved_weights,
            )
            saved_pid = saved_cfg.portfolio_id

        # Full aligned simulation (marked with train/test boundary in equity curve)
        full_sim = simulate_portfolio_path(
            return_matrix=r_mat,
            return_timestamps=ts_ret,
            symbols=cfg.symbols,
            target_weights=resolved_weights,
            initial_capital=cfg.initial_capital,
            rebalance_frequency=cfg.rebalance_frequency,
            transaction_cost_bps=cfg.transaction_cost_bps,
            annualization_factor=ann,
            risk_free_rate_annual=cfg.constraints.risk_free_rate_annual,
            benchmark_returns=bench_all,
            benchmark_symbol=bench_sym,
            benchmark_note=bench_note,
            rebalance_every_n_bars=cfg.constraints.rebalance_every_n_bars,
        )
        eq_weights = solved_by_method["equal_weight"]["weights"]
        eq_full_sim = simulate_portfolio_path(
            return_matrix=r_mat,
            return_timestamps=ts_ret,
            symbols=cfg.symbols,
            target_weights=eq_weights,
            initial_capital=cfg.initial_capital,
            rebalance_frequency=cfg.rebalance_frequency,
            transaction_cost_bps=cfg.transaction_cost_bps,
            annualization_factor=ann,
            risk_free_rate_annual=cfg.constraints.risk_free_rate_annual,
            benchmark_returns=bench_all,
            benchmark_symbol=bench_sym,
            benchmark_note=bench_note,
            rebalance_every_n_bars=cfg.constraints.rebalance_every_n_bars,
        )

        equity_curve = [
            {
                "timestamp": ts_ret[i],
                "portfolio_equity": full_sim.equities[i],
                "equal_weight_equity": eq_full_sim.equities[i],
                "drawdown_pct": full_sim.drawdown_pcts[i],
                "is_oos": i >= split_idx,
            }
            for i in range(n_obs)
        ]

        risk_contributions, concentration = compute_risk_contributions_and_concentration(
            symbols=cfg.symbols,
            asset_classes=asset_classes,
            weights=resolved_weights,
            return_matrix=r_mat,
            annualization_factor=ann,
        )
        correlation = compute_correlation_analytics(
            symbols=cfg.symbols,
            return_matrix=r_mat,
            return_timestamps=ts_ret,
            rolling_window=cfg.rolling_corr_window,
        )
        regime_slices = compute_regime_aware_portfolio_performance(
            net_returns=full_sim.net_returns,
            return_timestamps=ts_ret,
            symbols=cfg.symbols,
            weights=resolved_weights,
            raw_candles_by_symbol=aligned.raw_candles_by_symbol,
            timeframe=cfg.timeframe,
            annualization_factor=ann,
        )
        stress_tests = run_portfolio_stress_tests(
            symbols=cfg.symbols,
            weights=resolved_weights,
            return_matrix=r_mat,
            return_timestamps=ts_ret,
            portfolio_net_returns=full_sim.net_returns,
            equities=full_sim.equities,
            initial_capital=cfg.initial_capital,
            annualization_factor=ann,
            shock_cfg=cfg.stress_shock,
        )
        validation = run_portfolio_validation(
            cfg=cfg,
            symbols=cfg.symbols,
            return_matrix=r_mat,
            return_timestamps=ts_ret,
            annualization_factor=ann,
            selected_weights=resolved_weights,
            benchmark_returns=bench_all,
            benchmark_symbol=bench_sym,
            benchmark_note=bench_note,
        )

        combined_warnings: List[str] = []
        for w in aligned.coverage.warnings + correlation.warnings + (validation.warnings if validation else []):
            if w and w not in combined_warnings:
                combined_warnings.append(w)
        if not full_sim.metrics.sample_sufficient and full_sim.metrics.insufficiency_reason:
            combined_warnings.append(full_sim.metrics.insufficiency_reason)

        report = PortfolioAnalysisReport(
            run_id=run_id,
            portfolio_id=saved_pid,
            name=name,
            status="completed",
            created_at=created_at,
            completed_at=datetime.now(timezone.utc).isoformat(),
            config=cfg.model_copy(update={"portfolio_id": saved_pid, "name": name}),
            data_coverage=aligned.coverage,
            resolved_weights=resolved_weights,
            risk_metrics=full_sim.metrics,
            equal_weight_metrics=eq_full_sim.metrics,
            equity_curve=equity_curve,
            risk_contributions=risk_contributions,
            concentration=concentration,
            correlation=correlation,
            optimization_comparison=optimization_rows,
            regime_performance=regime_slices,
            stress_tests=stress_tests,
            validation=validation,
            methodology=methodology,
            limitations=limitations,
            warnings=combined_warnings,
        )
        self.repository.save_run(report)
        return report
