/**
 * Reihenfolge der Einrichtungskarten in der Anlagen-Konfiguration.
 *
 * Der Anlagen-Planer kommt direkt nach dem Standort: Dort wird der
 * Wechselrichter gewählt und übernommen. „Wechselrichter & MPPT“ dient danach
 * nur noch der Kontrolle bzw. der direkten Eingabe ohne Planer.
 */
export const SETUP_CARD_ORDER = [
  'location',
  'quickcheck',
  'planner',
  'system',
  'sources',
  'shading',
  'horizon',
  'snow',
  'modules',
  'losses',
]

export const SYSTEM_CARD_HINT = 'Wird vom Anlagen-Planer ausgefüllt – oder hier direkt eintragen '
  + '(z. B. bestehende Anlage).'

export function sortSetupCards(cards) {
  return [...(cards || [])].sort((a, b) => (
    SETUP_CARD_ORDER.indexOf(String(a?.key || ''))
    - SETUP_CARD_ORDER.indexOf(String(b?.key || ''))
  ))
}
