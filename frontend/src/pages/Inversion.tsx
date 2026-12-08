import { useState } from 'react'
import { Link } from 'react-router-dom'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { api, type Investment, type InvestmentInput } from '../api'
import InvestmentModal from '../components/InvestmentModal'
import InversionDashboard from '../components/InversionDashboard'
import InversionDetalle from '../components/InversionDetalle'
import NuevaAportacionButton from '../components/NuevaAportacionButton'
import SyncButton from '../components/SyncButton'
import { useHideAmounts } from '../hideAmounts'
import PageHeader from '../components/PageHeader'
import { PricesUpdatedAt } from '../marketSync'

const FOOTER_LINK = 'font-medium text-muted transition hover:text-fg'

const isManualWithUnits = (i: Investment) =>
  !i.synced && i.type !== 'seguros' && !i.transactions.some((t) => t.note === 'Kraken')

export default function Inversion() {
  const hideAmounts = useHideAmounts()
  const queryClient = useQueryClient()
  const { data: investments = [] } = useQuery({ queryKey: ['investments'], queryFn: () => api.investments.list() })
  const { data: summary = null } = useQuery({ queryKey: ['investments-summary'], queryFn: () => api.investments.summary() })
  const { data: categories = [] } = useQuery({ queryKey: ['categories'], queryFn: () => api.categories.list() })
  const investmentAccounts = categories.filter((c) => c.type === 'inversion')
  const [showModal, setShowModal] = useState(false)

  async function refresh() {
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: ['investments'] }),
      queryClient.invalidateQueries({ queryKey: ['investments-summary'] }),
      queryClient.invalidateQueries({ queryKey: ['investments-composition'] }),
    ])
  }

  async function handleSave(data: InvestmentInput) {
    await api.investments.create(data)
    setShowModal(false)
    await refresh()
  }

  return (
    <div className="mx-auto flex w-full max-w-[1400px] flex-col gap-3.5 xl:flex-1">
      <PageHeader crumbs={[{ label: 'Inversión' }]}>
        <div className="ml-auto flex flex-wrap items-center gap-2">
          <PricesUpdatedAt className="mr-1" />
          <Link to="/plan" className="btn">
            Plan de inversión
          </Link>
          <SyncButton />
        </div>
      </PageHeader>

      <InversionDashboard summary={summary} hideAmounts={hideAmounts}>
        <InversionDetalle investments={investments} hideAmounts={hideAmounts} />
        <div className="-mt-1.5 flex gap-4 px-1 text-xs">
          <button type="button" onClick={() => setShowModal(true)} className={FOOTER_LINK}>
            + Nueva inversión
          </button>
          <NuevaAportacionButton investments={investments.filter(isManualWithUnits)} className={FOOTER_LINK} />
        </div>
      </InversionDashboard>

      {showModal && (
        <InvestmentModal
          initial={null}
          accounts={investmentAccounts}
          onClose={() => setShowModal(false)}
          onSave={handleSave}
        />
      )}
    </div>
  )
}
