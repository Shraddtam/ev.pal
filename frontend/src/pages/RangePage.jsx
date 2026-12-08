import { useEffect, useState } from 'react'
import { api } from '../api/client'
import { ConfidenceBadge, Copilot, Field, FormActions, SkeletonPanel } from '../components/DemoKit'
import { notifyError, saveScenario } from '../utils/scenarios'

const initial = {
  mode: 'catalog',
  model_id: '',
  battery_kwh: 40.5,
  claimed_range_km: 465,
  vehicle_type: 'car',
  soc_pct: 90,
  reserve_soc_pct: 10,
  soh_pct: 96,
  ambient_temp_c: 30,
  ac_on: true,
  driving_mix: 'mixed',
  avg_speed_kmph: '',
  payload_kg: 150,
  terrain: 'flat',
  driving_style: 'normal',
  regen_level: 'medium',
}

const FACTOR_LABELS = {
  homologation_to_real_world: 'Homologation -> real-world',
  battery_soh: 'Battery SOH',
  speed_and_driving_mix: 'Speed / driving mix',
  ambient_temperature: 'Ambient temperature',
  ac_climate_load: 'AC / climate load',
  payload: 'Payload weight',
  terrain: 'Terrain gradient',
  driving_style: 'Driving style',
  regenerative_braking: 'Regen braking',
}

