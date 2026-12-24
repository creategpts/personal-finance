from datetime import date as date_type, datetime

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from .models import (
    MovementStatus,
    RecurrenceFrequency,
)


# ---- Category ----
class CategoryBase(BaseModel):
    name: str
    type: str  # 'income', 'expense', or one of models.ACCOUNT_TYPES
    visible: bool = True
    initial_balance: float = 0
    include_in_total: bool = True
    es_ingreso: bool = True
    es_gasto: bool = True
    es_pasivo: bool = False
    parent_id: int | None = None  # expense categories only: the top-level category this nests under
    icon: str = "Tag"  # lucide-react icon name, display only; a subcategory's icon is never shown, the parent's is used instead
    color: str = "#6b7280"


class CategoryCreate(CategoryBase):
    pass


class CategoryOut(CategoryBase):
    model_config = ConfigDict(from_attributes=True)
    id: int


# ---- Movement ----
class MovementBase(BaseModel):
    concept: str
    amount: float
    status: MovementStatus = MovementStatus.plan
    date: date_type
    origin: str
    destination: str
    group_name: str | None = None


class MovementCreate(MovementBase):
    pass


class MovementOut(MovementBase):
    model_config = ConfigDict(from_attributes=True)
    id: int
    year: int
    month: int
    week: int


# ---- Account values (live per-category balance) ----
class AccountValueItem(BaseModel):
    category: str
    amount: float


class AccountSnapshot(BaseModel):
    date: date_type
    items: list[AccountValueItem]
    total_assets: float


# ---- Recurring expenses ----
class RecurringExpenseBase(BaseModel):
    concept: str
    amount: float
    origin: str
    destination: str
    frequency: RecurrenceFrequency
    next_due_date: date_type
    active: bool = True
    auto_generate: bool = True


class RecurringExpenseCreate(RecurringExpenseBase):
    pass


class RecurringExpenseOut(RecurringExpenseBase):
    model_config = ConfigDict(from_attributes=True)
    id: int


# ---- Budget ----
class BudgetItem(BaseModel):
    category: str
    amount: float


class BudgetSet(BaseModel):
    items: list[BudgetItem]


# ---- Dashboard ----
class DashboardSummary(BaseModel):
    total_income: float
    total_income_passive: float = 0
    total_expenses: float
    total_savings: float
    total_investments: float
    total_budget: float | None = None


class BudgetVsActualItem(BaseModel):
    category: str
    planned: float
    actual: float


class CategoryBreakdownItem(BaseModel):
    category: str
    amount: float
    color: str
    icon: str
    es_pasivo: bool = False  # income only: flags a passive-income category


class TopDestinationItem(BaseModel):
    destination: str
    amount: float
    color: str  # a subcategory inherits its parent's color, matching the rest of the app


class NetWorthPoint(BaseModel):
    date: str  # "YYYY-MM-DD" — the point's evaluation date (granularity-dependent spacing)
    total: float
    by_type: dict[str, float]  # account_type key -> balance as of `date`
    investment_invertido: float  # capital invertido en inversiones, a fecha `date`
    investment_valor_actual: float  # valor de mercado de las inversiones, a fecha `date`


class MonthlyKpiPoint(BaseModel):
    month: str  # "YYYY-MM"
    income: float
    expense: float
    saving: float
    investment: float
    budget: float


# ---- Goals ----
class GoalTargetIn(BaseModel):
    eff_year: int | None = None  # defaults to the goal's start month on create
    eff_month: int | None = None
    amount: float | None = None  # fixed
    percent: float | None = None  # percent_income (0-100)
    target_amount: float | None = None  # target_date
    target_year: int | None = None
    target_month: int | None = None


class GoalTargetOut(GoalTargetIn):
    model_config = ConfigDict(from_attributes=True)
    id: int
    eff_year: int
    eff_month: int


class GoalCreate(BaseModel):
    name: str
    account: str
    type: str  # one of goals_logic.GOAL_TYPES
    active: bool = True
    start_year: int
    start_month: int
    target: GoalTargetIn


class GoalUpdate(BaseModel):
    name: str
    active: bool


class GoalOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str
    account: str
    type: str
    active: bool
    start_year: int
    start_month: int
    targets: list[GoalTargetOut]


class GoalProgressRow(BaseModel):
    year: int
    month: int
    target_month: float
    actual_month: float
    cum_target: float
    cum_actual: float
    on_track: bool
    status: str  # 'met' | 'failed' | 'open'


class GoalProgress(BaseModel):
    goal_id: int
    rows: list[GoalProgressRow]
    completed: bool
    meta: float | None = None  # target_date: effective meta (total balance target)
    deadline: str | None = None  # target_date: "YYYY-MM"


# ---- Investments ----
class InvestmentTransactionBase(BaseModel):
    date: date_type
    units: float  # positive = aportación/compra, negative = venta; unused (0) for lump-sum holdings
    amount: float  # positive = dinero entrante, negative = dinero saliente
    kind: str = "flow"  # "flow" (aportación/venta), "adjustment" (ajuste de valor, lump-sum only), "fee" (comisión, from syncs)
    note: str | None = None


