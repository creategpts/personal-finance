
// 'income', 'expense', or one of ACCOUNT_TYPES — hence a plain string
export type CategoryType = string
// The three fixed account types — the single source of truth for account grouping.
export const ACCOUNT_TYPES = ['ahorro', 'gasto', 'inversion'] as const
export type AccountCategoryType = (typeof ACCOUNT_TYPES)[number]
export type MovementStatus = 'Plan' | 'Done'

export interface Category {
  id: number
  name: string
  type: CategoryType
  visible: boolean
  initial_balance: number
  include_in_total: boolean
  es_ingreso: boolean // income categories: counts toward income KPI
  es_gasto: boolean // expense categories: counts toward expense KPI
  es_pasivo: boolean // income categories: passive (interest/dividends) vs active (salary)
  parent_id: number | null // expense categories only: top-level category this nests under
  icon: string // display only; a subcategory's own icon is never shown, its parent's is used instead
  color: string // hex
}

// create/update payload: only name+type required; the rest default server-side
export type CategoryInput = { name: string; type: CategoryType } & Partial<Omit<Category, 'id' | 'name' | 'type'>>

export interface Movement {
  id: number
  concept: string
  amount: number
  status: MovementStatus
  date: string
  year: number
  month: number
  week: number
  origin: string
  destination: string
  group_name: string | null // display-only umbrella label; movements sharing one collapse into a group row
}

export type MovementInput = Omit<Movement, 'id' | 'year' | 'month' | 'week'>

export interface AccountValueItem {
  category: string
  amount: number
}

export interface AccountSnapshot {
  date: string
  items: AccountValueItem[]
  total_assets: number
}

export interface DashboardSummary {
  total_income: number
  total_income_passive: number
  total_expenses: number
  total_savings: number
  total_investments: number
  total_budget: number | null
}

export interface BudgetVsActualItem {
  category: string
  planned: number
  actual: number
}

export interface CategoryBreakdownItem {
  category: string
  amount: number
  color: string
  icon: string
  es_pasivo: boolean
}

export interface TopDestinationItem {
  destination: string
  amount: number
  color: string
}

export type NetWorthGranularity = 'day' | 'week' | 'month'

export interface NetWorthPoint {
  date: string
  total: number
  by_type: Record<string, number>
  investment_invertido: number
  investment_valor_actual: number
}

export interface MonthlyKpiPoint {
  month: string // "YYYY-MM"
  income: number
  expense: number
  saving: number
  investment: number
  budget: number
}

export interface BudgetItem {
  category: string
  amount: number
}

export type KpiName = 'income' | 'expense' | 'saving' | 'investment'

export type RecurrenceFrequency = 'monthly' | 'quarterly' | 'yearly'

export interface RecurringExpense {
  id: number
  concept: string
  amount: number
  origin: string
  destination: string
  frequency: RecurrenceFrequency
  next_due_date: string
  active: boolean
  auto_generate: boolean
}

export type RecurringExpenseInput = Omit<RecurringExpense, 'id'>

export type GoalType = 'fixed' | 'percent_income' | 'target_date'

export interface GoalTarget {
  id: number
  eff_year: number
  eff_month: number
  amount: number | null // fixed
  percent: number | null // percent_income (0-100)
  target_amount: number | null // target_date
  target_year: number | null
  target_month: number | null
}

export type GoalTargetInput = Partial<Omit<GoalTarget, 'id'>>

export interface Goal {
  id: number
  name: string
  account: string
  type: GoalType
  active: boolean
  start_year: number
  start_month: number
  targets: GoalTarget[]
}

export interface GoalCreateInput {
  name: string
  account: string
  type: GoalType
  active: boolean
  start_year: number
  start_month: number
  target: GoalTargetInput
}

export interface GoalProgressRow {
  year: number
  month: number
  target_month: number
  actual_month: number
  cum_target: number
  cum_actual: number
  on_track: boolean
  status: 'met' | 'failed' | 'open'
}

export interface GoalProgress {
  goal_id: number
  rows: GoalProgressRow[]
  completed: boolean
  meta: number | null // target_date: total-balance target
  deadline: string | null // target_date: "YYYY-MM"
}

