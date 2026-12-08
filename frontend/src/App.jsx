import { useEffect, useState } from 'react'
import { api, setAuthExpiredHandler } from './api/client'
import AgentDrawer from './components/AgentDrawer'
import AuthDrawer from './components/AuthDrawer'
import { SavedScenariosDrawer, ToastViewport } from './components/DemoKit'
import AuthPage from './pages/AuthPage'
import EvModelsPage from './pages/EvModelsPage'
import TcoPage from './pages/TcoPage'
import SohPage from './pages/SohPage'
import RangePage from './pages/RangePage'
import PolicyPage from './pages/PolicyPage'
import RecommendPage from './pages/RecommendPage'
import ChargersPage from './pages/ChargersPage'
import MyVehiclePage from './pages/MyVehiclePage'
import './App.css'

const WORKSPACES = {
  buyer: {
    label: 'Buyer',
    tabs: [
      { id: 'models', label: 'Explore EVs' },
      { id: 'recommend', label: 'Find my match' },
      { id: 'tco', label: 'Ownership cost' },
      { id: 'range', label: 'Range' },
      { id: 'chargers', label: 'Chargers' },
      { id: 'policy', label: 'Policies' },
    ],
  },
  owner: {
    label: 'Owner',
    tabs: [
      { id: 'my_vehicle', label: 'My vehicle' },
      { id: 'soh', label: 'Battery health' },
      { id: 'range', label: 'Range' },
      { id: 'chargers', label: 'Chargers' },
      { id: 'tco', label: 'Cost planner' },
      { id: 'policy', label: 'Policies' },
    ],
  },
}

function getInitials(name = '') {
  const parts = name.trim().split(/\s+/).filter(Boolean)
  if (parts.length === 0) return 'U'
  if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase()
  return (parts[0][0] + parts[parts.length - 1][0]).toUpperCase()
}

function App() {
  const [backendOffline, setBackendOffline] = useState(false)
  const [mode, setMode] = useState('buyer')
  const [tab, setTab] = useState('models')
  const [dark, setDark] = useState(false)
  const [scenariosOpen, setScenariosOpen] = useState(false)
  const [agentOpen, setAgentOpen] = useState(false)
  const [accountOpen, setAccountOpen] = useState(false)
  const [user, setUser] = useState(null)
  const [authChecked, setAuthChecked] = useState(false)
  const workspace = WORKSPACES[mode]

  useEffect(() => {
    setAuthExpiredHandler(() => setUser(null))
    api.health()
      .then(() => setBackendOffline(false))
      .catch(() => setBackendOffline(true))
    api.refresh()
      .then((data) => {
        if (data?.user) setUser(data.user)
      })
      .finally(() => setAuthChecked(true))
  }, [])

  const selectMode = (nextMode) => {
    setMode(nextMode)
    const nextTabs = WORKSPACES[nextMode].tabs
    if (!nextTabs.some((item) => item.id === tab)) setTab(nextTabs[0].id)
  }

  if (!authChecked) {
    return (
      <div className={`auth-page ${dark ? 'dark' : ''}`}>
        <div className="auth-splash">
          <span className="brand-mark">EV Pal <span>✦</span></span>
        </div>
      </div>
    )
  }

  if (!user) {
    return (
      <>
        <AuthPage
          dark={dark}
          onToggleDark={() => setDark((d) => !d)}
          onAuthenticated={(signedInUser) => setUser(signedInUser)}
        />
        <ToastViewport />
      </>
    )
  }

  const firstName = user.full_name?.trim().split(/\s+/)[0] || 'Account'

  return (
    <div className={`app-shell ${dark ? 'dark' : ''}`}>
      <header className="top-nav">
        <div className="top-nav-inner">
          <div className="nav-left">
            <span className="brand-mark">EV Pal <span>✦</span></span>
            <div className="mode-switch" role="tablist" aria-label="Workspace mode">
              {Object.entries(WORKSPACES).map(([id, item]) => (
                <button
                  key={id}
                  type="button"
                  role="tab"
                  aria-selected={mode === id}
                  className={mode === id ? 'active' : ''}
                  onClick={() => selectMode(id)}
                >
                  {item.label}
                </button>
              ))}
            </div>
          </div>

          <div className="nav-right">
            {backendOffline && <span className="offline-pill">Backend offline</span>}
            <button className="nav-btn accent" type="button" onClick={() => setAgentOpen(true)}>
              ✦ Ask AI
            </button>
            <button className="nav-btn" type="button" onClick={() => setScenariosOpen(true)}>
              Saved
            </button>
            <button
              className="nav-btn icon-only"
              type="button"
              onClick={() => setDark((d) => !d)}
              title={dark ? 'Switch to light mode' : 'Switch to dark mode'}
              aria-label="Toggle theme"
            >
              {dark ? '☀' : '◐'}
            </button>
            <button className="account-chip" type="button" onClick={() => setAccountOpen(true)}>
              <span className="avatar-dot">{getInitials(user.full_name)}</span>
              <span>{firstName}</span>
            </button>
          </div>
        </div>

        <nav className="sub-nav" aria-label={`${workspace.label} sections`}>
          <div className="sub-nav-inner">
            {workspace.tabs.map((item) => (
              <button
                key={item.id}
                type="button"
                className={tab === item.id ? 'nav-tab active' : 'nav-tab'}
                onClick={() => setTab(item.id)}
              >
                {item.label}
              </button>
            ))}
          </div>
        </nav>
      </header>

      <main className="app-container">
        {tab === 'models' && <EvModelsPage />}
        {tab === 'my_vehicle' && (
          <MyVehiclePage
            user={user}
            authChecked={authChecked}
            onOpenAuth={() => setAccountOpen(true)}
            onAuthChange={setUser}
          />
        )}
        {tab === 'tco' && <TcoPage />}
        {tab === 'soh' && <SohPage />}
        {tab === 'range' && <RangePage />}
        {tab === 'chargers' && <ChargersPage />}
        {tab === 'policy' && <PolicyPage />}
        {tab === 'recommend' && <RecommendPage />}
      </main>

      <SavedScenariosDrawer open={scenariosOpen} onClose={() => setScenariosOpen(false)} />
      <AgentDrawer open={agentOpen} onClose={() => setAgentOpen(false)} workspaceMode={mode} />
      <AuthDrawer open={accountOpen} onClose={() => setAccountOpen(false)} user={user} onAuthChange={setUser} />
      <ToastViewport />
    </div>
  )
}

export default App
