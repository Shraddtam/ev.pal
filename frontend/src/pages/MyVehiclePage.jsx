import { useEffect, useState } from 'react'
import { api } from '../api/client'
import { ConfidenceBadge, Copilot, Field, SkeletonPanel } from '../components/DemoKit'
import { notifyError, notifyToast } from '../utils/scenarios'

const EMPTY_VEHICLE = {
  catalog_model_id: '',
  nickname: '',
  make: '',
  model: '',
  variant_name: '',
  vehicle_type: 'car',
  registration_number: '',
  vin: '',
  color: '',
  purchase_date: '',
  purchase_price_inr: '',
  odometer_km: 12000,
  battery_kwh: '',
  claimed_range_km: '',
  fast_charge_pct: 20,
  climate_zone: 'temperate',
  warranty_expiry_date: '',
  insurance_provider: '',
  insurance_policy_no: '',
  insurance_expiry_date: '',
  service_center_name: '',
  service_center_email: '',
  service_center_phone: '',
  service_center_address: '',
  notes: '',
}

const EMPTY_ISSUE = {
  title: '',
  category: 'charging',
  severity: 'medium',
  occurred_at: new Date().toISOString().slice(0, 10),
  odometer_km: '',
  symptoms: '',
  warning_lights: '',
  environment_notes: '',
}

const CATEGORY_LABELS = {
  battery: 'Battery & HV Pack',
  charging: 'AC / DC Charging',
  motor_drivetrain: 'Motor & Drivetrain',
  brakes_suspension: 'Brakes, Tyres & Suspension',
  software_infotainment: 'Software, App & Display',
  hvac_thermal: 'AC & Thermal Cooling',
  body_exterior: 'Body, Trim & Lights',
  other: 'Other',
}

const CHANNEL_LABELS = {
  smtp_email: 'Agent Direct Email (SMTP with PDF + Photos)',
  gmail_web: 'Gmail Web Compose',
  mailto: 'Default Email App (mailto)',
  whatsapp: 'WhatsApp Service Advisor',
  webhook: 'Service Portal / CRM Webhook (JSON + PDF)',
}

function cleanOptionalPayload(raw, numericKeys = []) {
  const numSet = new Set(numericKeys)
  const out = {}
  Object.entries(raw).forEach(([k, v]) => {
    if (v === '' || v === null || v === undefined) {
      out[k] = null
    } else if (numSet.has(k)) {
      out[k] = Number(v)
    } else {
      out[k] = v
    }
  })
  return out
}

