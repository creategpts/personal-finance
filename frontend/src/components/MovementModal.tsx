import { useState } from 'react'
import type { Category, Movement, MovementInput } from '../api'
import { isOrigin, isDestination } from '../categoryTypes'
import Money from './Money'
import { TrashIcon } from './Icons'
import CategoryPicker from './CategoryPicker'
import { destinationItems, originItems } from './pickerItems'
import Modal from './Modal'
import { useSettings } from '../settings'

// Sum a chain of signed decimals: "+4+3+5" -> 12, "13,55 - 4,55" -> 9, "5" -> 5. null if invalid.
// Comma is the decimal separator (es-ES); spaces around operators are ignored.
function evalAmount(raw: string): number | null {
  const s = raw.replace(/\s+/g, '').replace(/,/g, '.')
  if (!/^[+-]?(\d+(\.\d*)?|\.\d+)([+-](\d+(\.\d*)?|\.\d+))*$/.test(s)) return null
  const terms = s.match(/[+-]?(\d+(\.\d*)?|\.\d+)/g)
  return terms ? terms.reduce((sum, t) => sum + Number(t), 0) : null
}

interface Props {
  categories: Category[]
  initial?: Movement | null
  onClose: () => void
  onDelete?: () => void
  onSave: (data: MovementInput) => Promise<void>
}

const today = () => new Date().toISOString().slice(0, 10)

export default function MovementModal({ categories, initial, onClose, onDelete, onSave }: Props) {
  const settings = useSettings()
  const allOrigins = categories.filter((c) => isOrigin(c.type))
  const allDestinations = categories.filter((c) => isDestination(c.type))

  // default for a new movement: the category chosen in Configuración > General,
  // falling back to the first available if it's unset or no longer exists.
  const pick = (list: Category[], preferred: string) =>
    (list.some((c) => c.name === preferred) ? preferred : list[0]?.name) ?? ''
  const defaultOrigin = initial?.origin ?? pick(allOrigins, settings.default_origin)
  const defaultDestination = initial?.destination ?? pick(allDestinations, settings.default_destination)

  const [concept, setConcept] = useState(initial?.concept ?? '')
  const [amount, setAmount] = useState(initial?.amount?.toString() ?? '')
  const [status, setStatus] = useState<Movement['status']>(initial?.status ?? 'Done')
  const [date, setDate] = useState(initial?.date ?? today())
  const [origin, setOrigin] = useState(defaultOrigin)
  const [destination, setDestination] = useState(defaultDestination)
  const [saving, setSaving] = useState(false)

  const origins = originItems(categories)
  const destinations = destinationItems(categories)

  const computedAmount = evalAmount(amount)
  const showAggregate = /[+-]/.test(amount.trim()) && computedAmount !== null
  const dirty =
    concept !== (initial?.concept ?? '') ||
    amount !== (initial?.amount?.toString() ?? '') ||
    status !== (initial?.status ?? 'Done') ||
    date !== (initial?.date ?? today()) ||
    origin !== defaultOrigin ||
    destination !== defaultDestination

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault()
    if (computedAmount === null) return
    setSaving(true)
    try {
      await onSave({
        concept,
        amount: computedAmount,
        status,
        date,
        origin,
        destination,
        group_name: initial?.group_name ?? null, // preserve group; not editable here (only via bulk Agrupar)
      })
    } finally {
      setSaving(false)
    }
  }

  return (
    <Modal
      title={initial ? 'Editar movimiento' : 'Nuevo movimiento'}
      onClose={onClose}
      onSubmit={handleSubmit}
      headerAction={
        <button
          type="submit"
          disabled={!dirty || saving || computedAmount === null}
          className={`btn-primary ${dirty ? '' : 'invisible'}`}
        >
          Guardar
        </button>
      }
      footer={
        onDelete && (
          <button
            type="button"
            onClick={onDelete}
            className="ml-auto inline-flex items-center gap-1.5 text-sm font-medium text-red-500 transition hover:text-red-700"
          >
            <TrashIcon /> Eliminar movimiento
          </button>
        )
      }
    >
      <div className="space-y-5">
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-[0.67fr_1.6fr]">
          <label className="block text-sm">
            Importe
            <input
              autoFocus
              required
              type="text"
              inputMode="decimal"
              placeholder="+4+3+5"
              className="mt-1.5 input"
              value={amount}
              onChange={(e) => setAmount(e.target.value)}
            />
            {showAggregate && (
              <span className="mt-1.5 block text-xs text-muted">
                Se registrará: <span className="font-semibold text-fg"><Money value={computedAmount} /></span>
              </span>
            )}
          </label>
          <label className="block text-sm">
            Concepto
            <input
              required
              className="mt-1.5 input"
              value={concept}
              onChange={(e) => setConcept(e.target.value)}
            />
          </label>
        </div>

        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
          <div className="block text-sm">
            Origen
            <div className="mt-1.5">
              <CategoryPicker items={origins} value={origin} onChange={setOrigin} />
            </div>
          </div>
          <div className="block text-sm">
            Destino
            <div className="mt-1.5">
              <CategoryPicker items={destinations} value={destination} onChange={setDestination} />
            </div>
          </div>
        </div>

        <div className="flex flex-wrap items-start justify-between gap-4 sm:justify-end sm:gap-8">
          <label className="block text-sm">
            <span className="mb-1.5 block">Fecha</span>
            <input
              required
              type="date"
              className="input !w-auto"
              value={date}
              onChange={(e) => setDate(e.target.value)}
            />
          </label>
          <div className="text-sm">
            <span className="mb-1.5 block">Estado</span>
            <div className="inline-flex gap-0.5 rounded-lg border border-line bg-surface2 p-0.5">
              {(['Plan', 'Done'] as const).map((s) => (
                <button
                  key={s}
                  type="button"
                  onClick={() => setStatus(s)}
                  className={`rounded-md px-4 py-1.5 text-sm font-medium transition ${
                    status === s ? 'bg-primary text-primaryfg' : 'text-muted hover:text-fg'
                  }`}
                >
                  {s}
                </button>
              ))}
            </div>
          </div>
        </div>
      </div>
    </Modal>
  )
}
