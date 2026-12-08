import { useEffect, useRef, useState } from 'react'
import L from 'leaflet'
import 'leaflet/dist/leaflet.css'
import { api } from '../api/client'
import { ConfidenceBadge, Field, SkeletonPanel } from '../components/DemoKit'
import { notifyError, notifyToast } from '../utils/scenarios'

const CONNECTOR_OPTIONS = ['All', 'CCS2', 'Type 2', 'Bharat', 'CHAdeMO', 'Ather Grid']

let googleMapsPromise = null
function loadGoogleMapsScript(apiKey) {
  if (window.google?.maps) return Promise.resolve(window.google.maps)
  if (googleMapsPromise) return googleMapsPromise
  googleMapsPromise = new Promise((resolve, reject) => {
    window.gm_authFailure = () => reject(new Error('Google Maps JS auth failed'))
    const script = document.createElement('script')
    script.src = `https://maps.googleapis.com/maps/api/js?key=${encodeURIComponent(apiKey)}&v=weekly`
    script.async = true
    script.defer = true
    script.onload = () => (window.google?.maps ? resolve(window.google.maps) : reject(new Error('Maps JS unavailable')))
    script.onerror = () => reject(new Error('Failed to load Google Maps JS'))
    document.head.appendChild(script)
  })
  return googleMapsPromise
}

