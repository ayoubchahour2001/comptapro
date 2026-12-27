import type { ReactNode } from 'react'
import { BrowserRouter, Navigate, Route, Routes, useLocation } from 'react-router-dom'
import Layout from './components/Layout'
import { Loading } from './components/ui'
import { useApp } from './context/AppContext'
import { NAV } from './nav'
import Accounts from './pages/Accounts'
import Companies from './pages/Companies'
import CompanySettings from './pages/CompanySettings'
import FiscalYears from './pages/FiscalYears'
import Home from './pages/Home'
import Login from './pages/Login'
import Members from './pages/Members'
import { AuditLog, ChangePassword, ComingSoon, Reference } from './pages/Misc'
import SelectCompany from './pages/SelectCompany'
import Users from './pages/Users'
import Journals from './pages/Journals'
import JournalView from './pages/JournalView'
import Saisie from './pages/Saisie'
import { ExportExcel, ImportExcel } from './pages/ImportExport'
import { Balance, BilanCpc, GrandLivre } from './pages/Etats'
import Recherche from './pages/Recherche'
import Liasse from './pages/Liasse'
import { DeclarationTva, Factures } from './pages/Tva'
import Delais from './pages/Delais'
import Paie from './pages/Paie'
import Rapprochement from './pages/Rapprochement'
import Suivi from './pages/Suivi'

const ADMIN_PATHS = ['/parametres/societes', '/parametres/comptes', '/profil/mot-de-passe']

function RequireAuth({ children }: { children: ReactNode }) {
  const { ready, user } = useApp()
  const location = useLocation()
  if (!ready) return <Loading />
  if (!user) return <Navigate to="/login" replace state={{ from: location }} />
  if (user.must_change_password && location.pathname !== '/profil/mot-de-passe') return <Navigate to="/profil/mot-de-passe" replace />
  return <>{children}</>
}

function RequireCompany({ children }: { children: ReactNode }) {
  const { company, user } = useApp()
  const { pathname } = useLocation()
  const allowed = ADMIN_PATHS.includes(pathname) && (user?.is_superuser || pathname === '/profil/mot-de-passe')
  if (!company && !allowed) return <Navigate to="/societes" replace />
  return <>{children}</>
}

function Guard({ perm, admin, children }: { perm?: string; admin?: boolean; children: ReactNode }) {
  const { can, user } = useApp()
  if (admin && !user?.is_superuser) return <Navigate to="/accueil" replace />
  if (perm && !can(perm)) return <div className="narrow"><div className="alert alert-error">Vous n'avez pas accès à cette rubrique.</div></div>
  return <>{children}</>
}

const soonPaths = NAV.flatMap((s) => s.items ?? []).filter((i) => i.phase).map((i) => i.to)

export default function App() {
  return (
    <BrowserRouter>
      <Routes>
        <Route path="/login" element={<Login />} />
        <Route path="/societes" element={<RequireAuth><SelectCompany /></RequireAuth>} />
        <Route element={<RequireAuth><RequireCompany><Layout /></RequireCompany></RequireAuth>}>
          <Route path="/accueil" element={<Home />} />
          <Route path="/general/plan-comptable" element={<Guard perm="plan.consulter"><Accounts key="g" mode="general" /></Guard>} />
          <Route path="/general/tiers" element={<Guard perm="plan.consulter"><Accounts key="a" mode="auxiliaire" /></Guard>} />
          <Route path="/general/exercices" element={<Guard perm="exercice.consulter"><FiscalYears /></Guard>} />
          <Route path="/journaux" element={<Guard perm="ecriture.consulter"><JournalView /></Guard>} />
          <Route path="/journaux/gestion" element={<Guard perm="ecriture.consulter"><Journals /></Guard>} />
          <Route path="/saisie" element={<Guard perm="ecriture.consulter"><Saisie /></Guard>} />
          <Route path="/saisie/import" element={<Guard perm="ecriture.importer"><ImportExcel /></Guard>} />
          <Route path="/saisie/export" element={<Guard perm="ecriture.exporter"><ExportExcel /></Guard>} />
          <Route path="/balance" element={<Guard perm="etats.consulter"><Balance key="g" /></Guard>} />
          <Route path="/balance/auxiliaire" element={<Guard perm="etats.consulter"><Balance key="a" auxiliaire /></Guard>} />
          <Route path="/balance/grand-livre" element={<Guard perm="etats.consulter"><GrandLivre /></Guard>} />
          <Route path="/recherche" element={<Guard perm="ecriture.consulter"><Recherche /></Guard>} />
          <Route path="/tva/factures/vente" element={<Guard perm="tva.consulter"><Factures key="v" type="vente" /></Guard>} />
          <Route path="/tva/factures/achat" element={<Guard perm="tva.consulter"><Factures key="a" type="achat" /></Guard>} />
          <Route path="/tva/declaration" element={<Guard perm="tva.consulter"><DeclarationTva /></Guard>} />
          <Route path="/tva/delais" element={<Guard perm="tva.consulter"><Delais /></Guard>} />
          <Route path="/paie" element={<Guard perm="paie.consulter"><Paie /></Guard>} />
          <Route path="/rapprochement" element={<Guard perm="ecriture.consulter"><Rapprochement /></Guard>} />
          <Route path="/suivi" element={<Guard perm="ecriture.consulter"><Suivi /></Guard>} />
          <Route path="/rapports/liasse" element={<Guard perm="etats.consulter"><Liasse /></Guard>} />
          <Route path="/rapports/etats" element={<Guard perm="etats.consulter"><BilanCpc /></Guard>} />
          <Route path="/outils/historique" element={<Guard perm="historique.consulter"><AuditLog /></Guard>} />
          <Route path="/outils/referentiel" element={<Reference />} />
          <Route path="/parametres/societe" element={<Guard perm="societe.consulter"><CompanySettings /></Guard>} />
          <Route path="/parametres/utilisateurs" element={<Guard perm="utilisateurs.gerer"><Members /></Guard>} />
          <Route path="/parametres/societes" element={<Guard admin><Companies /></Guard>} />
          <Route path="/parametres/comptes" element={<Guard admin><Users /></Guard>} />
          <Route path="/profil/mot-de-passe" element={<ChangePassword />} />
          {soonPaths.map((p) => <Route key={p} path={p} element={<ComingSoon />} />)}
        </Route>
        <Route path="*" element={<Navigate to="/accueil" replace />} />
      </Routes>
    </BrowserRouter>
  )
}
