import { api } from '../api/client'

const toastListeners = new Set()

export function subscribeToasts(listener) {
  toastListeners.add(listener)
  return () => toastListeners.delete(listener)
}

export function notifyToast({ type = 'info', message, requestId = null }) {
  const item = {
    id: `${Date.now()}-${Math.random().toString(36).slice(2, 7)}`,
    type,
    message,
    requestId,
  }
  toastListeners.forEach((fn) => fn(item))
}

export function notifyError(err, fallbackMessage = 'Request failed') {
  const message = err?.message || fallbackMessage
  notifyToast({
    type: 'error',
    message,
    requestId: err?.requestId || null,
  })
}

const TAB_MAP = {
  TCO: 'tco',
  SOH: 'soh',
  Range: 'range',
  Recommender: 'recommender',
  PolicyEligibility: 'policy',
}

export async function saveScenario(name, inputs, outputs, explicitTab = null) {
  const tab = explicitTab || TAB_MAP[name] || 'tco'
  const label = `${name} · ${new Date().toLocaleTimeString('en-IN', { hour: '2-digit', minute: '2-digit' })}`
  try {
    const saved = await api.saveScenario({
      tab,
      name: label,
      inputs: inputs || {},
      outputs: outputs || {},
    })
    notifyToast({ type: 'success', message: `Saved "${saved.name}" to database.` })
    return saved
  } catch (err) {
    // Fallback to localStorage only if backend is unreachable.
    const key = 'ev-pal-scenarios'
    const existing = JSON.parse(localStorage.getItem(key) || '[]')
    existing.unshift({ name: label, tab, inputs, outputs, savedAt: new Date().toISOString() })
    localStorage.setItem(key, JSON.stringify(existing.slice(0, 10)))
    notifyError(err, 'Could not reach database; saved locally instead.')
    return null
  }
}