function IssueDispatchBox({ issue, vehicle, smtpConfigured, onDispatched }) {
  const [open, setOpen] = useState(false)
  const [channel, setChannel] = useState(smtpConfigured ? 'smtp_email' : 'gmail_web')
  const [recipientName, setRecipientName] = useState(vehicle.service_center_name || '')
  const [recipientContact, setRecipientContact] = useState(
    vehicle.service_center_email || vehicle.service_center_phone || ''
  )
  const [customNote, setCustomNote] = useState('')
  const [subject, setSubject] = useState('')
  const [messageBody, setMessageBody] = useState('')
  const [drafting, setDrafting] = useState(false)
  const [sending, setSending] = useState(false)
  const [lastDispatch, setLastDispatch] = useState(null)

  const handleChannelChange = (nextChannel) => {
    setChannel(nextChannel)
    if (nextChannel === 'whatsapp') {
      if (!recipientContact || recipientContact.includes('@')) {
        setRecipientContact(vehicle.service_center_phone || '')
      }
    } else if (nextChannel !== 'webhook') {
      if (!recipientContact || !recipientContact.includes('@')) {
        setRecipientContact(vehicle.service_center_email || '')
      }
    }
  }

  const handleDraft = async () => {
    setDrafting(true)
    try {
      const res = await api.draftIssueMessage(issue.id, {
        recipient_name: recipientName || null,
        custom_note: customNote || null,
        use_ai: true,
      })
      setSubject(res.subject)
      setMessageBody(res.body)
      notifyToast({
        type: 'success',
        message: `Drafted service message (${res.generated_by === 'gemini' ? 'Gemini AI' : 'template'}).`,
      })
    } catch (err) {
      notifyError(err, 'Failed to draft service message.')
    } finally {
      setDrafting(false)
    }
  }

  const handleSend = async (e) => {
    e.preventDefault()
    if (!recipientContact.trim()) {
      notifyToast({ type: 'error', message: 'Enter an email, phone number, or webhook URL.' })
      return
    }
    setSending(true)
    try {
      const res = await api.dispatchIssue(issue.id, {
        channel,
        recipient_contact: recipientContact.trim(),
        recipient_name: recipientName.trim() || null,
        subject: subject.trim() || null,
        message_body: messageBody.trim() || null,
        custom_note: customNote.trim() || null,
        use_ai_draft_if_empty: true,
      })
      setSubject(res.subject)
      setMessageBody(res.message_body)
      setLastDispatch(res)
      notifyToast({
        type: 'success',
        message: res.smtp_sent ? 'Email sent with PDF & attachments!' : 'Service report prepared for dispatch.',
      })
      onDispatched()
    } catch (err) {
      notifyError(err, 'Could not dispatch issue report.')
    } finally {
      setSending(false)
    }
  }

  const copyBody = () => {
    if (!messageBody) return
    navigator.clipboard?.writeText(`${subject}\n\n${messageBody}`)
    notifyToast({ type: 'success', message: 'Copied service message to clipboard.' })
  }

  return (
    <div className="dispatch-box">
      <button type="button" className="button copilot-button" onClick={() => setOpen(!open)}>
        ✉ {open ? 'Hide Service Dispatch' : 'Send / Mail to Service Center or Contact'}
      </button>

      {open && (
        <form onSubmit={handleSend} className="copilot-panel form-stack">
          <div className="form-grid">
            <Field label="Delivery method">
              <select value={channel} onChange={(e) => handleChannelChange(e.target.value)}>
                {Object.entries(CHANNEL_LABELS).map(([val, label]) => (
                  <option key={val} value={val}>{label}</option>
                ))}
              </select>
            </Field>
            <Field label="Recipient / Service center name">
              <input
                value={recipientName}
                placeholder="e.g. Tata Motors EV Service Pune"
                onChange={(e) => setRecipientName(e.target.value)}
              />
            </Field>
            <Field
              label={
                channel === 'whatsapp'
                  ? 'WhatsApp / Phone number'
                  : channel === 'webhook'
                    ? 'Webhook URL'
                    : 'Recipient email address'
              }
            >
              <input
                required
                value={recipientContact}
                placeholder={
                  channel === 'whatsapp'
                    ? '+91 98XXXXXXXX'
                    : channel === 'webhook'
                      ? 'https://...'
                      : 'service@dealer.example.com'
                }
                onChange={(e) => setRecipientContact(e.target.value)}
              />
            </Field>
            <Field label="Extra note for advisor (opt.)">
              <input
                value={customNote}
                placeholder="e.g. Requesting pickup on Saturday morning"
                onChange={(e) => setCustomNote(e.target.value)}
              />
            </Field>
          </div>

          <div className="pill-row">
            <button type="button" className="button secondary" onClick={handleDraft} disabled={drafting}>
              {drafting ? 'Drafting…' : '✦ Draft message with AI Agent'}
            </button>
            {messageBody && (
              <button type="button" className="button secondary" onClick={copyBody}>Copy text</button>
            )}
            <a
              className="button secondary"
              style={{ textDecoration: 'none' }}
              href={api.issueExportUrl(issue.id, 'pdf')}
            >
              Download PDF packet
            </a>
          </div>

          <Field label="Subject">
            <input
              value={subject}
              placeholder="Auto-generated if left blank"
              onChange={(e) => setSubject(e.target.value)}
            />
          </Field>
          <Field label="Message body (grounded in your vehicle & issue log)">
            <textarea
              rows={7}
              value={messageBody}
              placeholder="Click 'Draft message with AI Agent' to review/edit before sending, or click Send directly."
              onChange={(e) => setMessageBody(e.target.value)}
            />
          </Field>

          <div className="form-actions">
            <button type="submit" className="button primary" disabled={sending}>
              {sending ? 'Dispatching…' : 'Dispatch Report'}
            </button>
          </div>

          {lastDispatch && (
            <div className="warning-box">
              <strong>{lastDispatch.instructions}</strong>
              <div className="pill-row" style={{ marginTop: '0.55rem' }}>
                {lastDispatch.action_url && (
                  <a
                    className="button primary"
                    style={{ textDecoration: 'none' }}
                    href={lastDispatch.action_url}
                    target="_blank"
                    rel="noreferrer"
                  >
                    Open & Send Now ↗
                  </a>
                )}
                {lastDispatch.secondary_url && (
                  <a
                    className="button secondary"
                    style={{ textDecoration: 'none' }}
                    href={lastDispatch.secondary_url}
                    target="_blank"
                    rel="noreferrer"
                  >
                    Alternate Mail Option ↗
                  </a>
                )}
              </div>
            </div>
          )}
        </form>
      )}
    </div>
  )
}

