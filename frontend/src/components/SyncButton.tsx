import { useState } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { api, type BankAutoItem, type MyInvestorSyncResult } from '../api'

type Summary = NonNullable<MyInvestorSyncResult['summary']>

export interface SyncReport {
  lines: string[]
  auto: BankAutoItem[]
}

const FAILURE_MESSAGE: Partial<Record<MyInvestorSyncResult['status'], string>> = {
  invalid_credentials: 'rechazó el DNI o la contraseña de backend/.env.myinvestor.',
  invalid_code: 'código SMS incorrecto o caducado.',
  captcha: 'pide un captcha. Entra una vez en su web desde esta red y vuelve a intentarlo.',
  error: 'devolvió un error.',
}

function describe(source: string, unit: string, summary: Summary): string {
  return [
    `${source}: ${summary.funds} ${unit}(s), ${summary.prices} precio(s) actualizado(s).`,
    summary.rebuilt ? `${summary.rebuilt} con aportaciones rehechas.` : '',
    summary.created.length ? `Nuevos: ${summary.created.join(', ')}.` : '',
    summary.cash_movements ? `${summary.cash_movements} movimiento(s) de efectivo apuntado(s).` : '',
    summary.mismatches.length ? `No cuadra: ${summary.mismatches.join('; ')}` : '',
  ]
    .filter(Boolean)
    .join(' ')
}

async function syncMyInvestor(): Promise<string> {
  let res = await api.myinvestor.sync()
  if (res.status === 'code') {
    const code = window.prompt('Código SMS de MyInvestor')
    if (!code) return 'MyInvestor: cancelado.'
    res = await api.myinvestor.sync({ process_id: res.process_id, code: code.trim() })
  }
  if (res.status === 'ok' && res.summary) return describe('MyInvestor', 'fondo', res.summary)
  return ['MyInvestor:', FAILURE_MESSAGE[res.status], res.message].filter(Boolean).join(' ')
}

async function syncKraken(): Promise<string> {
  const res = await api.kraken.sync()
  if (res.status === 'ok' && res.summary) return describe('Kraken', 'cripto', res.summary)
  return `Kraken: ${res.message || 'devolvió un error.'}`
}

async function syncBanks(auto: BankAutoItem[]): Promise<string> {
  const res = await api.banks.sync()
  auto.push(...res.auto)
  return [`Bancos: ${res.fetched} movimiento(s) nuevo(s), ${res.auto.length} importado(s) solos, ${res.pending} por revisar.`, ...res.errors].join(' ')
}

async function settle(source: string, run: () => Promise<string>): Promise<string> {
  try {
    return await run()
  } catch (err) {
    return `${source}: ${err instanceof Error ? err.message : String(err)}`
  }
}

export default function SyncButton({ onDone }: { onDone: (report: SyncReport) => void }) {
  const queryClient = useQueryClient()
  const [busy, setBusy] = useState(false)

  async function run() {
    setBusy(true)
    try {
      const auto: BankAutoItem[] = []
      const lines = [
        await settle('MyInvestor', syncMyInvestor),
        await settle('Kraken', syncKraken),
        await settle('Bancos', () => syncBanks(auto)),
      ]
      await queryClient.invalidateQueries()
      onDone({ lines, auto })
    } finally {
      setBusy(false)
    }
  }

  return (
    <button type="button" onClick={run} disabled={busy} className="btn-primary whitespace-nowrap disabled:opacity-50">
      {busy ? 'Sincronizando…' : 'Sincronizar'}
    </button>
  )
}
