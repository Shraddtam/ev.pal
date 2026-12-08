import { useEffect, useState } from 'react'
import { api } from '../api/client'
import { notifyError, notifyToast } from '../utils/scenarios'

function isStrongPassword(pw) {
  return pw.length >= 8 && /[A-Z]/.test(pw) && /[a-z]/.test(pw) && /[0-9]/.test(pw)
}

function formatDate(ts) {
  if (!ts) return '—'
  try {
    return new Date(ts).toLocaleDateString('en-IN', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' })
  } catch {
    return String(ts)
  }
}

export default function AuthDrawer({ open, onClose, user, onAuthChange }) {
  const [section, setSection] = useState('profile') // 'profile' | 'password'
  const [editName, setEditName] = useState('')
  const [editPhone, setEditPhone] = useState('')
  const [editCity, setEditCity] = useState('')
  const [currentPassword, setCurrentPassword] = useState('')
  const [newPassword, setNewPassword] = useState('')
  const [sessions, setSessions] = useState([])
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState('')

  useEffect(() => {
    if (!open || !user) return
    let active = true
    api.listSessions()
      .then((list) => {
        if (active) setSessions(list.filter((s) => s.is_active))
      })
      .catch(() => {})
    return () => {
      active = false
    }
  }, [open, user])

  if (!open || !user) return null

  const openSection = (next) => {
    setSection(next)
    setError('')
    if (next === 'password') {
      api.listSessions()
        .then((list) => setSessions(list.filter((s) => s.is_active)))
        .catch(() => {})
    }
  }

  const handleUpdateProfile = async (e) => {
    e.preventDefault()
    setSubmitting(true)
    setError('')
    try {
      const updated = await api.updateMe({
        full_name: (editName || user.full_name).trim(),
        phone: (editPhone !== '' ? editPhone : user.phone || '').trim() || null,
        city: (editCity !== '' ? editCity : user.city || '').trim() || null,
      })
      onAuthChange(updated)
      notifyToast({ type: 'success', message: 'Profile saved.' })
    } catch (err) {
      setError(err.message)
      notifyError(err)
    } finally {
      setSubmitting(false)
    }
  }

  const handleChangePassword = async (e) => {
    e.preventDefault()
    setError('')
    if (!isStrongPassword(newPassword)) {
      setError('Use at least 8 characters with uppercase, lowercase, and a number.')
      return
    }
    setSubmitting(true)
    try {
      await api.changePassword({
        current_password: currentPassword,
        new_password: newPassword,
      })
      setCurrentPassword('')
      setNewPassword('')
      notifyToast({ type: 'success', message: 'Password updated.' })
      openSection('password')
    } catch (err) {
      setError(err.message)
    } finally {
      setSubmitting(false)
    }
  }

  const handleClaimLocal = async () => {
    setSubmitting(true)
    try {
      const res = await api.claimLocalData()
      const freshMe = await api.getMe()
      onAuthChange(freshMe)
      notifyToast({
        type: 'success',
        message: `Imported ${res.claimed_vehicles} vehicle(s) and ${res.claimed_scenarios} scenario(s).`,
      })
    } catch (err) {
      notifyError(err)
    } finally {
      setSubmitting(false)
    }
  }

  const handleLogout = async () => {
    await api.logout()
    onAuthChange(null)
    onClose()
  }

  const handleLogoutAll = async () => {
    await api.logoutAll()
    onAuthChange(null)
    onClose()
  }

  const handleRevoke = async (sessionId) => {
    try {
      await api.revokeSession(sessionId)
      setSessions((prev) => prev.filter((s) => s.id !== sessionId))
      notifyToast({ type: 'info', message: 'Signed out device.' })
    } catch (err) {
      notifyError(err)
    }
  }

  return (
    <div className="drawer-backdrop" role="dialog" aria-modal="true" aria-label="Account settings" onClick={onClose}>
      <div className="drawer-panel" onClick={(e) => e.stopPropagation()}>
        <div className="drawer-head">
          <div>
            <h3>{user.full_name}</h3>
            <p className="muted small-text">{user.email}</p>
          </div>
          <button className="button secondary" type="button" onClick={onClose}>Close</button>
        </div>

        <div className="segmented-control">
          <button type="button" className={section === 'profile' ? 'active' : ''} onClick={() => openSection('profile')}>
            Profile
          </button>
          <button type="button" className={section === 'password' ? 'active' : ''} onClick={() => openSection('password')}>
            Password &amp; Devices
          </button>
        </div>

        {error && <div className="auth-error">{error}</div>}

        {section === 'profile' ? (
          <div className="auth-section">
            {(user.unowned_local_vehicles > 0 || user.unowned_local_scenarios > 0) && (
              <div className="claim-banner">
                <p>
                  Import <strong>{user.unowned_local_vehicles}</strong> vehicle(s) and{' '}
                  <strong>{user.unowned_local_scenarios}</strong> saved scenario(s) from this device.
                </p>
                <button className="button secondary" type="button" disabled={submitting} onClick={handleClaimLocal}>
                  Import
                </button>
              </div>
            )}

            <form className="auth-form" onSubmit={handleUpdateProfile}>
              <label className="field">
                <span>Full name</span>
                <input
                  type="text"
                  defaultValue={user.full_name}
                  onChange={(e) => setEditName(e.target.value)}
                  required
                />
              </label>
              <label className="field">
                <span>Phone</span>
                <input
                  type="tel"
                  defaultValue={user.phone || ''}
                  onChange={(e) => setEditPhone(e.target.value)}
                  placeholder="+91 ..."
                />
              </label>
              <label className="field">
                <span>City</span>
                <input
                  type="text"
                  defaultValue={user.city || ''}
                  onChange={(e) => setEditCity(e.target.value)}
                  placeholder="Pune, Bengaluru…"
                />
              </label>
              <button className="button primary" type="submit" disabled={submitting}>
                {submitting ? 'Saving…' : 'Save changes'}
              </button>
            </form>

            <div className="account-footer">
              <button className="button secondary full-width" type="button" onClick={handleLogout}>
                Sign out
              </button>
            </div>
          </div>
        ) : (
          <div className="auth-section">
            <form className="auth-form" onSubmit={handleChangePassword}>
              <label className="field">
                <span>Current password</span>
                <input
                  type="password"
                  required
                  value={currentPassword}
                  onChange={(e) => setCurrentPassword(e.target.value)}
                />
              </label>
              <label className="field">
                <span>New password</span>
                <input
                  type="password"
                  required
                  minLength={8}
                  value={newPassword}
                  onChange={(e) => setNewPassword(e.target.value)}
                />
                <small className="field-hint">8+ characters with uppercase, lowercase, and a number.</small>
              </label>
              <button className="button primary" type="submit" disabled={submitting}>
                {submitting ? 'Updating…' : 'Update password'}
              </button>
            </form>

            <div className="sessions-header">
              <h4>Active devices ({sessions.length})</h4>
              <button className="link-button danger-link" type="button" onClick={handleLogoutAll}>
                Sign out all
              </button>
            </div>
            <div className="session-list">
              {sessions.map((s) => (
                <div key={s.id} className="session-card">
                  <div>
                    <div className="session-title-row">
                      <strong>{s.is_current ? 'This device' : 'Signed-in browser'}</strong>
                      {s.is_current && <span className="rule-badge eligible">Active</span>}
                    </div>
                    <p className="muted small-text">Since {formatDate(s.created_at)}</p>
                  </div>
                  {!s.is_current && (
                    <button className="button secondary" type="button" onClick={() => handleRevoke(s.id)}>
                      Sign out
                    </button>
                  )}
                </div>
              ))}
            </div>
          </div>
        )}
      </div>
    </div>
  )
}
