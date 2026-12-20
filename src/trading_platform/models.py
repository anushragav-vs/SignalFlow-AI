"""
SignalFlow AI - Quantitative Trading Platform Data Contracts
Strongly typed Pydantic v2 schemas for Candlestick Charts & Drawings, Market Scanner,
Declarative Strategy Builder, Paper Trading & Risk Controls, Multi-Strategy Signals,
and Trading Journal.
"""

from datetime import datetime, timezone
from typing import Any, Dict, List, Literal, Optional
from pydantic import BaseModel, Field


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


# Supported candle intervals verified against ForexCandleStore / TIMEFRAME_MINUTES
SUPPORTED_CHART_TIMEFRAMES: List[str] = ["5m", "15m", "1h", "4h", "1D", "1W"]

# -----------------------------------------------------------------------------
# Charts & Drawings
# -----------------------------------------------------------------------------
DrawingType = Literal["horizontal_line", "trendline", "vertical_line", "rectangle", "support_resistance", "price_marker"]


class ChartDrawingPoint(BaseModel):
    time: str
    price: float


class ChartDrawingCreate(BaseModel):
    symbol: str
    timeframe: str
    drawing_type: DrawingType
    label: str = ""
    color: str = "#14b8a6"
    points: List[ChartDrawingPoint] = Field(default_factory=list)
    meta: Dict[str, Any] = Field(default_factory=dict)


class ChartDrawing(ChartDrawingCreate):
    drawing_id: str
    version: int = 1
    created_at: str = Field(default_factory=utc_now_iso)
    updated_at: str = Field(default_factory=utc_now_iso)


# -----------------------------------------------------------------------------
# Market Scanner
# -----------------------------------------------------------------------------
ScannerConditionType = Literal[
    "ema_cross_bullish",
    "ema_cross_bearish",
    "sma_cross_bullish",
    "sma_cross_bearish",
    "rsi_oversold",
    "rsi_overbought",
    "macd_cross_bullish",
    "macd_cross_bearish",
    "atr_expansion",
    "breakout_high",
    "breakout_low",
    "sr_proximity",
    "momentum_bullish",
    "momentum_bearish",
    "volume_spike",
]


class ScannerConfigRequest(BaseModel):
    name: str = "Default Universe Scan"
    timeframe: str = "1h"
    symbols: List[str] = Field(default_factory=list)  # empty => full 24-instrument active universe
    conditions: List[ScannerConditionType] = Field(
        default_factory=lambda: [
            "ema_cross_bullish",
            "ema_cross_bearish",
            "rsi_oversold",
            "rsi_overbought",
            "macd_cross_bullish",
            "macd_cross_bearish",
            "atr_expansion",
            "breakout_high",
            "breakout_low",
        ]
    )
    rsi_oversold_level: float = Field(default=30.0, ge=5.0, le=50.0)
    rsi_overbought_level: float = Field(default=70.0, ge=50.0, le=95.0)
    atr_expansion_mult: float = Field(default=1.4, ge=1.05, le=5.0)
    volume_spike_mult: float = Field(default=1.5, ge=1.05, le=10.0)
    sr_proximity_pct: float = Field(default=0.35, ge=0.05, le=5.0)


class SavedScannerConfig(ScannerConfigRequest):
    scanner_id: str
    created_at: str = Field(default_factory=utc_now_iso)


class ScannerMatchRow(BaseModel):
    symbol: str
    display_name: str
    asset_class: str
    timeframe: str
    current_price: Optional[float] = None
    signal_direction: Literal["BULLISH", "BEARISH", "NEUTRAL"]
    trigger_condition: str
    condition_label: str
    indicator_values: Dict[str, Any] = Field(default_factory=dict)
    regime: Optional[str] = None
    signal_timestamp: Optional[str] = None
    data_freshness: str = "cached"
    score: float = 0.0
    note: str = "Detected technical condition (not a guaranteed trade opportunity)."


# -----------------------------------------------------------------------------
# Declarative Algorithmic Strategy Builder (Zero arbitrary code execution)
# -----------------------------------------------------------------------------
IndicatorField = Literal[
    "close",
    "open",
    "high",
    "low",
    "ema_fast",
    "ema_slow",
    "sma_fast",
    "sma_slow",
    "rsi_14",
    "macd",
    "macd_signal",
    "macd_hist",
    "bb_upper",
    "bb_lower",
    "bb_middle",
    "atr_14",
    "atr_pct",
    "prior_high",
    "prior_low",
    "vwap",
]

ComparatorOp = Literal["gt", "lt", "gte", "lte", "cross_above", "cross_below"]