export default function ChargersPage() {
  const [cities, setCities] = useState([])
  const [mapEngine, setMapEngine] = useState('leaflet') // 'google' | 'leaflet'
  const [gmapsKey, setGmapsKey] = useState(null)
  const [center, setCenter] = useState({ lat: 28.6139, lon: 77.209, label: 'Delhi, Delhi' })
  const [searchQuery, setSearchQuery] = useState('')
  const [filters, setFilters] = useState({
    radius_km: 15,
    connector_type: 'All',
    min_power_kw: '',
    live: true,
  })
  const [result, setResult] = useState(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState(null)
  const [selectedId, setSelectedId] = useState(null)

  const mapElRef = useRef(null)
  const leafletMapRef = useRef(null)
  const leafletLayerRef = useRef(null)
  const leafletMarkersRef = useRef({})

  const googleMapRef = useRef(null)
  const googleOverlaysRef = useRef([])
  const googleMarkersRef = useRef({})
  const googleInfoRef = useRef(null)

  useEffect(() => {
    api.listChargerCities().then(setCities).catch(() => {})
    api.getChargerConfig()
      .then((cfg) => {
        const key = cfg?.google_maps_js_key || import.meta.env.VITE_GOOGLE_MAPS_API_KEY
        if (key) {
          setGmapsKey(key)
          loadGoogleMapsScript(key)
            .then(() => setMapEngine('google'))
            .catch(() => setMapEngine('leaflet'))
        }
      })
      .catch(() => {})
  }, [])

  // Initialize Leaflet when mapEngine === 'leaflet'
  useEffect(() => {
    if (mapEngine !== 'leaflet' || !mapElRef.current) return
    if (googleMapRef.current) {
      googleMapRef.current = null
    }
    if (leafletMapRef.current) return

    const map = L.map(mapElRef.current).setView([center.lat, center.lon], 12)
    L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
      attribution: '&copy; OpenStreetMap contributors',
      maxZoom: 19,
    }).addTo(map)
    const layerGroup = L.layerGroup().addTo(map)

    map.on('click', (ev) => {
      setCenter({
        lat: Number(ev.latlng.lat.toFixed(5)),
        lon: Number(ev.latlng.lng.toFixed(5)),
        label: `Pinned (${ev.latlng.lat.toFixed(3)}, ${ev.latlng.lng.toFixed(3)})`,
      })
    })

    leafletMapRef.current = map
    leafletLayerRef.current = layerGroup
    return () => {
      map.remove()
      leafletMapRef.current = null
      leafletLayerRef.current = null
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [mapEngine])

  // Initialize Google Map when mapEngine === 'google'
  useEffect(() => {
    if (mapEngine !== 'google' || !mapElRef.current || !window.google?.maps) return
    if (leafletMapRef.current) {
      leafletMapRef.current.remove()
      leafletMapRef.current = null
      leafletLayerRef.current = null
    }
    if (googleMapRef.current) return

    const map = new window.google.maps.Map(mapElRef.current, {
      center: { lat: center.lat, lng: center.lon },
      zoom: 12,
      mapTypeControl: false,
      streetViewControl: false,
    })
    googleInfoRef.current = new window.google.maps.InfoWindow()
    map.addListener('click', (ev) => {
      setCenter({
        lat: Number(ev.latLng.lat().toFixed(5)),
        lon: Number(ev.latLng.lng().toFixed(5)),
        label: `Pinned (${ev.latLng.lat().toFixed(3)}, ${ev.latLng.lng().toFixed(3)})`,
      })
    })
    googleMapRef.current = map
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [mapEngine, gmapsKey])

  // Fetch nearby chargers whenever center or filters change
  useEffect(() => {
    let active = true
    Promise.resolve()
      .then(() => {
        if (active) {
          setLoading(true)
          setError(null)
        }
        return api.findNearbyChargers({
          lat: center.lat,
          lon: center.lon,
          radius_km: filters.radius_km,
          connector_type: filters.connector_type,
          min_power_kw: filters.min_power_kw,
          live: filters.live,
        })
      })
      .then((data) => {
        if (active) setResult(data)
      })
      .catch((err) => {
        if (active) {
          setError(err.message)
          notifyError(err, 'Failed to fetch nearby charging stations.')
        }
      })
      .finally(() => {
        if (active) setLoading(false)
      })
    return () => { active = false }
  }, [center.lat, center.lon, filters.radius_km, filters.connector_type, filters.min_power_kw, filters.live])

  // Render markers on active map engine
  useEffect(() => {
    const zoom = filters.radius_km >= 30 ? 10 : filters.radius_km >= 15 ? 11 : 13

    if (mapEngine === 'google' && googleMapRef.current && window.google?.maps) {
      const gmaps = window.google.maps
      const map = googleMapRef.current
      googleOverlaysRef.current.forEach((ov) => ov.setMap(null))
      googleOverlaysRef.current = []
      googleMarkersRef.current = {}

      map.setCenter({ lat: center.lat, lng: center.lon })
      map.setZoom(zoom)

      const circle = new gmaps.Circle({
        map,
        center: { lat: center.lat, lng: center.lon },
        radius: filters.radius_km * 1000,
        strokeColor: '#067a68',
        strokeOpacity: 0.7,
        strokeWeight: 1.5,
        fillColor: '#067a68',
        fillOpacity: 0.08,
        clickable: false,
      })
      googleOverlaysRef.current.push(circle)

      const centerPin = new gmaps.Marker({
        map,
        position: { lat: center.lat, lng: center.lon },
        title: center.label,
        icon: {
          path: gmaps.SymbolPath.CIRCLE,
          scale: 8,
          fillColor: '#1d4ed8',
          fillOpacity: 1,
          strokeColor: '#ffffff',
          strokeWeight: 2.5,
        },
      })
      googleOverlaysRef.current.push(centerPin)

      if (result?.chargers) {
        result.chargers.forEach((ch) => {
          const isGoogle = ch.source.includes('Google')
          const isLive = isGoogle || ch.source.includes('live')
          const marker = new gmaps.Marker({
            map,
            position: { lat: ch.lat, lng: ch.lon },
            title: ch.name,
            icon: {
              path: gmaps.SymbolPath.CIRCLE,
              scale: 8,
              fillColor: isLive ? '#059669' : '#d97706',
              fillOpacity: 0.95,
              strokeColor: '#ffffff',
              strokeWeight: 2,
            },
          })
          const html = `
            <div style="min-width:190px;font-family:system-ui,sans-serif;font-size:12px;color:#111;">
              <strong>${ch.name}</strong><br/>
              <span>${ch.operator || ch.address || 'Operator not listed'}</span><br/>
              <span>${ch.connector_type || 'Connector not listed'} · ${ch.power_kw ? `${ch.power_kw} kW` : 'kW N/A'}</span><br/>
              ${ch.availability_note ? `<span><b>${ch.availability_note}</b></span><br/>` : ''}
              <span><b>${ch.distance_km} km</b> away · ${ch.source}</span><br/>
              <a href="${ch.google_maps_url}" target="_blank" rel="noreferrer">Directions (Google Maps)</a>
            </div>
          `
          marker.addListener('click', () => {
            setSelectedId(ch.id)
            googleInfoRef.current.setContent(html)
            googleInfoRef.current.open(map, marker)
          })
          googleOverlaysRef.current.push(marker)
          googleMarkersRef.current[ch.id] = { marker, html }
        })
      }
      return
    }

    const map = leafletMapRef.current
    const layer = leafletLayerRef.current
    if (!map || !layer) return
    layer.clearLayers()
    leafletMarkersRef.current = {}

    map.setView([center.lat, center.lon], zoom)

    L.circle([center.lat, center.lon], {
      radius: filters.radius_km * 1000,
      color: '#067a68',
      fillColor: '#067a68',
      fillOpacity: 0.08,
      weight: 1.5,
    }).addTo(layer)

    L.circleMarker([center.lat, center.lon], {
      radius: 8,
      color: '#ffffff',
      weight: 2.5,
      fillColor: '#1d4ed8',
      fillOpacity: 1,
    })
      .bindPopup(`<strong>Search center</strong><br/>${center.label}`)
      .addTo(layer)

    if (result?.chargers) {
      result.chargers.forEach((ch) => {
        const isLive = ch.source.includes('live') || ch.source.includes('Google')
        const marker = L.circleMarker([ch.lat, ch.lon], {
          radius: 8,
          color: '#ffffff',
          weight: 2,
          fillColor: isLive ? '#059669' : '#d97706',
          fillOpacity: 0.95,
        })
        const popupHtml = `
          <div style="min-width:190px;font-family:system-ui,sans-serif;font-size:12px;">
            <strong>${ch.name}</strong><br/>
            <span>${ch.operator || ch.address || 'Operator not listed'}</span><br/>
            <span>${ch.connector_type || 'Connector not listed'} · ${ch.power_kw ? `${ch.power_kw} kW` : 'kW N/A'}</span><br/>
            <span><b>${ch.distance_km} km</b> away · ${ch.source}</span><br/>
            <a href="${ch.google_maps_url}" target="_blank" rel="noreferrer">Directions (Google Maps)</a>
          </div>
        `
        marker.bindPopup(popupHtml)
        marker.on('click', () => setSelectedId(ch.id))
        marker.addTo(layer)
        leafletMarkersRef.current[ch.id] = marker
      })
    }
  }, [mapEngine, center, filters.radius_km, result])

  const useMyLocation = () => {
    if (!navigator.geolocation) {
      notifyToast({ type: 'error', message: 'Geolocation is not supported by this browser.' })
      return
    }
    navigator.geolocation.getCurrentPosition(
      (pos) => {
        setCenter({
          lat: Number(pos.coords.latitude.toFixed(5)),
          lon: Number(pos.coords.longitude.toFixed(5)),
          label: 'Your current location',
        })
      },
      () => {
        notifyToast({ type: 'error', message: 'Could not read GPS location. Select a city or click on the map.' })
      },
      { timeout: 8000 },
    )
  }

  const handleGeocode = async (e) => {
    e.preventDefault()
    if (!searchQuery.trim()) return
    try {
      const hit = await api.geocodeLocation(searchQuery.trim())
      setCenter({ lat: hit.lat, lon: hit.lon, label: hit.label })
    } catch (err) {
      notifyError(err, 'Location not found.')
    }
  }

  const focusStation = (ch) => {
    setSelectedId(ch.id)
    if (mapEngine === 'google' && googleMapRef.current && googleMarkersRef.current[ch.id]) {
      const { marker, html } = googleMarkersRef.current[ch.id]
      googleMapRef.current.panTo({ lat: ch.lat, lng: ch.lon })
      googleInfoRef.current.setContent(html)
      googleInfoRef.current.open(googleMapRef.current, marker)
      return
    }
    const map = leafletMapRef.current
    const marker = leafletMarkersRef.current[ch.id]
    if (map && marker) {
      map.panTo([ch.lat, ch.lon])
      marker.openPopup()
    }
  }

  return (
    <section className="page">
      <div className="page-title">
        <div>
          <p className="eyebrow">Charging map</p>
          <h2>Find EV charging stations near you</h2>
        </div>
        <ConfidenceBadge type={result?.google_maps_configured || result?.live_osm_used ? 'Verified' : 'Demo'} />
      </div>

      <p className="disclaimer">
        Queries Google Places API (New, distance-ranked) and OpenStreetMap Overpass (up to 250 stations) when live
        lookup is enabled, falling back to seeded hubs when offline.
      </p>

      <div className="panel form-stack">
        <div className="pill-row">
          <button type="button" className="button primary" onClick={useMyLocation}>⌖ Use my location</button>
          <a
            className="button secondary"
            style={{ textDecoration: 'none' }}
            href={`https://www.google.com/maps/search/EV+charging+station/@${center.lat},${center.lon},13z`}
            target="_blank"
            rel="noreferrer"
          >
            Search all in Google Maps ↗
          </a>
          <select
            aria-label="Jump to Indian city"
            value=""
            onChange={(e) => {
              const city = cities.find((c) => c.name === e.target.value)
              if (city) setCenter({ lat: city.lat, lon: city.lon, label: `${city.name}, ${city.state}` })
            }}
          >
            <option value="">Jump to Indian city…</option>
            {cities.map((c) => <option key={c.name} value={c.name}>{c.name} ({c.state})</option>)}
          </select>
          <form onSubmit={handleGeocode} className="inline-search">
            <input
              type="text"
              placeholder="Search area or city in India…"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
            />
            <button type="submit" className="button secondary">Locate</button>
          </form>
        </div>

        <div className="filter-bar compact-grid">
          <Field label="Radius">
            <select value={filters.radius_km} onChange={(e) => setFilters((f) => ({ ...f, radius_km: Number(e.target.value) }))}>
              {[5, 10, 15, 25, 50].map((r) => <option key={r} value={r}>{r} km</option>)}
            </select>
          </Field>
          <Field label="Connector type">
            <select value={filters.connector_type} onChange={(e) => setFilters((f) => ({ ...f, connector_type: e.target.value }))}>
              {CONNECTOR_OPTIONS.map((c) => <option key={c} value={c}>{c}</option>)}
            </select>
          </Field>
          <Field label="Min power (kW)">
            <input
              type="number"
              min="0"
              step="10"
              placeholder="Any"
              value={filters.min_power_kw}
              onChange={(e) => setFilters((f) => ({ ...f, min_power_kw: e.target.value }))}
            />
          </Field>
          <label className="checkbox-field">
            <input
              type="checkbox"
              checked={filters.live}
              onChange={(e) => setFilters((f) => ({ ...f, live: e.target.checked }))}
            />
            <span>Include live map stations</span>
          </label>
        </div>
      </div>

      {result?.live_osm_note && (
        <div className="warning-box">{result.live_osm_note}</div>
      )}
      {error && <p className="error">{error}</p>}

      <div className="map-layout">
        <div className="map-card">
          <div ref={mapElRef} className="leaflet-container-box" />
          <div className="chart-legend">
            <span><i className="dot ev" /> Live station ({mapEngine === 'google' ? 'Google Maps' : 'OpenStreetMap'})</span>
            <span><i className="dot ice" /> Local seeded station (fallback)</span>
          </div>
        </div>

        <div className="charger-list-col">
          <h3>
            {loading ? 'Searching…' : `${result?.count ?? 0} stations within ${filters.radius_km} km`}
          </h3>
          {result?.providers_used?.length > 0 && (
            <small className="muted">Sources: {result.providers_used.join(' · ')}</small>
          )}
          {loading ? (
            <SkeletonPanel cards={2} />
          ) : !result || result.chargers.length === 0 ? (
            <div className="panel empty-state">
              <p>No stations matched inside {filters.radius_km} km. Try increasing the search radius or clearing connector filters.</p>
            </div>
          ) : (
            <div className="charger-cards">
              {result.chargers.map((ch) => (
                <article
                  key={ch.id}
                  className={`charger-card ${selectedId === ch.id ? 'selected' : ''}`}
                  onClick={() => focusStation(ch)}
                >
                  <div className="charger-head">
                    <strong>{ch.name}</strong>
                    <div className="pill-row">
                      {ch.ocpi_status && ch.ocpi_status !== 'UNKNOWN' && (
                        <span className={`rule-badge ${ch.ocpi_status === 'AVAILABLE' ? 'eligible' : 'ineligible'}`}>
                          {ch.ocpi_status}
                        </span>
                      )}
                      <span className="distance-pill">{ch.distance_km} km</span>
                    </div>
                  </div>
                  <p className="muted">
                    {ch.operator || ch.address || 'Operator not listed'}
                    {ch.city ? ` · ${ch.city}` : ''}
                  </p>
                  {ch.availability_note && (
                    <p className="muted" style={{ fontSize: '0.76rem', margin: '0.15rem 0' }}>
                      Status: <b>{ch.availability_note}</b>
                    </p>
                  )}
                  <div className="spec-meta-grid">
                    <span>Connector: <b>{ch.connector_type || 'Not published'}</b></span>
                    <span>Power: <b>{ch.power_kw ? `${ch.power_kw} kW` : 'Not published'}</b></span>
                    <span>Tariff: <b>{ch.tariff_note || (ch.price_per_kwh ? `₹${ch.price_per_kwh}/kWh` : 'Not published')}</b></span>
                    <span>Source: <b>{ch.source}</b></span>
                  </div>
                  <div className="doc-links" onClick={(e) => e.stopPropagation()}>
                    <a href={ch.google_maps_url} target="_blank" rel="noreferrer">Directions (Google Maps) ↗</a>
                    <a href={ch.osm_url} target="_blank" rel="noreferrer">View on OpenStreetMap ↗</a>
                  </div>
                </article>
              ))}
            </div>
          )}
        </div>
      </div>
    </section>
  )
}