export type InvestmentType = 'fondo_inversion' | 'roboadvisor' | 'criptomoneda' | 'mmpp' | 'seguros'

export type InvestmentTransactionKind = 'flow' | 'adjustment' | 'fee'

export interface InvestmentTransaction {
  id: number
  investment_id: number
  date: string
  units: number
  amount: number
  kind: InvestmentTransactionKind
  note: string | null
}

export type InvestmentTransactionInput = Omit<InvestmentTransaction, 'id' | 'investment_id'>

export interface InvestmentStats {
  units_held: number
  avg_cost: number
  total_invertido: number
  comisiones: number
  valor_actual: number
  plusvalia: number
  rentabilidad: number
}

export interface Investment {
  id: number
  name: string
  type: InvestmentType
  isin: string | null
  account: string | null
  target_weight: number
  tag: string | null
  tag_weight: number
  ft_symbol: string | null
  info_url: string | null
  active: boolean
  current_price: number
  price_updated_at: string | null
  synced: boolean
  transactions: InvestmentTransaction[]
  stats: InvestmentStats
}

export type InvestmentInput = {
  name: string
  type: InvestmentType
  isin: string | null
  account: string | null
  ft_symbol: string | null
  info_url: string | null
  active: boolean
  current_price?: number
}

export interface Tag {
  name: string
  target_weight: number
}

export interface Allocation {
  tags: Tag[]
  items: { investment_id: number; tag: string | null; tag_weight: number }[]
}

export interface PortfolioSummary {
  total_invertido: number
  valor_actual: number
  plusvalia: number
  rentabilidad: number
}

export interface PortfolioCompositionItem {
  investment_id: number
  name: string
  type: InvestmentType
  valor_actual: number
  weight_real: number
  weight_target: number
}

export interface MarketFund {
  investment_id: number
  name: string
  current_price: number
  price_updated_at: string | null
  units_held: number
  avg_cost: number | null
  high_52w: number | null
  all_time_high: number | null
  series: { date: string; price: number }[]
}

export interface MarketOverview {
  liquidity: { account: string | null; balance: number | null; emergency_fund: number; available: number | null }
  funds: MarketFund[]
}

export interface MarketSyncResult {
  investment_id: number
  ok: boolean
  skipped: boolean
  error: string | null
}

export interface PortfolioHistoryPoint {
  date: string
  total_invertido: number
  valor_actual: number
}

export type MyInvestorStatus = 'ok' | 'code' | 'invalid_credentials' | 'invalid_code' | 'captcha' | 'error'

export interface MyInvestorSyncResult {
  status: MyInvestorStatus
  process_id: string | null
  message: string
  summary: {
    funds: number
    created: string[]
    rebuilt: number
    prices: number
    mismatches: string[]
    cash_movements?: number
  } | null
}

async function request<T>(path: string, options?: RequestInit): Promise<T> {
  const res = await fetch(`/api${path}`, {
    headers: { 'Content-Type': 'application/json' },
    ...options,
  })
  if (!res.ok) {
    const body = await res.json().catch(() => null)
    throw new Error(body?.detail || `${options?.method ?? 'GET'} ${path} failed: ${res.status}`)
  }
  if (res.status === 204) return undefined as T
  return res.json()
}

export interface BankLink {
  id: number
  account: string
  aspsp: string
  iban: string | null
  valid_until: string | null
  last_synced: string | null
}

export interface BankPending {
  id: number
  account: string
  date: string
  amount: number
  text: string
  concept: string
  origin: string
  destination: string
  match_id: number | null
  match_label: string | null
}

export interface BankAutoItem {
  kind: 'transfer' | 'linked' | 'rule'
  account: string
  date: string
  amount: number
  text: string
  movement: string
}

export interface BankSyncResult {
  fetched: number
  pending: number
  errors: string[]
  auto: BankAutoItem[]
}

export type BankDecision = Pick<BankPending, 'id' | 'concept' | 'origin' | 'destination'> & {
  action: 'create' | 'link' | 'ignore'
  movement_id: number | null
}

