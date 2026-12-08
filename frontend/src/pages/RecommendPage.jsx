import { useEffect, useState } from 'react'
import { api } from '../api/client'
import { ConfidenceBadge, Copilot, Field, FormActions, SkeletonPanel } from '../components/DemoKit'
import { notifyError, saveScenario } from '../utils/scenarios'

const inr = (n) => `₹${Math.round(n).toLocaleString('en-IN')}`
const STATES = ['Delhi', 'Maharashtra', 'Gujarat', 'Karnataka', 'Tamil Nadu', 'Other']
const CITIES = [
  { name: 'Delhi NCR', state: 'Delhi', climate: 'hot' },
  { name: 'Mumbai', state: 'Maharashtra', climate: 'hot' },
  { name: 'Pune', state: 'Maharashtra', climate: 'temperate' },
  { name: 'Bengaluru', state: 'Karnataka', climate: 'temperate' },
  { name: 'Chennai', state: 'Tamil Nadu', climate: 'hot' },
  { name: 'Ahmedabad', state: 'Gujarat', climate: 'hot' },
  { name: 'Other', state: 'Other', climate: 'temperate' },
]

const PRESETS = {
  balanced: { cost: 40, range: 25, battery_health: 20, charging_speed: 15 },
  lowest_tco: { cost: 65, range: 15, battery_health: 10, charging_speed: 10 },
  max_range: { cost: 20, range: 55, battery_health: 15, charging_speed: 10 },
  fast_charging: { cost: 20, range: 20, battery_health: 15, charging_speed: 45 },
  battery_longevity: { cost: 20, range: 15, battery_health: 50, charging_speed: 15 },
}

const initialForm = {
  budget_inr: 1600000,
  daily_km: 40,
  city: 'Delhi NCR',
  state: 'Delhi',
  assumed_climate_zone: 'hot',
  vehicle_type: 'all',
  charging_access: 'home_and_public',
  trip_pattern: 'mixed',
  longest_weekly_trip_km: '',
  payment_mode: 'cash',
  ownership_years: 5,
  min_seats: '',
  priority_preference: 'balanced',
  preferred_brands: [],
  body_types: [],
}

