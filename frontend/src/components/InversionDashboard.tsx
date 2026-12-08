import type { ReactNode } from 'react'
import type { PortfolioSummary } from '../api'
import { COLOR_CRITICAL, COLOR_GOOD, fmtEur, fmtNum, sgn } from './inicio/format'
import { Amount } from './inicio/ui'

export default function InversionDashboard({
  summary,
  hideAmounts,
  children,
}: {
  summary: PortfolioSummary | null
  hideAmounts: boolean
  children?: ReactNode
}) {
  const plusvalia = summary?.plusvalia ?? 0
  const color = plusvalia < 0 ? COLOR_CRITICAL : COLOR_GOOD

  return (
    <div className="flex flex-col gap-3.5 xl:flex-1">
      <section className="grid gap-3.5 sm:grid-cols-3" aria-label="Resumen de cartera">
        <div className="card px-5 py-4">
          <div className="text-xs font-medium text-muted">Valor actual</div>
          <Amount hide={hideAmounts} className="mt-1.5 block text-2xl font-semibold tracking-tight text-fg">
            {fmtEur(summary?.valor_actual ?? 0)}
          </Amount>
        </div>
        <div className="card px-5 py-4">
          <div className="text-xs font-medium text-muted">Plusvalía</div>
          <div className="mt-1.5 flex items-baseline gap-2" style={{ color }}>
            <span className="num text-2xl font-semibold tracking-tight">
              {sgn(summary?.rentabilidad ?? 0)}
              {fmtNum(Math.abs(summary?.rentabilidad ?? 0), 2)} %
            </span>
            <Amount hide={hideAmounts} className="text-sm font-medium">
              {sgn(plusvalia)}
              {fmtEur(Math.abs(plusvalia))}
            </Amount>
          </div>
        </div>
        <div className="card px-5 py-4">
          <div className="text-xs font-medium text-muted">Capital invertido</div>
          <Amount hide={hideAmounts} className="mt-1.5 block text-2xl font-semibold tracking-tight text-fg">
            {fmtEur(summary?.total_invertido ?? 0)}
          </Amount>
        </div>
      </section>

      {children}
    </div>
  )
}
