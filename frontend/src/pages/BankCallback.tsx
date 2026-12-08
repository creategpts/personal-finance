import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { authClient } from '../lib/auth-client'
import { api } from '../api'

const LOCAL_ORIGIN = 'http://localhost:5180'

function Complete() {
  const [message, setMessage] = useState('Conectando con el banco…')
  const started = useRef(false)

  useEffect(() => {
    if (started.current) return
    started.current = true
    const params = new URLSearchParams(window.location.search)
    const code = params.get('code')
    const state = params.get('state')
    if (!code || !state) {
      setMessage(`El banco no autorizó la conexión: ${params.get('error_description') || params.get('error') || 'sin código'}`)
      return
    }
    api.banks
      .complete(code, state)
      .then((link) => setMessage(`${link.account} conectada con ${link.aspsp}${link.iban ? ` (${link.iban})` : ''}.`))
      .catch((err) => setMessage(err instanceof Error ? err.message : String(err)))
  }, [])

  return (
    <div className="flex min-h-dvh flex-col items-center justify-center gap-4 p-6 text-center">
      <p>{message}</p>
      <Link to="/movimientos" className="btn">Ir a Movimientos</Link>
    </div>
  )
}

export default function BankCallback() {
  if (window.location.origin !== LOCAL_ORIGIN) {
    window.location.replace(LOCAL_ORIGIN + window.location.pathname + window.location.search)
    return null
  }
  return <AfterSession />
}

function AfterSession() {
  const { data, isPending } = authClient.useSession()
  if (isPending) return <p className="p-6 text-center">Comprobando sesión…</p>
  if (!data) return <p className="p-6 text-center">Inicia sesión en la app y vuelve a conectar el banco.</p>
  return <Complete />
}
