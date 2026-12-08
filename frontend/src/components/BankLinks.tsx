import { useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { api, type Category } from '../api'

const ACCOUNT_TYPES = new Set(['ahorro', 'gasto', 'inversion'])

function formatDate(iso: string | null) {
  return iso ? new Date(iso).toLocaleDateString('es-ES') : '—'
}

export default function BankLinks({ categories }: { categories: Category[] }) {
  const queryClient = useQueryClient()
  const { data: links = [] } = useQuery({ queryKey: ['bank-links'], queryFn: () => api.banks.links() })
  const { data: aspsps = [] } = useQuery({ queryKey: ['bank-aspsps'], queryFn: () => api.banks.aspsps(), staleTime: Infinity })
  const accounts = categories.filter((c) => ACCOUNT_TYPES.has(c.type))
  const [account, setAccount] = useState('')
  const [aspsp, setAspsp] = useState('')
  const [busy, setBusy] = useState(false)

  async function connect(acc: string, bank: string) {
    setBusy(true)
    try {
      const { url } = await api.banks.start(acc, bank)
      window.location.href = url
    } catch (err) {
      alert(err instanceof Error ? err.message : String(err))
      setBusy(false)
    }
  }

  async function remove(id: number, acc: string) {
    if (!confirm(`Desconectar ${acc} del banco? Los movimientos ya importados se quedan.`)) return
    await api.banks.removeLink(id)
    queryClient.invalidateQueries({ queryKey: ['bank-links'] })
  }

  return (
    <section className="card mt-4 p-4">
      <h2 className="text-base font-semibold">Bancos conectados</h2>
      <p className="mt-1 text-sm text-muted">Lectura de movimientos vía Enable Banking (PSD2). El permiso dura 180 días.</p>

      <ul className="mt-3 divide-y divide-line">
        {links.map((l) => (
          <li key={l.id} className="flex flex-wrap items-center gap-x-4 gap-y-1 py-2 text-sm">
            <span className="font-medium">{l.account}</span>
            <span className="text-muted">{l.aspsp}{l.iban ? ` · ${l.iban}` : ''}</span>
            <span className="text-muted">Caduca {formatDate(l.valid_until)}</span>
            <span className="text-muted">Última sync {formatDate(l.last_synced)}</span>
            <span className="ml-auto flex gap-2">
              <button className="btn" disabled={busy} onClick={() => connect(l.account, l.aspsp)}>Renovar</button>
              <button className="btn text-red-600" onClick={() => remove(l.id, l.account)}>Quitar</button>
            </span>
          </li>
        ))}
        {links.length === 0 && <li className="py-2 text-sm text-faint">Ninguno todavía.</li>}
      </ul>

      <div className="mt-3 flex flex-wrap items-center gap-2">
        <select className="input w-auto" value={account} onChange={(e) => setAccount(e.target.value)} aria-label="Cuenta de la app">
          <option value="">Cuenta…</option>
          {accounts.map((c) => <option key={c.id} value={c.name}>{c.name}</option>)}
        </select>
        <input className="input w-64" list="bank-aspsps" placeholder="Banco…" value={aspsp} onChange={(e) => setAspsp(e.target.value)} aria-label="Banco" />
        <datalist id="bank-aspsps">
          {aspsps.map((a) => <option key={a} value={a} />)}
        </datalist>
        <button className="btn-primary" disabled={busy || !account || !aspsps.includes(aspsp)} onClick={() => connect(account, aspsp)}>
          Conectar
        </button>
      </div>
    </section>
  )
}
