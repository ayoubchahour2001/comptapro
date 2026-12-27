import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from 'react'
import { ApiError } from '../api'

/* ---------------------------------------------------------------- Toasts */

interface Toast {
  id: number
  kind: 'ok' | 'error' | 'info'
  text: string
}
const ToastCtx = createContext<(kind: Toast['kind'], text: string) => void>(() => undefined)

export function ToastProvider({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<Toast[]>([])
  const push = useCallback((kind: Toast['kind'], text: string) => {
    const id = Date.now() + Math.random()
    setToasts((t) => [...t, { id, kind, text }])
    setTimeout(() => setToasts((t) => t.filter((x) => x.id !== id)), kind === 'error' ? 6000 : 3500)
  }, [])
  return (
    <ToastCtx.Provider value={push}>
      {children}
      <div className="toasts" role="status" aria-live="polite">
        {toasts.map((t) => (
          <div key={t.id} className={`toast toast-${t.kind}`}>{t.text}</div>
        ))}
      </div>
    </ToastCtx.Provider>
  )
}

export function useToast() {
  const push = useContext(ToastCtx)
  return {
    ok: (t: string) => push('ok', t),
    info: (t: string) => push('info', t),
    error: (e: unknown) => push('error', e instanceof Error ? e.message : String(e)),
  }
}

/* ---------------------------------------------------------------- Modal */

export function Modal({
  title, onClose, children, footer, width = 560,
}: { title: string; onClose: () => void; children: ReactNode; footer?: ReactNode; width?: number }) {
  const ref = useRef<HTMLDivElement>(null)
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === 'Escape' && onClose()
    window.addEventListener('keydown', onKey)
    const first = ref.current?.querySelector<HTMLElement>('input, select, textarea, button.btn-primary')
    first?.focus()
    return () => window.removeEventListener('keydown', onKey)
  }, [onClose])
  return (
    <div className="modal-backdrop" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div className="modal" style={{ maxWidth: width }} ref={ref} role="dialog" aria-modal="true" aria-label={title}>
        <div className="modal-head">
          <h2>{title}</h2>
          <button className="icon-btn" onClick={onClose} aria-label="Fermer">×</button>
        </div>
        <div className="modal-body">{children}</div>
        {footer && <div className="modal-foot">{footer}</div>}
      </div>
    </div>
  )
}

/** Fenêtre de confirmation avant opération sensible (§5.4). */
export function Confirm({
  title, message, confirmLabel = 'Confirmer', danger, requireReason, onConfirm, onClose,
}: {
  title: string
  message: ReactNode
  confirmLabel?: string
  danger?: boolean
  requireReason?: { label: string; min: number }
  onConfirm: (reason: string) => Promise<void> | void
  onClose: () => void
}) {
  const [reason, setReason] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const valid = !requireReason || reason.trim().length >= requireReason.min
  const go = async () => {
    setBusy(true)
    setError('')
    try {
      await onConfirm(reason.trim())
      onClose()
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e))
    } finally {
      setBusy(false)
    }
  }
  return (
    <Modal
      title={title}
      onClose={onClose}
      width={480}
      footer={
        <>
          <button className="btn" onClick={onClose}>Annuler</button>
          <button className={danger ? 'btn btn-danger' : 'btn btn-primary'} disabled={!valid || busy} onClick={go}>
            {busy ? 'Traitement…' : confirmLabel}
          </button>
        </>
      }
    >
      <div className="confirm-msg">{message}</div>
      {requireReason && (
        <label className="field">
          <span>{requireReason.label}</span>
          <textarea rows={3} value={reason} onChange={(e) => setReason(e.target.value)} />
          <small className="muted">{requireReason.min} caractères minimum — enregistré dans l'historique.</small>
        </label>
      )}
      {error && <div className="alert alert-error">{error}</div>}
    </Modal>
  )
}

/* ---------------------------------------------------------------- Champs */

export function Field({
  label, error, children, hint, wide,
}: { label: string; error?: string[]; children: ReactNode; hint?: string; wide?: boolean }) {
  return (
    <label className={`field${error ? ' has-error' : ''}${wide ? ' wide' : ''}`}>
      <span>{label}</span>
      {children}
      {hint && !error && <small className="muted">{hint}</small>}
      {error && <small className="error">{error.join(' ')}</small>}
    </label>
  )
}

export function fieldErrors(e: unknown): Record<string, string[]> {
  return e instanceof ApiError ? e.fields : {}
}

export function PageHeader({ title, subtitle, actions }: { title: string; subtitle?: ReactNode; actions?: ReactNode }) {
  return (
    <div className="page-head">
      <div>
        <h1>{title}</h1>
        {subtitle && <p className="muted">{subtitle}</p>}
      </div>
      {actions && <div className="page-actions">{actions}</div>}
    </div>
  )
}

export function Badge({ tone = 'neutral', children }: { tone?: 'ok' | 'warn' | 'neutral' | 'danger' | 'info'; children: ReactNode }) {
  return <span className={`badge badge-${tone}`}>{children}</span>
}

export function Empty({ children }: { children: ReactNode }) {
  return <div className="empty">{children}</div>
}

export function Loading() {
  return <div className="loading">Chargement…</div>
}