class RuleCondition(BaseModel):
    left: IndicatorField
    op: ComparatorOp
    right_field: Optional[IndicatorField] = None
    right_value: Optional[float] = None


class RuleGroup(BaseModel):
    logic: Literal["AND", "OR"] = "AND"
    conditions: List[RuleCondition] = Field(default_factory=list)


class StrategyRiskParams(BaseModel):
    stop_loss_atr_mult: Optional[float] = Field(default=2.0, ge=0.25, le=10.0)
    take_profit_atr_mult: Optional[float] = Field(default=3.0, ge=0.25, le=20.0)
    trailing_stop_atr_mult: Optional[float] = Field(default=None, ge=0.25, le=10.0)
    position_sizing: Literal["fixed_fractional", "volatility_scaled"] = "fixed_fractional"
    position_size_pct: float = Field(default=0.10, ge=0.01, le=1.0)
    max_concurrent_positions: int = Field(default=3, ge=1, le=20)
    allowed_sessions: List[str] = Field(default_factory=list)  # empty => all sessions


class StrategyIndicatorConfig(BaseModel):
    fast_period: int = Field(default=9, ge=2, le=100)
    slow_period: int = Field(default=21, ge=3, le=250)
    rsi_period: int = Field(default=14, ge=5, le=50)
    atr_period: int = Field(default=14, ge=5, le=50)
    breakout_lookback: int = Field(default=20, ge=5, le=100)


class StrategyDefinitionCreate(BaseModel):
    name: str = Field(..., min_length=2, max_length=120)
    description: str = ""
    symbols: List[str] = Field(default_factory=lambda: ["EURUSD"])
    timeframe: str = "1h"
    indicators: StrategyIndicatorConfig = Field(default_factory=StrategyIndicatorConfig)
    entry_long: RuleGroup = Field(default_factory=RuleGroup)
    entry_short: Optional[RuleGroup] = None
    exit_long: RuleGroup = Field(default_factory=RuleGroup)
    exit_short: Optional[RuleGroup] = None
    risk: StrategyRiskParams = Field(default_factory=StrategyRiskParams)
    is_active: bool = True


class StrategyDefinition(StrategyDefinitionCreate):
    strategy_id: str
    version: int = 1
    created_at: str = Field(default_factory=utc_now_iso)
    updated_at: str = Field(default_factory=utc_now_iso)


# -----------------------------------------------------------------------------
# Paper Trading & Risk Management (Simulated Only — No Live Broker Execution)
# -----------------------------------------------------------------------------
class PaperRiskLimits(BaseModel):
    max_risk_per_trade_pct: float = Field(default=2.0, ge=0.1, le=25.0)
    max_open_positions: int = Field(default=5, ge=1, le=24)
    daily_loss_limit_pct: float = Field(default=5.0, ge=0.5, le=50.0)
    max_drawdown_pct: float = Field(default=15.0, ge=1.0, le=80.0)
    max_exposure_pct: float = Field(default=100.0, ge=5.0, le=200.0)


class PaperAccountCreate(BaseModel):
    name: str = Field(..., min_length=2, max_length=100)
    initial_capital: float = Field(default=100000.0, gt=0.0, le=100_000_000.0)
    risk_limits: PaperRiskLimits = Field(default_factory=PaperRiskLimits)
    active_strategy_ids: List[str] = Field(default_factory=list)


class PaperAccount(BaseModel):
    account_id: str
    name: str
    mode: Literal["PAPER_SIMULATION"] = "PAPER_SIMULATION"
    initial_capital: float
    balance: float
    equity: float
    unrealized_pnl: float
    realized_pnl: float
    total_costs: float
    peak_equity: float
    drawdown_pct: float
    daily_pnl: float
    gross_exposure: float
    available_balance: float
    open_positions_count: int = 0
    risk_limits: PaperRiskLimits
    active_strategy_ids: List[str] = Field(default_factory=list)
    status: Literal["active", "risk_halted"] = "active"
    created_at: str = Field(default_factory=utc_now_iso)
    updated_at: str = Field(default_factory=utc_now_iso)


OrderType = Literal["market", "limit", "stop"]
OrderSide = Literal["BUY", "SELL"]


class PaperOrderRequest(BaseModel):
    account_id: str
    symbol: str
    side: OrderSide
    order_type: OrderType = "market"
    quantity: float = Field(..., gt=0.0)
    limit_price: Optional[float] = Field(default=None, gt=0.0)
    stop_price: Optional[float] = Field(default=None, gt=0.0)
    stop_loss: Optional[float] = Field(default=None, gt=0.0)
    take_profit: Optional[float] = Field(default=None, gt=0.0)
    timeframe: str = "1h"
    strategy_id: Optional[str] = None
    notes: str = ""


