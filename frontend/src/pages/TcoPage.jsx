import { useEffect, useState } from 'react'
import { api } from '../api/client'
import { ConfidenceBadge, Copilot, Field, FormActions, SkeletonPanel } from '../components/DemoKit'
import { notifyError, saveScenario } from '../utils/scenarios'

const inr = (n) => `₹${Math.round(n).toLocaleString('en-IN')}`
const STATES = ['Delhi', 'Maharashtra', 'Gujarat', 'Karnataka', 'Tamil Nadu', 'Other']

const initial = {
  model_id: '',
  annual_km: 12000,
  state: 'Delhi',
  payment_mode: 'cash',
  ownership_years: 5,
  home_tariff_inr_per_kwh: 8,
  public_tariff_inr_per_kwh: 18,
  home_charging_share_pct: 80,
  loan_down_payment_pct: 20,
  loan_interest_rate_pct: 9.5,
  loan_tenure_years: 5,
  resale_mode: 'auto',
  annual_resale_depreciation_pct: 12,
  custom_resale_pct: 40,
  custom_resale_inr: '',
  include_ice_comparison: true,
  ice_vehicle_price_inr: '',
  ice_mileage_km_per_litre: 16,
  fuel_price_inr_per_litre: 105,
  ice_annual_maintenance_pct: 2.5,
}

function BreakEvenChart({ points }) {
  if (!points || points.length < 2) return null
  const width = 560
  const height = 210
  const pad = { top: 18, right: 20, bottom: 28, left: 66 }
  const innerW = width - pad.left - pad.right
  const innerH = height - pad.top - pad.bottom

  const allVals = points.flatMap((p) => [p.ev_cumulative_outlay_inr, p.ice_cumulative_outlay_inr])
  const minVal = Math.min(...allVals)
  const maxVal = Math.max(...allVals, minVal + 1)
  const maxYear = Math.max(...points.map((p) => p.year), 1)

  const x = (yr) => pad.left + (yr / maxYear) * innerW
  const y = (val) => pad.top + innerH - ((val - minVal) / (maxVal - minVal)) * innerH

  const evPath = points.map((p, idx) => `${idx === 0 ? 'M' : 'L'}${x(p.year).toFixed(1)},${y(p.ev_cumulative_outlay_inr).toFixed(1)}`).join(' ')
  const icePath = points.map((p, idx) => `${idx === 0 ? 'M' : 'L'}${x(p.year).toFixed(1)},${y(p.ice_cumulative_outlay_inr).toFixed(1)}`).join(' ')

  return (
    <div className="chart-wrap">
      <svg viewBox={`0 0 ${width} ${height}`} className="tco-chart" role="img" aria-label="Cumulative EV vs ICE outlay curve">
        <line x1={pad.left} y1={pad.top} x2={pad.left} y2={height - pad.bottom} stroke="currentColor" strokeOpacity="0.2" />
        <line x1={pad.left} y1={height - pad.bottom} x2={width - pad.right} y2={height - pad.bottom} stroke="currentColor" strokeOpacity="0.2" />
        <path d={evPath} fill="none" stroke="#067a68" strokeWidth="2.8" />
        <path d={icePath} fill="none" stroke="#d97706" strokeWidth="2.8" strokeDasharray="6 4" />
        {points.map((p) => (
          <g key={p.year}>
            <circle cx={x(p.year)} cy={y(p.ev_cumulative_outlay_inr)} r="3.4" fill="#067a68" />
            <circle cx={x(p.year)} cy={y(p.ice_cumulative_outlay_inr)} r="3.4" fill="#d97706" />
            <text x={x(p.year)} y={height - 8} textAnchor="middle" fontSize="10" fill="currentColor" opacity="0.7">Yr {p.year}</text>
          </g>
        ))}
        <text x={pad.left - 8} y={pad.top + 8} textAnchor="end" fontSize="10" fill="currentColor" opacity="0.7">₹{(maxVal / 100000).toFixed(1)}L</text>
        <text x={pad.left - 8} y={height - pad.bottom} textAnchor="end" fontSize="10" fill="currentColor" opacity="0.7">₹{(minVal / 100000).toFixed(1)}L</text>
      </svg>
      <div className="chart-legend">
        <span><i className="dot ev" /> EV cumulative outlay</span>
        <span><i className="dot ice" /> ICE cumulative outlay</span>
      </div>
    </div>
  )
}

