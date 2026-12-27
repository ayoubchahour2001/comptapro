import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom'
import { useApp } from '../context/AppContext'
import { formatDate } from '../format'
import { NAV, type NavItem } from '../nav'

function Logo() {
  return (
    <div className="logo" aria-label="Comptabilité">
      <svg viewBox="0 0 32 32" width="26" height="26" aria-hidden>
        <rect width="32" height="32" rx="7" fill="#f5efe1" />
        <path d="M8 22V10h4v12zM14 22V14h4v8zM20 22v-6h4v6z" fill="#0f5c55" />
      </svg>
      <span>Compta<b>Pro</b></span>
    </div>
  )
}


const ICONS: Record<string, string> = {
  Accueil: 'M4 4h7v7H4zM13 4h7v4h-7zM13 10h7v10h-7zM4 13h7v7H4z',
  'Général': 'M5 4h11a3 3 0 0 1 3 3v13H8a3 3 0 0 1-3-3zM5 17a3 3 0 0 1 3-3h11',
  Journaux: 'M4 5h16M4 10h16M4 15h10M4 20h7',
  Balance: 'M12 3v18M5 7h14M7 7l-3 7a3 3 0 0 0 6 0zM17 7l-3 7a3 3 0 0 0 6 0zM8 21h8',
  Saisie: 'M4 20h4L19 9l-4-4L4 16zM13.5 6.5l4 4',
  Rapports: 'M5 20V10M10 20V4M15 20v-7M20 20v-11',
  TVA: 'M6 3h9l4 4v14H6zM14 3v5h5M9 17l6-6M9.5 11.5h.01M14.5 16.5h.01',
  Paie: 'M3 7h18v12H3zM3 11h18M7 15h3M16 4v3M8 4v3',
  Rapprochement: 'M7 7h10M7 7l3-3M7 7l3 3M17 17H7M17 17l-3-3M17 17l-3 3',
  Suivi: 'M4 20V4M4 20h16M8 16l4-5 3 3 5-7',
  Outils: 'M14.7 6.3a4 4 0 0 0-5.4 5.4L3 18l3 3 6.3-6.3a4 4 0 0 0 5.4-5.4l-2.6 2.6-2.4-.6-.6-2.4z',
  'Paramètres': 'M12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6zM19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z',
}
export function Icon({ d, size = 18 }: { d: string; size?: number }) {
  return (
    <svg viewBox="0 0 24 24" width={size} height={size} fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden>
      <path d={d} />
    </svg>
  )
}
const I_SEARCH = 'M11 4a7 7 0 1 1 0 14 7 7 0 0 1 0-14zM20 20l-4-4'
const I_BELL = 'M6 8a6 6 0 1 1 12 0c0 7 3 9 3 9H3s3-2 3-9M10.3 21a1.9 1.9 0 0 0 3.4 0'
const I_PLUS = 'M12 5v14M5 12h14'
const I_SWITCH = 'M7 7h13l-3-3M17 17H4l3 3'
const I_MOON = 'M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z'
const I_SUN = 'M12 17a5 5 0 1 0 0-10 5 5 0 0 0 0 10zM12 1v2M12 21v2M4.2 4.2l1.4 1.4M18.4 18.4l1.4 1.4M1 12h2M21 12h2M4.2 19.8l1.4-1.4M18.4 5.6l1.4-1.4'
const I_MENU = 'M4 6h16M4 12h16M4 18h16'

export function useTheme() {
  const [theme, setTheme] = useState<string>(() => document.documentElement.dataset.theme || 'dark')
  const toggle = () => {
    const t = theme === 'dark' ? 'light' : 'dark'
    document.documentElement.dataset.theme = t
    try { localStorage.setItem('compta.theme', t) } catch { /* */ }
    setTheme(t)
  }
  return { theme, toggle }
}

function useVisible() {
  const { can, user } = useApp()
  return useCallback((it: NavItem) => (it.admin ? !!user?.is_superuser : !it.perm || can(it.perm)), [can, user])
}

