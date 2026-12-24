import { Link } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { api } from '../../api'
import { COLOR_CRITICAL, COLOR_GOOD, fmtEur, fmtEur0, fmtPct } from './format'
import { Breakdown, NetWorthTotal, usePatrimonio } from './Patrimonio'
import { Amount } from './ui'

const TAG_COLORS = ['#2563eb', '#0ea5e9', '#14b8a6', '#f59e0b', '#a855f7', '#ec4899']
const UNTAGGED_COLOR = '#737373'

interface TagSlice {
  name: string
  target: number | null
  color: string
  value: number
}

function useTagSummary() {
  const { data: investments = [] } = useQuery({ queryKey: ['investments'], queryFn: () => api.investments.list() })
  const { data: allocation } = useQuery({ queryKey: ['allocation'], queryFn: () => api.allocation.get() })
  const held = investments.filter((i) => i.active && i.stats.valor_actual > 0)
  const tags = allocation?.tags ?? []
  const groups = [
    ...tags.map((t, i) => ({ name: t.name, target: t.target_weight as number | null, color: TAG_COLORS[i % TAG_COLORS.length], list: held.filter((h) => h.tag === t.name) })),
    { name: 'Sin etiqueta', target: null, color: UNTAGGED_COLOR, list: held.filter((h) => !tags.some((t) => t.name === h.tag)) },
  ].filter((g) => g.list.length > 0)
  const slices: TagSlice[] = groups.map((g) => ({ name: g.name, target: g.target, color: g.color, value: g.list.reduce((s, h) => s + h.stats.valor_actual, 0) }))
  const total = slices.reduce((s, r) => s + r.value, 0)
  const plusvalia = held.reduce((s, h) => s + h.stats.plusvalia, 0)
  return { slices, total, plusvalia }
}

function InvestmentTags({ hide }: { hide: boolean }) {
  const { slices, total, plusvalia } = useTagSummary()
  return (
    <>
      <div className="flex items-start justify-between">
        <div className="text-[11px] font-medium uppercase tracking-wider text-muted">Inversión por etiqueta</div>
        <Link to="/inversion" className="text-xs font-medium text-muted transition hover:text-fg">
          Inversión →
        </Link>
      </div>
      {slices.length === 0 ? (
        <div className="py-10 text-center text-sm text-faint">Sin inversiones</div>
      ) : (
        <Donut slices={slices} total={total} plusvalia={plusvalia} hide={hide} />
      )}
    </>
  )
}

const W = 420
const H = 260
const CX = W / 2
const CY = H / 2
const R = 82
const STROKE = 22
const LABEL_R = R + STROKE / 2 + 22

function offClass(share: number, target: number | null) {
  const off = target == null ? 0 : share - target
  return target == null || Math.abs(off) < 2 ? 'fill-fg' : off > 0 ? 'fill-amber-500' : 'fill-sky-500'
}

const LINE_GAP = 34

function spread(points: { name: string; right: boolean; x: number; y: number }[]) {
  const placed = new Map<string, { right: boolean; x: number; y: number }>()
  for (const side of [true, false]) {
    const column = points.filter((p) => p.right === side).sort((a, b) => a.y - b.y)
    column.forEach((p, i) => {
      const y = i === 0 ? p.y : Math.max(p.y, placed.get(column[i - 1].name)!.y + LINE_GAP)
      placed.set(p.name, { right: p.right, x: p.x, y: Math.min(H - 20, Math.max(16, y)) })
    })
  }
  return placed
}

function Donut({ slices, total, plusvalia, hide }: { slices: TagSlice[]; total: number; plusvalia: number; hide: boolean }) {
  const length = 2 * Math.PI * R
  const gap = slices.length > 1 ? 2 : 0
  let start = 0
  const arcs = slices.map((s) => {
    const fraction = total > 0 ? s.value / total : 0
    const arc = { ...s, start, fraction, mid: (start + fraction / 2) * 2 * Math.PI - Math.PI / 2 }
    start += fraction
    return arc
  })
  const labels = spread(arcs.map((a) => ({ name: a.name, right: Math.cos(a.mid) >= 0, x: CX + LABEL_R * Math.cos(a.mid), y: CY + LABEL_R * Math.sin(a.mid) })))

  return (
    <div className="relative mx-auto mt-2 w-full max-w-[460px]">
      <svg viewBox={`0 0 ${W} ${H}`} className="w-full" role="img" aria-label="Reparto de la inversión por etiqueta">
        {arcs.map((a) => (
          <circle
            key={a.name}
            cx={CX}
            cy={CY}
            r={R}
            fill="none"
            stroke={a.color}
            strokeWidth={STROKE}
            strokeDasharray={`${Math.max(0, a.fraction * length - gap)} ${length}`}
            strokeDashoffset={-a.start * length}
            transform={`rotate(-90 ${CX} ${CY})`}
          >
            <title>{a.name}</title>
          </circle>
        ))}
        {arcs.map((a) => {
          const cos = Math.cos(a.mid)
          const sin = Math.sin(a.mid)
          const { right, x, y } = labels.get(a.name)!
          const share = a.fraction * 100
          return (
            <g key={a.name}>
              <line x1={CX + (R + STROKE / 2 + 3) * cos} y1={CY + (R + STROKE / 2 + 3) * sin} x2={x - (right ? 4 : -4)} y2={y} className="stroke-faint" strokeWidth="1" />
              <text x={x} y={y - 3} textAnchor={right ? 'start' : 'end'} className="fill-fg text-[13px] font-medium">
                {a.name}
              </text>
              <text x={x} y={y + 13} textAnchor={right ? 'start' : 'end'} className="num text-[12px]">
                <tspan className={offClass(share, a.target)}>{fmtPct(share, 1)}</tspan>
                <tspan className="fill-faint"> · {a.target == null ? '—' : fmtPct(a.target, 0)}</tspan>
              </text>
            </g>
          )
        })}
      </svg>
      <div className="pointer-events-none absolute inset-0 flex flex-col items-center justify-center">
        <Amount hide={hide} className="num text-lg font-semibold tracking-tight text-fg">
          {fmtEur0(total)}
        </Amount>
        <Amount hide={hide} className="num text-xs font-medium">
          <span style={{ color: plusvalia >= 0 ? COLOR_GOOD : COLOR_CRITICAL }}>
            {plusvalia >= 0 ? '+' : '−'}
            {fmtEur(Math.abs(plusvalia))}
          </span>
        </Amount>
      </div>
    </div>
  )
}

export default function PatrimonioCard({ hide }: { hide: boolean }) {
  const patrimonio = usePatrimonio()
  const empty = patrimonio.liquidity.length + patrimonio.invested.length === 0

  return (
    <section className="card grid min-w-0 divide-y divide-line overflow-hidden lg:grid-cols-2 lg:divide-x lg:divide-y-0" aria-label="Patrimonio e inversión">
      <div className="min-w-0 p-4">
        {empty ? (
          <div className="py-10 text-center text-sm text-faint">Sin datos</div>
        ) : (
          <>
            <NetWorthTotal data={patrimonio} hide={hide} />
            <Breakdown data={patrimonio} hide={hide} />
          </>
        )}
      </div>
      <div className="flex min-w-0 flex-col p-4">
        <InvestmentTags hide={hide} />
      </div>
    </section>
  )
}
