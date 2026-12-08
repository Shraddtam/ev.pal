import { useEffect, useState } from 'react'
import { api } from '../api/client'
import { ConfidenceBadge, Copilot, Field, FormActions, SkeletonPanel } from '../components/DemoKit'
import { notifyError, saveScenario } from '../utils/scenarios'

const inr = (n) => `₹${Math.round(n).toLocaleString('en-IN')}`
const STATES = ['Delhi', 'Maharashtra', 'Gujarat', 'Karnataka', 'Tamil Nadu', 'Other']
const SAMPLE_QUESTIONS = [
  'What is the FAME-II scheme?',
  "What is Karnataka's approach to EV policy?",
  'What are public charging standards in India?',
  'Do EVs get road tax exemptions?',
]

const initialEligibility = {
  model_id: '',
  state: 'Delhi',
  vehicle_type: 'car',
  body_type: 'Hatchback',
  buyer_category: 'individual',
  ex_showroom_price_inr: 799000,
  battery_kwh: 24,
  has_old_vehicle_to_scrap: false,
}

export default function PolicyPage() {
  const [models, setModels] = useState([])
  const [eligForm, setEligForm] = useState(initialEligibility)
  const [eligResult, setEligResult] = useState(null)
  const [eligError, setEligError] = useState(null)
  const [eligLoading, setEligLoading] = useState(false)

  const [question, setQuestion] = useState('')
  const [stateFilter, setStateFilter] = useState('All')
  const [collection, setCollection] = useState('policy')
  const [rerank, setRerank] = useState(false)
  const [synthesize, setSynthesize] = useState(false)
  const [qaResult, setQaResult] = useState(null)
  const [qaError, setQaError] = useState(null)
  const [qaLoading, setQaLoading] = useState(false)
  const [docLibrary, setDocLibrary] = useState({ documents: [], official_portals: [] })
  const [activeDoc, setActiveDoc] = useState(null)

  useEffect(() => {
    api.listModels().then(setModels).catch(() => {})
    api.listPolicyDocuments().then(setDocLibrary).catch(() => {})
  }, [])

  const openDocument = async (filename) => {
    if (!filename) return
    const base = String(filename).split(/[\\/]/).pop()
    if (!base) return
    try {
      const doc = await api.getPolicyDocument(base)
      setActiveDoc(doc)
    } catch (err) {
      notifyError(err, 'Could not load policy document.')
    }
  }

  const extractMdFilename = (ref) => {
    const m = String(ref || '').match(/([A-Za-z0-9_.-]+\.md)/)
    return m ? m[1] : null
  }

  const updateElig = (e) => {
    const { name, value, type, checked } = e.target
    if (type === 'checkbox') {
      setEligForm((f) => ({ ...f, [name]: checked }))
      return
    }
    if (name === 'model_id') {
      const m = models.find((item) => item.id === value)
      setEligForm((f) => ({
        ...f,
        model_id: value,
        vehicle_type: m?.vehicle_type || f.vehicle_type,
        body_type: m?.body_type || f.body_type,
        ex_showroom_price_inr: m?.price_inr ?? f.ex_showroom_price_inr,
        battery_kwh: m?.battery_kwh ?? f.battery_kwh,
      }))
      return
    }
    setEligForm((f) => ({
      ...f,
      [name]: ['ex_showroom_price_inr', 'battery_kwh'].includes(name) ? Number(value) : value,
    }))
  }

  const eligErrors = {}
  if (Number(eligForm.ex_showroom_price_inr) <= 0) eligErrors.ex_showroom_price_inr = 'Must be > ₹0'
  if (Number(eligForm.battery_kwh) <= 0) eligErrors.battery_kwh = 'Must be > 0 kWh'
  const hasEligErrors = Object.keys(eligErrors).length > 0

  const checkEligibility = async (e) => {
    e.preventDefault()
    if (hasEligErrors) return
    setEligLoading(true)
    setEligError(null)
    try {
      const payload = {
        ...eligForm,
        model_id: eligForm.model_id || null,
        ex_showroom_price_inr: Number(eligForm.ex_showroom_price_inr),
        battery_kwh: Number(eligForm.battery_kwh),
      }
      setEligResult(await api.checkPolicyEligibility(payload))
    } catch (err) {
      setEligError(err.message)
      notifyError(err)
    } finally {
      setEligLoading(false)
    }
  }

  const ask = async (q) => {
    setQaLoading(true)
    setQaError(null)
    setQaResult(null)
    try {
      setQaResult(await api.askPolicy({
        question: q,
        top_k: 3,
        state_filter: stateFilter === 'All' ? null : stateFilter,
        collection,
        rerank,
        synthesize,
      }))
    } catch (err) {
      setQaError(err.message)
      notifyError(err)
    } finally {
      setQaLoading(false)
    }
  }

  const handleQaSubmit = (e) => {
    e.preventDefault()
    if (question.trim()) ask(question.trim())
  }

  return (
    <section className="page">
      <div className="page-title">
        <div>
          <p className="eyebrow">Policy & incentives</p>
          <h2>Rule-based eligibility & policy library</h2>
        </div>
        <ConfidenceBadge type="Demo" />
      </div>

      <p className="disclaimer">
        Both the eligibility checker and policy search run deterministically over EV Pal’s illustrative demo dataset
        (see data/tco_assumptions.json and data/policy_corpus/). Confirm current subsidies and RTO exemptions with
        official state/central notifications before purchasing.
      </p>

      <div className="panel form-stack">
        <h3>Structured incentive eligibility checker</h3>
        <form onSubmit={checkEligibility} className="form-stack">
          <div className="form-grid">
            <Field label="Prefill from catalog (opt.)">
              <select name="model_id" value={eligForm.model_id} onChange={updateElig}>
                <option value="">Custom vehicle inputs</option>
                {models.map((m) => <option key={m.id} value={m.id}>{m.make} {m.model}</option>)}
              </select>
            </Field>
            <Field label="State">
              <select name="state" value={eligForm.state} onChange={updateElig}>
                {STATES.map((s) => <option key={s}>{s}</option>)}
              </select>
            </Field>
            <Field label="Vehicle type">
              <select name="vehicle_type" value={eligForm.vehicle_type} onChange={updateElig}>
                <option value="car">Car (4W)</option>
                <option value="two_wheeler">Two-wheeler (2W)</option>
                <option value="three_wheeler">Three-wheeler (3W)</option>
              </select>
            </Field>
            <Field label="Body / segment">
              <select name="body_type" value={eligForm.body_type} onChange={updateElig}>
                <option value="Hatchback">Hatchback</option>
                <option value="SUV">SUV</option>
                <option value="Sedan">Sedan</option>
                <option value="Scooter">Scooter</option>
                <option value="Motorcycle">Motorcycle</option>
              </select>
            </Field>
            <Field label="Buyer category">
              <select name="buyer_category" value={eligForm.buyer_category} onChange={updateElig}>
                <option value="individual">Individual / private</option>
                <option value="commercial">Commercial</option>
                <option value="fleet">Fleet operator</option>
              </select>
            </Field>
            <Field label="Ex-showroom price (₹)" error={eligErrors.ex_showroom_price_inr}>
              <input type="number" name="ex_showroom_price_inr" min="1" step="10000" value={eligForm.ex_showroom_price_inr} onChange={updateElig} />
            </Field>
            <Field label="Battery pack (kWh)" error={eligErrors.battery_kwh}>
              <input type="number" name="battery_kwh" min="0.5" max="300" step="0.5" value={eligForm.battery_kwh} onChange={updateElig} />
            </Field>
            <label className="checkbox-field">
              <input type="checkbox" name="has_old_vehicle_to_scrap" checked={eligForm.has_old_vehicle_to_scrap} onChange={updateElig} />
              <span>Retiring / scrapping old ICE vehicle</span>
            </label>
          </div>
          <FormActions
            submitLabel="Check eligibility"
            loading={eligLoading}
            disabled={hasEligErrors}
            onReset={() => { setEligForm(initialEligibility); setEligResult(null); setEligError(null) }}
            onSave={() => saveScenario('PolicyEligibility', eligForm, eligResult, 'policy')}
          />
        </form>

        {eligError && <p className="error">Error: {eligError}</p>}
        {eligLoading && <SkeletonPanel cards={3} />}

        {eligResult && (
          <div className="elig-results">
            <div className="metric-grid">
              <div>
                <small>Central subsidy (demo)</small>
                <b>{inr(eligResult.central_subsidy_inr)}</b>
                <span>{eligResult.eligible_central ? 'Eligible under demo rule' : 'Not eligible under demo rule'}</span>
              </div>
              <div>
                <small>{eligResult.state} subsidy (demo)</small>
                <b>{inr(eligResult.state_subsidy_inr)}</b>
                <span>{eligResult.eligible_state ? 'State top-up in demo data' : 'No flat state subsidy in demo data'}</span>
              </div>
              <div>
                <small>Effective price after subsidy</small>
                <b>{inr(eligResult.effective_price_after_subsidy_inr)}</b>
                <span>Total demo subsidy: {inr(eligResult.total_estimated_subsidy_inr)}</span>
              </div>
            </div>

            <div className="rules-list">
              {eligResult.rules_evaluated.map((rule, idx) => {
                const mdFile = extractMdFilename(rule.source_reference)
                return (
                  <div key={idx} className={`rule-card status-${rule.status}`}>
                    <div className="rule-head">
                      <strong>{rule.rule_name}</strong>
                      <span className={`rule-badge ${rule.status}`}>{rule.status}</span>
                    </div>
                    <p>{rule.reason}</p>
                    <div className="rule-foot">
                      <small className="muted">Source: {rule.source_reference}</small>
                      {mdFile && (
                        <button type="button" className="link-button" onClick={() => openDocument(mdFile)}>
                          Read document
                        </button>
                      )}
                    </div>
                  </div>
                )
              })}
            </div>

            <Copilot tab="policy" context={{ mode: 'eligibility', inputs: eligForm, computed_result: eligResult }} />
          </div>
        )}
      </div>

      <div className="panel form-stack">
        <h3>Search policy &amp; EV manuals (hybrid RRF + dense RAG)</h3>
        <form onSubmit={handleQaSubmit} className="qa-form">
          <input
            type="text"
            placeholder={collection === 'manuals' ? 'Ask about warning lights or charging errors…' : 'Ask a question about EV policy…'}
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
          />
          <select aria-label="Knowledge collection" value={collection} onChange={(e) => setCollection(e.target.value)}>
            <option value="policy">EV Policies</option>
            <option value="manuals">OEM Manuals &amp; Faults</option>
            <option value="all">All Docs</option>
          </select>
          <select aria-label="Filter by state" value={stateFilter} onChange={(e) => setStateFilter(e.target.value)}>
            <option value="All">All states</option>
            {STATES.map((s) => <option key={s} value={s}>{s}</option>)}
          </select>
          <button type="submit" disabled={qaLoading || !question.trim()}>
            {qaLoading ? 'Searching…' : 'Ask'}
          </button>
        </form>
        <div className="pill-row">
          <label className="checkbox-field">
            <input type="checkbox" checked={rerank} onChange={(e) => setRerank(e.target.checked)} />
            <span>LLM re-rank top 10 → 3</span>
          </label>
          <label className="checkbox-field">
            <input type="checkbox" checked={synthesize} onChange={(e) => setSynthesize(e.target.checked)} />
            <span>Summarize with inline citations (Gemini)</span>
          </label>
        </div>

        <div className="sample-questions">
          {SAMPLE_QUESTIONS.map((q) => (
            <button key={q} type="button" className="chip" onClick={() => { setQuestion(q); ask(q) }}>
              {q}
            </button>
          ))}
        </div>

        {qaError && <p className="error">Error: {qaError}</p>}
        {qaLoading && <SkeletonPanel cards={2} />}

        {qaResult && (
          <div className="qa-result inner">
            <p className="qa-answer">{qaResult.answer}</p>
            {qaResult.sources.length > 0 && (
              <div className="qa-sources">
                <strong>Sources:</strong>
                {qaResult.sources.map((s, i) => (
                  <div key={i} className="qa-source">
                    <span className="qa-source-title">{s.source_document}</span>
                    <span className="qa-source-meta">
                      last verified {s.last_verified} · relevance {s.relevance_score}
                      {s.source_filename && (
                        <>
                          {' · '}
                          <button type="button" className="link-button" onClick={() => openDocument(s.source_filename)}>
                            Read full doc
                          </button>
                        </>
                      )}
                    </span>
                  </div>
                ))}
              </div>
            )}
            <Copilot tab="policy" context={{ question: qaResult.query, retrieved_answer: qaResult.answer, sources: qaResult.sources }} />
          </div>
        )}
      </div>

      <div className="two-col-panels">
        <div className="panel form-stack">
          <h3>Sample policy documents (local corpus)</h3>
          <div className="saved-list">
            {docLibrary.documents.map((doc) => (
              <div key={doc.filename} className="saved-item">
                <div className="saved-item-head">
                  <strong>{doc.title}</strong>
                  <button type="button" className="chip" onClick={() => openDocument(doc.filename)}>Open</button>
                </div>
                <small className="muted">{doc.filename} · verified {doc.last_verified}</small>
              </div>
            ))}
          </div>
        </div>

        <div className="panel form-stack">
          <h3>Official government & regulatory portals</h3>
          <div className="saved-list">
            {docLibrary.official_portals.map((p) => (
              <div key={p.url} className="saved-item">
                <div className="saved-item-head">
                  <span className="rule-badge advisory">{p.category}</span>
                  <strong>{p.title}</strong>
                </div>
                <p className="muted" style={{ margin: '0.2rem 0', fontSize: '0.78rem' }}>{p.description}</p>
                <div className="doc-links">
                  <a href={p.url} target="_blank" rel="noreferrer">{p.url} ↗</a>
                </div>
              </div>
            ))}
          </div>
        </div>
      </div>

      {activeDoc && (
        <div className="drawer-backdrop" onClick={() => setActiveDoc(null)}>
          <aside className="drawer-panel" onClick={(e) => e.stopPropagation()} aria-label="Policy document viewer">
            <div className="drawer-head">
              <h3>{activeDoc.title}</h3>
              <button type="button" className="button secondary" onClick={() => setActiveDoc(null)}>Close</button>
            </div>
            <small className="muted">{activeDoc.filename} · last verified {activeDoc.last_verified}</small>
            {activeDoc.disclaimer && <p className="disclaimer">{activeDoc.disclaimer}</p>}
            <pre className="doc-viewer-text">{activeDoc.content}</pre>
          </aside>
        </div>
      )}
    </section>
  )
}