export default function RecommendPage() {
  const [facets, setFacets] = useState({ manufacturers: [], body_types: [] })
  const [catalogMap, setCatalogMap] = useState({})
  const [form, setForm] = useState(initialForm)
  const [weights, setWeights] = useState(PRESETS.balanced)
  const [data, setData] = useState(null)
  const [error, setError] = useState(null)
  const [loading, setLoading] = useState(false)

  useEffect(() => {
    api.getCatalogFilters().then(setFacets).catch(() => {})
    api.listModels().then((list) => {
      const byId = {}
      list.forEach((m) => { byId[m.id] = m })
      setCatalogMap(byId)
    }).catch(() => {})
  }, [])

  const handleCityChange = (e) => {
    const cityName = e.target.value
    const matched = CITIES.find((c) => c.name === cityName)
    setForm((f) => ({
      ...f,
      city: cityName,
      state: matched ? matched.state : f.state,
      assumed_climate_zone: matched ? matched.climate : f.assumed_climate_zone,
    }))
  }

  const handleFormChange = (e) => {
    const { name, value } = e.target
    if (name === 'priority_preference') {
      setForm((f) => ({ ...f, priority_preference: value }))
      if (PRESETS[value]) setWeights(PRESETS[value])
      return
    }
    setForm((f) => ({
      ...f,
      [name]: ['budget_inr', 'daily_km', 'ownership_years'].includes(name) ? Number(value) : value,
    }))
  }

  const toggleArrayItem = (field, item) => {
    setForm((f) => {
      const exists = f[field].includes(item)
      return { ...f, [field]: exists ? f[field].filter((x) => x !== item) : [...f[field], item] }
    })
  }

  const handleWeightChange = (key) => (e) => {
    setWeights((w) => ({ ...w, [key]: Number(e.target.value) }))
  }

  const fieldErrors = {}
  if (Number(form.budget_inr) <= 0) fieldErrors.budget_inr = 'Must be > ₹0'
  if (Number(form.daily_km) <= 0) fieldErrors.daily_km = 'Must be > 0 km'
  if (Number(form.ownership_years) <= 0 || Number(form.ownership_years) > 20) fieldErrors.ownership_years = 'Must be 1–20 yrs'
  const hasValidationErrors = Object.keys(fieldErrors).length > 0

  const handleSubmit = async (e) => {
    e.preventDefault()
    if (hasValidationErrors) return
    setLoading(true)
    setError(null)
    setData(null)
    try {
      const payload = {
        budget_inr: Number(form.budget_inr),
        daily_km: Number(form.daily_km),
        state: form.state,
        city: form.city,
        assumed_climate_zone: form.assumed_climate_zone,
        vehicle_type: form.vehicle_type,
        charging_access: form.charging_access,
        trip_pattern: form.trip_pattern,
        longest_weekly_trip_km: form.longest_weekly_trip_km === '' ? null : Number(form.longest_weekly_trip_km),
        payment_mode: form.payment_mode,
        ownership_years: Number(form.ownership_years),
        min_seats: form.min_seats === '' ? null : Number(form.min_seats),
        priority_preference: form.priority_preference,
        preferred_brands: form.preferred_brands,
        body_types: form.body_types,
        weights,
      }
      setData(await api.recommend(payload))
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
          <p className="eyebrow">Decision match</p>
          <h2>Rank models around what matters to you</h2>
        </div>
        <ConfidenceBadge type="Estimated" />
      </div>

      <form onSubmit={handleSubmit} className="panel form-stack">
        <div className="form-grid">
          <Field label="Budget (₹)" error={fieldErrors.budget_inr}>
            <input type="number" name="budget_inr" min="1" step="50000" value={form.budget_inr} onChange={handleFormChange} />
          </Field>
          <Field label="Daily distance (km)" error={fieldErrors.daily_km}>
            <input type="number" name="daily_km" min="1" value={form.daily_km} onChange={handleFormChange} />
          </Field>
          <Field label="City" hint="Sets climate & state defaults">
            <select name="city" value={form.city} onChange={handleCityChange}>
              {CITIES.map((c) => <option key={c.name} value={c.name}>{c.name}</option>)}
            </select>
          </Field>
          <Field label="State">
            <select name="state" value={form.state} onChange={handleFormChange}>
              {STATES.map((s) => <option key={s} value={s}>{s}</option>)}
            </select>
          </Field>
          <Field label="Vehicle category">
            <select name="vehicle_type" value={form.vehicle_type} onChange={handleFormChange}>
              <option value="all">All (Cars & 2W)</option>
              <option value="car">Cars only</option>
              <option value="two_wheeler">Two-wheelers only</option>
            </select>
          </Field>
          <Field label="Charging access">
            <select name="charging_access" value={form.charging_access} onChange={handleFormChange}>
              <option value="home_and_public">Home + public DC</option>
              <option value="home_only">Home charging mostly</option>
              <option value="workplace">Workplace + public</option>
              <option value="public_only">Public charging only</option>
            </select>
          </Field>
          <Field label="Trip pattern">
            <select name="trip_pattern" value={form.trip_pattern} onChange={handleFormChange}>
              <option value="city_commute">City commute</option>
              <option value="mixed">Mixed city + highway</option>
              <option value="frequent_highway">Frequent highway trips</option>
            </select>
          </Field>
          <Field label="Longest weekly trip (km, opt.)" hint="Checked against real-world range">
            <input type="number" name="longest_weekly_trip_km" min="0" placeholder="Optional" value={form.longest_weekly_trip_km} onChange={handleFormChange} />
          </Field>
          <Field label="Payment mode">
            <select name="payment_mode" value={form.payment_mode} onChange={handleFormChange}>
              <option value="cash">Cash</option>
              <option value="loan">Loan</option>
            </select>
          </Field>
          <Field label="Ownership years">
            <input type="number" name="ownership_years" min="1" max="20" value={form.ownership_years} onChange={handleFormChange} />
          </Field>
          <Field label="Min seats (opt.)">
            <input type="number" name="min_seats" min="1" max="12" placeholder="Any" value={form.min_seats} onChange={handleFormChange} />
          </Field>
          <Field label="Priority preset">
            <select name="priority_preference" value={form.priority_preference} onChange={handleFormChange}>
              <option value="balanced">Balanced</option>
              <option value="lowest_tco">Lowest TCO</option>
              <option value="max_range">Maximum range</option>
              <option value="fast_charging">Fastest charging</option>
              <option value="battery_longevity">Battery longevity</option>
            </select>
          </Field>
        </div>

        {(facets.manufacturers.length > 0 || facets.body_types.length > 0) && (
          <details className="subform">
            <summary>Brand & body-type filters</summary>
            <div className="chip-filter-groups">
              {facets.manufacturers.length > 0 && (
                <div>
                  <span className="sub-label">Preferred brands (leave none for all):</span>
                  <div className="sample-questions">
                    {facets.manufacturers.map((brand) => (
                      <button
                        key={brand}
                        type="button"
                        className={form.preferred_brands.includes(brand) ? 'chip active' : 'chip'}
                        onClick={() => toggleArrayItem('preferred_brands', brand)}
                      >
                        {brand}
                      </button>
                    ))}
                  </div>
                </div>
              )}
              {facets.body_types.length > 0 && (
                <div>
                  <span className="sub-label">Body types (leave none for all):</span>
                  <div className="sample-questions">
                    {facets.body_types.map((bt) => (
                      <button
                        key={bt}
                        type="button"
                        className={form.body_types.includes(bt) ? 'chip active' : 'chip'}
                        onClick={() => toggleArrayItem('body_types', bt)}
                      >
                        {bt}
                      </button>
                    ))}
                  </div>
                </div>
              )}
            </div>
          </details>
        )}

        <div className="weights-panel inner">
          <p className="weights-title">Adjust scoring weights (relative, normalized automatically):</p>
          <div className="weights-grid">
            {[
              ['cost', 'Cost'],
              ['range', 'Range'],
              ['battery_health', 'Battery health'],
              ['charging_speed', 'Charging speed'],
            ].map(([key, label]) => (
              <label key={key} className="weight-slider">
                <span>{label}: {weights[key]}</span>
                <input type="range" min="0" max="100" value={weights[key]} onChange={handleWeightChange(key)} />
              </label>
            ))}
          </div>
        </div>

        <FormActions
          submitLabel="Get recommendations"
          loading={loading}
          disabled={hasValidationErrors}
          onReset={() => { setForm(initialForm); setWeights(PRESETS.balanced); setData(null); setError(null) }}
          onSave={() => saveScenario('Recommender', { form, weights }, data, 'recommender')}
        />
      </form>

      {error && <p className="error">Error: {error}</p>}
      {loading && <SkeletonPanel cards={3} />}

      {data && (
        <div className="recommend-results">
          <p className="disclaimer">
            Ranking uses a transparent weighted-sum formula over normalized TCO, range, projected battery health, and
            charging speed — plus real-world range checks from the backend Range Estimator. No LLM involved in scoring.
          </p>

          {data.results.length === 0 ? (
            <div className="panel empty-state"><p>No catalog models matched your brand/body/seat filters.</p></div>
          ) : (
            data.results.map((r, i) => (
              <div key={r.model_id} className={`rec-card ${r.within_budget ? '' : 'over-budget'}`}>
                <div className="rec-header">
                  <span className="rec-rank">#{i + 1}</span>
                  <span className="rec-name">{r.make} {r.model}</span>
                  <span className="rec-score">{r.body_type} · score {r.score.toFixed(3)}</span>
                  {!r.within_budget && <span className="rec-badge">Over budget</span>}
                  {!r.meets_trip_requirement && <span className="rec-badge warn">Below weekly trip</span>}
                </div>
                <div className="rec-body">
                  <span>Effective price: <b>{inr(r.tco.effective_purchase_price_inr)}</b></span>
                  <span>TCO ({r.tco.ownership_years} yrs): <b>{inr(r.tco.total_cost_of_ownership_inr)}</b></span>
                  <span>Est. real range: <b>{r.estimated_real_range_km} km</b></span>
                  <span>Projected SOH: <b>{r.projected_soh_pct}%</b></span>
                </div>
                {r.score_breakdown && (
                  <div className="score-breakdown">
                    <span>Cost +{r.score_breakdown.cost_contrib.toFixed(2)}</span>
                    <span>Range +{r.score_breakdown.range_contrib.toFixed(2)}</span>
                    <span>Battery +{r.score_breakdown.battery_health_contrib.toFixed(2)}</span>
                    <span>Charging +{r.score_breakdown.charging_speed_contrib.toFixed(2)}</span>
                  </div>
                )}
                <p className="rec-note">{r.soh_adjusted_resale_note}</p>
                {catalogMap[r.model_id]?.documents && (catalogMap[r.model_id].documents.brochure_url || catalogMap[r.model_id].documents.manual_url) && (
                  <div className="doc-links">
                    {catalogMap[r.model_id].documents.official_page_url && (
                      <a href={catalogMap[r.model_id].documents.official_page_url} target="_blank" rel="noreferrer">Official specs ↗</a>
                    )}
                    {catalogMap[r.model_id].documents.brochure_url && (
                      <a href={catalogMap[r.model_id].documents.brochure_url} target="_blank" rel="noreferrer">Brochure ↗</a>
                    )}
                    {catalogMap[r.model_id].documents.manual_url && (
                      <a href={catalogMap[r.model_id].documents.manual_url} target="_blank" rel="noreferrer">Owner’s manual ↗</a>
                    )}
                  </div>
                )}
              </div>
            ))
          )}

          {data.sensitivity && data.sensitivity.length > 0 && (
            <div className="result-panel">
              <h3>Ranking sensitivity across priority profiles</h3>
              <div className="factor-grid">
                {data.sensitivity.map((s) => (
                  <div key={s.scenario} className="factor-row">
                    <span>{s.scenario}</span>
                    <b>#{1}: {s.top_model_name} ({s.top_score.toFixed(3)})</b>
                  </div>
                ))}
              </div>
            </div>
          )}

          <Copilot tab="recommender" context={{ inputs: form, weights, ranked_results: data.results }} />
        </div>
      )}
    </section>
  )
}