export default function RangePage() {
  const [models, setModels] = useState([])
  const [form, setForm] = useState(initial)
  const [result, setResult] = useState(null)
  const [error, setError] = useState(null)
  const [loading, setLoading] = useState(false)
  const [tripOrigin, setTripOrigin] = useState('Pune')
  const [tripDest, setTripDest] = useState('Mumbai')
  const [tripResult, setTripResult] = useState(null)
  const [tripLoading, setTripLoading] = useState(false)
  const [tripError, setTripError] = useState(null)

  useEffect(() => {
    api.listModels()
      .then((data) => {
        setModels(data)
        const first = data[0]
        if (first) {
          setForm((f) => ({
            ...f,
            model_id: first.id,
            battery_kwh: first.battery_kwh ?? f.battery_kwh,
            claimed_range_km: first.range_km ?? f.claimed_range_km,
            vehicle_type: first.vehicle_type || 'car',
          }))
        }
      })
      .catch((e) => setError(e.message))
  }, [])

  const selectModel = (e) => {
    const id = e.target.value
    const found = models.find((m) => m.id === id)
    setForm((f) => ({
      ...f,
      model_id: id,
      battery_kwh: found?.battery_kwh ?? f.battery_kwh,
      claimed_range_km: found?.range_km ?? f.claimed_range_km,
      vehicle_type: found?.vehicle_type || f.vehicle_type,
    }))
  }

  const update = (e) => {
    const { name, value, type, checked } = e.target
    if (type === 'checkbox') {
      setForm((f) => ({ ...f, [name]: checked }))
      return
    }
    const numeric = ['battery_kwh', 'claimed_range_km', 'soc_pct', 'reserve_soc_pct', 'soh_pct', 'ambient_temp_c', 'payload_kg']
    setForm((f) => ({ ...f, [name]: numeric.includes(name) ? Number(value) : value }))
  }

  const fieldErrors = {}
  if (Number(form.battery_kwh) <= 0) fieldErrors.battery_kwh = 'Must be > 0 kWh'
  if (Number(form.claimed_range_km) <= 0) fieldErrors.claimed_range_km = 'Must be > 0 km'
  if (Number(form.reserve_soc_pct) >= Number(form.soc_pct)) {
    fieldErrors.reserve_soc_pct = 'Reserve SOC must be lower than starting SOC'
  }
  const hasValidationErrors = Object.keys(fieldErrors).length > 0

  const submit = async (e) => {
    e.preventDefault()
    if (hasValidationErrors) return
    setLoading(true)
    setError(null)
    try {
      const payload = {
        model_id: form.mode === 'catalog' && form.model_id ? form.model_id : null,
        battery_kwh: Number(form.battery_kwh),
        claimed_range_km: Number(form.claimed_range_km),
        vehicle_type: form.vehicle_type,
        soc_pct: Number(form.soc_pct),
        reserve_soc_pct: Number(form.reserve_soc_pct),
        soh_pct: Number(form.soh_pct),
        ambient_temp_c: Number(form.ambient_temp_c),
        ac_on: form.ac_on,
        driving_mix: form.driving_mix,
        avg_speed_kmph: form.avg_speed_kmph === '' ? null : Number(form.avg_speed_kmph),
        payload_kg: Number(form.payload_kg),
        terrain: form.terrain,
        driving_style: form.driving_style,
        regen_level: form.regen_level,
      }
      setResult(await api.estimateRange(payload))
    } catch (err) {
      setError(err.message)
      notifyError(err)
    } finally {
      setLoading(false)
    }
  }

  const resetForm = () => {
    const first = models[0]
    setForm({
      ...initial,
      model_id: first?.id || '',
      battery_kwh: first?.battery_kwh ?? initial.battery_kwh,
      claimed_range_km: first?.range_km ?? initial.claimed_range_km,
      vehicle_type: first?.vehicle_type || 'car',
    })
    setResult(null)
    setError(null)
  }

  const selectedModel = form.mode === 'catalog' ? models.find((m) => m.id === form.model_id) : null

  return (
    <section className="page">
      <div className="page-title">
        <div>
          <p className="eyebrow">Real-world range</p>
          <h2>Estimate range under Indian driving conditions</h2>
        </div>
        <ConfidenceBadge type="Estimated" />
      </div>

      <p className="disclaimer">
        Deterministic backend physics-proxy model adjusting claimed homologated range for SOC window, battery SOH,
        temperature, AC load, speed, payload, terrain, driving style, and regen. Not a telematics prediction.
      </p>

      <form onSubmit={submit} className="panel form-stack">
        <div className="form-grid">
          <Field label="Spec source">
            <select name="mode" value={form.mode} onChange={update}>
              <option value="catalog">Catalog EV</option>
              <option value="custom">Custom specs</option>
            </select>
          </Field>

          {form.mode === 'catalog' && (
            <Field label="Vehicle">
              <select value={form.model_id} onChange={selectModel}>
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
          )}

          <Field label="Vehicle type">
            <select name="vehicle_type" value={form.vehicle_type} onChange={update}>
              <option value="car">Car</option>
              <option value="two_wheeler">Two-wheeler</option>
              <option value="three_wheeler">Three-wheeler</option>
            </select>
          </Field>

          <Field label="Battery pack (kWh)" error={fieldErrors.battery_kwh}>
            <input name="battery_kwh" type="number" step="0.1" min="0.5" max="300" value={form.battery_kwh} onChange={update} />
          </Field>

          <Field label="Claimed range (km)" error={fieldErrors.claimed_range_km}>
            <input name="claimed_range_km" type="number" min="10" max="2000" value={form.claimed_range_km} onChange={update} />
          </Field>

          <Field label="Current SOC (%)" hint="Starting charge level">
            <input name="soc_pct" type="number" min="5" max="100" value={form.soc_pct} onChange={update} />
          </Field>

          <Field label="Reserve buffer (%)" hint="Minimum SOC kept in reserve" error={fieldErrors.reserve_soc_pct}>
            <input name="reserve_soc_pct" type="number" min="0" max="45" value={form.reserve_soc_pct} onChange={update} />
          </Field>

          <Field label="Battery SOH (%)" hint="Use Battery Health tab if unknown">
            <input name="soh_pct" type="number" min="40" max="100" step="0.5" value={form.soh_pct} onChange={update} />
          </Field>

          <Field label="Driving mix">
            <select name="driving_mix" value={form.driving_mix} onChange={update}>
              <option value="city">City (stop & go)</option>
              <option value="mixed">Mixed city + highway</option>
              <option value="highway">Highway cruising</option>
            </select>
          </Field>

          <Field label="Avg speed (km/h, opt.)" hint="Leave blank to use driving mix baseline">
            <input name="avg_speed_kmph" type="number" min="10" max="180" placeholder="Auto" value={form.avg_speed_kmph} onChange={update} />
          </Field>

          <Field label="Ambient temp (°C)">
            <input name="ambient_temp_c" type="number" min="-10" max="55" value={form.ambient_temp_c} onChange={update} />
          </Field>

          <Field label="Payload (kg)" hint="Passengers + luggage">
            <input name="payload_kg" type="number" min="0" max="1000" value={form.payload_kg} onChange={update} />
          </Field>

          <Field label="Terrain">
            <select name="terrain" value={form.terrain} onChange={update}>
              <option value="flat">Flat</option>
              <option value="rolling">Rolling</option>
              <option value="hilly">Hilly / ghats</option>
            </select>
          </Field>

          <Field label="Driving style">
            <select name="driving_style" value={form.driving_style} onChange={update}>
              <option value="eco">Eco</option>
              <option value="normal">Normal</option>
              <option value="spirited">Spirited</option>
            </select>
          </Field>

          <Field label="Regen braking">
            <select name="regen_level" value={form.regen_level} onChange={update}>
              <option value="low">Low</option>
              <option value="medium">Medium</option>
              <option value="high">High</option>
            </select>
          </Field>

          {form.vehicle_type === 'car' && (
            <label className="checkbox-field">
              <input name="ac_on" type="checkbox" checked={form.ac_on} onChange={update} />
              <span>Cabin AC active</span>
            </label>
          )}
        </div>

        <FormActions
          submitLabel="Estimate range"
          loading={loading}
          disabled={hasValidationErrors}
          onReset={resetForm}
          onSave={() => saveScenario('Range', form, result, 'range')}
        />
      </form>

      {error && <p className="error">{error}</p>}
      {loading && <SkeletonPanel cards={3} />}

      {result && (
        <>
          <div className="metric-grid">
            <div>
              <small>Usable range ({form.soc_pct}% → {form.reserve_soc_pct}%)</small>
              <b>{result.usable_range_from_current_soc_km} km</b>
              <span>{result.effective_usable_kwh} kWh usable</span>
            </div>
            <div>
              <small>Full-charge real-world range</small>
              <b>{result.full_charge_real_world_km} km</b>
              <span>{result.range_retention_vs_claimed_pct}% of {result.claimed_range_km} km claimed</span>
            </div>
            <div>
              <small>City / Highway reference</small>
              <b>{result.city_range_km} / {result.highway_range_km} km</b>
              <span>{result.efficiency_wh_per_km} Wh/km</span>
            </div>
          </div>

          {result.warnings.length > 0 && (
            <div className="warning-box">
              <strong>Range advisories</strong>
              <ul>
                {result.warnings.map((w, i) => <li key={i}>{w}</li>)}
              </ul>
            </div>
          )}

          <div className="result-panel">
            <h3>Deterministic adjustment breakdown</h3>
            <div className="factor-grid">
              {Object.entries(result.factor_breakdown).map(([k, val]) => (
                <div key={k} className="factor-row">
                  <span>{FACTOR_LABELS[k] || k}</span>
                  <b>×{val.toFixed(3)}</b>
                </div>
              ))}
            </div>
            <p className="model-note">{result.methodology_note}</p>
            {selectedModel?.documents && (selectedModel.documents.official_page_url || selectedModel.documents.brochure_url || selectedModel.documents.manual_url) && (
              <div className="doc-links spaced">
                <strong>Official vehicle documents:</strong>
                {selectedModel.documents.official_page_url && <a href={selectedModel.documents.official_page_url} target="_blank" rel="noreferrer">Official specs ↗</a>}
                {selectedModel.documents.brochure_url && <a href={selectedModel.documents.brochure_url} target="_blank" rel="noreferrer">Brochure ↗</a>}
                {selectedModel.documents.manual_url && <a href={selectedModel.documents.manual_url} target="_blank" rel="noreferrer">Owner’s manual ↗</a>}
              </div>
            )}
          </div>

          <Copilot tab="range" context={{ inputs: form, computed_result: result }} />
        </>
      )}

      <div className="panel form-stack">
        <h3>EV Trip &amp; Route Charger Planner</h3>
        <form
          className="form-grid"
          onSubmit={async (e) => {
            e.preventDefault()
            setTripLoading(true)
            setTripError(null)
            try {
              const res = await api.planTrip({
                origin: tripOrigin.trim(),
                destination: tripDest.trim(),
                model_id: form.mode === 'catalog' ? form.model_id || null : null,
                battery_kwh: Number(form.battery_kwh),
                claimed_range_km: Number(form.claimed_range_km),
                vehicle_type: form.vehicle_type,
                start_soc_pct: Number(form.soc_pct),
                reserve_soc_pct: Number(form.reserve_soc_pct),
                ambient_temp_c: Number(form.ambient_temp_c),
                ac_on: form.ac_on,
              })
              setTripResult(res)
            } catch (err) {
              setTripError(err.message)
              notifyError(err, 'Trip planning failed.')
            } finally {
              setTripLoading(false)
            }
          }}
        >
          <Field label="Origin city / area">
            <input required value={tripOrigin} onChange={(e) => setTripOrigin(e.target.value)} placeholder="e.g. Pune" />
          </Field>
          <Field label="Destination city / area">
            <input required value={tripDest} onChange={(e) => setTripDest(e.target.value)} placeholder="e.g. Goa, Mumbai" />
          </Field>
          <button type="submit" disabled={tripLoading || !tripOrigin.trim() || !tripDest.trim()}>
            {tripLoading ? 'Planning…' : 'Plan route & stops'}
          </button>
        </form>

        {tripError && <p className="error">{tripError}</p>}

        {tripResult && (
          <div className="form-stack">
            <div className="metric-grid">
              <div>
                <small>Route distance ({tripResult.route_source})</small>
                <b>{tripResult.route_distance_km} km</b>
                <span>{tripResult.origin.label} → {tripResult.destination.label}</span>
              </div>
              <div>
                <small>First highway leg ({form.soc_pct}% → {form.reserve_soc_pct}%)</small>
                <b>{tripResult.first_leg_usable_km} km</b>
                <span>80% recharge leg: {tripResult.highway_80pct_leg_km} km</span>
              </div>
              <div>
                <small>Charging stops needed</small>
                <b>{tripResult.charging_stops_needed}</b>
                <span>{tripResult.can_complete_nonstop ? 'Can complete non-stop' : 'Fast-charge stops recommended'}</span>
              </div>
            </div>

            {tripResult.stops?.length > 0 && (
              <div className="saved-list">
                {tripResult.stops.map((s) => (
                  <div key={s.stop_number} className="saved-item">
                    <div className="saved-item-head">
                      <span className="rule-badge advisory">Stop #{s.stop_number}</span>
                      <strong>Around {s.at_route_km} km mark — charge to {s.target_charge_to_soc_pct}%</strong>
                    </div>
                    {s.suggested_charger ? (
                      <p className="muted small-text">
                        Suggested charger: <strong>{s.suggested_charger.name}</strong> ({s.suggested_charger.power_kw ? `${s.suggested_charger.power_kw} kW` : 'Fast/AC'}) ·{' '}
                        <a href={s.suggested_charger.google_maps_url} target="_blank" rel="noreferrer">Open in Maps ↗</a>
                      </p>
                    ) : (
                      <p className="muted small-text">Check live fast chargers near {s.waypoint_lat}, {s.waypoint_lon}.</p>
                    )}
                  </div>
                ))}
              </div>
            )}
          </div>
        )}
      </div>
    </section>
  )
}
