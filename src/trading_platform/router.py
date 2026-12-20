"""
SignalFlow AI - Quantitative Trading Platform FastAPI Router
Exposes REST endpoints for Advanced Candlestick Charts & Drawings, Market Scanner,
Declarative Strategy Builder, Paper Trading & Risk Controls, Multi-Strategy Signals,
and Trading Journal without touching any existing SignalFlow API contract.
"""

from typing import Any, Dict, List, Optional
from fastapi import APIRouter, HTTPException, Path, Query
from pydantic import BaseModel, Field

from src.trading_platform.models import (
    ChartDrawingCreate,
    JournalEntryUpdate,
    PaperAccountCreate,
    PaperOrderRequest,
    ScannerConfigRequest,
    StrategyDefinitionCreate,
)
from src.trading_platform.paper_trading import PaperTradingEngine
from src.trading_platform.service import TradingPlatformService


class BacktestCustomStrategyRequest(BaseModel):
    symbol: str = "EURUSD"
    timeframe: str = "1h"
    initial_capital: float = Field(default=10000.0, gt=0.0)


class GenerateSignalsRequest(BaseModel):
    timeframe: str = "1h"
    symbols: Optional[List[str]] = None


class PositionSizeCalcRequest(BaseModel):
    account_equity: float = Field(..., gt=0.0)
    risk_pct: float = Field(..., gt=0.0, le=50.0)
    entry_price: float = Field(..., gt=0.0)
    stop_loss_price: float = Field(..., gt=0.0)
    take_profit_price: Optional[float] = Field(default=None, gt=0.0)