function TopBar({ onPalette, onBurger }: { onPalette: () => void; onBurger: () => void }) {
  const { can, user, company, access, fiscalYears, fiscalYear, selectFiscalYear, ranges, range, selectRange, logout, leaveCompany } = useApp()
  const navigate = useNavigate()
  const { theme, toggle } = useTheme()
  const [menu, setMenu] = useState(false)
  const menuRef = useRef<HTMLDivElement>(null)
  useEffect(() => {
    const close = (e: MouseEvent) => menuRef.current && !menuRef.current.contains(e.target as Node) && setMenu(false)
    document.addEventListener('mousedown', close)
    return () => document.removeEventListener('mousedown', close)
  }, [])

  return (
    <header className="topbar">
      <button className="top-icon burger-mobile" onClick={onBurger} aria-label="Menu"><Icon d={I_MENU} /></button>
      <button
        className="ctx-chip ctx-company"
        title="Changer de société"
        onClick={() => {
          leaveCompany()
          navigate('/societes')
        }}
      >
        <small>Société</small>
        <strong>{company?.raison_sociale}</strong>
      </button>
      <label className="ctx-chip">
        <small>Exercice</small>
        <select value={fiscalYear?.id ?? ''} onChange={(e) => selectFiscalYear(Number(e.target.value))} disabled={!fiscalYears.length}>
          {!fiscalYears.length && <option value="">Aucun exercice</option>}
          {fiscalYears.map((f) => (
            <option key={f.id} value={f.id}>
              {f.code}{f.statut === 'cloture' ? ' 🔒' : ''}
            </option>
          ))}
        </select>
      </label>
      <label className="ctx-chip ctx-period">
        <small>Période {range && <em>{formatDate(range.debut)} → {formatDate(range.fin)}</em>}</small>
        <select value={range?.key ?? ''} onChange={(e) => selectRange(e.target.value)} disabled={!ranges.length}>
          {ranges.map((r) => (
            <option key={r.key} value={r.key}>{r.label}</option>
          ))}
        </select>
      </label>
      <div className="topbar-spacer" />
      {can('ecriture.consulter') && (
        <button className="top-search" onClick={() => navigate('/recherche')} title="Rechercher une écriture : compte, montant, libellé (Alt+R)">
          <Icon d={I_SEARCH} size={16} />
          <span className="txt">Rechercher une écriture…</span>
        </button>
      )}
      <button className="top-icon" onClick={onPalette} title="Aller à un écran (Ctrl+K)" aria-label="Aller à un écran">
        <Icon d={I_SWITCH} />
      </button>
      <button className="top-icon theme-toggle" onClick={toggle} title={theme === 'dark' ? 'Thème clair' : 'Thème sombre'} aria-label="Changer de thème">
        <Icon d={theme === 'dark' ? I_SUN : I_MOON} />
      </button>
      <button className="top-icon" title="Notifications" aria-label="Notifications"><Icon d={I_BELL} /></button>
      <div className="user-menu" ref={menuRef}>
        <button className="user-btn" onClick={() => setMenu((m) => !m)}>
          <span className="avatar">{(user?.first_name?.[0] ?? user?.username[0] ?? '?').toUpperCase()}</span>
          <span className="user-meta">
            <strong>{user?.full_name}</strong>
            <small>{user?.is_superuser ? 'Administrateur général' : access?.role_label}</small>
          </span>
        </button>
        {menu && (
          <div className="dropdown dropdown-right">
            <button onClick={() => { setMenu(false); navigate('/profil/mot-de-passe') }}>Changer mon mot de passe</button>
            <button onClick={() => { setMenu(false); leaveCompany(); navigate('/societes') }}>Changer de société</button>
            <hr />
            <button onClick={async () => { await logout(); navigate('/login') }}>Se déconnecter</button>
          </div>
        )}
      </div>
    </header>
  )
}

function Sidebar({ collapsed, onToggle }: { collapsed: boolean; onToggle: () => void }) {
  const visible = useVisible()
  const location = useLocation()
  const navigate = useNavigate()
  const { company, access, user, leaveCompany, can } = useApp()
  const activeSection = NAV.find((s) => (s.items ?? []).some((i) => location.pathname === i.to || location.pathname.startsWith(i.to + '/')))?.label ?? null
  const [open, setOpen] = useState<string | null>(activeSection)
  useEffect(() => { if (activeSection) setOpen(activeSection) }, [activeSection])
  const groups: [string, string[]][] = [['Navigation', ['Accueil', 'Général', 'Journaux', 'Saisie', 'Rapprochement', 'TVA', 'Paie']], ['États et rapports', ['Balance', 'Rapports']], ['Administration', ['Outils', 'Paramètres']], ['Dossier', ['Suivi']]]

  return (
    <aside className="sidebar">
      <div className="side-head">
        <Logo />
        <button className="side-burger" onClick={onToggle} title={collapsed ? 'Déplier le menu' : 'Replier le menu'} aria-label="Replier le menu"><Icon d={I_MENU} /></button>
      </div>
      <button className="side-company" title="Changer de dossier" onClick={() => { leaveCompany(); navigate('/societes') }}>
        <span className="company-initial">{company?.raison_sociale.replace(/^Soci[ée]t[ée]\s+/i, '')[0]?.toUpperCase()}</span>
        <div>
          <strong>{company?.raison_sociale}</strong>
          <small>{user?.is_superuser ? 'Administrateur général' : access?.role_label} ▾</small>
        </div>
      </button>
      <div className="side-quick">
        <button title="Rechercher une écriture" onClick={() => navigate('/recherche')}><Icon d={I_SEARCH} /></button>
        <button title="Nouvelle écriture" onClick={() => navigate('/saisie')}><Icon d={I_PLUS} /></button>
        <button title="Notifications"><Icon d={I_BELL} /></button>
        <button title="Changer de dossier" onClick={() => { leaveCompany(); navigate('/societes') }}><Icon d={I_SWITCH} /></button>
      </div>
      {groups.map(([glabel, names]) => (
        <div key={glabel}>
          <div className="side-label">{glabel}</div>
          <nav className="side-nav">
            {names.map((name) => {
              const section = NAV.find((s) => s.label === name)
              if (!section) return null
              if (section.perm && !can(section.perm)) return null
              if (section.to) {
                return (
                  <NavLink key={name} to={section.to} className={({ isActive }) => `side-item${isActive ? ' active' : ''}`} title={name}>
                    <span className="side-ico"><Icon d={ICONS[name]} /></span><span className="txt">{name}</span>
                  </NavLink>
                )
              }
              const items = (section.items ?? []).filter(visible)
              if (!items.length) return null
              const isOpen = open === name && !collapsed
              return (
                <div key={name}>
                  <button className={`side-item${activeSection === name ? ' active' : ''}${isOpen ? ' open' : ''}`} title={name}
                    onClick={() => (collapsed ? navigate(items[0].to) : setOpen(isOpen ? null : name))}>
                    <span className="side-ico"><Icon d={ICONS[name]} /></span><span className="txt">{name}</span>
                    <span className="chev">›</span>
                  </button>
                  {isOpen && (
                    <div className="side-sub">
                      {items.map((it) => (
                        <NavLink key={it.to} to={it.to} end className={({ isActive }) => `${isActive ? 'active' : ''}${it.phase ? ' soon' : ''}`}>
                          <span>{it.label}</span>
                          {it.phase ? <small className="phase-tag">Ph. {it.phase}</small> : it.shortcut && <kbd>{it.shortcut}</kbd>}
                        </NavLink>
                      ))}
                    </div>
                  )}
                </div>
              )
            })}
          </nav>
        </div>
      ))}
      <div className="side-foot">ComptaPro · CGNC Maroc</div>
    </aside>
  )
}

