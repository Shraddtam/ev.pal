import { useEffect, useState } from 'react'
import { api } from '../api/client'
import { ConfidenceBadge, Field } from '../components/DemoKit'

const inr = (n) => (n === null || n === undefined ? 'Not published' : `₹${Math.round(n).toLocaleString('en-IN')}`)
const pub = (v, suffix = '') => (v === null || v === undefined ? '—' : `${v}${suffix}`)

const INITIAL_FILTERS = {
  vehicle_type: 'car',
  search: '',
  manufacturer: 'All',
  body_type: 'All',
  status: 'all',
  min_price: '',
  max_price: '',
  min_seats: '',
  min_speed: '',
  sort: 'price_asc',
  view: 'grid',
}

function VehicleCard({ m, selectedForCompare, onToggleCompare, disableCompare }) {
  const isTwoWheeler = m.vehicle_type === 'two_wheeler'
  return (
    <article className="vehicle-card">
      <div className="vehicle-top">
        <span className="model-mark">{isTwoWheeler ? '2W' : '4W'}</span>
        <span>{m.body_type}</span>
      </div>
      <h3>{m.make} {m.model}</h3>
      <p className="price">
        {inr(m.price_inr)} {m.price_inr !== null && <small>ex-showroom</small>}
      </p>
      <div className="vehicle-stats">
        <span><b>{pub(m.battery_kwh, ' kWh')}</b></span>
        <span><b>{pub(m.range_km, ' km')}</b> range</span>
        {isTwoWheeler
          ? <span><b>{pub(m.top_speed_kmph, ' km/h')}</b> top</span>
          : <span><b>{pub(m.charging_speed_kw, ' kW')}</b> charge</span>}
      </div>
      <div className="spec-meta-grid">
        {!isTwoWheeler && <span>Seats: <b>{pub(m.seats)}</b></span>}
        {!isTwoWheeler && <span>Top speed: <b>{pub(m.top_speed_kmph, ' km/h')}</b></span>}
        {isTwoWheeler && <span>Power: <b>{pub(m.motor_power_kw, ' kW')}</b></span>}
        <span>Chemistry: <b>{pub(m.chemistry)}</b></span>
        <span>Warranty: <b>{pub(m.warranty_years, ' yr')}</b></span>
      </div>
      <div className="doc-links">
        {m.documents?.official_page_url && (
          <a href={m.documents.official_page_url} target="_blank" rel="noreferrer">Official specs ↗</a>
        )}
        {m.documents?.brochure_url && m.documents.brochure_url !== m.documents.official_page_url && (
          <a href={m.documents.brochure_url} target="_blank" rel="noreferrer">Brochure ↗</a>
        )}
        {m.documents?.manual_url && (
          <a href={m.documents.manual_url} target="_blank" rel="noreferrer">Manual ↗</a>
        )}
      </div>
      <div className="card-foot">
        <ConfidenceBadge type={m.verified ? 'Verified' : 'Demo'} />
        <button
          type="button"
          className={selectedForCompare ? 'chip active' : 'chip'}
          disabled={!selectedForCompare && disableCompare}
          onClick={() => onToggleCompare(m.id)}
        >
          {selectedForCompare ? '✓ Comparing' : '+ Compare'}
        </button>
      </div>
    </article>
  )
}