def create_trading_platform_router(service: TradingPlatformService) -> APIRouter:
    router = APIRouter(prefix="/api/platform", tags=["Quantitative Trading Platform"])

    # ---- Charts & Drawings ----
    @router.get("/charts/{symbol:path}")
    def get_chart_series(
        symbol: str,
        timeframe: str = Query(default="1h"),
        limit: int = Query(default=400, ge=50, le=2000),
    ) -> Dict[str, Any]:
        try:
            return service.get_chart_series(symbol=symbol, timeframe=timeframe, limit=limit)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    @router.post("/drawings")
    def post_drawing(req: ChartDrawingCreate) -> Dict[str, Any]:
        try:
            return service.create_drawing(req).model_dump()
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    @router.delete("/drawings/{drawing_id}")
    def delete_drawing(drawing_id: str = Path(...)) -> Dict[str, Any]:
        deleted = service.delete_drawing(drawing_id)
        if not deleted:
            raise HTTPException(status_code=404, detail=f"Drawing '{drawing_id}' not found.")
        return {"deleted": True, "drawing_id": drawing_id}

    # ---- Quantitative Market Scanner ----
    @router.post("/scanner/scan")
    def post_scanner_scan(req: ScannerConfigRequest = ScannerConfigRequest()) -> Dict[str, Any]:
        return service.run_scan(req)

    @router.get("/scanner/configs")
    def get_scanner_configs() -> Dict[str, Any]:
        cfgs = service.list_scanners()
        return {"count": len(cfgs), "configs": [c.model_dump() for c in cfgs]}

    @router.post("/scanner/configs")
    def post_scanner_config(req: ScannerConfigRequest) -> Dict[str, Any]:
        return service.save_scanner(req).model_dump()

    @router.delete("/scanner/configs/{scanner_id}")
    def delete_scanner_config(scanner_id: str = Path(...)) -> Dict[str, Any]:
        if not service.delete_scanner(scanner_id):
            raise HTTPException(status_code=404, detail=f"Scanner config '{scanner_id}' not found.")
        return {"deleted": True, "scanner_id": scanner_id}

    # ---- Strategy Builder ----
    @router.get("/strategies")
    def get_custom_strategies() -> Dict[str, Any]:
        items = service.list_strategies()
        return {"count": len(items), "strategies": [s.model_dump() for s in items]}

    @router.post("/strategies")
    def post_custom_strategy(req: StrategyDefinitionCreate) -> Dict[str, Any]:
        return service.create_strategy(req).model_dump()

    @router.put("/strategies/{strategy_id}")
    def put_custom_strategy(strategy_id: str, req: StrategyDefinitionCreate) -> Dict[str, Any]:
        try:
            return service.update_strategy(strategy_id, req).model_dump()
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc))

    @router.delete("/strategies/{strategy_id}")
    def delete_custom_strategy(strategy_id: str) -> Dict[str, Any]:
        if not service.delete_strategy(strategy_id):
            raise HTTPException(status_code=404, detail=f"Strategy '{strategy_id}' not found.")
        return {"deleted": True, "strategy_id": strategy_id}

    @router.get("/strategies/{strategy_id}/versions")
    def get_strategy_versions(strategy_id: str) -> Dict[str, Any]:
        versions = service.list_strategy_versions(strategy_id)
        return {"strategy_id": strategy_id, "count": len(versions), "versions": versions}

    @router.post("/strategies/{strategy_id}/backtest")
    def post_backtest_custom_strategy(
        strategy_id: str,
        req: BacktestCustomStrategyRequest = BacktestCustomStrategyRequest(),
    ) -> Dict[str, Any]:
        try:
            return service.backtest_custom_strategy(
                strategy_id=strategy_id,
                symbol=req.symbol,
                timeframe=req.timeframe,
                initial_capital=req.initial_capital,
            )
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc))
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    # ---- Paper Trading & Risk ----
    @router.get("/paper/accounts")
    def get_paper_accounts() -> Dict[str, Any]:
        accs = service.paper.list_accounts()
        return {"count": len(accs), "accounts": [a.model_dump() for a in accs]}

    @router.post("/paper/accounts")
    def post_paper_account(req: PaperAccountCreate) -> Dict[str, Any]:
        return service.paper.create_account(req).model_dump()

    @router.get("/paper/accounts/{account_id}")
    def get_paper_account_detail(account_id: str) -> Dict[str, Any]:
        acc = service.paper.get_account(account_id)
        if not acc:
            raise HTTPException(status_code=404, detail=f"Paper account '{account_id}' not found.")
        positions = service.repository.list_paper_positions(account_id)
        orders = service.repository.list_paper_orders(account_id)
        execs = service.repository.list_paper_executions(account_id)
        return {
            "account": acc.model_dump(),
            "positions": [p.model_dump() for p in positions],
            "orders": [o.model_dump() for o in orders],
            "executions": [e.model_dump() for e in execs],
        }

    @router.post("/paper/orders")
    def post_paper_order(req: PaperOrderRequest) -> Dict[str, Any]:
        try:
            return service.paper.place_order(req)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc))
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    @router.post("/paper/positions/{position_id}/close")
    def post_close_paper_position(position_id: str, reason: str = Query(default="manual_close")) -> Dict[str, Any]:
        try:
            return service.paper.close_position(position_id, reason=reason)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc))

    @router.post("/risk/position-size")
    def post_position_size_calc(req: PositionSizeCalcRequest) -> Dict[str, Any]:
        try:
            return PaperTradingEngine.calculate_position_size(
                account_equity=req.account_equity,
                risk_pct=req.risk_pct,
                entry_price=req.entry_price,
                stop_loss_price=req.stop_loss_price,
                take_profit_price=req.take_profit_price,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    # ---- Multi-Strategy Signals ----
    @router.get("/signals")
    def get_strategy_signals(
        symbol: Optional[str] = None,
        timeframe: Optional[str] = None,
        limit: int = Query(default=150, ge=1, le=500),
    ) -> Dict[str, Any]:
        sigs = service.repository.list_signals(symbol=symbol, timeframe=timeframe, limit=limit)
        return {
            "count": len(sigs),
            "aggregations": [a.model_dump() for a in service.signals.aggregate(sigs)],
            "signals": [s.model_dump() for s in sigs],
        }

    @router.post("/signals/generate")
    def post_generate_signals(req: GenerateSignalsRequest = GenerateSignalsRequest()) -> Dict[str, Any]:
        return service.signals.generate_signals(timeframe=req.timeframe, symbols=req.symbols)

    # ---- Trading Journal ----
    @router.get("/journal")
    def get_trading_journal(
        symbol: Optional[str] = None,
        strategy_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        return service.list_journal(symbol=symbol, strategy_id=strategy_id)

    @router.post("/journal")
    def post_trading_journal_entry(payload: Dict[str, Any]) -> Dict[str, Any]:
        return service.create_manual_journal_entry(payload).model_dump()

    @router.put("/journal/{entry_id}")
    def put_trading_journal_entry(entry_id: str, req: JournalEntryUpdate) -> Dict[str, Any]:
        try:
            return service.update_journal_entry(entry_id, req).model_dump()
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc))

    return router
