import { useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { api, type BankPending } from '../api'
import BankReviewModal from './BankReviewModal'

export default function BankSyncButton() {
  const queryClient = useQueryClient()
  const { data: categories = [] } = useQuery({ queryKey: ['categories'], queryFn: () => api.categories.list() })
  const [busy, setBusy] = useState(false)
  const [pending, setPending] = useState<BankPending[] | null>(null)

  async function run() {
    setBusy(true)
    try {
      const res = await api.banks.sync()
      if (res.errors.length) alert(res.errors.join('\n'))
      const rows = await api.banks.pending()
      if (rows.length) setPending(rows)
      else if (!res.errors.length) alert('Bancos al día: no hay movimientos nuevos.')
    } catch (err) {
      alert(err instanceof Error ? err.message : String(err))
    } finally {
      setBusy(false)
    }
  }

  return (
    <>
      <button type="button" onClick={run} disabled={busy} className="btn whitespace-nowrap disabled:opacity-50">
        {busy ? 'Sincronizando…' : 'Sincronizar bancos'}
      </button>
      {pending && (
        <BankReviewModal
          pending={pending}
          categories={categories}
          onClose={() => setPending(null)}
          onSaved={() => {
            setPending(null)
            queryClient.invalidateQueries()
          }}
        />
      )}
    </>
  )
}
