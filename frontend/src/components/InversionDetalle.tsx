import { useEffect, useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { api, type Allocation, type Investment } from '../api'
import HoldingsTable, { num, type Editor, type ItemRow, type TagRow } from './HoldingsTable'
import { REFS, store, stored, type RefKey } from './InversionOportunidades'

const isEmpty = (inv: Investment) => inv.stats.total_invertido === 0 && inv.stats.valor_actual === 0

interface Draft {
  tags: TagRow[]
  items: Record<number, ItemRow>
}

function toDraft(allocation: Allocation): Draft {
  return {
    tags: allocation.tags.map((t, i) => ({ key: i, name: t.name, weight: String(t.target_weight) })),
    items: Object.fromEntries(
      allocation.items.map((it) => {
        const index = allocation.tags.findIndex((t) => t.name === it.tag)
        return [it.investment_id, { tagKey: index >= 0 ? index : null, weight: String(it.tag_weight) }]
      }),
    ),
  }
}

export default function InversionDetalle({ investments, hideAmounts }: { investments: Investment[]; hideAmounts: boolean }) {
  const queryClient = useQueryClient()
  const { data: market } = useQuery({ queryKey: ['investments-market'], queryFn: () => api.investments.market() })
  const { data: allocation } = useQuery({ queryKey: ['allocation'], queryFn: () => api.allocation.get() })
  const [draft, setDraft] = useState<Draft | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [reference, setReference] = useState<RefKey>(() => {
    const saved = stored<string>('dip_reference', 'all_time_high')
    return REFS.find((r) => r.key === saved)?.key ?? 'all_time_high'
  })
  useEffect(() => store('dip_reference', reference), [reference])

  const view = draft ?? (allocation ? toDraft(allocation) : { tags: [], items: {} })
  const item = (id: number): ItemRow => view.items[id] ?? { tagKey: null, weight: '0' }
  const tagOf = (id: number) => view.tags.find((t) => t.key === item(id).tagKey) ?? null
  const held = investments.filter((i) => !isEmpty(i))
  const portfolio = held.filter((i) => i.active).reduce((s, i) => s + i.stats.valor_actual, 0)
  const groups = [
    ...view.tags.map((t) => ({ tag: t as TagRow | null, holdings: held.filter((i) => tagOf(i.id)?.key === t.key) })),
    { tag: null, holdings: held.filter((i) => !tagOf(i.id)) },
  ].filter((g) => g.holdings.length > 0 || (draft && g.tag))
  const funds = new Map((market?.funds ?? []).map((f) => [f.investment_id, f]))
  const tagTotal = view.tags.reduce((s, t) => s + num(t.weight), 0)

  const update = (fn: (d: Draft) => Draft) => setDraft((d) => (d ? fn(d) : d))
  const editor: Editor | null = draft && {
    tags: draft.tags,
    setItem: (id, patch) => update((d) => ({ ...d, items: { ...d.items, [id]: { ...(d.items[id] ?? { tagKey: null, weight: '0' }), ...patch } } })),
    setTag: (key, patch) => update((d) => ({ ...d, tags: d.tags.map((t) => (t.key === key ? { ...t, ...patch } : t)) })),
    removeTag: (key) => update((d) => ({ ...d, tags: d.tags.filter((t) => t.key !== key) })),
  }
  const addTag = () => update((d) => ({ ...d, tags: [...d.tags, { key: Math.max(-1, ...d.tags.map((t) => t.key)) + 1, name: '', weight: '0' }] }))
  const cancel = () => {
    setDraft(null)
    setError(null)
  }

  async function save() {
    setBusy(true)
    setError(null)
    try {
      await api.allocation.save({
        tags: view.tags.map((t) => ({ name: t.name.trim(), target_weight: num(t.weight) })),
        items: investments.map((inv) => ({ investment_id: inv.id, tag: tagOf(inv.id)?.name.trim() || null, tag_weight: tagOf(inv.id) ? num(item(inv.id).weight) : 0 })),
      })
      await Promise.all(['allocation', 'investments', 'investments-composition'].map((key) => queryClient.invalidateQueries({ queryKey: [key] })))
      setDraft(null)
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err))
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="flex flex-col gap-3.5">
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2 px-1 text-xs text-muted">
        {draft ? (
          <>
            <button type="button" onClick={save} disabled={busy} className="btn-primary px-2.5 py-1 text-xs disabled:opacity-50">
              {busy ? 'Guardando…' : 'Guardar'}
            </button>
            <button type="button" onClick={cancel} className="btn px-2.5 py-1 text-xs">
              Cancelar
            </button>
            <button type="button" onClick={addTag} className="font-medium hover:text-fg">
              + Etiqueta
            </button>
          </>
        ) : (
          <button type="button" onClick={() => allocation && setDraft(toDraft(allocation))} disabled={!allocation} className="btn hidden px-2.5 py-1 text-xs md:inline-flex">
            Editar pesos
          </button>
        )}
        {view.tags.length > 0 && Math.abs(tagTotal - 100) >= 0.05 && <span className="text-red-600">Las etiquetas suman {tagTotal.toLocaleString('es-ES')} %, no 100 %</span>}
        {error && <span className="text-red-600">{error}</span>}
        {funds.size > 0 && (
          <div className="ml-auto flex items-center gap-2">
            Caída desde
            <div className="flex rounded-lg border border-line p-0.5">
              {REFS.map((r) => (
                <button
                  key={r.key}
                  type="button"
                  onClick={() => setReference(r.key)}
                  className={`rounded-md px-2.5 py-1 font-medium transition ${reference === r.key ? 'bg-primary text-primaryfg' : 'text-muted hover:text-fg'}`}
                >
                  {r.label}
                </button>
              ))}
            </div>
          </div>
        )}
      </div>

      {groups.length > 0 && (
        <HoldingsTable groups={groups} portfolio={portfolio} item={item} editor={editor} hideAmounts={hideAmounts} market={funds} reference={reference} />
      )}

      {investments.length === 0 && <div className="card px-4 py-10 text-center text-faint">Sin inversiones registradas</div>}
    </div>
  )
}
