import { Link, useNavigate } from 'react-router-dom'
import { X } from 'lucide-react'
import type { Investment, MarketFund } from '../api'
import DecimalInput from './DecimalInput'
import { dayChange, drawdown, type RefKey } from './InversionOportunidades'
import Money from './Money'

export interface TagRow {
  key: number
  name: string
  weight: string
}

export interface ItemRow {
  tagKey: number | null
  weight: string
}

export interface Group {
  tag: TagRow | null
  holdings: Investment[]
}

export interface Editor {
  tags: TagRow[]
  setItem: (id: number, patch: Partial<ItemRow>) => void
  setTag: (key: number, patch: Partial<TagRow>) => void
  removeTag: (key: number) => void
}

export const num = (v: string) => Number(v) || 0
const pct = (v: number, digits = 1) => `${v.toLocaleString('es-ES', { minimumFractionDigits: digits, maximumFractionDigits: digits })} %`
const tone = (v: number) => (v < 0 ? 'text-red-600' : 'text-emerald-600')
const activeValue = (list: Investment[]) => list.filter((i) => i.active).reduce((s, i) => s + i.stats.valor_actual, 0)
const offTone = (actual: number | null, target: number | null) => {
  const off = actual == null || target == null ? 0 : actual - target
  return target == null || Math.abs(off) < 2 ? 'text-fg' : off > 0 ? 'text-amber-500' : 'text-sky-500'
}