export default function TcoPage() {
  const [models, setModels] = useState([])
  const [form, setForm] = useState(initial)
  const [result, setResult] = useState(null)
  const [error, setError] = useState(null)
  const [loading, setLoading] = useState(false)

  useEffect(() => {
    api.listModels()
      .then((data) => {
        setModels(data)
        const first = data[0]
        if (first) {
          setForm((f) => ({
            ...f,
            model_id: first.id,
            ice_mileage_km_per_litre: first.vehicle_type === 'two_wheeler' ? 45 : 16,
          }))
        }
      })
      .catch((e) => setError(e.message))
  }, [])

  const numericFields = new Set([
    'annual_km', 'ownership_years', 'home_tariff_inr_per_kwh', 'public_tariff_inr_per_kwh',
    'home_charging_share_pct', 'loan_down_payment_pct', 'loan_interest_rate_pct',
    'loan_tenure_years', 'annual_resale_depreciation_pct', 'custom_resale_pct',
    'ice_mileage_km_per_litre', 'fuel_price_inr_per_litre', 'ice_annual_maintenance_pct',
  ])

  const update = (e) => {
    const { name, value, type, checked } = e.target
    if (type === 'checkbox') {
      setForm((f) => ({ ...f, [name]: checked }))
      return
    }
    if (name === 'model_id') {
      const found = models.find((m) => m.id === value)
      setForm((f) => ({
        ...f,
        model_id: value,
        ice_mileage_km_per_litre: found?.vehicle_type === 'two_wheeler' ? 45 : 16,
      }))
      return
    }
    setForm((f) => ({ ...f, [name]: numericFields.has(name) ? Number(value) : value }))
  }

  const fieldErrors = {}
  if (Number(form.annual_km) <= 0) fieldErrors.annual_km = 'Must be > 0 km'
  if (Number(form.home_tariff_inr_per_kwh) < 0) fieldErrors.home_tariff_inr_per_kwh = 'Cannot be negative'
  if (Number(form.public_tariff_inr_per_kwh) < 0) fieldErrors.public_tariff_inr_per_kwh = 'Cannot be negative'
  const hasValidationErrors = Object.keys(fieldErrors).length > 0

  const submit = async (e) => {
    e.preventDefault()
    if (hasValidationErrors) return
    setLoading(true)
    setError(null)
    try {
      const payload = {
        model_id: form.model_id,
        annual_km: Number(form.annual_km),
        state: form.state,
        payment_mode: form.payment_mode,
        ownership_years: Number(form.ownership_years),
        home_tariff_inr_per_kwh: Number(form.home_tariff_inr_per_kwh),
        public_tariff_inr_per_kwh: Number(form.public_tariff_inr_per_kwh),
        home_charging_share_pct: Number(form.home_charging_share_pct),
        loan_down_payment_pct: form.payment_mode === 'loan' ? Number(form.loan_down_payment_pct) : null,
        loan_interest_rate_pct: form.payment_mode === 'loan' ? Number(form.loan_interest_rate_pct) : null,
        loan_tenure_years: form.payment_mode === 'loan' ? Number(form.loan_tenure_years) : null,
        resale_mode: form.resale_mode,
        annual_resale_depreciation_pct: form.resale_mode === 'auto' ? Number(form.annual_resale_depreciation_pct) : null,
        custom_resale_pct: form.resale_mode === 'custom_pct' ? Number(form.custom_resale_pct) : null,
        custom_resale_inr: form.resale_mode === 'custom_value' && form.custom_resale_inr !== '' ? Number(form.custom_resale_inr) : null,
        include_ice_comparison: form.include_ice_comparison,
        ice_vehicle_price_inr: form.ice_vehicle_price_inr === '' ? null : Number(form.ice_vehicle_price_inr),
        ice_mileage_km_per_litre: Number(form.ice_mileage_km_per_litre),
        fuel_price_inr_per_litre: Number(form.fuel_price_inr_per_litre),
        ice_annual_maintenance_pct: Number(form.ice_annual_maintenance_pct),
      }
      setResult(await api.calculateTco(payload))
    } catch (err) {
      setError(err.message)
      notifyError(err)
    } finally {
      setLoading(false)
    }
  }

  const maxKmTco = result?.sensitivity?.by_annual_km
    ? Math.max(...result.sensitivity.by_annual_km.flatMap((p) => [p.ev_tco_inr, p.ice_tco_inr || 0]), 1)
    : 1
  const selectedModel = models.find((m) => m.id === form.model_id)

  return (
    <section className="page">
      <div className="page-title">
        <div>
          <p className="eyebrow">Ownership planner</p>
          <h2>See the cost beyond the sticker price</h2>
        </div>
        <ConfidenceBadge type="Estimated" />
      </div>

      <form onSubmit={submit} className="panel form-stack">
        <div className="form-grid">
          <Field label="Vehicle" hint="4-Wheelers and 2-Wheelers">
            <select name="model_id" value={form.model_id} onChange={update}>
              <optgroup label="4-Wheelers (Cars)">
                {models.filter((m) => m.vehicle_type === 'car').map((m) => (
                  <option key={m.id} value={m.id}>{m.make} {m.model}</option>
                ))}
              </optgroup>
              <optgroup label="2-Wheelers (Scooters & Bikes)">
                {models.filter((m) => m.vehicle_type === 'two_wheeler').map((m) => (
                  <option key={m.id} value={m.id}>{m.make} {m.model}</option>
                ))}
              </optgroup>
            </select>
          </Field>
          <Field label="State" hint="Used for illustrative subsidy">
            <select name="state" value={form.state} onChange={update}>
              {STATES.map((s) => <option key={s}>{s}</option>)}
            </select>
          </Field>
          <Field label="Annual distance (km)" error={fieldErrors.annual_km}>
            <input name="annual_km" type="number" min="100" step="500" value={form.annual_km} onChange={update} />
          </Field>
          <Field label="Ownership (years)">
            <select name="ownership_years" value={form.ownership_years} onChange={update}>
              {[3, 5, 7, 8, 10].map((n) => <option key={n} value={n}>{n}</option>)}
            </select>
          </Field>
          <Field label="Payment mode">
            <select name="payment_mode" value={form.payment_mode} onChange={update}>
              <option value="cash">Cash</option>
              <option value="loan">Loan</option>
            </select>
          </Field>
        </div>

        <details className="subform" open>
          <summary>Charging tariffs & home/public mix</summary>
          <div className="form-grid">
            <Field label={`Home charging share (${form.home_charging_share_pct}%)`}>
              <input name="home_charging_share_pct" type="range" min="0" max="100" value={form.home_charging_share_pct} onChange={update} />
            </Field>
            <Field label="Home tariff (₹/kWh)">
              <input name="home_tariff_inr_per_kwh" type="number" step="0.5" min="0" max="50" value={form.home_tariff_inr_per_kwh} onChange={update} />
            </Field>
            <Field label="Public DC tariff (₹/kWh)">
              <input name="public_tariff_inr_per_kwh" type="number" step="0.5" min="0" max="80" value={form.public_tariff_inr_per_kwh} onChange={update} />
            </Field>
          </div>
        </details>

        {form.payment_mode === 'loan' && (
          <details className="subform" open>
            <summary>Loan financing details</summary>
            <div className="form-grid">
              <Field label="Down payment (%)">
                <input name="loan_down_payment_pct" type="number" min="0" max="90" step="1" value={form.loan_down_payment_pct} onChange={update} />
              </Field>
              <Field label="Interest rate (% p.a.)">
                <input name="loan_interest_rate_pct" type="number" min="0" max="30" step="0.25" value={form.loan_interest_rate_pct} onChange={update} />
              </Field>
              <Field label="Loan tenure (years)">
                <input name="loan_tenure_years" type="number" min="1" max="15" value={form.loan_tenure_years} onChange={update} />
              </Field>
            </div>
          </details>
        )}

        <details className="subform">
          <summary>Resale & ICE petrol/diesel comparison</summary>
          <div className="form-grid">
            <Field label="Resale method">
              <select name="resale_mode" value={form.resale_mode} onChange={update}>
                <option value="auto">Straight-line depreciation</option>
                <option value="custom_pct">Custom % of price</option>
                <option value="custom_value">Custom resale (₹)</option>
              </select>
            </Field>
            {form.resale_mode === 'auto' && (
              <Field label="Annual depreciation (%)">
                <input name="annual_resale_depreciation_pct" type="number" min="0" max="40" step="0.5" value={form.annual_resale_depreciation_pct} onChange={update} />
              </Field>
            )}
            {form.resale_mode === 'custom_pct' && (
              <Field label="Resale value (% of sticker)">
                <input name="custom_resale_pct" type="number" min="0" max="100" value={form.custom_resale_pct} onChange={update} />
              </Field>
            )}
            {form.resale_mode === 'custom_value' && (
              <Field label="Custom resale (₹)">
                <input name="custom_resale_inr" type="number" min="0" step="10000" value={form.custom_resale_inr} onChange={update} />
              </Field>
            )}
            <label className="checkbox-field">
              <input name="include_ice_comparison" type="checkbox" checked={form.include_ice_comparison} onChange={update} />
              <span>Compare vs ICE equivalent</span>
            </label>
            {form.include_ice_comparison && (
              <>
                <Field label="ICE price (₹, opt.)" hint="Leave blank for segment proxy">
                  <input name="ice_vehicle_price_inr" type="number" min="0" step="25000" placeholder="Auto (~78%)" value={form.ice_vehicle_price_inr} onChange={update} />
                </Field>
                <Field label="ICE mileage (km/L)">
                  <input name="ice_mileage_km_per_litre" type="number" min="1" max="120" step="0.5" value={form.ice_mileage_km_per_litre} onChange={update} />
                </Field>
                <Field label="Fuel price (₹/L)">
                  <input name="fuel_price_inr_per_litre" type="number" min="1" max="300" step="1" value={form.fuel_price_inr_per_litre} onChange={update} />
                </Field>
                <Field label="ICE maintenance (% / yr)">
                  <input name="ice_annual_maintenance_pct" type="number" min="0" max="20" step="0.25" value={form.ice_annual_maintenance_pct} onChange={update} />
                </Field>
              </>
            )}
          </div>
        </details>

        <FormActions
          submitLabel="Calculate cost"
          loading={loading}
          disabled={!form.model_id || hasValidationErrors}
          onReset={() => { setForm({ ...initial, model_id: models[0]?.id || '' }); setResult(null); setError(null) }}
          onSave={() => saveScenario('TCO', form, result, 'tco')}
        />
      </form>

      {error && <p className="error">{error}</p>}
      {loading && <SkeletonPanel cards={3} />}

      {result && (
        <>
          <div className="metric-grid">
            <div>
              <small>Total ownership cost</small>
              <b>{inr(result.total_cost_of_ownership_inr)}</b>
              <span>{result.ownership_years} year estimate</span>
            </div>
            <div>
              <small>Cost per km</small>
              <b>₹{result.cost_per_km_inr.toFixed(2)}</b>
              <span>effective tariff ₹{result.effective_tariff_inr_per_kwh}/kWh</span>
            </div>
            <div>
              <small>Monthly ownership cost</small>
              <b>{inr(result.monthly_cost_inr)}</b>
              <span>calculated estimate</span>
            </div>
          </div>

          <div className="result-panel">
            <h3>Cost breakdown</h3>
            <div className="cost-line"><span>Sticker price minus subsidies ({inr(result.total_subsidy_inr)})</span><b>{inr(result.effective_purchase_price_inr)}</b></div>
            <div className="cost-line"><span>Charging (Home {inr(result.home_charging_cost_total_inr)} + Public {inr(result.public_charging_cost_total_inr)})</span><b>{inr(result.running_cost_total_inr)}</b></div>
            <div className="cost-line"><span>Maintenance & insurance</span><b>{inr(result.maintenance_cost_total_inr + result.insurance_cost_total_inr)}</b></div>
            {result.loan && (
              <div className="cost-line">
                <span>Loan interest (EMI {inr(result.loan.monthly_emi_inr)}/mo · {result.loan.interest_rate_pct}% · {result.loan.tenure_years} yr)</span>
                <b>{inr(result.loan.total_interest_inr)}</b>
              </div>
            )}
            <div className="cost-line"><span>Estimated resale value</span><b>−{inr(result.resale_value_inr)}</b></div>
            <div className="cost-line total"><span>Net Total Cost of Ownership</span><b>{inr(result.total_cost_of_ownership_inr)}</b></div>
            {selectedModel?.documents && (selectedModel.documents.official_page_url || selectedModel.documents.brochure_url || selectedModel.documents.manual_url) && (
              <div className="doc-links spaced">
                <strong>Vehicle documents:</strong>
                {selectedModel.documents.official_page_url && <a href={selectedModel.documents.official_page_url} target="_blank" rel="noreferrer">Official specs ↗</a>}
                {selectedModel.documents.brochure_url && <a href={selectedModel.documents.brochure_url} target="_blank" rel="noreferrer">Brochure ↗</a>}
                {selectedModel.documents.manual_url && <a href={selectedModel.documents.manual_url} target="_blank" rel="noreferrer">Owner’s manual ↗</a>}
              </div>
            )}
          </div>

          {result.ice_comparison && (
            <div className="result-panel">
              <h3>EV vs ICE comparison & break-even</h3>
              <div className="spec-meta-grid">
                <span>ICE price{result.ice_comparison.ice_price_is_assumed ? ' (proxy)' : ''}: <b>{inr(result.ice_comparison.ice_price_inr)}</b></span>
                <span>ICE total TCO: <b>{inr(result.ice_comparison.ice_total_cost_of_ownership_inr)}</b></span>
                <span>Net EV savings: <b>{inr(result.ice_comparison.net_savings_with_ev_inr)}</b></span>
                <span>Break-even: <b>{result.ice_comparison.break_even_years !== null ? `${result.ice_comparison.break_even_years} yrs (${Math.round(result.ice_comparison.break_even_km).toLocaleString('en-IN')} km)` : `Not within ${result.ownership_years} yrs`}</b></span>
              </div>
              <BreakEvenChart points={result.ice_comparison.yearly_cumulative} />
            </div>
          )}

          {result.sensitivity && (
            <div className="two-col-panels">
              <div className="result-panel">
                <h3>Annual km sensitivity</h3>
                <div className="bar-list">
                  {result.sensitivity.by_annual_km.map((pt) => (
                    <div key={pt.label} className="bar-row">
                      <div className="bar-label">
                        <span>{pt.label} ({Math.round(pt.annual_km).toLocaleString('en-IN')} km)</span>
                        <b>{inr(pt.ev_tco_inr)}{pt.ice_tco_inr !== null ? ` vs ICE ${inr(pt.ice_tco_inr)}` : ''}</b>
                      </div>
                      <div className="bar-track">
                        <div className="bar-fill ev" style={{ width: `${Math.min(100, (pt.ev_tco_inr / maxKmTco) * 100)}%` }} />
                      </div>
                    </div>
                  ))}
                </div>
              </div>

              <div className="result-panel">
                <h3>Tariff sensitivity (₹/kWh)</h3>
                <div className="bar-list">
                  {result.sensitivity.by_tariff.map((pt) => (
                    <div key={pt.tariff_inr_per_kwh} className="bar-row">
                      <div className="bar-label">
                        <span>₹{pt.tariff_inr_per_kwh}/kWh</span>
                        <b>{inr(pt.ev_tco_inr)} (₹{pt.ev_cost_per_km_inr}/km)</b>
                      </div>
                      <div className="bar-track">
                        <div className="bar-fill tariff" style={{ width: `${Math.min(100, (pt.ev_running_total_inr / Math.max(...result.sensitivity.by_tariff.map((t) => t.ev_running_total_inr), 1)) * 100)}%` }} />
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            </div>
          )}

          <Copilot tab="tco" context={{ inputs: form, computed_result: result }} />
        </>
      )}
    </section>
  )
}