export default function EvModelsPage() {
  const [models, setModels] = useState([])
  const [facets, setFacets] = useState({
    vehicle_types: [],
    manufacturers: [],
    body_types: [],
    statuses: [],
    seats: [],
    counts: {},
  })
  const [error, setError] = useState(null)
  const [filters, setFilters] = useState(INITIAL_FILTERS)
  const [compareIds, setCompareIds] = useState([])
  const [compareData, setCompareData] = useState(null)
  const [comparing, setComparing] = useState(false)

  const queryKey = JSON.stringify({
    vehicle_type: filters.vehicle_type,
    search: filters.search.trim(),
    manufacturer: filters.manufacturer,
    body_type: filters.body_type,
    status: filters.status,
    min_price: filters.min_price,
    max_price: filters.max_price,
    min_seats: filters.vehicle_type === 'two_wheeler' ? '' : filters.min_seats,
    min_speed: filters.min_speed,
    sort: filters.sort,
  })
  const [settledKey, setSettledKey] = useState('')
  const loading = settledKey !== queryKey

  useEffect(() => {
    let active = true
    api.getCatalogFilters({ vehicle_type: filters.vehicle_type })
      .then((data) => {
        if (active) setFacets(data)
      })
      .catch(() => {})
    return () => { active = false }
  }, [filters.vehicle_type])

  useEffect(() => {
    let active = true
    const query = JSON.parse(queryKey)
    api.listModels(query)
      .then((data) => {
        if (active) {
          setModels(data)
          setError(null)
          setSettledKey(queryKey)
        }
      })
      .catch((e) => {
        if (active) {
          setError(e.message)
          setSettledKey(queryKey)
        }
      })
    return () => { active = false }
  }, [queryKey])

  const updateFilter = (key, value) => setFilters((f) => ({ ...f, [key]: value }))

  const switchCategory = (nextType) => {
    setFilters((f) => ({
      ...INITIAL_FILTERS,
      vehicle_type: nextType,
      sort: f.sort,
      view: f.view,
    }))
  }

  const resetFilters = () =>
    setFilters((f) => ({ ...INITIAL_FILTERS, vehicle_type: f.vehicle_type, view: f.view }))

  const toggleCompare = (id) => {
    setCompareIds((prev) =>
      prev.includes(id) ? prev.filter((x) => x !== id) : prev.length < 3 ? [...prev, id] : prev
    )
  }

  const runCompare = async () => {
    if (compareIds.length < 2) return
    setComparing(true)
    try {
      const res = await api.compareModels({ model_ids: compareIds, state: 'Maharashtra' })
      setCompareData(res)
    } catch (e) {
      setError(e.message)
    } finally {
      setComparing(false)
    }
  }

  const isTwoWheeler = filters.vehicle_type === 'two_wheeler'
  const fourWheelers = models.filter((m) => m.vehicle_type === 'car')
  const twoWheelers = models.filter((m) => m.vehicle_type === 'two_wheeler')
  const counts = facets.counts || {}

  return (
    <section className="page">
      <div className="page-title">
        <div>
          <p className="eyebrow">India EV catalog</p>
          <h2>
            {filters.vehicle_type === 'car'
              ? '4-Wheeler Electric Cars'
              : filters.vehicle_type === 'two_wheeler'
                ? '2-Wheeler Electric Scooters & Bikes'
                : 'All Electric Vehicles in India'}
          </h2>
        </div>

        <div className="category-switcher" role="tablist" aria-label="Separate 4-Wheelers and 2-Wheelers">
          <button
            type="button"
            role="tab"
            aria-selected={filters.vehicle_type === 'car'}
            className={filters.vehicle_type === 'car' ? 'active' : ''}
            onClick={() => switchCategory('car')}
          >
            4-Wheelers {counts.car ? <span className="count-badge">{counts.car}</span> : null}
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={filters.vehicle_type === 'two_wheeler'}
            className={filters.vehicle_type === 'two_wheeler' ? 'active' : ''}
            onClick={() => switchCategory('two_wheeler')}
          >
            2-Wheelers {counts.two_wheeler ? <span className="count-badge">{counts.two_wheeler}</span> : null}
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={filters.vehicle_type === 'all'}
            className={filters.vehicle_type === 'all' ? 'active' : ''}
            onClick={() => switchCategory('all')}
          >
            All {counts.all ? <span className="count-badge">{counts.all}</span> : null}
          </button>
        </div>
      </div>

      {error && <p className="error">{error}</p>}

      <div className="panel form-stack">
        <div className="pill-row">
          <span className="muted small-text">
            Showing <strong>{models.length}</strong> {filters.vehicle_type === 'car' ? '4-wheeler(s)' : filters.vehicle_type === 'two_wheeler' ? '2-wheeler(s)' : 'EV model(s)'}
          </span>
          <button type="button" className="chip reset-chip" onClick={resetFilters}>Clear filters</button>
          {compareIds.length > 0 && (
            <button
              type="button"
              className="button primary"
              disabled={compareIds.length < 2 || comparing}
              onClick={runCompare}
            >
              {comparing ? 'Comparing…' : `Compare (${compareIds.length}/3)`}
            </button>
          )}
          {compareIds.length > 0 && (
            <button type="button" className="chip reset-chip" onClick={() => { setCompareIds([]); setCompareData(null) }}>
              Clear compare
            </button>
          )}
          <div className="view-toggle">
            <button type="button" className={filters.view === 'grid' ? 'active' : ''} onClick={() => updateFilter('view', 'grid')}>Grid</button>
            <button type="button" className={filters.view === 'list' ? 'active' : ''} onClick={() => updateFilter('view', 'list')}>List</button>
          </div>
        </div>

        <div className="filter-bar compact-grid">
          <Field label="Search">
            <input
              placeholder={isTwoWheeler ? 'e.g. Ola, Ather, TVS, Revolt' : 'e.g. Tata, Mahindra, BYD, MG'}
              value={filters.search}
              onChange={(e) => updateFilter('search', e.target.value)}
            />
          </Field>

          <Field label="Brand">
            <select value={filters.manufacturer} onChange={(e) => updateFilter('manufacturer', e.target.value)}>
              <option value="All">All brands ({facets.manufacturers.length})</option>
              {facets.manufacturers.map((x) => <option key={x} value={x}>{x}</option>)}
            </select>
          </Field>

          <Field label="Body style">
            <select value={filters.body_type} onChange={(e) => updateFilter('body_type', e.target.value)}>
              <option value="All">All body styles</option>
              {facets.body_types.map((x) => <option key={x} value={x}>{x}</option>)}
            </select>
          </Field>

          <Field label="Min price (₹)">
            <input
              type="number"
              min="0"
              step={isTwoWheeler ? 10000 : 100000}
              placeholder="Any"
              value={filters.min_price}
              onChange={(e) => updateFilter('min_price', e.target.value)}
            />
          </Field>

          <Field label="Max price (₹)">
            <input
              type="number"
              min="0"
              step={isTwoWheeler ? 10000 : 100000}
              placeholder="Any"
              value={filters.max_price}
              onChange={(e) => updateFilter('max_price', e.target.value)}
            />
          </Field>

          {!isTwoWheeler && (
            <Field label="Min seats">
              <input
                type="number"
                min="2"
                max="8"
                placeholder="Any"
                value={filters.min_seats}
                onChange={(e) => updateFilter('min_seats', e.target.value)}
              />
            </Field>
          )}

          <Field label="Sort">
            <select value={filters.sort} onChange={(e) => updateFilter('sort', e.target.value)}>
              <option value="price_asc">Price: low to high</option>
              <option value="price_desc">Price: high to low</option>
              <option value="range_desc">Range: high to low</option>
              <option value="battery_desc">Battery: high to low</option>
              <option value="speed_desc">Top speed: high to low</option>
            </select>
          </Field>
        </div>
      </div>

      {loading ? (
        <div className="skeleton-grid"><i /><i /><i /></div>
      ) : models.length === 0 ? (
        <div className="panel empty-state">
          <p>No EV models match your current filters.</p>
          <button type="button" className="button secondary spaced-top" onClick={resetFilters}>Reset filters</button>
        </div>
      ) : filters.vehicle_type === 'all' ? (
        <div className="form-stack">
          {fourWheelers.length > 0 && (
            <div className="category-group">
              <div className="category-section-head">
                <h3>4-Wheelers (Cars &amp; SUVs)</h3>
                <span className="count-badge">{fourWheelers.length}</span>
              </div>
              <div className={`vehicle-results ${filters.view}`}>
                {fourWheelers.map((m) => (
                  <VehicleCard
                    key={m.id}
                    m={m}
                    selectedForCompare={compareIds.includes(m.id)}
                    onToggleCompare={toggleCompare}
                    disableCompare={compareIds.length >= 3}
                  />
                ))}
              </div>
            </div>
          )}

          {twoWheelers.length > 0 && (
            <div className="category-group">
              <div className="category-section-head">
                <h3>2-Wheelers (Scooters, Mopeds &amp; Motorcycles)</h3>
                <span className="count-badge">{twoWheelers.length}</span>
              </div>
              <div className={`vehicle-results ${filters.view}`}>
                {twoWheelers.map((m) => (
                  <VehicleCard
                    key={m.id}
                    m={m}
                    selectedForCompare={compareIds.includes(m.id)}
                    onToggleCompare={toggleCompare}
                    disableCompare={compareIds.length >= 3}
                  />
                ))}
              </div>
            </div>
          )}
        </div>
      ) : (
        <div className={`vehicle-results ${filters.view}`}>
          {models.map((m) => (
            <VehicleCard
              key={m.id}
              m={m}
              selectedForCompare={compareIds.includes(m.id)}
              onToggleCompare={toggleCompare}
              disableCompare={compareIds.length >= 3}
            />
          ))}
        </div>
      )}

      {compareData && (
        <div className="drawer-backdrop" onClick={() => setCompareData(null)}>
          <aside className="drawer-panel wide" onClick={(e) => e.stopPropagation()} aria-label="Side-by-side EV comparison">
            <div className="drawer-head">
              <h3>Side-by-Side Comparison ({compareData.state})</h3>
              <button type="button" className="button secondary" onClick={() => setCompareData(null)}>Close</button>
            </div>
            <div className="compare-table-wrap">
              <table className="compare-table">
                <thead>
                  <tr>
                    <th>Metric</th>
                    {compareData.items.map((it) => (
                      <th key={it.model.id}>{it.model.make} {it.model.model}</th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  <tr><td>Ex-showroom price</td>{compareData.items.map((it) => <td key={it.model.id}>{inr(it.model.price_inr)}</td>)}</tr>
                  <tr><td>Battery pack</td>{compareData.items.map((it) => <td key={it.model.id}>{pub(it.model.battery_kwh, ' kWh')}</td>)}</tr>
                  <tr><td>Claimed range</td>{compareData.items.map((it) => <td key={it.model.id}>{pub(it.model.range_km, ' km')}</td>)}</tr>
                  <tr><td>Est. real-world range</td>{compareData.items.map((it) => <td key={it.model.id}>{pub(it.real_world_range_km, ' km')}</td>)}</tr>
                  <tr><td>Est. highway range</td>{compareData.items.map((it) => <td key={it.model.id}>{pub(it.highway_range_km, ' km')}</td>)}</tr>
                  <tr><td>5-yr TCO ({compareData.state})</td>{compareData.items.map((it) => <td key={it.model.id}>{it.tco_5yr_inr != null ? inr(it.tco_5yr_inr) : '—'}</td>)}</tr>
                  <tr><td>Running cost / km</td>{compareData.items.map((it) => <td key={it.model.id}>{it.running_cost_per_km_inr != null ? `₹${it.running_cost_per_km_inr}` : '—'}</td>)}</tr>
                  <tr><td>Top speed</td>{compareData.items.map((it) => <td key={it.model.id}>{pub(it.model.top_speed_kmph, ' km/h')}</td>)}</tr>
                  <tr><td>Warranty</td>{compareData.items.map((it) => <td key={it.model.id}>{pub(it.model.warranty_years, ' yr')}</td>)}</tr>
                </tbody>
              </table>
            </div>
          </aside>
        </div>
      )}
    </section>
  )
}
