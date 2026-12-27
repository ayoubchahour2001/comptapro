import { useEffect, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { api, type Paginated } from '../api'
import { Badge, PageHeader } from '../components/ui'
import { AreaChart, BarChart, Donut, Ring } from '../components/Charts'
import { Icon } from '../components/Layout'
import { useApp } from '../context/AppContext'
import { deviseSymbole, formatDate, formatDateTime, formatEntier, formatMontant } from '../format'
import type { AuditEntry } from '../types'

interface Resume {
  classes: { classe: string; libelle: string; nb: number }[]
  generaux: number
  auxiliaires: number
  inactifs: number
}

const MOIS_COURTS = ['Janv', 'Févr', 'Mars', 'Avr', 'Mai', 'Juin', 'Juil', 'Août', 'Sept', 'Oct', 'Nov', 'Déc']

interface Indicateurs {
  chiffre_affaires: string; achats: string; resultat: string; banques: string; caisse: string
  creances_clients: string; dettes_fournisseurs: string; tva: string; brouillards: number; nb_ecritures: number
  produits: string; charges: string
  mensuel: { mois: string; produits: string; charges: string }[]
  repartition_charges: { poste: string; montant: string }[]
}
const MOIS = ['janv.', 'févr.', 'mars', 'avr.', 'mai', 'juin', 'juil.', 'août', 'sept.', 'oct.', 'nov.', 'déc.']
const POSTES: Record<string, string> = { '611': 'Achats de marchandises', '612': 'Achats consommés', '613': 'Charges externes', '614': 'Autres charges externes', '616': 'Impôts et taxes', '617': 'Personnel', '618': 'Autres charges', '619': 'Dotations', '631': 'Intérêts', '638': 'Charges financières', '670': 'Impôts sur les résultats' }

export default function Home() {
  const { company, fiscalYear, can, range } = useApp()
  const [resume, setResume] = useState<Resume | null>(null)
  const [activity, setActivity] = useState<AuditEntry[]>([])
  const [ind, setInd] = useState<Indicateurs | null>(null)
  const navigate = useNavigate()

  useEffect(() => {
    if (!company) return
    if (can('plan.consulter')) api<Resume>('/accounts/resume/').then(setResume).catch(() => setResume(null))
    if (can('historique.consulter'))
      api<Paginated<AuditEntry>>('/audit-logs/', { params: { page_size: 6 } }).then((r) => setActivity(r.results)).catch(() => undefined)
  }, [company, can])

  useEffect(() => {
    if (!company || !fiscalYear || !can('etats.consulter')) return
    api<Indicateurs>('/etats/indicateurs/', { params: { fiscal_year: fiscalYear.id, date_debut: range?.debut, date_fin: range?.fin } })
      .then(setInd).catch(() => setInd(null))
  }, [company, fiscalYear, range?.debut, range?.fin, can])

  const today = new Date().toISOString().slice(0, 10)
  const max = Math.max(1, ...(resume?.classes.map((c) => c.nb) ?? [1]))
  let progress = 0
  if (fiscalYear) {
    const s = +new Date(fiscalYear.date_debut), e = +new Date(fiscalYear.date_fin), n = Date.now()
    progress = Math.min(100, Math.max(0, ((n - s) / (e - s)) * 100))
  }

  return (
    <div>
      <PageHeader
        title={company?.raison_sociale ?? ''}
        subtitle={
          <>
            {company?.forme_juridique} {company?.ville && `· ${company.ville}`} {company?.ice && `· ICE ${company.ice}`}
          </>
        }
      />

      {(() => {
        const dv = company?.devise ?? 'MAD'
        const m = (k: keyof Indicateurs) => (ind ? formatMontant(ind[k] as string) : '—')
        const HERO: [keyof Indicateurs, string, string, string, string][] = [
          ['chiffre_affaires', "Chiffre d'affaires", 'g-pink', 'M3 3h2l2.4 12.2a2 2 0 0 0 2 1.8h8.6a2 2 0 0 0 2-1.6L21 8H6M9 21h.01M18 21h.01', '/balance?classe=7'],
          ['resultat', 'Résultat provisoire', 'g-green', 'M5 20V10M10 20V4M15 20v-7M20 20v-11', '/rapports/etats'],
          ['banques', 'Trésorerie banques', 'g-cyan', 'M3 10l9-6 9 6M5 10v9M19 10v9M9 10v9M15 10v9M3 21h18', '/recherche?mode=compte&q=5141'],
          ['achats', 'Total des achats', 'g-orange', 'M6 2l1.5 4h9L18 2M3 6h18l-2 14H5z', '/balance?classe=6'],
        ]
        return (
          <>
            <section className="hero-kpis">
              {HERO.map(([k, label, g, ico, to]) => (
                <button key={k} className={`hero ${g}`} onClick={() => navigate(to)}>
                  <div className="h-top">
                    <span className="h-ico"><Icon d={ico} size={20} /></span>
                    <span className="h-trend">{range?.label}</span>
                  </div>
                  <div className="h-bottom">
                    <small>{label}</small>
                    <b>{m(k)} <span style={{ fontSize: 14, opacity: .85 }}>{deviseSymbole(dv)}</span></b>
                  </div>
                </button>
              ))}
            </section>
            <section className="mini-kpis">
              {([['caisse', 'Solde de caisse', '#22c98a'], ['creances_clients', 'Créances clients', '#3cc8ff'],
                 ['dettes_fournisseurs', 'Dettes fournisseurs', '#ff4f7f'], ['tva', 'TVA due (facturée − récupérable)', '#f6bd16']] as [keyof Indicateurs, string, string][]).map(([k, label, col]) => (
                <div key={k} className="mini-kpi">
                  <span className="dot" style={{ background: `${col}22`, color: col }}><Icon d="M12 2v20M17 5H9.5a3.5 3.5 0 0 0 0 7h5a3.5 3.5 0 0 1 0 7H6" /></span>
                  <div><small>{label}</small><b className={ind && Number(ind[k]) < 0 ? 'neg' : ''}>{m(k)} {deviseSymbole(dv)}</b></div>
                </div>
              ))}
            </section>
          </>
        )
      })()}
      {ind && ind.brouillards > 0 && (
        <div className="alert alert-warn clickable" onClick={() => navigate('/journaux')}>
          {ind.brouillards} écriture(s) en attente de validation (brouillard) sur l'exercice {fiscalYear?.code}. Ouvrir les journaux →
        </div>
      )}
      {ind && (
        <div className="dash-grid">
          <section className="card chart-card">
            <div className="card-head"><h2>Produits et charges par mois</h2>
              <span className="legend-dots"><span><i style={{ background: '#6d7dff' }} />Produits</span><span><i style={{ background: '#ff4f7f' }} />Charges</span></span></div>
            <div className="card-body">
              {ind.mensuel.length ? (
                <BarChart labels={ind.mensuel.map((x) => MOIS[Number(x.mois.slice(5, 7)) - 1])}
                  series={[{ name: 'Produits', color: ['#8c98ff', '#5a69f2'], values: ind.mensuel.map((x) => Number(x.produits)) },
                           { name: 'Charges', color: ['#ff7fa0', '#e0245c'], values: ind.mensuel.map((x) => Number(x.charges)) }]} />
              ) : <p className="muted">Aucune écriture de produits ou de charges.</p>}
            </div>
          </section>
          <section className="card chart-card">
            <div className="card-head"><h2>Répartition des charges</h2><Link to="/balance?classe=6" className="link">Balance →</Link></div>
            <div className="card-body">
              {ind.repartition_charges.length ? (
                <Donut items={ind.repartition_charges.map((x) => ({ label: `${x.poste} ${POSTES[x.poste] ?? ''}`, value: Number(x.montant) }))}
                  center={formatMontant(ind.charges).replace(/,\d+$/, '')} sub={`charges (${deviseSymbole(company?.devise)})`} />
              ) : <p className="muted">Aucune charge sur la période.</p>}
            </div>
          </section>
        </div>
      )}
      {ind && ind.mensuel.length > 1 && (
        <section className="card chart-card">
          <div className="card-head"><h2>Résultat cumulé de l'exercice</h2><span className="muted small">produits − charges, cumul mensuel</span></div>
          <div className="card-body">
            <AreaChart labels={ind.mensuel.map((x) => MOIS[Number(x.mois.slice(5, 7)) - 1])}
              values={ind.mensuel.reduce<number[]>((acc, x) => [...acc, (acc[acc.length - 1] ?? 0) + Number(x.produits) - Number(x.charges)], [])} />
          </div>
        </section>
      )}

      <div className="grid-2">
        <section className="card">
          <div className="card-head">
            <h2>Exercice {fiscalYear?.code ?? '—'}</h2>
            {fiscalYear && <Badge tone={fiscalYear.statut === 'ouvert' ? 'ok' : 'neutral'}>{fiscalYear.statut_label}</Badge>}
          </div>
          {fiscalYear ? (
            <>
              <div className="ring-row">
                <Ring value={progress} label="Avancement de l'exercice" color="#22c98a" />
                <div className="ring-info">
                  <p className="muted">Du {formatDate(fiscalYear.date_debut)} au {formatDate(fiscalYear.date_fin)} · {fiscalYear.nb_mois} périodes</p>
                  {ind && <p><b>{formatEntier(ind.nb_ecritures)}</b> écriture(s){ind.brouillards ? <> · <Badge tone="warn">{ind.brouillards} brouillard(s)</Badge></> : null}</p>}
                </div>
              </div>
              <div className="period-strip">
                {fiscalYear.periods.map((p) => {
                  const cur = p.date_debut <= today && p.date_fin >= today
                  const sel = range && p.date_debut >= range.debut && p.date_fin <= range.fin
                  return (
                    <span key={p.id} title={`${p.libelle}${p.est_verrouillee ? ' — verrouillée' : ''}`}
                      className={`pchip${cur ? ' current' : ''}${p.est_verrouillee ? ' locked' : ''}${sel ? ' selected' : ''}`}>
                      {MOIS_COURTS[Number(p.date_debut.slice(5, 7)) - 1]}
                    </span>
                  )
                })}
              </div>
            </>
          ) : (
            <p className="muted">
              Aucun exercice. {can('exercice.creer') && <Link to="/general/exercices">Créer un exercice →</Link>}
            </p>
          )}
        </section>

        <section className="card">
          <div className="card-head">
            <h2>Plan comptable</h2>
            <Link to="/general/plan-comptable" className="link">Ouvrir →</Link>
          </div>
          {resume ? (
            <>
              <p className="muted">
                {formatEntier(resume.generaux)} comptes généraux · {formatEntier(resume.auxiliaires)} comptes auxiliaires
                {resume.inactifs > 0 && ` · ${resume.inactifs} inactifs`}
              </p>
              <div className="bars">
                {resume.classes.map((c) => (
                  <Link key={c.classe} to={`/general/plan-comptable?classe=${c.classe}`} className="bar-row">
                    <span className="bar-label"><b>{c.classe}</b> {c.libelle}</span>
                    <span className="bar"><i style={{ width: `${(c.nb / max) * 100}%` }} /></span>
                    <span className="bar-val">{c.nb}</span>
                  </Link>
                ))}
              </div>
            </>
          ) : (
            <p className="muted">—</p>
          )}
        </section>
      </div>

      {activity.length > 0 && (
        <section className="card">
          <div className="card-head">
            <h2>Activité récente</h2>
            <Link to="/outils/historique" className="link">Historique complet →</Link>
          </div>
          <ul className="activity">
            {activity.map((a) => (
              <li key={a.id}>
                <span className="when">{formatDateTime(a.created_at)}</span>
                <span><b>{a.username || 'système'}</b> — {a.action_label}{a.object_repr && ` : ${a.object_repr}`}</span>
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  )
}