class InvestmentTransactionCreate(InvestmentTransactionBase):
    pass


class InvestmentTransactionOut(InvestmentTransactionBase):
    model_config = ConfigDict(from_attributes=True)
    id: int
    investment_id: int


class InvestmentBase(BaseModel):
    name: str
    type: str  # one of models.INVESTMENT_TYPES
    isin: str | None = None
    account: str | None = None  # Category.name of the Cuenta (type='inversion') this holding sits in
    ft_symbol: str | None = None  # FT tearsheet "s=" param, e.g. "LU1234567890:EUR"
    info_url: str | None = None
    active: bool = True

    @field_validator("info_url")
    @classmethod
    def _http_url(cls, v: str | None) -> str | None:
        v = (v or "").strip()
        if not v:
            return None
        if not v.lower().startswith(("http://", "https://")):
            raise ValueError("La URL debe empezar por http:// o https://")
        return v


class InvestmentCreate(InvestmentBase):
    pass


class InvestmentUpdate(InvestmentBase):
    current_price: float | None = None  # manual price edit; omit to keep current


class InvestmentStats(BaseModel):
    units_held: float
    avg_cost: float
    total_invertido: float
    comisiones: float = 0.0
    valor_actual: float
    plusvalia: float
    rentabilidad: float


class InvestmentOut(InvestmentBase):
    id: int
    target_weight: float = 0
    tag: str | None = None
    tag_weight: float = 0
    current_price: float
    price_updated_at: datetime | None = None
    synced: bool = False  # fondo de MyInvestor: aportaciones y precio solo los escribe su sync
    transactions: list[InvestmentTransactionOut]
    stats: InvestmentStats


class PortfolioSummary(BaseModel):
    total_invertido: float
    valor_actual: float
    plusvalia: float
    rentabilidad: float


class PortfolioCompositionItem(BaseModel):
    investment_id: int
    name: str
    type: str
    valor_actual: float
    weight_real: float
    weight_target: float


class MarketSyncResult(BaseModel):
    investment_id: int
    ok: bool
    skipped: bool = False
    error: str | None = None


class MarketPricePoint(BaseModel):
    date: date_type
    price: float


class MarketFund(BaseModel):
    investment_id: int
    name: str
    current_price: float
    price_updated_at: datetime | None
    units_held: float
    avg_cost: float | None  # None when nothing is held, so the chart skips that line
    high_52w: float | None
    all_time_high: float | None
    series: list[MarketPricePoint]


class Liquidity(BaseModel):
    account: str | None
    balance: float | None
    emergency_fund: float
    available: float | None  # balance - emergency_fund, never below 0


class MarketOverview(BaseModel):
    liquidity: Liquidity
    funds: list[MarketFund]


class FxRate(BaseModel):
    currency: str
    rate: float  # unidades de `currency` por 1 EUR


class PortfolioHistoryPoint(BaseModel):
    date: str
    total_invertido: float
    valor_actual: float


class MyInvestorSyncRequest(BaseModel):
    process_id: str | None = None  # second step, when MyInvestor asked for an SMS code
    code: str | None = None


class MyInvestorSyncSummary(BaseModel):
    funds: int
    created: list[str]
    rebuilt: int
    prices: int
    mismatches: list[str]
    cash_movements: int = 0


class MyInvestorSyncResult(BaseModel):
    status: str  # ok | code | invalid_credentials | invalid_code | captcha | error
    process_id: str | None = None
    message: str = ""
    summary: MyInvestorSyncSummary | None = None


class SyncResult(BaseModel):
    """Result of a sync with no login step (Kraken)."""

    status: str  # ok | error
    message: str = ""
    summary: MyInvestorSyncSummary | None = None


# ---- Banks (Enable Banking) ----
class BankLinkStart(BaseModel):
    account: str
    aspsp: str


class BankLinkComplete(BaseModel):
    code: str
    state: str


class BankLinkOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    account: str
    aspsp: str
    iban: str | None
    valid_until: datetime | None
    last_synced: date_type | None


class BankAutoItem(BaseModel):
    kind: str  # transfer | linked | rule
    account: str
    date: date_type
    amount: float
    text: str
    movement: str


class BankSyncResult(BaseModel):
    fetched: int
    pending: int
    errors: list[str]
    auto: list[BankAutoItem]


class BankPendingOut(BaseModel):
    id: int
    account: str
    date: date_type
    amount: float
    text: str
    concept: str
    origin: str
    destination: str
    match_id: int | None
    match_label: str | None


class BankDecision(BaseModel):
    id: int
    action: str  # create | link | ignore
    concept: str = ""
    origin: str = ""
    destination: str = ""
    movement_id: int | None = None


class TagIn(BaseModel):
    name: str
    target_weight: float = Field(ge=0, le=100)


class AllocationItem(BaseModel):
    investment_id: int
    tag: str | None = None
    tag_weight: float = Field(default=0, ge=0, le=100)


class Allocation(BaseModel):
    tags: list[TagIn]
    items: list[AllocationItem]

