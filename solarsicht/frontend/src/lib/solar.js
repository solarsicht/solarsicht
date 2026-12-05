import { pad2 } from './utils.js'

const deg2rad = (deg) => (deg * Math.PI) / 180
const rad2deg = (rad) => (rad * 180) / Math.PI

/**
 * Einfache Sonnenstandsformel (NOAA-nah) für den Browser.
 * Liefert Höhe und Azimut für einen lokalen Zeitpunkt.
 */
export function sunPosition(date, latitude, longitude, timeZone = 'Europe/Vienna') {
  const local = new Date(date)
  const y = local.getFullYear()
  const startOfYear = new Date(y, 0, 1)
  const doy = Math.floor((local - startOfYear) / 86_400_000) + 1
  const decl = deg2rad(23.44) * Math.sin((2 * Math.PI * (284 + doy)) / 365)
  const B = (2 * Math.PI * (doy - 1)) / 365
  const eot = 229.18 * (
    0.000075 +
    0.001868 * Math.cos(B) -
    0.032077 * Math.sin(B) -
    0.014615 * Math.cos(2 * B) -
    0.040849 * Math.sin(2 * B)
  )
  const utcMinutes = local.getUTCHours() * 60 + local.getUTCMinutes()
  const utcHours = utcMinutes / 60
  const solarTime = utcHours + longitude / 15 + eot / 60
  const hourAngle = deg2rad((solarTime - 12) * 15)
  const lat = deg2rad(latitude)
  const sinElev = Math.sin(lat) * Math.sin(decl) + Math.cos(lat) * Math.cos(decl) * Math.cos(hourAngle)
  const elevation = rad2deg(Math.asin(Math.max(-1, Math.min(1, sinElev))))
  let azimuth = rad2deg(Math.atan2(
    Math.sin(hourAngle),
    Math.cos(hourAngle) * Math.sin(lat) - Math.tan(decl) * Math.cos(lat),
  )) + 180
  azimuth = ((azimuth % 360) + 360) % 360
  return { elevation, azimuth }
}

function sunPathForDate(month, day, latitude, longitude, timeZone) {
  const year = new Date().getFullYear()
  const points = []
  for (let minutes = 0; minutes <= 24 * 60; minutes += 10) {
    const d = new Date(year, month - 1, day, 0, minutes)
    const { elevation, azimuth } = sunPosition(d, latitude, longitude, timeZone)
    if (elevation > -1) {
      points.push([Number(azimuth.toFixed(2)), Number(elevation.toFixed(2))])
    }
  }
  return points
}

export function summerSunPath(latitude, longitude, timeZone) {
  return sunPathForDate(6, 21, latitude, longitude, timeZone)
}

export function winterSunPath(latitude, longitude, timeZone) {
  return sunPathForDate(12, 21, latitude, longitude, timeZone)
}

export function sunPositionForHour(latitude, longitude, timeZone, date = new Date(), hours = 12) {
  const d = new Date(date)
  d.setHours(Math.floor(hours), Math.round((hours % 1) * 60), 0, 0)
  return sunPosition(d, latitude, longitude, timeZone)
}

export function horizonSeries(horizon) {
  return (horizon || []).map((height, index) => [index * 5, Number(height || 0)])
}

export function currentTimeLabel() {
  const now = new Date()
  return `${pad2(now.getHours())}:${pad2(now.getMinutes())}`
}