export default function MyVehiclePage({ user = null, authChecked = true, onOpenAuth = null, onAuthChange = null }) {
  const [catalog, setCatalog] = useState([])
  const [config, setConfig] = useState({ smtp_configured: false })
  const [vehicles, setVehicles] = useState([])
  const [selectedVehicleId, setSelectedVehicleId] = useState(null)
  const [showVehicleForm, setShowVehicleForm] = useState(false)
  const [editingVehicleId, setEditingVehicleId] = useState(null)
  const [vehicleForm, setVehicleForm] = useState(EMPTY_VEHICLE)
  const [savingVehicle, setSavingVehicle] = useState(false)

  const [issues, setIssues] = useState([])
  const [issueForm, setIssueForm] = useState(EMPTY_ISSUE)
  const [pendingFiles, setPendingFiles] = useState([])
  const [pendingCaption, setPendingCaption] = useState('')
  const [savingIssue, setSavingIssue] = useState(false)
  const [loading, setLoading] = useState(false)
  const [claiming, setClaiming] = useState(false)

  const loadGarage = async (preferId = null) => {
    setLoading(true)
    try {
      const list = await api.listMyVehicles()
      setVehicles(list)
      if (list.length === 0) {
        setSelectedVehicleId(null)
        setShowVehicleForm(true)
      } else {
        const nextId = preferId && list.some((v) => v.id === preferId) ? preferId : list[0].id
        setSelectedVehicleId(nextId)
      }
    } catch (err) {
      if (err.status !== 401) {
        notifyError(err, 'Failed to load My Vehicle garage.')
      }
    } finally {
      setLoading(false)
    }
  }

  const loadIssues = async (vid) => {
    if (!vid) {
      setIssues([])
      return
    }
    try {
      const list = await api.listVehicleIssues(vid)
      setIssues(list)
    } catch (err) {
      if (err.status !== 401) {
        notifyError(err, 'Failed to load vehicle issues.')
      }
    }
  }

  useEffect(() => {
    api.listModels().then(setCatalog).catch(() => {})
    api.getMyVehicleConfig().then(setConfig).catch(() => {})
  }, [])

  const userId = user?.id || null

  useEffect(() => {
    if (!authChecked || !userId) return
    let active = true
    api.listMyVehicles()
      .then((list) => {
        if (!active) return
        setVehicles(list)
        if (list.length === 0) {
          setSelectedVehicleId(null)
          setShowVehicleForm(true)
        } else {
          setSelectedVehicleId(list[0].id)
          setShowVehicleForm(false)
        }
      })
      .catch((err) => {
        if (active && err.status !== 401) {
          notifyError(err, 'Failed to load My Vehicle garage.')
        }
      })
    return () => {
      active = false
    }
  }, [authChecked, userId])

  const claimLegacyVehicles = async () => {
    setClaiming(true)
    try {
      const res = await api.claimLocalData()
      const fresh = await api.getMe()
      if (onAuthChange) onAuthChange(fresh)
      notifyToast({
        type: 'success',
        message: `Imported ${res.claimed_vehicles} local vehicle(s) into your account.`,
      })
      await loadGarage()
    } catch (err) {
      notifyError(err, 'Could not import local vehicles.')
    } finally {
      setClaiming(false)
    }
  }

  useEffect(() => {
    if (selectedVehicleId) {
      loadIssues(selectedVehicleId)
      const v = vehicles.find((item) => item.id === selectedVehicleId)
      if (v) {
        setIssueForm((prev) => ({ ...prev, odometer_km: v.odometer_km }))
      }
    } else {
      setIssues([])
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selectedVehicleId])

  const activeVehicle = vehicles.find((v) => v.id === selectedVehicleId) || null

  const prefillFromCatalog = (e) => {
    const modelId = e.target.value
    const found = catalog.find((m) => m.id === modelId)
    if (!found) {
      setVehicleForm((f) => ({ ...f, catalog_model_id: '' }))
      return
    }
    setVehicleForm((f) => ({
      ...f,
      catalog_model_id: found.id,
      make: found.make,
      model: found.model,
      variant_name: found.variant_name || '',
      vehicle_type: found.vehicle_type || 'car',
      battery_kwh: found.battery_kwh ?? '',
      claimed_range_km: found.range_km ?? '',
      purchase_price_inr: f.purchase_price_inr || (found.price_inr ?? ''),
    }))
  }

  const startAddVehicle = () => {
    setEditingVehicleId(null)
    setVehicleForm(EMPTY_VEHICLE)
    setShowVehicleForm(true)
  }

  const startEditVehicle = (v) => {
    setEditingVehicleId(v.id)
    setVehicleForm({
      catalog_model_id: v.catalog_model_id || '',
      nickname: v.nickname || '',
      make: v.make || '',
      model: v.model || '',
      variant_name: v.variant_name || '',
      vehicle_type: v.vehicle_type || 'car',
      registration_number: v.registration_number || '',
      vin: v.vin || '',
      color: v.color || '',
      purchase_date: v.purchase_date || '',
      purchase_price_inr: v.purchase_price_inr ?? '',
      odometer_km: v.odometer_km ?? 0,
      battery_kwh: v.battery_kwh ?? '',
      claimed_range_km: v.claimed_range_km ?? '',
      fast_charge_pct: v.fast_charge_pct ?? 20,
      climate_zone: v.climate_zone || 'temperate',
      warranty_expiry_date: v.warranty_expiry_date || '',
      insurance_provider: v.insurance_provider || '',
      insurance_policy_no: v.insurance_policy_no || '',
      insurance_expiry_date: v.insurance_expiry_date || '',
      service_center_name: v.service_center_name || '',
      service_center_email: v.service_center_email || '',
      service_center_phone: v.service_center_phone || '',
      service_center_address: v.service_center_address || '',
      notes: v.notes || '',
    })
    setShowVehicleForm(true)
  }

  const saveVehicle = async (e) => {
    e.preventDefault()
    setSavingVehicle(true)
    try {
      const payload = cleanOptionalPayload(vehicleForm, [
        'purchase_price_inr',
        'odometer_km',
        'battery_kwh',
        'claimed_range_km',
        'fast_charge_pct',
      ])
      payload.odometer_km = Number(vehicleForm.odometer_km || 0)
      payload.fast_charge_pct = Number(vehicleForm.fast_charge_pct || 0)
      payload.make = vehicleForm.make.trim()
      payload.model = vehicleForm.model.trim()
      payload.vehicle_type = vehicleForm.vehicle_type
      payload.climate_zone = vehicleForm.climate_zone

      let saved
      if (editingVehicleId) {
        saved = await api.updateMyVehicle(editingVehicleId, payload)
        notifyToast({ type: 'success', message: 'Updated vehicle profile.' })
      } else {
        saved = await api.createMyVehicle(payload)
        notifyToast({ type: 'success', message: `Added ${saved.make} ${saved.model} to your garage.` })
      }
      setShowVehicleForm(false)
      setEditingVehicleId(null)
      await loadGarage(saved.id)
    } catch (err) {
      notifyError(err, 'Could not save vehicle profile.')
    } finally {
      setSavingVehicle(false)
    }
  }

  const removeVehicle = async (id) => {
    try {
      await api.deleteMyVehicle(id)
      notifyToast({ type: 'info', message: 'Removed vehicle from garage.' })
      await loadGarage()
    } catch (err) {
      notifyError(err, 'Could not delete vehicle.')
    }
  }

  const submitIssue = async (e) => {
    e.preventDefault()
    if (!activeVehicle) return
    setSavingIssue(true)
    try {
      const payload = {
        title: issueForm.title.trim(),
        category: issueForm.category,
        severity: issueForm.severity,
        occurred_at: issueForm.occurred_at || null,
        odometer_km: issueForm.odometer_km === '' ? activeVehicle.odometer_km : Number(issueForm.odometer_km),
        symptoms: issueForm.symptoms.trim(),
        warning_lights: issueForm.warning_lights.trim() || null,
        environment_notes: issueForm.environment_notes.trim() || null,
      }
      const created = await api.createVehicleIssue(activeVehicle.id, payload)
      for (const file of pendingFiles) {
        await api.uploadIssueAttachment(created.id, file, pendingCaption)
      }
      setIssueForm({ ...EMPTY_ISSUE, odometer_km: payload.odometer_km })
      setPendingFiles([])
      setPendingCaption('')
      notifyToast({ type: 'success', message: `Logged issue #${created.id}.` })
      await loadGarage(activeVehicle.id)
      await loadIssues(activeVehicle.id)
    } catch (err) {
      notifyError(err, 'Could not log vehicle issue.')
    } finally {
      setSavingIssue(false)
    }
  }

  const uploadExtraFile = async (issueId, fileList) => {
    if (!fileList || fileList.length === 0) return
    try {
      for (const file of Array.from(fileList)) {
        await api.uploadIssueAttachment(issueId, file, '')
      }
      notifyToast({ type: 'success', message: 'Attached file(s) to issue.' })
      await loadIssues(activeVehicle.id)
    } catch (err) {
      notifyError(err, 'Attachment upload failed.')
    }
  }

  const changeIssueStatus = async (issueId, nextStatus) => {
    try {
      await api.updateVehicleIssue(issueId, { status: nextStatus })
      await loadGarage(activeVehicle.id)
      await loadIssues(activeVehicle.id)
    } catch (err) {
      notifyError(err, 'Could not update issue status.')
    }
  }

  const removeIssue = async (issueId) => {
    try {
      await api.deleteVehicleIssue(issueId)
      notifyToast({ type: 'info', message: `Deleted issue #${issueId}.` })
      await loadGarage(activeVehicle.id)
      await loadIssues(activeVehicle.id)
    } catch (err) {
      notifyError(err, 'Could not delete issue.')
    }
  }

  if (!authChecked || loading) {
    return (
      <section className="page">
        <SkeletonPanel cards={3} />
      </section>
    )
  }

  if (!user) {
    return (
      <section className="page">
        <div className="panel auth-gate-card">
          <p className="eyebrow">Protected owner garage</p>
          <h2>Sign in to access My Vehicle</h2>
          <p className="muted">
            Your personal EV profile (registration plate, VIN, warranty, insurance policy, diagnostic photos, and
            service-center dispatches) is strictly isolated to your authenticated EV Pal account.
          </p>
          <div className="form-actions">
            <button type="button" className="button primary" onClick={onOpenAuth}>
              Sign in or Create account
            </button>
          </div>
        </div>
      </section>
    )
  }

  return (
    <section className="page">
      {user.unowned_local_vehicles > 0 && (
        <div className="claim-banner">
          <p>
            You have <strong>{user.unowned_local_vehicles}</strong> vehicle(s) created locally before signing in.
          </p>
          <button type="button" className="button secondary" disabled={claiming} onClick={claimLegacyVehicles}>
            {claiming ? 'Importing…' : 'Import into my account'}
          </button>
        </div>
      )}
      <div className="page-title">
        <div>
          <p className="eyebrow">Owner garage & service log</p>
          <h2>My Vehicle</h2>
        </div>
        <div className="pill-row">
          {vehicles.map((v) => (
            <button
              key={v.id}
              type="button"
              className={v.id === selectedVehicleId ? 'chip active' : 'chip'}
              onClick={() => { setSelectedVehicleId(v.id); setShowVehicleForm(false) }}
            >
              {v.nickname || `${v.make} ${v.model}`} {v.registration_number ? `· ${v.registration_number}` : ''}
            </button>
          ))}
          <button type="button" className="button secondary" onClick={startAddVehicle}>+ Add EV</button>
        </div>
      </div>

      {showVehicleForm && (
        <form onSubmit={saveVehicle} className="panel form-stack">
          <div className="saved-item-head">
            <h3>{editingVehicleId ? 'Edit My EV Profile' : 'Register Your EV'}</h3>
            {vehicles.length > 0 && (
              <button type="button" className="button secondary" onClick={() => setShowVehicleForm(false)}>Cancel</button>
            )}
          </div>

          <div className="form-grid">
            <Field label="Prefill from EV Pal catalog (opt.)">
              <select value={vehicleForm.catalog_model_id} onChange={prefillFromCatalog}>
                <option value="">Custom / enter manually</option>
                <optgroup label="4-Wheelers (Cars)">
                  {catalog.filter((m) => m.vehicle_type === 'car').map((m) => (
                    <option key={m.id} value={m.id}>{m.make} {m.model} ({m.variant_name || m.body_type})</option>
                  ))}
                </optgroup>
                <optgroup label="2-Wheelers (Scooters & Bikes)">
                  {catalog.filter((m) => m.vehicle_type === 'two_wheeler').map((m) => (
                    <option key={m.id} value={m.id}>{m.make} {m.model} ({m.variant_name || m.body_type})</option>
                  ))}
                </optgroup>
              </select>
            </Field>
            <Field label="Nickname (opt.)">
              <input value={vehicleForm.nickname} placeholder="e.g. Daily Commuter" onChange={(e) => setVehicleForm({ ...vehicleForm, nickname: e.target.value })} />
            </Field>
            <Field label="Make *">
              <input required value={vehicleForm.make} placeholder="e.g. Tata, Ather, MG" onChange={(e) => setVehicleForm({ ...vehicleForm, make: e.target.value })} />
            </Field>
            <Field label="Model *">
              <input required value={vehicleForm.model} placeholder="e.g. Nexon.ev, 450X" onChange={(e) => setVehicleForm({ ...vehicleForm, model: e.target.value })} />
            </Field>
            <Field label="Variant / Trim">
              <input value={vehicleForm.variant_name} placeholder="e.g. Empowered 45" onChange={(e) => setVehicleForm({ ...vehicleForm, variant_name: e.target.value })} />
            </Field>
            <Field label="Vehicle category">
              <select value={vehicleForm.vehicle_type} onChange={(e) => setVehicleForm({ ...vehicleForm, vehicle_type: e.target.value })}>
                <option value="car">Car (4W)</option>
                <option value="two_wheeler">Two-wheeler (2W)</option>
                <option value="three_wheeler">Three-wheeler (3W)</option>
              </select>
            </Field>
            <Field label="Registration number">
              <input value={vehicleForm.registration_number} placeholder="e.g. MH-14-EV-4021" onChange={(e) => setVehicleForm({ ...vehicleForm, registration_number: e.target.value })} />
            </Field>
            <Field label="VIN / Chassis number">
              <input value={vehicleForm.vin} placeholder="Optional 17-char VIN" onChange={(e) => setVehicleForm({ ...vehicleForm, vin: e.target.value })} />
            </Field>
            <Field label="Color">
              <input value={vehicleForm.color} placeholder="e.g. Teal Blue" onChange={(e) => setVehicleForm({ ...vehicleForm, color: e.target.value })} />
            </Field>
            <Field label="Odometer reading (km) *">
              <input required type="number" min="0" value={vehicleForm.odometer_km} onChange={(e) => setVehicleForm({ ...vehicleForm, odometer_km: e.target.value })} />
            </Field>
            <Field label="Battery pack (kWh)">
              <input type="number" step="0.1" min="0.5" value={vehicleForm.battery_kwh} onChange={(e) => setVehicleForm({ ...vehicleForm, battery_kwh: e.target.value })} />
            </Field>
            <Field label="Claimed range (km)">
              <input type="number" min="10" value={vehicleForm.claimed_range_km} onChange={(e) => setVehicleForm({ ...vehicleForm, claimed_range_km: e.target.value })} />
            </Field>
            <Field label="Purchase date">
              <input type="date" value={vehicleForm.purchase_date} onChange={(e) => setVehicleForm({ ...vehicleForm, purchase_date: e.target.value })} />
            </Field>
            <Field label="Purchase price (₹)">
              <input type="number" min="0" step="1000" value={vehicleForm.purchase_price_inr} onChange={(e) => setVehicleForm({ ...vehicleForm, purchase_price_inr: e.target.value })} />
            </Field>
            <Field label="Fast-charge share (%)">
              <input type="number" min="0" max="100" value={vehicleForm.fast_charge_pct} onChange={(e) => setVehicleForm({ ...vehicleForm, fast_charge_pct: e.target.value })} />
            </Field>
            <Field label="Climate zone">
              <select value={vehicleForm.climate_zone} onChange={(e) => setVehicleForm({ ...vehicleForm, climate_zone: e.target.value })}>
                <option value="temperate">Temperate</option>
                <option value="hot">Hot</option>
                <option value="cold">Cold</option>
              </select>
            </Field>
          </div>

          <details className="subform" open>
            <summary>Warranty, insurance & preferred service center contact</summary>
            <div className="form-grid">
              <Field label="Battery warranty expiry">
                <input type="date" value={vehicleForm.warranty_expiry_date} onChange={(e) => setVehicleForm({ ...vehicleForm, warranty_expiry_date: e.target.value })} />
              </Field>
              <Field label="Insurance provider">
                <input value={vehicleForm.insurance_provider} placeholder="e.g. HDFC ERGO / Acko" onChange={(e) => setVehicleForm({ ...vehicleForm, insurance_provider: e.target.value })} />
              </Field>
              <Field label="Insurance policy no.">
                <input value={vehicleForm.insurance_policy_no} onChange={(e) => setVehicleForm({ ...vehicleForm, insurance_policy_no: e.target.value })} />
              </Field>
              <Field label="Insurance expiry">
                <input type="date" value={vehicleForm.insurance_expiry_date} onChange={(e) => setVehicleForm({ ...vehicleForm, insurance_expiry_date: e.target.value })} />
              </Field>
              <Field label="Service center name">
                <input value={vehicleForm.service_center_name} placeholder="e.g. Authorized EV Service Center" onChange={(e) => setVehicleForm({ ...vehicleForm, service_center_name: e.target.value })} />
              </Field>
              <Field label="Service center email">
                <input type="email" value={vehicleForm.service_center_email} placeholder="service@dealer.com" onChange={(e) => setVehicleForm({ ...vehicleForm, service_center_email: e.target.value })} />
              </Field>
              <Field label="Service center phone / WhatsApp">
                <input value={vehicleForm.service_center_phone} placeholder="+91 98XXXXXXXX" onChange={(e) => setVehicleForm({ ...vehicleForm, service_center_phone: e.target.value })} />
              </Field>
              <Field label="Service center address">
                <input value={vehicleForm.service_center_address} placeholder="Branch / area" onChange={(e) => setVehicleForm({ ...vehicleForm, service_center_address: e.target.value })} />
              </Field>
            </div>
            <Field label="Owner notes" className="spaced-top">
              <textarea rows={2} value={vehicleForm.notes} placeholder="Charger serial no., tyre pressure preference, accessories, etc." onChange={(e) => setVehicleForm({ ...vehicleForm, notes: e.target.value })} />
            </Field>
          </details>

          <div className="form-actions">
            <button type="submit" className="button primary" disabled={savingVehicle}>
              {savingVehicle ? 'Saving…' : editingVehicleId ? 'Save Changes' : 'Save My Vehicle'}
            </button>
          </div>
        </form>
      )}

      {activeVehicle && (
        <>
          <div className="panel form-stack">
            <div className="saved-item-head">
              <div>
                <h3 style={{ fontSize: '1.25rem' }}>
                  {activeVehicle.nickname ? `${activeVehicle.nickname} — ` : ''}
                  {activeVehicle.make} {activeVehicle.model} {activeVehicle.variant_name ? `(${activeVehicle.variant_name})` : ''}
                </h3>
                <small className="muted">
                  Reg: <b>{activeVehicle.registration_number || 'Not set'}</b> · VIN: <b>{activeVehicle.vin || 'Not set'}</b> · Color: <b>{activeVehicle.color || 'Not set'}</b>
                </small>
              </div>
              <ConfidenceBadge type="Estimated" />
              <div className="pill-row">
                <button type="button" className="button secondary" onClick={() => startEditVehicle(activeVehicle)}>Edit profile</button>
                <button type="button" className="chip reset-chip" onClick={() => removeVehicle(activeVehicle.id)}>Remove</button>
              </div>
            </div>

            <div className="metric-grid">
              <div>
                <small>Estimated Battery SOH</small>
                <b>{activeVehicle.health_snapshot.estimated_soh_pct !== null ? `${activeVehicle.health_snapshot.estimated_soh_pct}%` : 'N/A'}</b>
                <span>Age ~{activeVehicle.health_snapshot.age_months} mos · {Math.round(activeVehicle.odometer_km).toLocaleString('en-IN')} km</span>
              </div>
              <div>
                <small>Est. Real-World Full Range</small>
                <b>{activeVehicle.health_snapshot.estimated_real_range_km !== null ? `${activeVehicle.health_snapshot.estimated_real_range_km} km` : 'Add battery & range'}</b>
                <span>{activeVehicle.battery_kwh ? `${activeVehicle.battery_kwh} kWh pack` : 'Pack size not set'}</span>
              </div>
              <div>
                <small>Service & Issue Status</small>
                <b>{activeVehicle.health_snapshot.open_issues_count} open</b>
                <span>{activeVehicle.service_center_name || 'Add preferred service center'}</span>
              </div>
            </div>

            <div className="spec-meta-grid">
              <span>Purchase date: <b>{activeVehicle.purchase_date || 'Not set'}</b></span>
              <span>Warranty expiry: <b>{activeVehicle.warranty_expiry_date || 'Not set'}</b></span>
              <span>Insurance: <b>{activeVehicle.insurance_provider || 'Not set'} {activeVehicle.insurance_expiry_date ? `(exp ${activeVehicle.insurance_expiry_date})` : ''}</b></span>
              <span>Service contact: <b>{activeVehicle.service_center_email || activeVehicle.service_center_phone || 'Not set'}</b></span>
            </div>

            {activeVehicle.notes && <p className="muted" style={{ margin: 0, fontSize: '0.82rem' }}>Notes: {activeVehicle.notes}</p>}

            <div className="doc-links spaced">
              <strong>Manuals & Documents:</strong>
              {activeVehicle.documents?.official_page_url && (
                <a href={activeVehicle.documents.official_page_url} target="_blank" rel="noreferrer">Official specs ↗</a>
              )}
              {activeVehicle.documents?.brochure_url && (
                <a href={activeVehicle.documents.brochure_url} target="_blank" rel="noreferrer">Brochure ↗</a>
              )}
              {activeVehicle.documents?.manual_url && (
                <a href={activeVehicle.documents.manual_url} target="_blank" rel="noreferrer">Owner’s manual ↗</a>
              )}
            </div>

            <Copilot tab="my_vehicle" context={{ vehicle: activeVehicle, open_issues: issues }} />
          </div>

          <form onSubmit={submitIssue} className="panel form-stack">
            <h3>Log a Problem / Diagnostic Entry</h3>
            <p className="muted" style={{ margin: 0, fontSize: '0.8rem' }}>
              Record any fault, noise, charging interruption, or warning light with photos and logs—then export as PDF / Text / JSON / HTML or let the Agent dispatch it to your service center.
            </p>
            <div className="form-grid">
              <Field label="Problem title *">
                <input
                  required
                  minLength={3}
                  placeholder="e.g. CCS2 fast charging stops at 48% with HV alert"
                  value={issueForm.title}
                  onChange={(e) => setIssueForm({ ...issueForm, title: e.target.value })}
                />
              </Field>
              <Field label="Category">
                <select value={issueForm.category} onChange={(e) => setIssueForm({ ...issueForm, category: e.target.value })}>
                  {Object.entries(CATEGORY_LABELS).map(([k, label]) => <option key={k} value={k}>{label}</option>)}
                </select>
              </Field>
              <Field label="Severity">
                <select value={issueForm.severity} onChange={(e) => setIssueForm({ ...issueForm, severity: e.target.value })}>
                  <option value="low">Low</option>
                  <option value="medium">Medium</option>
                  <option value="high">High</option>
                  <option value="critical">Critical</option>
                </select>
              </Field>
              <Field label="Date noticed">
                <input type="date" value={issueForm.occurred_at} onChange={(e) => setIssueForm({ ...issueForm, occurred_at: e.target.value })} />
              </Field>
              <Field label="Odometer at event (km)">
                <input type="number" min="0" value={issueForm.odometer_km} onChange={(e) => setIssueForm({ ...issueForm, odometer_km: e.target.value })} />
              </Field>
              <Field label="Dashboard warning lights (opt.)">
                <input
                  placeholder="e.g. Red battery icon, Check EV system"
                  value={issueForm.warning_lights}
                  onChange={(e) => setIssueForm({ ...issueForm, warning_lights: e.target.value })}
                />
              </Field>
            </div>

            <Field label="Symptoms & detailed description *">
              <textarea
                required
                minLength={5}
                rows={3}
                placeholder="Describe what happened, how often it occurs, and any error codes shown on the cluster or charger…"
                value={issueForm.symptoms}
                onChange={(e) => setIssueForm({ ...issueForm, symptoms: e.target.value })}
              />
            </Field>

            <div className="form-grid">
              <Field label="Weather / charger / driving context (opt.)">
                <input
                  placeholder="e.g. 60 kW Statiq charger, 39°C afternoon, after 80 km highway drive"
                  value={issueForm.environment_notes}
                  onChange={(e) => setIssueForm({ ...issueForm, environment_notes: e.target.value })}
                />
              </Field>
              <Field label="Attach photos & files (JPG, PNG, WebP, PDF, TXT, CSV)">
                <input
                  type="file"
                  multiple
                  accept="image/*,.pdf,.txt,.csv,.log"
                  onChange={(e) => setPendingFiles(Array.from(e.target.files || []))}
                />
              </Field>
              {pendingFiles.length > 0 && (
                <Field label="Photo / file caption (opt.)">
                  <input
                    placeholder="e.g. Cluster warning photo & charger screen"
                    value={pendingCaption}
                    onChange={(e) => setPendingCaption(e.target.value)}
                  />
                </Field>
              )}
            </div>

            {pendingFiles.length > 0 && (
              <div className="pill-row">
                {pendingFiles.map((f, idx) => (
                  <span key={idx} className="chip">{f.name} ({Math.round(f.size / 1024)} KB)</span>
                ))}
              </div>
            )}

            <div className="form-actions">
              <button type="submit" className="button primary" disabled={savingIssue}>
                {savingIssue ? 'Saving entry & photos…' : 'Save Problem Entry'}
              </button>
            </div>
          </form>

          <div className="form-stack">
            <h3>Logged Problems & Diagnostic Reports ({issues.length})</h3>
            {issues.length === 0 ? (
              <div className="panel empty-state">
                <p>No problems logged for this vehicle yet. Any issue you record above will appear here with export & service-dispatch controls.</p>
              </div>
            ) : (
              issues.map((iss) => (
                <article key={iss.id} className="panel form-stack issue-card">
                  <div className="saved-item-head">
                    <span className={`rule-badge ${iss.severity === 'critical' || iss.severity === 'high' ? 'ineligible' : 'advisory'}`}>
                      {iss.severity}
                    </span>
                    <strong style={{ fontSize: '1.02rem' }}>#{iss.id} · {iss.title}</strong>
                    <select
                      aria-label="Issue status"
                      value={iss.status}
                      onChange={(e) => changeIssueStatus(iss.id, e.target.value)}
                      style={{ width: 'auto', padding: '0.28rem 0.5rem', fontSize: '0.78rem', borderRadius: '8px' }}
                    >
                      <option value="open">Open</option>
                      <option value="reported">Reported to service</option>
                      <option value="in_service">In service</option>
                      <option value="resolved">Resolved</option>
                    </select>
                    <button type="button" className="chip reset-chip" onClick={() => removeIssue(iss.id)}>Delete</button>
                  </div>

                  <div className="spec-meta-grid">
                    <span>Category: <b>{CATEGORY_LABELS[iss.category] || iss.category}</b></span>
                    <span>Occurred: <b>{iss.occurred_at || 'Not specified'}</b></span>
                    <span>Odometer: <b>{iss.odometer_km !== null ? `${Math.round(iss.odometer_km).toLocaleString('en-IN')} km` : 'N/A'}</b></span>
                    <span>Warning lights: <b>{iss.warning_lights || 'None'}</b></span>
                  </div>

                  <p className="qa-answer" style={{ margin: 0 }}>{iss.symptoms}</p>
                  {iss.environment_notes && (
                    <small className="muted">Context: {iss.environment_notes}</small>
                  )}

                  {iss.attachments?.length > 0 && (
                    <div className="attachment-gallery">
                      {iss.attachments.map((att) =>
                        att.is_image ? (
                          <a
                            key={att.id}
                            href={api.attachmentUrl(att.id)}
                            target="_blank"
                            rel="noreferrer"
                            className="photo-thumb"
                            title={att.caption || att.original_filename}
                          >
                            <img src={api.attachmentUrl(att.id)} alt={att.original_filename} />
                            <span>{att.original_filename}</span>
                          </a>
                        ) : (
                          <a
                            key={att.id}
                            href={api.attachmentUrl(att.id)}
                            target="_blank"
                            rel="noreferrer"
                            className="chip"
                          >
                            📎 {att.original_filename} ({Math.round(att.size_bytes / 1024)} KB)
                          </a>
                        )
                      )}
                    </div>
                  )}

                  <div className="pill-row export-bar">
                    <strong style={{ fontSize: '0.78rem' }}>Save / Export:</strong>
                    <a className="chip" href={api.issueExportUrl(iss.id, 'pdf')}>PDF (.pdf)</a>
                    <a className="chip" href={api.issueExportUrl(iss.id, 'txt')}>Text (.txt)</a>
                    <a className="chip" href={api.issueExportUrl(iss.id, 'md')}>Markdown (.md)</a>
                    <a className="chip" href={api.issueExportUrl(iss.id, 'json')}>JSON (.json)</a>
                    <a className="chip" href={api.issueExportUrl(iss.id, 'html', true)} target="_blank" rel="noreferrer">Printable HTML ↗</a>
                    <label className="chip" style={{ cursor: 'pointer' }}>
                      + Add photo/file
                      <input
                        type="file"
                        multiple
                        accept="image/*,.pdf,.txt,.csv,.log"
                        style={{ display: 'none' }}
                        onChange={(e) => uploadExtraFile(iss.id, e.target.files)}
                      />
                    </label>
                  </div>

                  <IssueDispatchBox
                    issue={iss}
                    vehicle={activeVehicle}
                    smtpConfigured={config.smtp_configured}
                    onDispatched={() => loadIssues(activeVehicle.id)}
                  />

                  {iss.dispatches?.length > 0 && (
                    <div className="dispatch-history">
                      <small className="muted">
                        <b>Dispatch history:</b>{' '}
                        {iss.dispatches.map((d) => `${d.channel} → ${d.recipient_contact} (${d.status})`).join(' · ')}
                      </small>
                    </div>
                  )}
                </article>
              ))
            )}
          </div>
        </>
      )}
    </section>
  )
}
