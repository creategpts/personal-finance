import { useState } from 'react'
import { api, type BankDecision, type BankPending, type Category } from '../api'
import { categoryOptions } from '../pages/Configuracion'
import Modal from './Modal'
import Money from './Money'

const cell = 'w-full rounded-md border border-line bg-surface px-2 py-1 text-sm text-fg outline-none focus:border-faint'

function initialDecision(p: BankPending): BankDecision {
  return {
    id: p.id,
    action: p.match_id ? 'link' : 'create',
    concept: p.concept,
    origin: p.origin,
    destination: p.destination,
    movement_id: p.match_id,
  }
}

function BankSide({ name }: { name: string }) {
  return <span className="inline-block rounded-md bg-surface2 px-2 py-1 text-sm font-medium text-fg">{name}</span>
}

function Row({ pending, decision, categories, onChange }: {
  pending: BankPending
  decision: BankDecision
  categories: Category[]
  onChange: (d: BankDecision) => void
}) {
  const incoming = pending.destination === pending.account
  const creating = decision.action === 'create'
  const counterpart = (
    <select
      className={`${cell} ${creating && !(incoming ? decision.origin : decision.destination) ? 'border-red-500' : ''}`}
      disabled={!creating}
      value={incoming ? decision.origin : decision.destination}
      onChange={(e) => onChange(incoming ? { ...decision, origin: e.target.value } : { ...decision, destination: e.target.value })}
    >
      <option value="">—</option>
      {categoryOptions(categories, incoming ? 'origin' : 'destination')}
    </select>
  )
  return (
    <tr className={`border-t border-line ${decision.action === 'ignore' ? 'opacity-40' : ''}`}>
      <td className="whitespace-nowrap px-1 py-1.5 text-muted">{pending.date.slice(8, 10)}/{pending.date.slice(5, 7)}</td>
      <td className="px-1 py-1.5">
        <input className={cell} disabled={!creating} value={decision.concept} onChange={(e) => onChange({ ...decision, concept: e.target.value })} />
        <p className="mt-0.5 truncate text-xs text-faint" title={pending.text}>{pending.text}</p>
      </td>
      <td className={`whitespace-nowrap px-1 py-1.5 text-right font-medium ${incoming ? 'text-emerald-600' : ''}`}>
        {incoming ? '+' : '−'}<Money value={pending.amount} />
      </td>
      <td className="px-1 py-1.5">{incoming ? counterpart : <BankSide name={pending.account} />}</td>
      <td className="px-1 py-1.5">{incoming ? <BankSide name={pending.account} /> : counterpart}</td>
      <td className="px-1 py-1.5">
        <select className={cell} value={decision.action} onChange={(e) => onChange({ ...decision, action: e.target.value as BankDecision['action'] })}>
          <option value="create">Crear</option>
          {pending.match_id && <option value="link">Ya existe: {pending.match_label}</option>}
          <option value="ignore">Descartar</option>
        </select>
      </td>
    </tr>
  )
}

export default function BankReviewModal({ pending, categories, onClose, onSaved }: {
  pending: BankPending[]
  categories: Category[]
  onClose: () => void
  onSaved: () => void
}) {
  const [decisions, setDecisions] = useState(() => pending.map(initialDecision))
  const [saving, setSaving] = useState(false)
  const missing = decisions.filter((d) => d.action === 'create' && (!d.origin || !d.destination)).length

  async function save() {
    setSaving(true)
    try {
      await api.banks.decide(decisions)
      onSaved()
    } catch (err) {
      alert(err instanceof Error ? err.message : String(err))
    } finally {
      setSaving(false)
    }
  }

  return (
    <Modal
      title={`Movimientos del banco (${pending.length})`}
      size="xl"
      onClose={onClose}
      bodyClassName="!py-4 overflow-y-auto"
      headerAction={
        <button onClick={save} disabled={saving || missing > 0} className="btn-primary">
          Guardar
        </button>
      }
      footer={
        <p className="text-sm text-muted">
          La cuenta del banco va marcada; el otro extremo viene propuesto por lo que elegiste otras veces.
          {missing > 0 && <span className="ml-1 font-medium text-red-600">{missing} sin origen/destino.</span>}
        </p>
      }
    >
      <div className="-mx-1 overflow-x-auto px-1">
        <table className="w-full min-w-[760px] text-sm">
          <thead className="sticky top-0 bg-surface">
            <tr className="text-left text-xs font-medium uppercase tracking-wider text-muted">
              <th className="px-1 py-2">Fecha</th>
              <th className="px-1 py-2">Concepto</th>
              <th className="px-1 py-2 text-right">Importe</th>
              <th className="px-1 py-2">Origen</th>
              <th className="px-1 py-2">Destino</th>
              <th className="px-1 py-2">Acción</th>
            </tr>
          </thead>
          <tbody>
            {pending.map((p, i) => (
              <Row
                key={p.id}
                pending={p}
                decision={decisions[i]}
                categories={categories}
                onChange={(d) => setDecisions((ds) => ds.map((x, idx) => (idx === i ? d : x)))}
              />
            ))}
          </tbody>
        </table>
      </div>
    </Modal>
  )
}
