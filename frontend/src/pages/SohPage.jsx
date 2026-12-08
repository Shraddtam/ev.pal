import { useState } from 'react'
import { api } from '../api/client'
import { ConfidenceBadge, Copilot, Field, FormActions, SkeletonPanel } from '../components/DemoKit'
import { notifyError, saveScenario } from '../utils/scenarios'

const initial = {
  age_months: 24,
  mileage_km: 40000,
  fast_charge_pct: 20,
  climate_zone: 'temperate',
  chemistry: 'unknown',
  pack_size_kwh: '',
  avg_soc_pct: '',
  cycle_count: '',
  parking_condition: 'covered',
  depth_of_discharge_pct: '',
  driving_style: 'normal',
}

const ADJUSTMENT_LABELS = {
  chemistry: 'Chemistry',
  parking: 'Parking exposure',
  driving_style: 'Driving style',
  soc_and_dod: 'SOC & DoD',
  cycle_count: 'Cycle aging',
  pack_size_effect: 'Pack size cycling',
}

export default function SohPage() {
  const [form, setForm] = useState(initial)
  const [result, setResult] = useState(null)
  const [error, setError] = useState(null)
  const [loading, setLoading] = useState(false)

  const numericFields = new Set(['age_months', 'mileage_km', 'fast_charge_pct'])

  const handleChange = (e) => {
    const { name, value } = e.target
    setForm((f) => ({
      ...f,
      [name]: numericFields.has(name) ? Number(value) : value,
    }))
  }

  const outOfRangeWarnings = []
  if (form.age_months > 96) outOfRangeWarnings.push('Age > 96 months exceeds the synthetic training range (0–96 months).')
  if (form.mileage_km > 200000) outOfRangeWarnings.push('Odometer > 200,000 km exceeds the synthetic training range (0–200,000 km).')

  const fieldErrors = {}
  if (form.age_months < 0 || form.age_months > 240) fieldErrors.age_months = 'Must be 0–240 months'
  if (form.mileage_km < 0) fieldErrors.mileage_km = 'Cannot be negative'
  if (form.fast_charge_pct < 0 || form.fast_charge_pct > 100) fieldErrors.fast_charge_pct = 'Must be 0–100%'
  const hasValidationErrors = Object.keys(fieldErrors).length > 0

  const handleSubmit = async (e) => {
    e.preventDefault()
    if (hasValidationErrors) return
    setLoading(true)
    setError(null)
    setResult(null)
    try {
      const payload = {
        age_months: Number(form.age_months),
        mileage_km: Number(form.mileage_km),
        fast_charge_pct: Number(form.fast_charge_pct),
        climate_zone: form.climate_zone,
        chemistry: form.chemistry,
        pack_size_kwh: form.pack_size_kwh === '' ? null : Number(form.pack_size_kwh),
        avg_soc_pct: form.avg_soc_pct === '' ? null : Number(form.avg_soc_pct),
        cycle_count: form.cycle_count === '' ? null : Number(form.cycle_count),
        parking_condition: form.parking_condition,
        depth_of_discharge_pct: form.depth_of_discharge_pct === '' ? null : Number(form.depth_of_discharge_pct),
        driving_style: form.driving_style,
      }
      const data = await api.estimateSoh(payload)
      setResult(data)
    } catch (err) {
      setError(err.message)
      notifyError(err)
    } finally {
      setLoading(false)
    }
  }

  return (
    <section className="page">
      <div className="page-title">
        <div>
          <p className="eyebrow">Battery health</p>
          <h2>Understand battery condition</h2>
        </div>
        <ConfidenceBadge type="Estimated" />
      </div>

      <p className="disclaimer">
        Estimated from indirect usage factors — age, mileage, fast-charging habits, climate —
        using a RandomForest model trained on synthetic data (0–96 months, 0–200,000 km) plus
        deterministic chemistry/usage modifiers. Not a real BMS/diagnostic reading.
      </p>

      <form onSubmit={handleSubmit} className="panel form-stack">
        <div className="form-grid">
          <Field label="Vehicle age (months)" hint="Trained on 0–96 months" error={fieldErrors.age_months}>
            <input type="number" name="age_months" min="0" max="240" value={form.age_months} onChange={handleChange} />
          </Field>
          <Field label="Mileage (km)" hint="Trained on 0–200,000 km" error={fieldErrors.mileage_km}>
            <input type="number" name="mileage_km" min="0" max="1000000" value={form.mileage_km} onChange={handleChange} />
          </Field>
          <Field label="Fast-charge usage (%)" error={fieldErrors.fast_charge_pct}>
            <input type="number" name="fast_charge_pct" min="0" max="100" value={form.fast_charge_pct} onChange={handleChange} />
          </Field>
          <Field label="Climate zone">
            <select name="climate_zone" value={form.climate_zone} onChange={handleChange}>
              <option value="hot">Hot</option>
              <option value="temperate">Temperate</option>
              <option value="cold">Cold</option>
            </select>
          </Field>
        </div>

        <details className="subform" open>
          <summary>Battery chemistry, charging habits & driving profile</summary>
          <div className="form-grid">
            <Field label="Battery chemistry">
              <select name="chemistry" value={form.chemistry} onChange={handleChange}>
                <option value="unknown">Unknown / not sure</option>
                <option value="LFP">LFP (Lithium Iron Phosphate)</option>
                <option value="NMC">NMC (Nickel Manganese Cobalt)</option>
                <option value="NCA">NCA (Nickel Cobalt Aluminum)</option>
              </select>
            </Field>
            <Field label="Pack size (kWh, opt.)">
              <input type="number" name="pack_size_kwh" min="1" max="250" step="0.5" placeholder="e.g. 40.5" value={form.pack_size_kwh} onChange={handleChange} />
            </Field>
            <Field label="Typical resting/target SOC (%)" hint="e.g. 80% daily limit">
              <input type="number" name="avg_soc_pct" min="10" max="100" placeholder="Optional" value={form.avg_soc_pct} onChange={handleChange} />
            </Field>
            <Field label="Cycle count (opt.)" hint="If known from OBD/BMS">
              <input type="number" name="cycle_count" min="0" max="10000" placeholder="Auto if pack given" value={form.cycle_count} onChange={handleChange} />
            </Field>
            <Field label="Depth of discharge (%)" hint="Typical % used per cycle">
              <input type="number" name="depth_of_discharge_pct" min="5" max="100" placeholder="Optional" value={form.depth_of_discharge_pct} onChange={handleChange} />
            </Field>
            <Field label="Parking condition">
              <select name="parking_condition" value={form.parking_condition} onChange={handleChange}>
                <option value="shaded_garage">Shaded / indoor garage</option>
                <option value="covered">Covered / partial shade</option>
                <option value="open_sun">Open sun</option>
              </select>
            </Field>
            <Field label="Driving style">
              <select name="driving_style" value={form.driving_style} onChange={handleChange}>
                <option value="gentle">Gentle</option>
                <option value="normal">Normal</option>
                <option value="aggressive">Aggressive</option>
              </select>
            </Field>
          </div>
        </details>

        {outOfRangeWarnings.length > 0 && (
          <div className="warning-box">
            <strong>Input range notice</strong>
            <ul>{outOfRangeWarnings.map((w, i) => <li key={i}>{w}</li>)}</ul>
          </div>
        )}

        <FormActions
          submitLabel="Estimate SOH"
          loading={loading}
          disabled={hasValidationErrors}
          onReset={() => { setForm(initial); setResult(null); setError(null) }}
          onSave={() => saveScenario('SOH', form, result, 'soh')}
        />
        <div className="pill-row">
          <label className="button secondary">
            Import OBD-II / BMS CSV
            <input
              type="file"
              accept=".csv,text/csv"
              hidden
              onChange={async (e) => {
                const file = e.target.files?.[0]
                e.target.value = ''
                if (!file) return
                setLoading(true)
                setError(null)
                try {
                  const imported = await api.importSohCsv(file)
                  setForm((f) => ({ ...f, ...imported.latest_inputs }))
                  setResult({
                    ...imported.estimate,
                    model_type: `BMS CSV (${imported.rows_parsed} rows) + RandomForestRegressor`,
                    note: imported.anomalies?.length
                      ? `Anomalies detected: ${imported.anomalies.join(' ')}`
                      : 'Parsed telemetry CSV successfully.',
                  })
                } catch (err) {
                  setError(err.message)
                  notifyError(err)
                } finally {
                  setLoading(false)
                }
              }}
            />
          </label>
        </div>
      </form>

      {error && <p className="error">Error: {error}</p>}
      {loading && <SkeletonPanel cards={2} />}

      {result && (
        <div className="soh-result wide">
          <div className="soh-gauge">
            <span className="soh-value">{result.estimated_soh_pct}%</span>
            <span className="soh-label">
              Estimated SOH (ML baseline: {result.base_ml_soh_pct}%
              {result.confidence_interval_low_pct != null && result.confidence_interval_high_pct != null
                ? ` · 90% CI: ${result.confidence_interval_low_pct}%–${result.confidence_interval_high_pct}%`
                : ''}
              )
            </span>
          </div>

          <div className="metric-grid" style={{ marginBottom: '0.85rem' }}>
            <div>
              <small>90% Confidence Band</small>
              <b>
                {result.confidence_interval_low_pct != null
                  ? `${result.confidence_interval_low_pct}% – ${result.confidence_interval_high_pct}%`
                  : '—'}
              </b>
            </div>
            <div>
              <small>Est. Years to 80% SOH (RUL)</small>
              <b>{result.estimated_years_to_80pct_soh != null ? `${result.estimated_years_to_80pct_soh} yrs` : '—'}</b>
            </div>
            <div>
              <small>Est. Equivalent Cycles</small>
              <b>{result.estimated_cycles !== null ? result.estimated_cycles : '—'}</b>
            </div>
          </div>

          {result.feature_contributions && Object.keys(result.feature_contributions).length > 0 && (
            <div style={{ marginBottom: '0.75rem' }}>
              <span className="sub-label">ML Feature Impact Breakdown (vs. new temperate baseline)</span>
              <div className="factor-grid">
                {Object.entries(result.feature_contributions).map(([k, delta]) => (
                  <div key={k} className="factor-row">
                    <span>{k.replaceAll('_', ' ')}</span>
                    <b>{delta > 0 ? `+${delta}%` : `${delta}%`}</b>
                  </div>
                ))}
              </div>
            </div>
          )}

          {result.warnings && result.warnings.length > 0 && (
            <div className="warning-box">
              <strong>Validated model-range & battery warnings</strong>
              <ul>
                {result.warnings.map((w, i) => <li key={i}>{w}</li>)}
              </ul>
            </div>
          )}

          <div className="factor-grid">
            {Object.entries(result.adjustment_breakdown || {}).map(([k, delta]) => (
              <div key={k} className="factor-row">
                <span>{ADJUSTMENT_LABELS[k] || k}</span>
                <b>{delta > 0 ? `+${delta}%` : `${delta}%`}</b>
              </div>
            ))}
          </div>

          <p className="model-note">{result.model_type}</p>
          <p className="model-note">{result.note}</p>
          <Copilot tab="soh" context={{ inputs: form, computed_result: result }} />
        </div>
      )}

      <div className="panel form-stack">
        <h3>Official owner’s manuals & battery care references</h3>
        <div className="doc-links">
          <a href="https://ev.tatamotors.com/owners-manual" target="_blank" rel="noreferrer">Tata.ev Owner’s Manuals ↗</a>
          <a href="https://www.mgmotor.co.in/tools/owners-manual" target="_blank" rel="noreferrer">MG Motor E-Manuals ↗</a>
          <a href="https://www.hyundai.com/in/en/connect-to-service/owners-manual" target="_blank" rel="noreferrer">Hyundai Owner’s Manuals ↗</a>
          <a href="https://www.mahindraelectricsuv.com/important-documents.html" target="_blank" rel="noreferrer">Mahindra Electric Manuals ↗</a>
          <a href="https://www.atherenergy.com/user-manuals" target="_blank" rel="noreferrer">Ather User Manuals ↗</a>
          <a href="https://www.tvsmotor.com/our-service/user-manual" target="_blank" rel="noreferrer">TVS User Manuals ↗</a>
          <a href="https://powermin.gov.in" target="_blank" rel="noreferrer">Ministry of Power Charging Guidelines ↗</a>
        </div>
      </div>
    </section>
  )
}
