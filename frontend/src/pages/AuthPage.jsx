import { useState } from 'react'
import { api } from '../api/client'
import { notifyToast } from '../utils/scenarios'

function isStrongPassword(pw) {
  return pw.length >= 8 && /[A-Z]/.test(pw) && /[a-z]/.test(pw) && /[0-9]/.test(pw)
}

export default function AuthPage({ dark, onToggleDark, onAuthenticated }) {
  const [mode, setMode] = useState('login') // 'login' | 'signup'
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [fullName, setFullName] = useState('')
  const [city, setCity] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState('')

  const switchMode = (next) => {
    setMode(next)
    setError('')
  }

  const handleSubmit = async (e) => {
    e.preventDefault()
    setError('')

    if (mode === 'signup' && !isStrongPassword(password)) {
      setError('Use at least 8 characters with an uppercase letter, a lowercase letter, and a number.')
      return
    }

    setSubmitting(true)
    try {
      const data =
        mode === 'login'
          ? await api.login({ email: email.trim(), password })
          : await api.signup({
              email: email.trim(),
              password,
              full_name: fullName.trim(),
              city: city.trim() || null,
            })
      notifyToast({
        type: 'success',
        message: mode === 'login' ? `Welcome back, ${data.user.full_name}` : `Welcome to EV Pal, ${data.user.full_name}`,
      })
      onAuthenticated(data.user)
    } catch (err) {
      setError(err.message)
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <div className={`auth-page ${dark ? 'dark' : ''}`}>
      <div className="auth-topbar">
        <span className="brand-mark">EV Pal <span>✦</span></span>
        <button className="icon-btn" type="button" onClick={onToggleDark} aria-label="Toggle color theme">
          {dark ? '☀ Light' : '◐ Dark'}
        </button>
      </div>

      <main className="auth-center">
        <div className="auth-card">
          <div className="auth-card-head">
            <h1>{mode === 'login' ? 'Sign in' : 'Create your account'}</h1>
            <p className="muted">
              {mode === 'login'
                ? 'Explore EVs, plan ownership costs, and manage your garage.'
                : 'Get started with EV Pal in under a minute.'}
            </p>
          </div>

          <div className="segmented-control" role="tablist" aria-label="Authentication mode">
            <button
              type="button"
              role="tab"
              aria-selected={mode === 'login'}
              className={mode === 'login' ? 'active' : ''}
              onClick={() => switchMode('login')}
            >
              Sign in
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={mode === 'signup'}
              className={mode === 'signup' ? 'active' : ''}
              onClick={() => switchMode('signup')}
            >
              Sign up
            </button>
          </div>

          {error && <div className="auth-error" role="alert">{error}</div>}

          <form className="auth-form" onSubmit={handleSubmit}>
            {mode === 'signup' && (
              <div className="auth-row">
                <label className="field">
                  <span>Full name</span>
                  <input
                    type="text"
                    required
                    minLength={2}
                    autoComplete="name"
                    placeholder="Your name"
                    value={fullName}
                    onChange={(e) => setFullName(e.target.value)}
                  />
                </label>
                <label className="field">
                  <span>City (optional)</span>
                  <input
                    type="text"
                    placeholder="Pune, Bengaluru…"
                    value={city}
                    onChange={(e) => setCity(e.target.value)}
                  />
                </label>
              </div>
            )}

            <label className="field">
              <span>Email</span>
              <input
                type="email"
                required
                autoComplete="email"
                placeholder="you@example.com"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
              />
            </label>

            <label className="field">
              <span>Password</span>
              <input
                type="password"
                required
                minLength={mode === 'signup' ? 8 : 1}
                autoComplete={mode === 'login' ? 'current-password' : 'new-password'}
                placeholder={mode === 'login' ? 'Enter your password' : 'Create a password'}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
              />
              {mode === 'signup' && (
                <small className="field-hint">8+ characters with uppercase, lowercase, and a number.</small>
              )}
            </label>

            <button className="button primary full-width" type="submit" disabled={submitting}>
              {submitting ? (mode === 'login' ? 'Signing in…' : 'Creating account…') : mode === 'login' ? 'Sign in' : 'Create account'}
            </button>
          </form>

          <p className="auth-switch-note">
            {mode === 'login' ? (
              <>
                New to EV Pal?{' '}
                <button type="button" className="link-button" onClick={() => switchMode('signup')}>
                  Create an account
                </button>
              </>
            ) : (
              <>
                Already have an account?{' '}
                <button type="button" className="link-button" onClick={() => switchMode('login')}>
                  Sign in
                </button>
              </>
            )}
          </p>
        </div>
      </main>
    </div>
  )
}
