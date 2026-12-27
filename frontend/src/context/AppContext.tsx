import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react'
import { api, ensureCsrf, setActiveCompanyId, setUnauthorizedHandler } from '../api'
import type { Company, CompanyAccess, FiscalYear, SavedPeriod, User } from '../types'

/** Plage de dates active (§5.3 « période sélectionnée », §7.4 « périodes mémorisées »). */
export interface DateRange {
  key: string
  label: string
  debut: string
  fin: string
}

interface AppState {
  ready: boolean
  user: User | null
  access: CompanyAccess | null
  company: Company | null
  fiscalYears: FiscalYear[]
  fiscalYear: FiscalYear | null
  range: DateRange | null
  ranges: DateRange[]
  savedPeriods: SavedPeriod[]
  can: (perm: string) => boolean
  login: (username: string, password: string) => Promise<void>
  logout: () => Promise<void>
  refreshUser: () => Promise<User | null>
  selectCompany: (id: number, fyId?: number) => Promise<void>
  leaveCompany: () => void
  reloadCompany: () => Promise<void>
  reloadFiscalYears: () => Promise<void>
  selectFiscalYear: (id: number) => void
  selectRange: (key: string) => void
  reloadSavedPeriods: () => Promise<void>
}

const Ctx = createContext<AppState | null>(null)

const LS_COMPANY = 'compta.company'
const lsFy = (companyId: number) => `compta.fy.${companyId}`
const lsRange = (companyId: number) => `compta.range.${companyId}`

function safeGet(key: string) {
  try {
    return localStorage.getItem(key)
  } catch {
    return null
  }
}
function safeSet(key: string, value: string | null) {
  try {
    if (value === null) localStorage.removeItem(key)
    else localStorage.setItem(key, value)
  } catch {
    /* stockage indisponible */
  }
}

function iso(d: Date) {
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
}

export function buildRanges(fy: FiscalYear | null, saved: SavedPeriod[]): DateRange[] {
  if (!fy) return []
  const out: DateRange[] = [{ key: 'exercice', label: `Exercice complet ${fy.code}`, debut: fy.date_debut, fin: fy.date_fin }]
  const today = new Date()
  const inFy = (d: string) => d >= fy.date_debut && d <= fy.date_fin
  const cur = fy.periods.find((p) => inFy(iso(today)) && p.date_debut <= iso(today) && p.date_fin >= iso(today))
  if (cur) {
    out.push({ key: 'mois-en-cours', label: `Mois en cours (${cur.libelle})`, debut: cur.date_debut, fin: cur.date_fin })
    const prev = fy.periods.find((p) => p.numero === cur.numero - 1)
    if (prev) out.push({ key: 'mois-precedent', label: `Mois précédent (${prev.libelle})`, debut: prev.date_debut, fin: prev.date_fin })
    const q = Math.floor((cur.numero - 1) / 3)
    const qp = fy.periods.slice(q * 3, q * 3 + 3)
    if (qp.length) out.push({ key: 'trimestre-en-cours', label: `Trimestre en cours (T${q + 1})`, debut: qp[0].date_debut, fin: qp[qp.length - 1].date_fin })
  }
  for (let q = 0; q * 3 < fy.periods.length; q++) {
    const qp = fy.periods.slice(q * 3, q * 3 + 3)
    out.push({ key: `T${q + 1}`, label: `${q + 1}${q === 0 ? 'er' : 'e'} trimestre`, debut: qp[0].date_debut, fin: qp[qp.length - 1].date_fin })
  }
  for (const p of fy.periods) out.push({ key: `p${p.id}`, label: p.libelle, debut: p.date_debut, fin: p.date_fin })
  for (const s of saved) out.push({ key: `s${s.id}`, label: `★ ${s.nom}`, debut: s.date_debut, fin: s.date_fin })
  return out
}

