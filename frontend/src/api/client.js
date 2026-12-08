// Thin fetch wrapper with in-memory JWT access tokens and HttpOnly cookie refresh.
// All requests go through the /api proxy (see vite.config.js) so same-origin
// HttpOnly refresh cookies work transparently without storing JWTs in localStorage.

const BASE = '/api'

let accessToken = null
let refreshInFlight = null
let onAuthExpired = null

export function setAccessToken(token) {
  accessToken = token || null
}

export function getAccessToken() {
  return accessToken
}

export function setAuthExpiredHandler(handler) {
  onAuthExpired = typeof handler === 'function' ? handler : null
}

async function silentRefresh() {
  if (!refreshInFlight) {
    refreshInFlight = fetch(`${BASE}/auth/refresh`, {
      method: 'POST',
      credentials: 'include',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({}),
    })
      .then(async (res) => {
        if (!res.ok) {
          accessToken = null
          if (onAuthExpired) onAuthExpired()
          return null
        }
        const data = await res.json()
        accessToken = data.access_token || null
        return data
      })
      .catch(() => {
        accessToken = null
        return null
      })
      .finally(() => {
        refreshInFlight = null
      })
  }
  return refreshInFlight
}

async function request(path, options = {}, _retried = false) {
  const isFormData = typeof FormData !== 'undefined' && options.body instanceof FormData
  const headers = isFormData
    ? { ...(options.headers || {}) }
    : { 'Content-Type': 'application/json', ...(options.headers || {}) }

  if (accessToken && !headers.Authorization) {
    headers.Authorization = `Bearer ${accessToken}`
  }

  const res = await fetch(`${BASE}${path}`, {
    ...options,
    credentials: 'include',
    headers,
  })

  if (res.status === 401 && !_retried && !path.startsWith('/auth/')) {
    const refreshed = await silentRefresh()
    if (refreshed?.access_token) {
      return request(path, options, true)
    }
  }

  if (!res.ok) {
    const body = await res.json().catch(() => ({}))
    const id = body.request_id ? ` · request ${body.request_id}` : ''
    const err = new Error(`${body.message || `Request failed (${res.status})`}${id}`)
    err.requestId = body.request_id || null
    err.status = res.status
    err.details = body.details || null
    throw err
  }
  return res.json()
}

function toQueryString(params = {}) {
  const qs = new URLSearchParams()
  Object.entries(params).forEach(([key, value]) => {
    if (value !== undefined && value !== null && value !== '' && value !== 'All' && value !== 'all') {
      qs.set(key, String(value))
    }
  })
  const str = qs.toString()
  return str ? `?${str}` : ''
}

