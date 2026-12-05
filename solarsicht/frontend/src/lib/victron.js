/**
 * Hilfsfunktionen für die Victron-Auswahl im Wechselrichter-/MPPT-Dialog.
 * Reine Funktionen, damit sie ohne Browser testbar sind.
 */

export function victronRefKey(ref) {
  if (!ref || !ref.type) return ''
  const tracker = ref.tracker === null || ref.tracker === undefined ? '' : ref.tracker
  return `${ref.type}:${ref.instance}:${tracker}`
}

export function parseVictronRefKey(key) {
  const text = String(key || '')
  if (!text) return null
  const parts = text.split(':')
  if (parts.length < 2) return null
  const type = parts[0] === 'pvinverter' ? 'pvinverter' : parts[0] === 'solarcharger' ? 'solarcharger' : null
  if (!type) return null
  const instance = Number(parts[1])
  if (!Number.isFinite(instance) || instance < 0) return null
  const tracker = type === 'solarcharger' && parts[2] !== undefined && parts[2] !== ''
    ? Math.max(0, Math.round(Number(parts[2])))
    : null
  return { type, instance: Math.round(instance), tracker }
}

export function victronDeviceName(device) {
  return String(device?.name || device?.custom_name || device?.product_name
    || `${device?.type || 'Gerät'} ${device?.instance ?? ''}`).trim()
}

export function victronDeviceOptions(devices) {
  const options = []
  for (const device of devices || []) {
    if (!device || !device.type) continue
    const name = victronDeviceName(device)
    if (device.type === 'pvinverter') {
      const ref = { type: 'pvinverter', instance: Number(device.instance), tracker: null }
      options.push({ value: victronRefKey(ref), label: `${name} · AC-Leistung`, ref })
      continue
    }
    if (device.type !== 'solarcharger') continue
    const trackers = Array.isArray(device.trackers) && device.trackers.length
      ? [...new Set(device.trackers.map((value) => Math.max(0, Math.round(Number(value)))))]
      : Array.from({ length: Math.max(0, Number(device.tracker_count) || 0) }, (_value, index) => index)
    const totalRef = { type: 'solarcharger', instance: Number(device.instance), tracker: null }
    options.push({ value: victronRefKey(totalRef), label: `${name} · Gesamt`, ref: totalRef })
    for (const tracker of trackers) {
      const ref = { type: 'solarcharger', instance: Number(device.instance), tracker }
      options.push({ value: victronRefKey(ref), label: `${name} · Tracker ${tracker + 1}`, ref })
    }
  }
  return options
}

export function victronRefLabel(ref, devices) {
  if (!ref) return 'Kein Victron-Gerät'
  const key = victronRefKey(ref)
  const option = victronDeviceOptions(devices).find((item) => item.value === key)
  if (option) return option.label
  const type = ref.type === 'pvinverter' ? 'PV-Wechselrichter' : 'Solarladeregler'
  const tracker = ref.tracker === null || ref.tracker === undefined ? '' : ` · Tracker ${Number(ref.tracker) + 1}`
  return `${type} ${ref.instance}${tracker}`
}

export function hasVictronDevices(devices) {
  return Array.isArray(devices) && devices.length > 0
}
