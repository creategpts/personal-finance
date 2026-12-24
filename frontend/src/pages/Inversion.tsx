import { useQuery } from '@tanstack/react-query'
import { api, type Investment } from '../api'
import InversionDashboard from '../components/InversionDashboard'
import InversionDetalle from '../components/InversionDetalle'
import NuevaAportacionButton from '../components/NuevaAportacionButton'
import { useHideAmounts } from '../hideAmounts'
import PageHeader from '../components/PageHeader'
import { PricesUpdatedAt } from '../marketSync'

const FOOTER_LINK = 'font-medium text-muted transition hover:text-fg'

const isManualWithUnits = (i: Investment) =>
  !i.synced && i.type !== 'seguros' && !i.transactions.some((t) => t.note === 'Kraken')

export default function Inversion() {
  const hideAmounts = useHideAmounts()
  const { data: investments = [] } = useQuery({ queryKey: ['investments'], queryFn: () => api.investments.list() })
  const { data: summary = null } = useQuery({ queryKey: ['investments-summary'], queryFn: () => api.investments.summary() })

  return (
    <div className="mx-auto flex w-full max-w-[1400px] flex-col gap-3.5 xl:flex-1">
      <PageHeader crumbs={[{ label: 'Inversión' }]}>
        <div className="ml-auto flex flex-wrap items-center gap-2">
          <PricesUpdatedAt className="mr-1" />
        </div>
      </PageHeader>

      <InversionDashboard summary={summary} hideAmounts={hideAmounts}>
        <InversionDetalle investments={investments} hideAmounts={hideAmounts} />
        <div className="-mt-1.5 flex gap-4 px-1 text-xs">
          <NuevaAportacionButton investments={investments.filter(isManualWithUnits)} className={FOOTER_LINK} />
        </div>
      </InversionDashboard>

    </div>
  )
}