export function AppProvider({ children }: { children: ReactNode }) {
  const [ready, setReady] = useState(false)
  const [user, setUser] = useState<User | null>(null)
  const [company, setCompany] = useState<Company | null>(null)
  const [fiscalYears, setFiscalYears] = useState<FiscalYear[]>([])
  const [fyId, setFyId] = useState<number | null>(null)
  const [rangeKey, setRangeKey] = useState<string>('exercice')
  const [savedPeriods, setSavedPeriods] = useState<SavedPeriod[]>([])

  const access = useMemo(
    () => user?.companies?.find((c) => c.id === company?.id) ?? null,
    [user, company],
  )

  const resetCompany = useCallback(() => {
    setActiveCompanyId(null)
    setCompany(null)
    setFiscalYears([])
    setFyId(null)
    setSavedPeriods([])
  }, [])

  const loadFiscalYears = useCallback(async (companyId: number) => {
    const list = await api<FiscalYear[]>('/fiscal-years/')
    setFiscalYears(list)
    const stored = Number(safeGet(lsFy(companyId)))
    const today = iso(new Date())
    const pick =
      list.find((f) => f.id === stored) ??
      list.find((f) => f.date_debut <= today && f.date_fin >= today) ??
      list.find((f) => f.statut === 'ouvert') ??
      list[0]
    setFyId(pick?.id ?? null)
    setRangeKey(safeGet(lsRange(companyId)) ?? 'exercice')
  }, [])

  const reloadSavedPeriods = useCallback(async () => {
    try {
      setSavedPeriods(await api<SavedPeriod[]>('/saved-periods/'))
    } catch {
      setSavedPeriods([])
    }
  }, [])

  const selectCompany = useCallback(
    async (id: number, fyId?: number) => {
      if (fyId) safeSet(lsFy(id), String(fyId))
      setActiveCompanyId(id)
      try {
        const c = await api<Company>(`/companies/${id}/`)
        setCompany(c)
        safeSet(LS_COMPANY, String(id))
        await Promise.all([loadFiscalYears(id), reloadSavedPeriods()])
      } catch (e) {
        resetCompany()
        safeSet(LS_COMPANY, null)
        throw e
      }
    },
    [loadFiscalYears, reloadSavedPeriods, resetCompany],
  )

  const refreshUser = useCallback(async () => {
    try {
      const me = await api<User>('/auth/me/')
      setUser(me)
      return me
    } catch {
      setUser(null)
      return null
    }
  }, [])

  useEffect(() => {
    setUnauthorizedHandler(() => {
      setUser(null)
      resetCompany()
    })
    ;(async () => {
      await ensureCsrf().catch(() => undefined)
      const me = await refreshUser()
      const stored = Number(safeGet(LS_COMPANY))
      if (me && stored && me.companies?.some((c) => c.id === stored)) {
        await selectCompany(stored).catch(() => undefined)
      }
      setReady(true)
    })()
  }, [refreshUser, selectCompany, resetCompany])

  const login = useCallback(
    async (username: string, password: string) => {
      await ensureCsrf()
      const me = await api<User>('/auth/login/', { method: 'POST', body: { username, password } })
      setUser(me)
      const stored = Number(safeGet(LS_COMPANY))
      const accessible = me.companies ?? []
      const target = accessible.find((c) => c.id === stored) ?? (accessible.length === 1 ? accessible[0] : null)
      if (target) await selectCompany(target.id).catch(() => undefined)
    },
    [selectCompany],
  )

  const logout = useCallback(async () => {
    await api('/auth/logout/', { method: 'POST' }).catch(() => undefined)
    setUser(null)
    resetCompany()
    await ensureCsrf().catch(() => undefined)
  }, [resetCompany])

  const leaveCompany = useCallback(() => {
    resetCompany()
    safeSet(LS_COMPANY, null)
  }, [resetCompany])

  const reloadCompany = useCallback(async () => {
    if (!company) return
    setCompany(await api<Company>(`/companies/${company.id}/`))
    await refreshUser()
  }, [company, refreshUser])

  const reloadFiscalYears = useCallback(async () => {
    if (!company) return
    const list = await api<FiscalYear[]>('/fiscal-years/')
    setFiscalYears(list)
    if (!list.some((f) => f.id === fyId)) setFyId(list[0]?.id ?? null)
  }, [company, fyId])

  const selectFiscalYear = useCallback(
    (id: number) => {
      setFyId(id)
      setRangeKey('exercice')
      if (company) {
        safeSet(lsFy(company.id), String(id))
        safeSet(lsRange(company.id), 'exercice')
      }
    },
    [company],
  )

  const fiscalYear = fiscalYears.find((f) => f.id === fyId) ?? null
  const ranges = useMemo(() => buildRanges(fiscalYear, savedPeriods), [fiscalYear, savedPeriods])
  const range = ranges.find((r) => r.key === rangeKey) ?? ranges[0] ?? null

  const selectRange = useCallback(
    (key: string) => {
      setRangeKey(key)
      if (company) safeSet(lsRange(company.id), key)
    },
    [company],
  )

  const can = useCallback(
    (perm: string) => !!user && (user.is_superuser || !!access?.permissions.includes(perm)),
    [user, access],
  )

  const value: AppState = {
    ready, user, access, company, fiscalYears, fiscalYear, range, ranges, savedPeriods, can,
    login, logout, refreshUser, selectCompany, leaveCompany, reloadCompany, reloadFiscalYears,
    selectFiscalYear, selectRange, reloadSavedPeriods,
  }
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>
}

export function useApp() {
  const ctx = useContext(Ctx)
  if (!ctx) throw new Error('useApp hors AppProvider')
  return ctx
}
