import { api } from '../api'
import { PageHeader, useToast } from '../components/ui'
import { useApp } from '../context/AppContext'
import { formatDateTime } from '../format'
import type { Company } from '../types'
import { CompanyFields, useCompanyForm } from './CompanyForm'

export default function CompanySettings() {
  const { company, can, reloadCompany } = useApp()
  const toast = useToast()
  const { form, setForm, errors, setErrors, clearErrors, set } = useCompanyForm(company ?? {})
  const editable = can('societe.modifier')

  const save = async () => {
    clearErrors()
    try {
      const { id, created_at, updated_at, is_active, ...body } = form as Company
      void id; void created_at; void updated_at; void is_active
      await api(`/companies/${company!.id}/`, { method: 'PATCH', body })
      await reloadCompany()
      toast.ok('Paramètres enregistrés.')
    } catch (e) {
      setErrors(e)
      toast.error(e)
    }
  }

  return (
    <div>
      <PageHeader
        title="Fiche société"
        subtitle={company && <>Dernière modification : {formatDateTime(company.updated_at)}</>}
        actions={editable && (
          <>
            <button className="btn" onClick={() => setForm(company ?? {})}>Annuler les modifications</button>
            <button className="btn btn-primary" onClick={save}>Enregistrer</button>
          </>
        )}
      />
      <section className="card">
        <CompanyFields form={form} errors={errors} set={set} readOnly={!editable} />
      </section>
      <div className="note">
        Les taux, règles et modèles de déclaration de TVA seront paramétrés en phase 5 et devront être validés par un
        professionnel au Maroc (§16.3, §32).
      </div>
    </div>
  )
}