export const api = {
  categories: {
    list: () => request<Category[]>('/categories'),
    create: (data: CategoryInput) =>
      request<Category>('/categories', { method: 'POST', body: JSON.stringify(data) }),
    update: (id: number, data: CategoryInput) =>
      request<Category>(`/categories/${id}`, { method: 'PUT', body: JSON.stringify(data) }),
    remove: (id: number) => request<void>(`/categories/${id}`, { method: 'DELETE' }),
  },
  movements: {
    list: (
      params: {
        year?: number
        month?: number
        status?: MovementStatus
        origin?: string
        destination?: string
        kpi?: KpiName
      } = {},
    ) => {
      const qs = new URLSearchParams(
        Object.entries(params).filter(([, v]) => v !== undefined) as [string, string][],
      ).toString()
      return request<Movement[]>(`/movements${qs ? `?${qs}` : ''}`)
    },
    create: (data: MovementInput) =>
      request<Movement>('/movements', { method: 'POST', body: JSON.stringify(data) }),
    update: (id: number, data: MovementInput) =>
      request<Movement>(`/movements/${id}`, { method: 'PUT', body: JSON.stringify(data) }),
    remove: (id: number) => request<void>(`/movements/${id}`, { method: 'DELETE' }),
    clear: () => request<void>('/movements', { method: 'DELETE' }),
  },
  accountValues: {
    latest: () => request<AccountSnapshot | null>('/account-values/latest'),
  },
  dashboard: {
    summary: (fromDate: string, toDate: string) =>
      request<DashboardSummary>(`/dashboard/summary?from_date=${fromDate}&to_date=${toDate}`),
    budgetVsActual: (fromDate: string, toDate: string) =>
      request<BudgetVsActualItem[]>(`/dashboard/budget-vs-actual?from_date=${fromDate}&to_date=${toDate}`),
    netWorth: (from: string, to: string, granularity: NetWorthGranularity = 'month') =>
      request<NetWorthPoint[]>(`/dashboard/net-worth?from_date=${from}&to_date=${to}&granularity=${granularity}`),
    monthlySeries: (months: number) => request<MonthlyKpiPoint[]>(`/dashboard/monthly-series?months=${months}`),
    breakdown: (fromDate: string, toDate: string, kpi: 'expense' | 'income') =>
      request<CategoryBreakdownItem[]>(`/dashboard/breakdown?from_date=${fromDate}&to_date=${toDate}&kpi=${kpi}`),
    topDestinations: (fromDate: string, toDate: string, limit = 10) =>
      request<TopDestinationItem[]>(`/dashboard/top-destinations?from_date=${fromDate}&to_date=${toDate}&limit=${limit}`),
  },
  budgets: {
    get: (year: number, month: number) =>
      request<BudgetItem[]>(`/budgets?year=${year}&month=${month}`),
    set: (year: number, month: number, items: BudgetItem[]) =>
      request<BudgetItem[]>(`/budgets?year=${year}&month=${month}`, {
        method: 'PUT',
        body: JSON.stringify({ items }),
      }),
    clear: (year: number, month: number) =>
      request<void>(`/budgets?year=${year}&month=${month}`, { method: 'DELETE' }),
  },
  recurring: {
    list: () => request<RecurringExpense[]>('/recurring'),
    create: (data: RecurringExpenseInput) =>
      request<RecurringExpense>('/recurring', { method: 'POST', body: JSON.stringify(data) }),
    update: (id: number, data: RecurringExpenseInput) =>
      request<RecurringExpense>(`/recurring/${id}`, { method: 'PUT', body: JSON.stringify(data) }),
    remove: (id: number) => request<void>(`/recurring/${id}`, { method: 'DELETE' }),
  },
  goals: {
    list: () => request<Goal[]>('/goals'),
    create: (data: GoalCreateInput) =>
      request<Goal>('/goals', { method: 'POST', body: JSON.stringify(data) }),
    update: (id: number, data: { name: string; active: boolean }) =>
      request<Goal>(`/goals/${id}`, { method: 'PUT', body: JSON.stringify(data) }),
    addTarget: (id: number, data: GoalTargetInput) =>
      request<Goal>(`/goals/${id}/targets`, { method: 'POST', body: JSON.stringify(data) }),
    remove: (id: number) => request<void>(`/goals/${id}`, { method: 'DELETE' }),
    progress: (id: number) => request<GoalProgress>(`/goals/${id}/progress`),
  },
  settings: {
    get: () => request<Record<string, string>>('/settings'),
    set: (data: Record<string, string>) =>
      request<Record<string, string>>('/settings', { method: 'PUT', body: JSON.stringify(data) }),
  },
  myinvestor: {
    sync: (data: { process_id?: string | null; code?: string | null } = {}) =>
      request<MyInvestorSyncResult>('/myinvestor/sync', { method: 'POST', body: JSON.stringify(data) }),
  },
  banks: {
    aspsps: () => request<string[]>('/banks/aspsps'),
    links: () => request<BankLink[]>('/banks/links'),
    start: (account: string, aspsp: string) =>
      request<{ url: string }>('/banks/links/start', { method: 'POST', body: JSON.stringify({ account, aspsp }) }),
    complete: (code: string, state: string) =>
      request<BankLink>('/banks/links/complete', { method: 'POST', body: JSON.stringify({ code, state }) }),
    removeLink: (id: number) => request<void>(`/banks/links/${id}`, { method: 'DELETE' }),
    sync: () => request<BankSyncResult>('/banks/sync', { method: 'POST' }),
    pending: () => request<BankPending[]>('/banks/pending'),
    decide: (decisions: BankDecision[]) =>
      request<{ applied: number }>('/banks/pending', { method: 'POST', body: JSON.stringify(decisions) }),
  },
  kraken: {
    sync: () => request<Omit<MyInvestorSyncResult, 'process_id'>>('/kraken/sync', { method: 'POST' }),
  },
  allocation: {
    get: () => request<Allocation>('/allocation'),
    save: (data: Allocation) => request<Allocation>('/allocation', { method: 'PUT', body: JSON.stringify(data) }),
  },
  investments: {
    list: () => request<Investment[]>('/investments'),
    create: (data: InvestmentInput) =>
      request<Investment>('/investments', { method: 'POST', body: JSON.stringify(data) }),
    update: (id: number, data: InvestmentInput) =>
      request<Investment>(`/investments/${id}`, { method: 'PUT', body: JSON.stringify(data) }),
    remove: (id: number) => request<void>(`/investments/${id}`, { method: 'DELETE' }),
    addTransaction: (id: number, data: InvestmentTransactionInput) =>
      request<Investment>(`/investments/${id}/transactions`, { method: 'POST', body: JSON.stringify(data) }),
    updateTransaction: (id: number, transactionId: number, data: InvestmentTransactionInput) =>
      request<Investment>(`/investments/${id}/transactions/${transactionId}`, { method: 'PUT', body: JSON.stringify(data) }),
    removeTransaction: (id: number, transactionId: number) =>
      request<Investment>(`/investments/${id}/transactions/${transactionId}`, { method: 'DELETE' }),
    fxRate: (currency: string) => request<{ currency: string; rate: number }>(`/investments/fx/${encodeURIComponent(currency)}`),
    history: (type?: InvestmentType) =>
      request<PortfolioHistoryPoint[]>(`/investments/history${type ? `?type=${type}` : ''}`),
    historyFor: (id: number) => request<PortfolioHistoryPoint[]>(`/investments/${id}/history`),
    market: () => request<MarketOverview>('/investments/market'),
    syncMarket: (id: number) => request<MarketSyncResult>(`/investments/${id}/sync-market`, { method: 'POST' }),
    summary: () => request<PortfolioSummary>('/investments/summary'),
    composition: () => request<PortfolioCompositionItem[]>('/investments/composition'),
  },
  backup: {
    list: () => request<{ dir: string; files: string[] }>('/backup'),
    create: () => request<{ file: string; counts: Record<string, number> }>('/backup', { method: 'POST' }),
    restore: (file: string) =>
      request<{ restored: Record<string, number> }>('/backup/restore', {
        method: 'POST',
        body: JSON.stringify({ file }),
      }),
    remove: (file: string) =>
      request<{ deleted: string }>(`/backup?file=${encodeURIComponent(file)}`, { method: 'DELETE' }),
  },
}
