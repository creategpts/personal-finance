import { useQuery, useQueryClient, type QueryClient } from '@tanstack/react-query'
import { api, type Investment } from './api'

const SYNC_MS = 10 * 60 * 1000

const isTracked = (i: Investment) => i.active && i.type !== 'seguros' && i.type !== 'roboadvisor' && Boolean(i.ft_symbol || i.isin)

async function syncAll(queryClient: QueryClient, ids: number[]) {
  const results = await Promise.all(ids.map((id) => api.investments.syncMarket(id).catch(() => null)))
  await Promise.all(
    ['investments', 'investments-market', 'investments-summary', 'investments-composition', 'account-values'].map((key) =>
      queryClient.invalidateQueries({ queryKey: [key] }),
    ),
  )
  return results
}

const syncKey = (ids: number[]) => ['investments-market-sync', ids.join(',')]

export function useMarketSync() {
  const queryClient = useQueryClient()
  const { data: investments = [] } = useQuery({ queryKey: ['investments'], queryFn: () => api.investments.list() })
  const ids = investments.filter(isTracked).map((i) => i.id)
  return useQuery({
    queryKey: syncKey(ids),
    enabled: ids.length > 0,
    refetchInterval: SYNC_MS,
    queryFn: () => syncAll(queryClient, ids),
  })
}

function parseUtc(iso: string) {
  return new Date(/Z|[+-]\d\d:?\d\d$/.test(iso) ? iso : `${iso}Z`)
}

export function PricesUpdatedAt({ className = '' }: { className?: string }) {
  const { data: investments = [] } = useQuery({ queryKey: ['investments'], queryFn: () => api.investments.list() })
  const stamps = investments.filter((i) => (i.synced || i.transactions.some((t) => t.note === 'Kraken')) && i.price_updated_at).map((i) => parseUtc(i.price_updated_at!).getTime())
  if (stamps.length === 0) return null
  const last = new Date(Math.max(...stamps))
  return (
    <span className={`num text-[11.5px] text-faint ${className}`}>
      Sincronizado {last.toLocaleString('es-ES', { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' })}
    </span>
  )
}
