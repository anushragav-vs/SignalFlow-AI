"""
SignalFlow AI - Simulated Paper Trading & Risk Protection Engine
Executes strictly simulated market/limit/stop orders against actual cached OHLCV prices
with spread, slippage, and commission modeling. Enforces hard account risk limits and
automatically records linked Trading Journal entries. NO live broker execution.
"""

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
import uuid

from src.forex_data.candle_store import ForexCandleStore
from src.market_universe.registry import MarketUniverseRegistry
from src.quant_labs.validation.cost_simulator import TransactionCostSimulator
from src.trading_platform.models import (
    PaperAccount,
    PaperAccountCreate,
    PaperExecution,
    PaperOrder,
    PaperOrderRequest,
    PaperPosition,
    PaperRiskLimits,
    TradingJournalEntry,
    utc_now_iso,
)
from src.trading_platform.repository import TradingPlatformRepository


class PaperTradingEngine:
    def __init__(
        self,
        repository: TradingPlatformRepository,
        candle_store: ForexCandleStore,
        registry: MarketUniverseRegistry,
    ):
        self.repository = repository
        self.candle_store = candle_store
        self.registry = registry

    def create_account(self, req: PaperAccountCreate) -> PaperAccount:
        now = utc_now_iso()
        acc_id = f"pa_{uuid.uuid4().hex[:10]}"
        raw = {
            "account_id": acc_id,
            "name": req.name.strip(),
            "mode": "PAPER_SIMULATION",
            "initial_capital": round(float(req.initial_capital), 2),
            "balance": round(float(req.initial_capital), 2),
            "peak_equity": round(float(req.initial_capital), 2),
            "realized_pnl": 0.0,
            "total_costs": 0.0,
            "daily_pnl": 0.0,
            "daily_pnl_date": now[:10],
            "risk_limits": req.risk_limits.model_dump(),
            "active_strategy_ids": list(req.active_strategy_ids),
            "status": "active",
            "created_at": now,
            "updated_at": now,
        }
        self.repository.upsert_paper_account_raw(raw)
        return self.get_account(acc_id)  # type: ignore[return-value]

    def _latest_price(self, symbol: str, timeframe: str = "1h") -> Optional[tuple[float, str]]:
        for tf in (timeframe, "15m", "1h", "5m", "1D"):
            candles = self.candle_store.get_candles(symbol, tf, limit=2)
            if candles:
                last = candles[-1]
                return float(last.close), last.timestamp
        return None

    def get_account(self, account_id: str) -> Optional[PaperAccount]:
        raw = self.repository.get_paper_account_raw(account_id)
        if not raw:
            return None
        return self._hydrate_account(raw)

    def list_accounts(self) -> List[PaperAccount]:
        return [self._hydrate_account(r) for r in self.repository.list_paper_accounts_raw()]

    def _hydrate_account(self, raw: Dict[str, Any]) -> PaperAccount:
        open_pos = self.repository.list_paper_positions(raw["account_id"], status="open")
        unrealized = 0.0
        exposure = 0.0
        for p in open_pos:
            px_info = self._latest_price(p.symbol)
            cur_px = px_info[0] if px_info else p.current_price
            u_pnl = (
                (cur_px - p.entry_price) * p.quantity
                if p.direction == "LONG"
                else (p.entry_price - cur_px) * p.quantity
            )
            p.current_price = round(cur_px, 6)
            p.unrealized_pnl = round(u_pnl, 2)
            p.risk_exposure = round(cur_px * p.quantity, 2)
            self.repository.save_paper_position(p)
            unrealized += u_pnl
            exposure += cur_px * p.quantity

        balance = float(raw["balance"])
        equity = balance + unrealized
        peak = max(float(raw["peak_equity"]), equity)
        dd_pct = ((peak - equity) / peak * 100.0) if peak > 0 else 0.0
        limits = PaperRiskLimits(**raw["risk_limits"])
        avail = max(0.0, equity - exposure * 0.25)  # simplified margin buffer for paper simulation

        status = raw.get("status", "active")
        if dd_pct >= limits.max_drawdown_pct:
            status = "risk_halted"

        return PaperAccount(
            account_id=raw["account_id"],
            name=raw["name"],
            mode="PAPER_SIMULATION",
            initial_capital=round(float(raw["initial_capital"]), 2),
            balance=round(balance, 2),
            equity=round(equity, 2),
            unrealized_pnl=round(unrealized, 2),
            realized_pnl=round(float(raw["realized_pnl"]), 2),
            total_costs=round(float(raw["total_costs"]), 2),
            peak_equity=round(peak, 2),
            drawdown_pct=round(dd_pct, 2),
            daily_pnl=round(float(raw["daily_pnl"]), 2),
            gross_exposure=round(exposure, 2),
            available_balance=round(avail, 2),
            open_positions_count=len(open_pos),
            risk_limits=limits,
            active_strategy_ids=raw.get("active_strategy_ids", []),
            status=status,  # type: ignore[arg-type]
            created_at=raw["created_at"],
            updated_at=raw["updated_at"],
        )

    def place_order(self, req: PaperOrderRequest) -> Dict[str, Any]:
        norm_sym = self.registry.normalize_symbol(req.symbol)
        if not norm_sym or not self.registry.is_supported(norm_sym):
            raise ValueError(f"Unsupported instrument '{req.symbol}'. Must be in active 24-instrument universe.")

        raw_acc = self.repository.get_paper_account_raw(req.account_id)
        if not raw_acc:
            raise KeyError(f"Paper account '{req.account_id}' not found.")

        account = self._hydrate_account(raw_acc)
        now = utc_now_iso()
        order_id = f"po_{uuid.uuid4().hex[:10]}"

        def _reject(reason: str) -> Dict[str, Any]:
            ord_obj = PaperOrder(
                order_id=order_id,
                account_id=req.account_id,
                symbol=norm_sym,
                side=req.side,
                order_type=req.order_type,
                quantity=req.quantity,
                limit_price=req.limit_price,
                stop_price=req.stop_price,
                stop_loss=req.stop_loss,
                take_profit=req.take_profit,
                strategy_id=req.strategy_id,
                status="rejected",
                rejection_reason=reason,
                signal_timestamp=now,
                notes=req.notes,
            )
            self.repository.save_paper_order(ord_obj)
            return {"order": ord_obj.model_dump(), "execution": None, "position": None, "account": account.model_dump()}

        if account.status == "risk_halted":
            return _reject(f"Account risk-halted: drawdown {account.drawdown_pct:.2f}% reached max limit {account.risk_limits.max_drawdown_pct:.2f}%.")

        today = now[:10]
        if raw_acc.get("daily_pnl_date") == today:
            daily_loss_pct = (-account.daily_pnl / max(account.initial_capital, 1e-9)) * 100.0
            if daily_loss_pct >= account.risk_limits.daily_loss_limit_pct:
                return _reject(
                    f"Daily loss limit reached ({daily_loss_pct:.2f}% >= {account.risk_limits.daily_loss_limit_pct:.2f}%)."
                )

        px_info = self._latest_price(norm_sym, req.timeframe)
        if px_info is None:
            return _reject(f"No real cached OHLCV price available for {norm_sym}; refusing to invent a fill.")
        raw_px, bar_ts = px_info

        open_positions = self.repository.list_paper_positions(req.account_id, status="open")
        if len(open_positions) >= account.risk_limits.max_open_positions:
            return _reject(
                f"Max open positions limit reached ({len(open_positions)}/{account.risk_limits.max_open_positions})."
            )

        # Check pending trigger semantics for limit/stop orders
        if req.order_type == "limit":
            if req.limit_price is None:
                return _reject("limit_price is required for limit orders.")
            triggered = (req.side == "BUY" and raw_px <= req.limit_price) or (
                req.side == "SELL" and raw_px >= req.limit_price
            )
            if not triggered:
                pending = PaperOrder(
                    order_id=order_id,
                    account_id=req.account_id,
                    symbol=norm_sym,
                    side=req.side,
                    order_type=req.order_type,
                    quantity=req.quantity,
                    limit_price=req.limit_price,
                    stop_price=req.stop_price,
                    stop_loss=req.stop_loss,
                    take_profit=req.take_profit,
                    strategy_id=req.strategy_id,
                    status="pending",
                    signal_timestamp=now,
                    notes=req.notes,
                )
                self.repository.save_paper_order(pending)
                return {"order": pending.model_dump(), "execution": None, "position": None, "account": account.model_dump()}
            raw_px = req.limit_price

        elif req.order_type == "stop":
            if req.stop_price is None:
                return _reject("stop_price is required for stop orders.")
            triggered = (req.side == "BUY" and raw_px >= req.stop_price) or (
                req.side == "SELL" and raw_px <= req.stop_price
            )
            if not triggered:
                pending = PaperOrder(
                    order_id=order_id,
                    account_id=req.account_id,
                    symbol=norm_sym,
                    side=req.side,
                    order_type=req.order_type,
                    quantity=req.quantity,
                    limit_price=req.limit_price,
                    stop_price=req.stop_price,
                    stop_loss=req.stop_loss,
                    take_profit=req.take_profit,
                    strategy_id=req.strategy_id,
                    status="pending",
                    signal_timestamp=now,
                    notes=req.notes,
                )
                self.repository.save_paper_order(pending)
                return {"order": pending.model_dump(), "execution": None, "position": None, "account": account.model_dump()}

        # Compute realistic simulated execution friction
        cost_cfg = TransactionCostSimulator.resolve_cost_config(symbol=norm_sym)
        half_spread = 0.5 * cost_cfg.spread_pips * cost_cfg.pip_size
        half_slip = 0.5 * cost_cfg.slippage_pips * cost_cfg.pip_size
        fill_px = raw_px + half_spread + half_slip if req.side == "BUY" else max(1e-8, raw_px - half_spread - half_slip)
        notional = fill_px * req.quantity

        # Exposure check
        new_exposure_pct = ((account.gross_exposure + notional) / max(account.equity, 1e-9)) * 100.0
        if new_exposure_pct > account.risk_limits.max_exposure_pct:
            return _reject(
                f"Order exceeds max exposure limit ({new_exposure_pct:.1f}% > {account.risk_limits.max_exposure_pct:.1f}%)."
            )

        # Risk per trade check when stop-loss is defined
        if req.stop_loss is not None:
            risk_usd = abs(fill_px - req.stop_loss) * req.quantity
            risk_pct = (risk_usd / max(account.equity, 1e-9)) * 100.0
            if risk_pct > account.risk_limits.max_risk_per_trade_pct:
                return _reject(
                    f"Order stop-loss risk ({risk_pct:.2f}% of equity) exceeds max_risk_per_trade_pct ({account.risk_limits.max_risk_per_trade_pct:.2f}%)."
                )

        spread_cost = round(half_spread * req.quantity, 4)
        slip_cost = round(half_slip * req.quantity, 4)
        comm_cost = round(notional * cost_cfg.commission_bps * 1e-4, 4)
        total_cost = round(spread_cost + slip_cost + comm_cost, 2)

        pos_id = f"pp_{uuid.uuid4().hex[:10]}"
        exec_id = f"pe_{uuid.uuid4().hex[:10]}"
        direction = "LONG" if req.side == "BUY" else "SHORT"

        pos = PaperPosition(
            position_id=pos_id,
            account_id=req.account_id,
            symbol=norm_sym,
            direction=direction,  # type: ignore[arg-type]
            quantity=round(req.quantity, 6),
            entry_price=round(fill_px, 6),
            current_price=round(raw_px, 6),
            stop_loss=req.stop_loss,
            take_profit=req.take_profit,
            unrealized_pnl=round(-total_cost, 2),
            realized_pnl=0.0,
            execution_costs=total_cost,
            risk_exposure=round(notional, 2),
            strategy_id=req.strategy_id,
            status="open",
            opened_at=now,
        )
        ord_obj = PaperOrder(
            order_id=order_id,
            account_id=req.account_id,
            symbol=norm_sym,
            side=req.side,
            order_type=req.order_type,
            quantity=round(req.quantity, 6),
            limit_price=req.limit_price,
            stop_price=req.stop_price,
            stop_loss=req.stop_loss,
            take_profit=req.take_profit,
            strategy_id=req.strategy_id,
            status="filled",
            signal_timestamp=now,
            filled_at=now,
            fill_price=round(fill_px, 6),
            execution_cost=total_cost,
            notes=req.notes or f"Filled against cached bar {bar_ts}",
        )
        exec_obj = PaperExecution(
            execution_id=exec_id,
            account_id=req.account_id,
            order_id=order_id,
            position_id=pos_id,
            symbol=norm_sym,
            side=req.side,
            quantity=round(req.quantity, 6),
            raw_price=round(raw_px, 6),
            fill_price=round(fill_px, 6),
            spread_cost=round(spread_cost, 2),
            slippage_cost=round(slip_cost, 2),
            commission_cost=round(comm_cost, 2),
            total_cost=total_cost,
            realized_pnl=0.0,
            strategy_id=req.strategy_id,
            executed_at=now,
        )

        raw_acc["balance"] = round(float(raw_acc["balance"]) - comm_cost, 2)
        raw_acc["total_costs"] = round(float(raw_acc["total_costs"]) + total_cost, 2)
        raw_acc["updated_at"] = now
        self.repository.upsert_paper_account_raw(raw_acc)
        self.repository.save_paper_order(ord_obj)
        self.repository.save_paper_position(pos)
        self.repository.save_paper_execution(exec_obj)

        # Auto-create linked Trading Journal Entry
        j_entry = TradingJournalEntry(
            entry_id=f"je_{uuid.uuid4().hex[:10]}",
            account_id=req.account_id,
            position_id=pos_id,
            execution_id=exec_id,
            symbol=norm_sym,
            direction=direction,  # type: ignore[arg-type]
            strategy_id=req.strategy_id,
            entry_price=round(fill_px, 6),
            execution_costs=total_cost,
            opened_at=now,
            entry_reason=req.notes or f"{req.order_type.upper()} paper execution",
            auto_created=True,
            created_at=now,
            updated_at=now,
        )
        self.repository.save_journal_entry(j_entry)

        updated_acc = self._hydrate_account(raw_acc)
        return {
            "order": ord_obj.model_dump(),
            "execution": exec_obj.model_dump(),
            "position": pos.model_dump(),
            "account": updated_acc.model_dump(),
        }

    def close_position(self, position_id: str, reason: str = "manual_close") -> Dict[str, Any]:
        pos = self.repository.get_paper_position(position_id)
        if not pos or pos.status != "open":
            raise KeyError(f"Open paper position '{position_id}' not found.")

        raw_acc = self.repository.get_paper_account_raw(pos.account_id)
        if not raw_acc:
            raise KeyError(f"Paper account '{pos.account_id}' not found.")

        px_info = self._latest_price(pos.symbol)
        raw_px = px_info[0] if px_info else pos.current_price
        close_side = "SELL" if pos.direction == "LONG" else "BUY"

        cost_cfg = TransactionCostSimulator.resolve_cost_config(symbol=pos.symbol)
        half_spread = 0.5 * cost_cfg.spread_pips * cost_cfg.pip_size
        half_slip = 0.5 * cost_cfg.slippage_pips * cost_cfg.pip_size
        exit_fill = raw_px - half_spread - half_slip if close_side == "SELL" else raw_px + half_spread + half_slip
        comm_cost = exit_fill * pos.quantity * cost_cfg.commission_bps * 1e-4
        exit_total_cost = round((half_spread + half_slip) * pos.quantity + comm_cost, 2)

        gross_pnl = (
            (exit_fill - pos.entry_price) * pos.quantity
            if pos.direction == "LONG"
            else (pos.entry_price - exit_fill) * pos.quantity
        )
        net_realized = round(gross_pnl - comm_cost, 2)
        now = utc_now_iso()

        pos.status = "closed"
        pos.current_price = round(raw_px, 6)
        pos.close_price = round(exit_fill, 6)
        pos.closed_at = now
        pos.close_reason = reason
        pos.unrealized_pnl = 0.0
        pos.realized_pnl = net_realized
        pos.execution_costs = round(pos.execution_costs + exit_total_cost, 2)
        self.repository.save_paper_position(pos)

        exec_obj = PaperExecution(
            execution_id=f"pe_{uuid.uuid4().hex[:10]}",
            account_id=pos.account_id,
            order_id=f"close_{pos.position_id}",
            position_id=pos.position_id,
            symbol=pos.symbol,
            side=close_side,  # type: ignore[arg-type]
            quantity=pos.quantity,
            raw_price=round(raw_px, 6),
            fill_price=round(exit_fill, 6),
            spread_cost=round(half_spread * pos.quantity, 2),
            slippage_cost=round(half_slip * pos.quantity, 2),
            commission_cost=round(comm_cost, 2),
            total_cost=exit_total_cost,
            realized_pnl=net_realized,
            strategy_id=pos.strategy_id,
            executed_at=now,
        )
        self.repository.save_paper_execution(exec_obj)

        today = now[:10]
        if raw_acc.get("daily_pnl_date") != today:
            raw_acc["daily_pnl_date"] = today
            raw_acc["daily_pnl"] = 0.0
        raw_acc["balance"] = round(float(raw_acc["balance"]) + net_realized, 2)
        raw_acc["realized_pnl"] = round(float(raw_acc["realized_pnl"]) + net_realized, 2)
        raw_acc["daily_pnl"] = round(float(raw_acc["daily_pnl"]) + net_realized, 2)
        raw_acc["total_costs"] = round(float(raw_acc["total_costs"]) + exit_total_cost, 2)
        raw_acc["updated_at"] = now
        self.repository.upsert_paper_account_raw(raw_acc)

        # Update linked journal entry automatically
        existing_j = self.repository.find_journal_by_position(pos.position_id)
        if existing_j:
            existing_j.exit_price = round(exit_fill, 6)
            existing_j.realized_pnl = net_realized
            existing_j.execution_costs = pos.execution_costs
            existing_j.closed_at = now
            existing_j.exit_reason = reason
            existing_j.updated_at = now
            self.repository.save_journal_entry(existing_j)

        return {
            "position": pos.model_dump(),
            "execution": exec_obj.model_dump(),
            "account": self._hydrate_account(raw_acc).model_dump(),
        }

    @staticmethod
    def calculate_position_size(
        account_equity: float,
        risk_pct: float,
        entry_price: float,
        stop_loss_price: float,
        take_profit_price: Optional[float] = None,
    ) -> Dict[str, Any]:
        stop_dist = abs(entry_price - stop_loss_price)
        if account_equity <= 0 or risk_pct <= 0 or stop_dist <= 1e-9:
            raise ValueError("Equity, risk_pct, and stop-loss distance must all be strictly positive.")
        risk_usd = account_equity * (risk_pct / 100.0)
        qty = risk_usd / stop_dist
        notional = qty * entry_price
        rr = (abs(take_profit_price - entry_price) / stop_dist) if take_profit_price is not None else None
        return {
            "account_equity": round(account_equity, 2),
            "risk_pct": round(risk_pct, 3),
            "risk_amount_usd": round(risk_usd, 2),
            "stop_distance": round(stop_dist, 6),
            "stop_distance_pct": round((stop_dist / max(entry_price, 1e-9)) * 100.0, 4),
            "recommended_quantity": round(qty, 4),
            "notional_exposure_usd": round(notional, 2),
            "risk_reward_ratio": round(rr, 2) if rr is not None else None,
        }
