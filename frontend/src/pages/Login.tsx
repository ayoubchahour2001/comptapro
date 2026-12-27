import { useState, type FormEvent } from 'react'
import { Navigate, useNavigate } from 'react-router-dom'
import { useApp } from '../context/AppContext'

export default function Login() {
  const { user, company, login } = useApp()
  const navigate = useNavigate()
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  if (user) return <Navigate to={company ? '/accueil' : '/societes'} replace />

  const submit = async (e: FormEvent) => {
    e.preventDefault()
    setBusy(true)
    setError('')
    try {
      await login(username.trim(), password)
      navigate('/societes')
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err))
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="auth-screen">
      <div className="auth-panel">
        <div className="auth-brand">
          <svg viewBox="0 0 32 32" width="44" height="44" aria-hidden>
            <rect width="32" height="32" rx="7" fill="#0f5c55" />
            <path d="M8 22V10h4v12zM14 22V14h4v8zM20 22v-6h4v6z" fill="#f5efe1" />
          </svg>
          <div>
            <h1>Compta<b>Pro</b></h1>
            <p>Comptabilité multi-sociétés — cadre marocain</p>
          </div>
        </div>
        <form onSubmit={submit} className="auth-form">
          <label className="field">
            <span>Identifiant</span>
            <input autoFocus autoComplete="username" value={username} onChange={(e) => setUsername(e.target.value)} required />
          </label>
          <label className="field">
            <span>Mot de passe</span>
            <input type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} required />
          </label>
          {error && <div className="alert alert-error">{error}</div>}
          <button className="btn btn-primary btn-block" disabled={busy}>
            {busy ? 'Connexion…' : 'Se connecter'}
          </button>
        </form>
        <p className="auth-foot">Connexion sécurisée — toutes les opérations sensibles sont tracées.</p>
      </div>
      <div className="auth-art" aria-hidden>
        <div className="ledger">
          {['VE', 'AC', 'BQ', 'CA', 'OD', 'PA', 'IM'].map((j, i) => (
            <div key={j} className="ledger-row" style={{ animationDelay: `${i * 90}ms` }}>
              <span>{j}</span>
              <i style={{ width: `${40 + ((i * 37) % 50)}%` }} />
            </div>
          ))}
        </div>
      </div>
    </div>
  )
}