function CommandPalette({ onClose }: { onClose: () => void }) {
  const visible = useVisible()
  const navigate = useNavigate()
  const [q, setQ] = useState('')
  const [idx, setIdx] = useState(0)
  const entries = useMemo(
    () => [
      { label: 'Accueil', to: '/accueil', section: '' },
      ...NAV.flatMap((s) => (s.items ?? []).filter(visible).map((i) => ({ label: i.label, to: i.to, section: s.label }))),
    ],
    [visible],
  )
  const norm = (s: string) => s.normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase()
  const results = entries.filter((e) => norm(`${e.section} ${e.label}`).includes(norm(q)))
  const go = (to: string) => {
    navigate(to)
    onClose()
  }
  return (
    <div className="modal-backdrop" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div className="palette">
        <input
          autoFocus
          placeholder="Aller à… (plan comptable, exercices, historique)"
          value={q}
          onChange={(e) => { setQ(e.target.value); setIdx(0) }}
          onKeyDown={(e) => {
            if (e.key === 'Escape') onClose()
            if (e.key === 'ArrowDown') { e.preventDefault(); setIdx((i) => Math.min(i + 1, results.length - 1)) }
            if (e.key === 'ArrowUp') { e.preventDefault(); setIdx((i) => Math.max(i - 1, 0)) }
            if (e.key === 'Enter' && results[idx]) go(results[idx].to)
          }}
        />
        <ul>
          {results.map((r, i) => (
            <li key={r.to} className={i === idx ? 'sel' : ''} onMouseEnter={() => setIdx(i)} onClick={() => go(r.to)}>
              <span>{r.label}</span>
              <small>{r.section}</small>
            </li>
          ))}
          {!results.length && <li className="muted">Aucun résultat</li>}
        </ul>
      </div>
    </div>
  )
}

export default function Layout() {
  const [palette, setPalette] = useState(false)
  const navigate = useNavigate()
  const visible = useVisible()

  useEffect(() => {
    const shortcuts: Record<string, string> = {}
    for (const s of NAV) for (const i of s.items ?? []) if (i.shortcut && visible(i)) shortcuts[i.shortcut.split('+')[1].toLowerCase()] = i.to
    const onKey = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault()
        setPalette(true)
      } else if (e.altKey && !e.ctrlKey && shortcuts[e.code.replace('Key', '').toLowerCase()]) {
        e.preventDefault()
        navigate(shortcuts[e.code.replace('Key', '').toLowerCase()])
      } else if (e.altKey && e.code === 'KeyH') {
        e.preventDefault()
        navigate('/accueil')
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [navigate, visible])

  const [collapsed, setCollapsed] = useState<boolean>(() => { try { return localStorage.getItem('compta.side') === '0' } catch { return false } })
  const [mobile, setMobile] = useState(false)
  const location = useLocation()
  useEffect(() => setMobile(false), [location.pathname])
  const toggleSide = () => {
    setCollapsed((c) => {
      try { localStorage.setItem('compta.side', c ? '1' : '0') } catch { /* */ }
      return !c
    })
  }
  return (
    <div className={`app with-side${collapsed ? ' collapsed' : ''}${mobile ? ' mobile-open' : ''}`}>
      <Sidebar collapsed={collapsed} onToggle={toggleSide} />
      <div className="main-col" onClick={() => mobile && setMobile(false)}>
        <TopBar onPalette={() => setPalette(true)} onBurger={() => setMobile(true)} />
        <main className="content">
          <Outlet />
        </main>
      </div>
      {palette && <CommandPalette onClose={() => setPalette(false)} />}
    </div>
  )
}
