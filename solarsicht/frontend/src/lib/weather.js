export const WMO_GROUPS = {
  clear: { label: 'Klar', icon: 'clear' },
  partly: { label: 'Leicht bewölkt', icon: 'partly' },
  cloudy: { label: 'Bewölkt', icon: 'cloudy' },
  fog: { label: 'Nebel', icon: 'fog' },
  drizzle: { label: 'Nieselregen', icon: 'drizzle' },
  rain: { label: 'Regen', icon: 'rain' },
  snow: { label: 'Schnee', icon: 'snow' },
  thunder: { label: 'Gewitter', icon: 'thunder' },
}

export function weatherGroup(code) {
  const n = Number(code)
  if (n === 0) return 'clear'
  if (n === 1 || n === 2) return 'partly'
  if (n === 3) return 'cloudy'
  if (n === 45 || n === 48) return 'fog'
  if ([51, 53, 55, 56, 57].includes(n)) return 'drizzle'
  if ([61, 63, 65, 66, 67, 80, 81, 82].includes(n)) return 'rain'
  if ([71, 73, 75, 77, 85, 86].includes(n)) return 'snow'
  if ([95, 96, 99].includes(n)) return 'thunder'
  return 'cloudy'
}

export function weatherLabel(code) {
  return WMO_GROUPS[weatherGroup(code)]?.label || 'Bewölkt'
}

export function isNightHour(hour) {
  return Number(hour) < 6 || Number(hour) >= 20
}
