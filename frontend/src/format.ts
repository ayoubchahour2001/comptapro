/** Conventions d'affichage françaises (§9.1, §24.1) : 12 500,50 DH */

const nf = new Intl.NumberFormat('fr-FR', { minimumFractionDigits: 2, maximumFractionDigits: 2 })
const intf = new Intl.NumberFormat('fr-FR')

export function formatMontant(value: number | string | null | undefined, devise?: string): string {
  if (value === null || value === undefined || value === '') return ''
  const n = typeof value === 'string' ? Number(value) : value
  if (Number.isNaN(n)) return ''
  // Intl utilise une espace fine insécable ; on la remplace par une espace insécable classique.
  const s = nf.format(n).replace(/ /g, ' ')
  return devise ? `${s} ${deviseSymbole(devise)}` : s
}

export const DEVISES: { code: string; label: string }[] = [
  { code: 'MAD', label: 'MAD — Dirham (DH)' },
  { code: 'EUR', label: 'EUR — Euro (€)' },
  { code: 'USD', label: 'USD — Dollar ($)' },
  { code: 'GBP', label: 'GBP — Livre (£)' },
  { code: 'CHF', label: 'CHF — Franc suisse' },
  { code: 'CAD', label: 'CAD — Dollar canadien' },
]

export function deviseSymbole(devise?: string | null): string {
  switch ((devise ?? 'MAD').toUpperCase()) {
    case 'MAD': return 'DH'
    case 'EUR': return '€'
    case 'USD': return '$'
    case 'GBP': return '£'
    default: return (devise ?? '').toUpperCase()
  }
}

export function formatEntier(n: number): string {
  return intf.format(n).replace(/ /g, ' ')
}

/** Interprète une saisie « 12 500,50 » ou « 12500.50 » en nombre. */
export function parseMontant(input: string): number | null {
  const cleaned = input.replace(/[\s  ]/g, '').replace(',', '.')
  if (!cleaned) return null
  const n = Number(cleaned)
  return Number.isFinite(n) ? n : null
}

export function formatDate(iso: string | null | undefined): string {
  if (!iso) return ''
  const [y, m, d] = iso.slice(0, 10).split('-')
  return `${d}/${m}/${y}`
}

export function formatDateTime(iso: string | null | undefined): string {
  if (!iso) return ''
  return new Date(iso).toLocaleString('fr-FR', { dateStyle: 'short', timeStyle: 'short' })
}
