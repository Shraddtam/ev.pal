import { useEffect, useState } from 'react'
import { api } from '../api/client'
import { SkeletonPanel } from './DemoKit'
import { notifyError, notifyToast } from '../utils/scenarios'

const SAMPLE_PROMPTS = [
  'Compare 5-year TCO and highway range of Tata Nexon.ev vs MG Windsor EV in Pune.',
  'Recommend the best EV under ₹16L for 45 km/day in Delhi and list nearby fast chargers.',
  'Check my registered vehicle issues and prepare a service center report.',
]

export default function AgentDrawer({ open, onClose, workspaceMode }) {
  const [question, setQuestion] = useState('')
  const [conversationId, setConversationId] = useState(null)
  const [conversations, setConversations] = useState([])
  const [messages, setMessages] = useState([])
  const [latestResult, setLatestResult] = useState(null)
  const [loading, setLoading] = useState(false)
  const [confirming, setConfirming] = useState(false)
  const [confirmedDispatch, setConfirmedDispatch] = useState(null)
  const [diagResult, setDiagResult] = useState(null)
  const [diagLoading, setDiagLoading] = useState(false)
  const [error, setError] = useState(null)

  const refreshThreads = () => {
    api.listAgentConversations()
      .then(setConversations)
      .catch(() => {})
  }

  useEffect(() => {
    if (open) refreshThreads()
  }, [open])

  if (!open) return null

  const startNewChat = () => {
    setConversationId(null)
    setMessages([])
    setLatestResult(null)
    setConfirmedDispatch(null)
    setDiagResult(null)
    setError(null)
  }

  const loadThread = async (id) => {
    try {
      const detail = await api.getAgentConversation(id)
      setConversationId(detail.id)
      setMessages(detail.messages || [])
      setLatestResult(null)
      setConfirmedDispatch(null)
      setError(null)
    } catch (err) {
      notifyError(err, 'Could not load conversation.')
    }
  }

  const runQuery = async (q) => {
    const prompt = (q ?? question).trim()
    if (!prompt) return
    setLoading(true)
    setError(null)
    setConfirmedDispatch(null)
    try {
      const res = await api.queryAgent({
        question: prompt,
        context: { workspace_mode: workspaceMode },
        max_steps: 5,
        conversation_id: conversationId,
      })
      if (res.conversation_id) setConversationId(res.conversation_id)
      setLatestResult(res)
      setMessages((prev) => [
        ...prev,
        { id: `u-${Date.now()}`, role: 'user', content: prompt },
        {
          id: `a-${Date.now()}`,
          role: 'assistant',
          content: res.answer,
          specialist: res.specialist,
          tool_calls: res.tool_calls,
          grounding_report: res.grounding_report,
        },
      ])
      setQuestion('')
      refreshThreads()
    } catch (err) {
      setError(err.message)
      notifyError(err, 'Agent query failed.')
    } finally {
      setLoading(false)
    }
  }

  const handleConfirmDispatch = async (preview) => {
    setConfirming(true)
    try {
      const res = await api.confirmAgentDispatch({
        issue_id: preview.issue_id,
        channel: preview.channel,
        recipient_contact: preview.recipient_contact,
        recipient_name: preview.recipient_name || null,
        subject: preview.subject,
        message_body: preview.message_body,
      })
      setConfirmedDispatch(res)
      notifyToast({ type: 'success', message: `Dispatched issue #${preview.issue_id} via ${preview.channel}.` })
    } catch (err) {
      notifyError(err, 'Dispatch confirmation failed.')
    } finally {
      setConfirming(false)
    }
  }

  const handlePhotoDiagnosis = async (e) => {
    const file = e.target.files?.[0]
    e.target.value = ''
    if (!file) return
    setDiagLoading(true)
    setError(null)
    try {
      const res = await api.diagnoseVehicleImage(file, question.trim())
      setDiagResult(res)
      notifyToast({ type: 'info', message: 'Analyzed diagnostic photo.' })
    } catch (err) {
      notifyError(err, 'Photo diagnosis failed.')
    } finally {
      setDiagLoading(false)
    }
  }

  return (
    <div className="drawer-backdrop" onClick={onClose}>
      <aside className="drawer-panel wide" onClick={(e) => e.stopPropagation()} aria-label="EV Pal Agent">
        <div className="drawer-head">
          <div>
            <h3>✦ EV Pal Agent</h3>
            <p className="muted small-text">Multi-turn grounded assistant &amp; photo fault triage</p>
          </div>
          <div className="pill-row">
            <button type="button" className="button secondary" onClick={startNewChat}>New chat</button>
            <button type="button" className="button secondary" onClick={onClose}>Close</button>
          </div>
        </div>

        {conversations.length > 0 && (
          <div className="pill-row">
            <select
              aria-label="Past conversations"
              value={conversationId || ''}
              onChange={(e) => (e.target.value ? loadThread(e.target.value) : startNewChat())}
            >
              <option value="">Current / New conversation</option>
              {conversations.map((c) => (
                <option key={c.id} value={c.id}>{c.title}</option>
              ))}
            </select>
          </div>
        )}

        <form onSubmit={(e) => { e.preventDefault(); runQuery() }} className="qa-form">
          <input
            type="text"
            placeholder="Ask a question or describe a fault…"
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
          />
          <label className="button secondary" title="Upload dashboard warning or charger error photo">
            📷 Photo
            <input type="file" accept="image/*" hidden onChange={handlePhotoDiagnosis} />
          </label>
          <button type="submit" disabled={loading || question.trim().length < 3}>
            {loading ? 'Working…' : 'Ask'}
          </button>
        </form>

        <div className="sample-questions">
          {SAMPLE_PROMPTS.map((p) => (
            <button key={p} type="button" className="chip" onClick={() => runQuery(p)}>
              {p}
            </button>
          ))}
        </div>

        {error && <p className="error">{error}</p>}
        {(loading || diagLoading) && <SkeletonPanel cards={2} />}

        {diagResult && !diagLoading && (
          <div className="result-panel form-stack">
            <div className="saved-item-head">
              <strong>Photo Fault Triage</strong>
              <span className={`rule-badge ${diagResult.diagnosis.safe_to_drive ? 'eligible' : 'ineligible'}`}>
                {diagResult.diagnosis.safe_to_drive ? 'Safe to drive cautiously' : 'Do not drive — service needed'}
              </span>
            </div>
            <p className="small-text"><strong>Observed:</strong> {diagResult.observed_summary}</p>
            <p className="small-text"><strong>Recommended action:</strong> {diagResult.diagnosis.guidance}</p>
            {diagResult.manual_references?.length > 0 && (
              <p className="muted small-text">
                Manual match: <strong>{diagResult.manual_references[0].source_document}</strong>
              </p>
            )}
          </div>
        )}

        {messages.length > 0 && (
          <div className="saved-list">
            {messages.map((m) => (
              <div key={m.id} className="saved-item">
                <div className="saved-item-head">
                  <span className={`rule-badge ${m.role === 'user' ? 'advisory' : 'eligible'}`}>
                    {m.role === 'user' ? 'You' : (m.specialist || 'agent').replaceAll('_', ' ')}
                  </span>
                  {m.grounding_report && (
                    <small className="muted">
                      {m.grounding_report.grounded ? '✓ Numbers verified' : '⚠ Check rounding'}
                    </small>
                  )}
                </div>
                <div className="qa-answer" style={{ marginTop: '0.35rem' }}>{m.content}</div>
              </div>
            ))}
          </div>
        )}

        {latestResult && !loading && (
          <div className="form-stack">
            {latestResult.structured_results?.dispatch_vehicle_issue?.map((d, idx) => (
              <div key={idx} className="result-panel form-stack">
                {d.status === 'awaiting_confirmation' ? (
                  <>
                    <div className="saved-item-head">
                      <strong>Confirm Service Dispatch (Issue #{d.issue_id})</strong>
                      <span className="rule-badge advisory">{d.channel}</span>
                    </div>
                    <p className="small-text"><strong>To:</strong> {d.recipient_contact}</p>
                    <p className="small-text"><strong>Subject:</strong> {d.subject}</p>
                    <p className="muted small-text">{d.message_body}</p>
                    <div className="pill-row">
                      <button
                        type="button"
                        className="button primary"
                        disabled={confirming}
                        onClick={() => handleConfirmDispatch(d)}
                      >
                        {confirming ? 'Sending…' : 'Confirm & Send'}
                      </button>
                      {d.export_pdf_url && (
                        <a className="button secondary" style={{ textDecoration: 'none' }} href={d.export_pdf_url}>
                          Download PDF
                        </a>
                      )}
                    </div>
                  </>
                ) : (
                  <div className="pill-row">
                    {d.action_url && (
                      <a className="button primary" style={{ textDecoration: 'none' }} href={d.action_url} target="_blank" rel="noreferrer">
                        Open Prepared Dispatch ({d.channel}) ↗
                      </a>
                    )}
                    {d.export_pdf_url && (
                      <a className="button secondary" style={{ textDecoration: 'none' }} href={d.export_pdf_url}>
                        Download Issue PDF
                      </a>
                    )}
                  </div>
                )}
              </div>
            ))}

            {confirmedDispatch && (
              <div className="result-panel">
                <p className="small-text"><strong>Dispatch Result:</strong> {confirmedDispatch.instructions}</p>
                {confirmedDispatch.action_url && (
                  <a className="button primary spaced-top" style={{ display: 'inline-block', textDecoration: 'none' }} href={confirmedDispatch.action_url} target="_blank" rel="noreferrer">
                    Open {confirmedDispatch.dispatch?.channel} ↗
                  </a>
                )}
              </div>
            )}

            {latestResult.tool_calls?.length > 0 && (
              <details className="subform">
                <summary>Executed deterministic tools ({latestResult.tool_calls.length})</summary>
                <div className="saved-list">
                  {latestResult.tool_calls.map((tc, idx) => (
                    <div key={idx} className="saved-item">
                      <div className="saved-item-head">
                        <span className={`rule-badge ${tc.ok ? 'eligible' : 'ineligible'}`}>{tc.tool}</span>
                        <strong>{tc.summary}</strong>
                        <small className="muted">{tc.duration_ms} ms</small>
                      </div>
                      <small className="muted">Args: {JSON.stringify(tc.args)}</small>
                    </div>
                  ))}
                </div>
              </details>
            )}
          </div>
        )}
      </aside>
    </div>
  )
}
