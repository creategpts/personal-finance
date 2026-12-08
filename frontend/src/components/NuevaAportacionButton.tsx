import { useState } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { api, type Investment, type InvestmentTransactionInput } from '../api'
import { parseDecimal, today } from '../pages/InvestmentLedger'
import Modal from './Modal'

export default function NuevaAportacionButton({ investments, className }: { investments: Investment[]; className: string }) {
  const queryClient = useQueryClient()
  const [open, setOpen] = useState(false)
  const funds = [...investments].sort((a, b) => Number(b.active) - Number(a.active) || a.name.localeCompare(b.name))
  if (funds.length === 0) return null

  return (
    <>
      <button type="button" onClick={() => setOpen(true)} className={className}>
        + Registrar aportación
      </button>
      {open && (
        <QuickContributionModal
          funds={funds}
          onClose={() => setOpen(false)}
          onSave={async (id, data) => {
            await api.investments.addTransaction(id, data)
            setOpen(false)
            await queryClient.invalidateQueries()
          }}
        />
      )}
    </>
  )
}

function QuickContributionModal({
  funds,
  onClose,
  onSave,
}: {
  funds: Investment[]
  onClose: () => void
  onSave: (investmentId: number, data: InvestmentTransactionInput) => Promise<void>
}) {
  const [kind, setKind] = useState<'buy' | 'sell'>('buy')
  const [date, setDate] = useState(today())
  const [fundId, setFundId] = useState(funds[0]?.id ?? 0)
  const [price, setPrice] = useState(() => (funds[0]?.current_price ? String(funds[0].current_price) : ''))
  const [amount, setAmount] = useState('')
  const [busy, setBusy] = useState(false)

  const lumpSum = funds.find((f) => f.id === fundId)?.type === 'seguros'
  const parsedPrice = parseDecimal(price)
  const parsedAmount = parseDecimal(amount)
  const valid = fundId > 0 && parsedAmount > 0 && (lumpSum || parsedPrice > 0)

  function pickFund(id: number) {
    setFundId(id)
    const fund = funds.find((f) => f.id === id)
    if (fund?.current_price) setPrice(String(fund.current_price))
  }

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault()
    if (!valid) return
    const sign = kind === 'buy' ? 1 : -1
    setBusy(true)
    try {
      await onSave(fundId, { date, units: lumpSum ? 0 : (sign * parsedAmount) / parsedPrice, amount: sign * parsedAmount, kind: 'flow', note: null })
    } finally {
      setBusy(false)
    }
  }

  return (
    <Modal
      title="Registrar aportación"
      size="sm"
      onClose={onClose}
      onSubmit={handleSubmit}
      headerAction={
        <button type="submit" disabled={busy || !valid} className="btn-primary">
          Guardar
        </button>
      }
    >
      <div className="space-y-3">
        <div className="grid grid-cols-2 gap-2">
          {(['buy', 'sell'] as const).map((k) => (
            <button
              key={k}
              type="button"
              onClick={() => setKind(k)}
              aria-pressed={kind === k}
              className={`rounded-lg border px-2 py-1.5 text-xs font-medium transition-colors ${
                kind === k ? 'border-fg bg-surface2 text-fg' : 'border-line text-muted hover:text-fg'
              }`}
            >
              {k === 'buy' ? 'Compra' : 'Venta'}
            </button>
          ))}
        </div>
        <label className="block text-xs text-muted">
          Fondo
          <select required className="input mt-1" value={fundId} onChange={(e) => pickFund(Number(e.target.value))}>
            {funds.map((f) => (
              <option key={f.id} value={f.id}>
                {f.active ? f.name : `${f.name} (inactiva)`}
              </option>
            ))}
          </select>
        </label>
        <label className="block text-xs text-muted">
          Fecha
          <input required type="date" className="input mt-1" value={date} onChange={(e) => setDate(e.target.value)} />
        </label>
        <div className={`grid gap-2 ${lumpSum ? 'grid-cols-1' : 'grid-cols-2'}`}>
          {!lumpSum && (
            <label className="block text-xs text-muted">
              Precio de {kind === 'buy' ? 'compra' : 'venta'}
              <input required type="text" inputMode="decimal" className="input mt-1" value={price} onChange={(e) => setPrice(e.target.value)} />
            </label>
          )}
          <label className="block text-xs text-muted">
            Importe €
            <input required autoFocus type="text" inputMode="decimal" className="input mt-1" value={amount} onChange={(e) => setAmount(e.target.value)} />
          </label>
        </div>
        {valid && !lumpSum && (
          <p className="num text-[11.5px] text-faint">{(parsedAmount / parsedPrice).toLocaleString('es-ES', { maximumFractionDigits: 3 })} participaciones</p>
        )}
      </div>
    </Modal>
  )
}
