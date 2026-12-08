import { useEffect, useState } from 'react'
import { api } from '../api/client'
import { notifyError, subscribeToasts } from '../utils/scenarios'

export function ConfidenceBadge({ type = 'Demo' }) {
  return <span className={`confidence confidence-${type.toLowerCase()}`}>{type}</span>
}

export function Field({ label, hint, error, children, className = '' }) {
  return (
    <label className={`field ${error ? 'has-error' : ''} ${className}`}>
      <span>{label} {hint && <span className="hint" title={hint}>ⓘ</span>}</span>
      {children}
      {error && <small className="field-error">{error}</small>}
    </label>
  )
}

export function FormActions({ onReset, onSave, submitLabel, loading, disabled = false }) {
  return (
    <div className="form-actions">
      <button className="button secondary" type="button" onClick={onReset}>Reset</button>
      <button className="button secondary" type="button" onClick={onSave}>Save scenario</button>
      <button className="button primary" type="submit" disabled={disabled || loading}>{loading ? 'Working…' : submitLabel}</button>
    </div>
  )
}

export function SkeletonPanel({ cards = 3 }) {
  return (
    <div className="skeleton-grid" aria-busy="true" aria-label="Loading results">
      {Array.from({ length: cards }).map((_, idx) => <i key={idx} />)}
    </div>
  )
}

export function ToastViewport() {
  const [toasts, setToasts] = useState([])

  useEffect(() => {
    return subscribeToasts((item) => {
      setToasts((prev) => [...prev.slice(-3), item])
      setTimeout(() => {
        setToasts((prev) => prev.filter((t) => t.id !== item.id))
      }, 6000)
    })
  }, [])

  if (toasts.length === 0) return null

  return (
    <div className="toast-viewport" role="status" aria-live="polite">
      {toasts.map((t) => (
        <div key={t.id} className={`toast toast-${t.type}`}>
          <div className="toast-body">
            <strong>{t.type === 'error' ? 'Error' : t.type === 'success' ? 'Saved' : 'Notice'}</strong>
            <span>{t.message}</span>
            {t.requestId && <small className="toast-req">Request ID: {t.requestId}</small>}
          </div>
          <button
            type="button"
            className="toast-close"
            aria-label="Dismiss"
            onClick={() => setToasts((prev) => prev.filter((x) => x.id !== t.id))}
          >
            ×
          </button>
        </div>
      ))}
    </div>
  )
}

export function SavedScenariosDrawer({ open, onClose }) {
  const [items, setItems] = useState([])
  const [loading, setLoading] = useState(false)

  useEffect(() => {
    if (!open) return
    let active = true
    Promise.resolve().then(() => {
      if (active) setLoading(true)
      return api.listScenarios()
    })
      .then((data) => { if (active) setItems(data) })
      .catch((err) => { if (active) notifyError(err, 'Failed to load saved scenarios.') })
      .finally(() => { if (active) setLoading(false) })
    return () => { active = false }
  }, [open])

  if (!open) return null

  const remove = async (id) => {
    try {
      await api.deleteScenario(id)
      setItems((prev) => prev.filter((x) => x.id !== id))
    } catch (err) {
      notifyError(err, 'Could not delete scenario.')
    }
  }

  return (
    <div className="drawer-backdrop" onClick={onClose}>
      <aside className="drawer-panel" onClick={(e) => e.stopPropagation()} aria-label="Saved scenarios">
        <div className="drawer-head">
          <h3>Saved scenarios</h3>
          <button type="button" className="button secondary" onClick={onClose}>Close</button>
        </div>
        {loading ? (
          <SkeletonPanel cards={2} />
        ) : items.length === 0 ? (
          <p className="muted">No saved scenarios yet. Use “Save scenario” on any calculator tab.</p>
        ) : (
          <div className="saved-list">
            {items.map((item) => (
              <div key={item.id} className="saved-item">
                <div className="saved-item-head">
                  <span className="rule-badge advisory">{item.tab}</span>
                  <strong>{item.name}</strong>
                  <button type="button" className="chip reset-chip" onClick={() => remove(item.id)}>Delete</button>
                </div>
                <small className="muted">{new Date(item.created_at).toLocaleString('en-IN')}</small>
              </div>
            ))}
          </div>
        )}
      </aside>
    </div>
  )
}

export function Copilot({ tab, context }) {
  const [open, setOpen] = useState(false)
  const [question, setQuestion] = useState('Explain these results in plain language.')
  const [answer, setAnswer] = useState('')
  const [state, setState] = useState('idle')
  const ask = async () => {
    setState('loading'); setAnswer('')
    try {
      const result = await api.explain({ tab, question, grounded_context: context })
      setAnswer(result.explanation); setState('done')
    } catch (err) {
      notifyError(err, 'AI explanation unavailable.')
      setAnswer('AI explanation unavailable. Your computed results above are still available.'); setState('unavailable')
    }
  }
  return (
    <div className="copilot">
      <button type="button" className="button copilot-button" onClick={() => setOpen(!open)}>✦ Ask Copilot about this</button>
      {open && (
        <div className="copilot-panel">
          <p>Copilot only explains the values already shown. It does not calculate or add vehicle data.</p>
          <div className="copilot-input">
            <input value={question} onChange={(e) => setQuestion(e.target.value)} />
            <button className="button primary" type="button" onClick={ask} disabled={state === 'loading'}>{state === 'loading' ? 'Explaining…' : 'Ask'}</button>
          </div>
          {answer && <p className={state === 'unavailable' ? 'muted' : ''}>{answer}</p>}
        </div>
      )}
    </div>
  )
}