export default function HoldingsTable({
  groups,
  portfolio,
  item,
  editor,
  hideAmounts,
  market,
  reference,
}: {
  groups: Group[]
  portfolio: number
  item: (id: number) => ItemRow
  editor: Editor | null
  hideAmounts: boolean
  market: Map<number, MarketFund>
  reference: RefKey
}) {
  const navigate = useNavigate()
  const blur = hideAmounts ? 'select-none blur-sm' : ''
  const fall = (inv: Investment) => {
    const f = market.get(inv.id)
    return f ? drawdown(f, reference) : null
  }
  const sorted = (list: Investment[]) => [...list].sort((a, b) => b.stats.valor_actual - a.stats.valor_actual)

  return (
    <div className="card overflow-hidden">
      <table className="tbl hidden table-fixed md:table">
        <colgroup>
          <col />
          <col className="w-32" />
          <col className="w-32" />
          <col className="w-44" />
          <col className="w-28" />
          <col className="w-20" />
        </colgroup>
        <thead>
          <tr>
            <th>Nombre</th>
            <th className="text-right">Invertido</th>
            <th className="text-right">Valor</th>
            <th className="text-right">Peso · objetivo</th>
            <th className="text-right">Rentabilidad</th>
            <th className="text-right">Caída</th>
          </tr>
        </thead>
        {groups.map(({ tag, holdings }) => {
          const total = activeValue(holdings)
          const invested = holdings.reduce((s, i) => s + i.stats.total_invertido, 0)
          const value = holdings.reduce((s, i) => s + i.stats.valor_actual, 0)
          const share = portfolio > 0 ? (total / portfolio) * 100 : null
          const inner = holdings.reduce((s, i) => s + num(item(i.id).weight), 0)
          return (
            <tbody key={tag?.key ?? 'none'}>
              <tr className="bg-surface2/60">
                <td className="font-semibold text-fg">
                  {editor && tag ? (
                    <div className="flex items-center gap-1.5">
                      <input
                        className="input min-w-0 flex-1 py-1 text-sm"
                        placeholder="Nombre de la etiqueta"
                        value={tag.name}
                        onChange={(e) => editor.setTag(tag.key, { name: e.target.value })}
                        aria-label="Nombre de la etiqueta"
                      />
                      <button type="button" onClick={() => editor.removeTag(tag.key)} className="p-1 text-muted hover:text-fg" aria-label={`Quitar ${tag.name || 'etiqueta'}`}>
                        <X className="h-4 w-4" />
                      </button>
                    </div>
                  ) : (
                    (tag?.name ?? 'Sin etiqueta')
                  )}
                </td>
                <td className="text-right font-medium">
                  <Money value={invested} className={blur} />
                </td>
                <td className="text-right font-medium">
                  <Money value={value} className={blur} />
                </td>
                <td className="text-right">
                  {editor && tag ? (
                    <div className="flex flex-col items-end gap-0.5">
                      <PercentInput value={tag.weight} onChange={(v) => editor.setTag(tag.key, { weight: v })} label={`Objetivo de ${tag.name || 'la etiqueta'}`} />
                      {holdings.length > 0 && Math.abs(inner - 100) >= 0.05 && <span className="num text-[11px] text-red-600">Reparto {pct(inner)}</span>}
                    </div>
                  ) : (
                    <WeightBar actual={share} target={tag ? num(tag.weight) : null} />
                  )}
                </td>
                <td className={`text-right font-medium ${tone(value - invested)}`}>{invested > 0 ? pct(((value - invested) / invested) * 100, 2) : '—'}</td>
                <td />
              </tr>
              {editor && tag && holdings.length === 0 && (
                <tr>
                  <td colSpan={6} className="pl-8 text-xs text-faint">
                    Sin fondos. Asígnale uno con el selector de etiqueta.
                  </td>
                </tr>
              )}
              {sorted(holdings).map((inv) => {
                const weight = inv.active && total > 0 ? (inv.stats.valor_actual / total) * 100 : null
                const f = fall(inv)
                return (
                  <tr
                    key={inv.id}
                    onClick={editor ? undefined : () => navigate(`/inversion/${inv.id}`)}
                    className={`${editor ? '' : 'cursor-pointer hover:bg-surface2'} ${inv.active ? '' : 'opacity-50'}`}
                  >
                    <td className="min-w-0 pl-8">
                      <div className="flex items-center gap-2">
                        <div className="min-w-0 flex-1">
                          <Link to={`/inversion/${inv.id}`} onClick={(e) => e.stopPropagation()} className="block truncate font-medium text-fg hover:underline" title={inv.name}>
                            {inv.name}
                          </Link>
                          {inv.account && <span className="block truncate text-[11px] text-faint">{inv.account}</span>}
                        </div>
                        {editor && (
                          <select
                            className="input w-36 shrink-0 py-1 text-xs"
                            value={item(inv.id).tagKey ?? ''}
                            onChange={(e) => editor.setItem(inv.id, { tagKey: e.target.value === '' ? null : Number(e.target.value) })}
                            aria-label={`Etiqueta de ${inv.name}`}
                          >
                            <option value="">Sin etiqueta</option>
                            {editor.tags.map((t) => (
                              <option key={t.key} value={t.key}>
                                {t.name || 'Sin nombre'}
                              </option>
                            ))}
                          </select>
                        )}
                      </div>
                    </td>
                    <td className="text-right">
                      <Money value={inv.stats.total_invertido} className={blur} />
                    </td>
                    <td className="text-right">
                      <Money value={inv.stats.valor_actual} className={blur} />
                      <DayChange fund={market.get(inv.id)} />
                    </td>
                    <td className="text-right">
                      {editor && tag ? (
                        <div className="flex flex-col items-end gap-0.5">
                          <PercentInput value={item(inv.id).weight} onChange={(v) => editor.setItem(inv.id, { weight: v })} label={`Peso de ${inv.name} dentro de ${tag.name}`} />
                          <span className="num text-[11px] text-faint">{pct((num(tag.weight) * num(item(inv.id).weight)) / 100)} de la cartera</span>
                        </div>
                      ) : (
                        <WeightBar actual={weight} target={tag ? num(item(inv.id).weight) : null} />
                      )}
                    </td>
                    <td className={`text-right font-medium ${tone(inv.stats.rentabilidad)}`}>
                      {pct(inv.stats.rentabilidad, 2)}
                      <Money value={inv.stats.plusvalia} className={`block text-[11px] font-normal ${blur}`} />
                    </td>
                    <td className="num whitespace-nowrap text-right text-fg">{f == null ? '—' : `−${f.toFixed(1)} %`}</td>
                  </tr>
                )
              })}
            </tbody>
          )
        })}
      </table>

      <div className="md:hidden">
        {groups.map(({ tag, holdings }) => {
          const total = activeValue(holdings)
          const share = portfolio > 0 ? (total / portfolio) * 100 : null
          return (
            <div key={tag?.key ?? 'none'}>
              <div className="flex items-baseline justify-between gap-2 bg-surface2/60 px-4 py-2 text-sm">
                <span className="font-semibold text-fg">{tag?.name ?? 'Sin etiqueta'}</span>
                <span className="num text-xs">
                  <span className={offTone(share, tag ? num(tag.weight) : null)}>{share == null ? '—' : pct(share)}</span>
                  {tag && <span className="text-faint"> · {pct(num(tag.weight))}</span>}
                </span>
              </div>
              <div className="divide-y divide-linesoft">
                {sorted(holdings).map((inv) => (
                  <Link key={inv.id} to={`/inversion/${inv.id}`} className={`block px-4 py-3 active:bg-surface2 ${inv.active ? '' : 'opacity-50'}`}>
                    <div className="flex items-start justify-between gap-2">
                      <div className="min-w-0 flex-1">
                        <span className="block truncate font-medium text-fg">{inv.name}</span>
                        {inv.account && <span className="block truncate text-[11px] text-faint">{inv.account}</span>}
                      </div>
                      <span className={`shrink-0 text-right text-sm font-medium ${tone(inv.stats.rentabilidad)}`}>{pct(inv.stats.rentabilidad, 2)}</span>
                    </div>
                    <div className="mt-2 grid grid-cols-3 gap-x-4 text-xs">
                      <Money value={inv.stats.total_invertido} className={`num text-muted ${blur}`} />
                      <Money value={inv.stats.valor_actual} className={`num text-fg ${blur}`} />
                      <span className="num text-right text-fg">
                        {inv.active && total > 0 ? pct((inv.stats.valor_actual / total) * 100) : '—'}
                        {tag && <span className="text-faint"> · {pct(num(item(inv.id).weight))}</span>}
                      </span>
                    </div>
                  </Link>
                ))}
              </div>
            </div>
          )
        })}
      </div>
    </div>
  )
}

function PercentInput({ value, onChange, label }: { value: string; onChange: (v: string) => void; label: string }) {
  return (
    <div className="relative w-20" onClick={(e) => e.stopPropagation()}>
      <DecimalInput className="input py-1 pr-6 text-right text-sm" value={value} onChange={onChange} aria-label={label} />
      <span className="pointer-events-none absolute right-2 top-1/2 -translate-y-1/2 text-xs text-faint">%</span>
    </div>
  )
}

function DayChange({ fund }: { fund: MarketFund | undefined }) {
  const change = fund ? dayChange(fund) : null
  if (change == null) return null
  return (
    <div className={`num text-[11px] ${tone(change)}`}>
      {change > 0 ? '+' : ''}
      {change.toFixed(2)} % día
    </div>
  )
}

function WeightBar({ actual, target }: { actual: number | null; target: number | null }) {
  return (
    <span className="num whitespace-nowrap">
      <span className={offTone(actual, target)}>{actual == null ? '—' : pct(actual)}</span>
      <span className="text-faint"> · {target == null ? '—' : pct(target)}</span>
    </span>
  )
}