class PaperOrder(BaseModel):
    order_id: str
    account_id: str
    symbol: str
    side: OrderSide
    order_type: OrderType
    quantity: float
    limit_price: Optional[float] = None
    stop_price: Optional[float] = None
    stop_loss: Optional[float] = None
    take_profit: Optional[float] = None
    strategy_id: Optional[str] = None
    status: Literal["pending", "filled", "rejected", "cancelled"]
    rejection_reason: Optional[str] = None
    signal_timestamp: str
    filled_at: Optional[str] = None
    fill_price: Optional[float] = None
    execution_cost: float = 0.0
    notes: str = ""


class PaperPosition(BaseModel):
    position_id: str
    account_id: str
    symbol: str
    direction: Literal["LONG", "SHORT"]
    quantity: float
    entry_price: float
    current_price: float
    stop_loss: Optional[float] = None
    take_profit: Optional[float] = None
    unrealized_pnl: float
    realized_pnl: float = 0.0
    execution_costs: float = 0.0
    risk_exposure: float
    strategy_id: Optional[str] = None
    status: Literal["open", "closed"] = "open"
    opened_at: str
    closed_at: Optional[str] = None
    close_price: Optional[float] = None
    close_reason: Optional[str] = None


class PaperExecution(BaseModel):
    execution_id: str
    account_id: str
    order_id: str
    position_id: Optional[str] = None
    symbol: str
    side: OrderSide
    quantity: float
    raw_price: float
    fill_price: float
    spread_cost: float
    slippage_cost: float
    commission_cost: float
    total_cost: float
    realized_pnl: float = 0.0
    strategy_id: Optional[str] = None
    execution_note: str = "Simulated paper fill (next eligible bar price + spread/slippage/commission)."
    executed_at: str = Field(default_factory=utc_now_iso)


# -----------------------------------------------------------------------------
# Multi-Strategy Signal Engine
# -----------------------------------------------------------------------------
class StrategySignal(BaseModel):
    signal_id: str
    symbol: str
    direction: Literal["LONG", "SHORT", "NEUTRAL"]
    source_type: Literal["user_strategy", "builtin_quant", "prediction_model"]
    strategy_id: str
    strategy_name: str
    timeframe: str
    signal_timestamp: str
    entry_reference_price: Optional[float] = None
    stop_loss: Optional[float] = None
    take_profit: Optional[float] = None
    indicator_evidence: Dict[str, Any] = Field(default_factory=dict)
    regime: Optional[str] = None
    status: Literal["active", "triggered", "expired", "dismissed"] = "active"
    outcome: Optional[str] = None
    note: str = ""


class SignalAggregationRow(BaseModel):
    symbol: str
    timeframe: str
    total_signals: int
    long_count: int
    short_count: int
    neutral_count: int
    agreement_state: Literal["aligned_long", "aligned_short", "disagreement", "neutral"]
    consensus_score: float  # Transparent rule-based balance [-100, +100], NOT a win probability
    signals: List[StrategySignal] = Field(default_factory=list)
    disclosure: str = "Rule-based agreement count only; correlated strategies are not independent confirmation."


# -----------------------------------------------------------------------------
# Trading Journal
# -----------------------------------------------------------------------------
class JournalEntryUpdate(BaseModel):
    thesis: Optional[str] = None
    entry_reason: Optional[str] = None
    exit_reason: Optional[str] = None
    observations: Optional[str] = None
    mistakes: Optional[str] = None
    screenshot_url: Optional[str] = None
    tags: Optional[List[str]] = None


class TradingJournalEntry(BaseModel):
    entry_id: str
    account_id: Optional[str] = None
    position_id: Optional[str] = None
    execution_id: Optional[str] = None
    symbol: str
    direction: Literal["LONG", "SHORT"]
    strategy_id: Optional[str] = None
    entry_price: Optional[float] = None
    exit_price: Optional[float] = None
    realized_pnl: Optional[float] = None
    execution_costs: float = 0.0
    opened_at: Optional[str] = None
    closed_at: Optional[str] = None
    thesis: str = ""
    entry_reason: str = ""
    exit_reason: str = ""
    observations: str = ""
    mistakes: str = ""
    screenshot_url: str = ""
    tags: List[str] = Field(default_factory=list)
    auto_created: bool = False
    created_at: str = Field(default_factory=utc_now_iso)
    updated_at: str = Field(default_factory=utc_now_iso)