export const api = {
  health: () => request('/health'),

  // Auth, sessions & security audit
  signup: async (payload) => {
    const data = await request('/auth/signup', { method: 'POST', body: JSON.stringify(payload) })
    setAccessToken(data.access_token)
    return data
  },
  login: async (payload) => {
    const data = await request('/auth/login', { method: 'POST', body: JSON.stringify(payload) })
    setAccessToken(data.access_token)
    return data
  },
  refresh: async () => {
    const data = await silentRefresh()
    return data
  },
  logout: async () => {
    try {
      await request('/auth/logout', { method: 'POST' })
    } finally {
      setAccessToken(null)
    }
  },
  logoutAll: async () => {
    try {
      return await request('/auth/logout-all', { method: 'POST' })
    } finally {
      setAccessToken(null)
    }
  },
  getMe: () => request('/auth/me'),
  updateMe: (payload) => request('/auth/me', { method: 'PATCH', body: JSON.stringify(payload) }),
  changePassword: (payload) => request('/auth/change-password', { method: 'POST', body: JSON.stringify(payload) }),
  listSessions: () => request('/auth/sessions'),
  revokeSession: (sessionId) => request(`/auth/sessions/${encodeURIComponent(sessionId)}`, { method: 'DELETE' }),
  listSecurityEvents: () => request('/auth/security-events'),
  claimLocalData: () => request('/auth/claim-local-data', { method: 'POST' }),

  // Catalog & Calculators
  listModels: (params = {}) => request(`/ev-models/${toQueryString(params)}`),
  compareModels: (payload) =>
    request('/ev-models/compare', { method: 'POST', body: JSON.stringify(payload) }),
  getCatalogFilters: (params = {}) => request(`/ev-models/filters${toQueryString(params)}`),
  getCatalogMeta: () => request('/ev-models/meta'),
  calculateTco: (payload) =>
    request('/tco/calculate', { method: 'POST', body: JSON.stringify(payload) }),
  estimateSoh: (payload) =>
    request('/soh/estimate', { method: 'POST', body: JSON.stringify(payload) }),
  importSohCsv: (file) => {
    const fd = new FormData()
    fd.append('file', file)
    return request('/soh/import-csv', { method: 'POST', body: fd })
  },
  estimateRange: (payload) =>
    request('/range/estimate', { method: 'POST', body: JSON.stringify(payload) }),
  planTrip: (payload) =>
    request('/range/trip-plan', { method: 'POST', body: JSON.stringify(payload) }),
  askPolicy: (payload) =>
    request('/policy/ask', { method: 'POST', body: JSON.stringify(payload) }),
  checkPolicyEligibility: (payload) =>
    request('/policy/eligibility', { method: 'POST', body: JSON.stringify(payload) }),
  listPolicyDocuments: () => request('/policy/documents'),
  getPolicyDocument: (filename) => request(`/policy/documents/${encodeURIComponent(filename)}`),
  listChargerCities: () => request('/chargers/cities'),
  getChargerConfig: () => request('/chargers/config'),
  geocodeLocation: (q) => request(`/chargers/geocode${toQueryString({ q })}`),
  findNearbyChargers: (params) => request(`/chargers/nearby${toQueryString(params)}`),
  recommend: (payload) =>
    request('/recommend/', { method: 'POST', body: JSON.stringify(payload) }),
  queryAgent: (payload) =>
    request('/agent/query', { method: 'POST', body: JSON.stringify(payload) }),
  confirmAgentDispatch: (payload) =>
    request('/agent/confirm-dispatch', { method: 'POST', body: JSON.stringify(payload) }),
  diagnoseVehicleImage: (file, note = '') => {
    const fd = new FormData()
    fd.append('file', file)
    if (note) fd.append('note', note)
    return request('/agent/diagnose-image', { method: 'POST', body: fd })
  },
  listAgentConversations: () => request('/agent/conversations'),
  getAgentConversation: (id) => request(`/agent/conversations/${encodeURIComponent(id)}`),
  deleteAgentConversation: (id) => request(`/agent/conversations/${encodeURIComponent(id)}`, { method: 'DELETE' }),
  listAgentTools: () => request('/agent/tools'),
  listScenarios: (tab) => request(`/scenarios/${toQueryString({ tab })}`),
  saveScenario: (payload) =>
    request('/scenarios/', { method: 'POST', body: JSON.stringify(payload) }),
  deleteScenario: (id) =>
    request(`/scenarios/${id}`, { method: 'DELETE' }),

  // Owner Garage & Issue Dispatch (authenticated)
  getMyVehicleConfig: () => request('/my-vehicle/config'),
  listMyVehicles: () => request('/my-vehicle/vehicles'),
  createMyVehicle: (payload) =>
    request('/my-vehicle/vehicles', { method: 'POST', body: JSON.stringify(payload) }),
  updateMyVehicle: (id, payload) =>
    request(`/my-vehicle/vehicles/${id}`, { method: 'PATCH', body: JSON.stringify(payload) }),
  deleteMyVehicle: (id) =>
    request(`/my-vehicle/vehicles/${id}`, { method: 'DELETE' }),
  listVehicleIssues: (vehicleId) => request(`/my-vehicle/vehicles/${vehicleId}/issues`),
  createVehicleIssue: (vehicleId, payload) =>
    request(`/my-vehicle/vehicles/${vehicleId}/issues`, { method: 'POST', body: JSON.stringify(payload) }),
  updateVehicleIssue: (issueId, payload) =>
    request(`/my-vehicle/issues/${issueId}`, { method: 'PATCH', body: JSON.stringify(payload) }),
  deleteVehicleIssue: (issueId) =>
    request(`/my-vehicle/issues/${issueId}`, { method: 'DELETE' }),
  uploadIssueAttachment: (issueId, file, caption = '') => {
    const fd = new FormData()
    fd.append('file', file)
    if (caption) fd.append('caption', caption)
    return request(`/my-vehicle/issues/${issueId}/attachments`, { method: 'POST', body: fd })
  },
  draftIssueMessage: (issueId, payload) =>
    request(`/my-vehicle/issues/${issueId}/draft-message`, { method: 'POST', body: JSON.stringify(payload) }),
  dispatchIssue: (issueId, payload) =>
    request(`/my-vehicle/issues/${issueId}/dispatch`, { method: 'POST', body: JSON.stringify(payload) }),
  issueExportUrl: (issueId, format = 'pdf', inline = false) =>
    `${BASE}/my-vehicle/issues/${issueId}/export${toQueryString({ format, inline: inline ? 'true' : undefined })}`,
  attachmentUrl: (attachmentId) => `${BASE}/my-vehicle/attachments/${attachmentId}`,
  explain: (payload) =>
    request('/chat/explain', { method: 'POST', body: JSON.stringify(payload) }),
}
