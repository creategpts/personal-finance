import { useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { X } from 'lucide-react'
import { api, type BankDecision, type BankPending, type Category } from '../../api'
import CategoryPicker from '../CategoryPicker'
import { destinationItems, originItems } from '../pickerItems'
import type { SyncReport } from '../SyncButton'
import { COLOR_GOOD, fmtEur, shortDate } from './format'
import { Amount, PanelHeader } from './ui'

const AUTO_LABEL = { transfer: 'Traspaso', linked: 'Ya apuntado', rule: 'Conocido' } as const

function counterpartOf(p: BankPending) {
  return p.destination === p.account ? p.origin : p.destination
}

function decision(p: BankPending, concept: string, counterpart: string, action: BankDecision['action']): BankDecision {
  const incoming = p.destination === p.account
  return {
    id: p.id,
    action,
    concept,
    origin: incoming ? counterpart : p.account,
    destination: incoming ? p.account : counterpart,
    movement_id: action === 'link' ? p.match_id : null,
  }
}

type Edit = { concept: string; counterpart: string }

function PendingCard({ pending, edit, onEdit, categories, hide, onDecide }: {
  pending: BankPending
  edit: Edit
  onEdit: (e: Edit) => void
  categories: Category[]
  hide: boolean
  onDecide: (d: BankDecision) => void
}) {
  const incoming = pending.destination === pending.account
  const { concept, counterpart } = edit
  return (
    <li className="flex flex-wrap items-center gap-x-3 gap-y-2 px-4 py-3">
      <div className="min-w-0 flex-1 basis-60">
        <input
          className="w-full rounded-md border border-transparent bg-transparent px-1.5 py-0.5 text-sm font-medium text-fg outline-none hover:border-line focus:border-faint"
          value={concept}
          onChange={(e) => onEdit({ ...edit, concept: e.target.value })}
          aria-label="Concepto"
        />
        <p className="truncate px-1.5 text-xs text-faint" title={pending.text}>
          {shortDate(pending.date)} · {pending.account} · {pending.text}
        </p>
      </div>
      <Amount hide={hide} className="w-24 text-right text-sm font-medium">
        <span style={incoming ? { color: COLOR_GOOD } : undefined}>{incoming ? '+' : '−'}{fmtEur(pending.amount)}</span>
      </Amount>
      <div className="flex w-56 items-center gap-1.5 text-xs text-muted">
        <span>{incoming ? 'De' : 'A'}</span>
        <div className="flex-1">
          <CategoryPicker items={incoming ? originItems(categories) : destinationItems(categories)} value={counterpart} onChange={(v) => onEdit({ ...edit, counterpart: v })} />
        </div>
      </div>
      <div className="flex items-center gap-1.5">
        {pending.match_id && (
          <button type="button" className="btn px-2.5 py-1 text-xs" title={pending.match_label ?? ''} onClick={() => onDecide(decision(pending, concept, counterpart, 'link'))}>
            Ya apuntado
          </button>
        )}
        <button type="button" className="btn-primary px-2.5 py-1 text-xs disabled:opacity-50" disabled={!counterpart} onClick={() => onDecide(decision(pending, concept, counterpart, 'create'))}>
          Aceptar
        </button>
        <button type="button" className="p-1 text-faint hover:text-red-600" title="Descartar" aria-label="Descartar" onClick={() => onDecide(decision(pending, concept, counterpart, 'ignore'))}>
          <X size={16} />
        </button>
      </div>
    </li>
  )
}

function AutoList({ report, hide }: { report: SyncReport; hide: boolean }) {
  const [open, setOpen] = useState(false)
  if (!report.auto.length) return null
  return (
    <div className="border-b border-line px-4 py-2 text-sm">
      <button type="button" className="text-muted hover:text-fg" onClick={() => setOpen((o) => !o)}>
        {report.auto.length} importado(s) automáticamente {open ? '▴' : '▾'}
      </button>
      {open && (
        <ul className="mt-2 space-y-1 text-xs">
          {report.auto.map((a, i) => (
            <li key={i} className="flex gap-2">
              <span className="w-20 shrink-0 text-faint">{AUTO_LABEL[a.kind]}</span>
              <Amount hide={hide} className="w-20 shrink-0 text-right">{fmtEur(a.amount)}</Amount>
              <span className="truncate text-muted">{a.movement}</span>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}

export default function SyncInbox({ report, onDismiss, categories, hide }: {
  report: SyncReport | null
  onDismiss: () => void
  categories: Category[]
  hide: boolean
}) {
  const queryClient = useQueryClient()
  const { data: pending = [] } = useQuery({ queryKey: ['bank-pending'], queryFn: () => api.banks.pending() })
  const [busy, setBusy] = useState(false)
  const [edits, setEdits] = useState<Record<number, Edit>>({})
  const editOf = (p: BankPending) => edits[p.id] ?? { concept: p.concept, counterpart: counterpartOf(p) }

  async function decide(decisions: BankDecision[]) {
    setBusy(true)
    try {
      await api.banks.decide(decisions)
      await queryClient.invalidateQueries()
    } catch (err) {
      alert(err instanceof Error ? err.message : String(err))
    } finally {
      setBusy(false)
    }
  }

  function acceptAll() {
    const ready = pending.filter((p) => editOf(p).counterpart)
    decide(ready.map((p) => decision(p, editOf(p).concept, editOf(p).counterpart, p.match_id ? 'link' : 'create')))
  }

  if (!report && !pending.length) return null

  return (
    <section className={`card ${busy ? 'pointer-events-none opacity-60' : ''}`}>
      <PanelHeader title={pending.length ? `Por revisar (${pending.length})` : 'Sincronización'}>
        {pending.length > 1 && (
          <button type="button" className="text-xs font-medium text-muted hover:text-fg" onClick={acceptAll}>
            Aceptar todo
          </button>
        )}
        {report && (
          <button type="button" className="text-faint hover:text-fg" aria-label="Cerrar resumen" onClick={onDismiss}>
            <X size={14} />
          </button>
        )}
      </PanelHeader>
      {report && (
        <ul className="border-b border-line px-4 py-2 text-xs text-muted">
          {report.lines.map((line) => <li key={line}>{line}</li>)}
        </ul>
      )}
      {report && <AutoList report={report} hide={hide} />}
      {pending.length > 0 && (
        <ul className="divide-y divide-line">
          {pending.map((p) => (
            <PendingCard key={p.id} pending={p} edit={editOf(p)} onEdit={(e) => setEdits((all) => ({ ...all, [p.id]: e }))} categories={categories} hide={hide} onDecide={(d) => decide([d])} />
          ))}
        </ul>
      )}
    </section>
  )
}
