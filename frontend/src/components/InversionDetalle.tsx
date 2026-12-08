import { Link } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { api, type Investment } from '../api'
import HoldingsTable from './HoldingsTable'

const isEmpty = (inv: Investment) => inv.stats.total_invertido === 0 && inv.stats.valor_actual === 0
const NO_ACCOUNT = 'Sin cuenta'

export default function InversionDetalle({ investments, hideAmounts }: { investments: Investment[]; hideAmounts: boolean }) {
  const { data: market } = useQuery({ queryKey: ['investments-market'], queryFn: () => api.investments.market() })
  const empty = investments.filter(isEmpty)
  const byAccount = new Map<string, Investment[]>()
  for (const inv of investments.filter((i) => !isEmpty(i))) {
    const key = inv.account ?? NO_ACCOUNT
    byAccount.set(key, [...(byAccount.get(key) ?? []), inv])
  }
  const groups = [...byAccount.entries()].sort(
    ([, a], [, b]) => b.reduce((sum, inv) => sum + inv.stats.valor_actual, 0) - a.reduce((sum, inv) => sum + inv.stats.valor_actual, 0),
  )

  return (
    <div className="flex flex-col gap-3.5">
      {groups.map(([account, holdings]) => {
        const allFunds = holdings.every((inv) => inv.type === 'fondo_inversion')
        const allCrypto = holdings.every((inv) => inv.type === 'criptomoneda')
        return (
          <HoldingsTable
            key={account}
            title={account}
            holdings={holdings}
            lumpSum={holdings.every((inv) => inv.type === 'seguros')}
            showWeights={holdings.some((inv) => inv.type === 'fondo_inversion')}
            showUnits={!allFunds && !allCrypto}
            brief={allFunds || allCrypto}
            showAvgCost={allCrypto || !allFunds}
            hideAmounts={hideAmounts}
            funds={holdings.some((inv) => inv.type === 'fondo_inversion') ? market?.funds : undefined}
          />
        )
      })}

      {empty.length > 0 && (
        <p className="flex flex-wrap items-center gap-x-3 gap-y-1 px-1 text-xs text-faint">
          <span>Sin posición</span>
          {empty.map((inv) => (
            <Link key={inv.id} to={`/inversion/${inv.id}`} className="text-muted transition hover:text-fg hover:underline">
              {inv.name}
            </Link>
          ))}
        </p>
      )}

      {investments.length === 0 && <div className="card px-4 py-10 text-center text-faint">Sin inversiones registradas</div>}
    </div>
  )
}
