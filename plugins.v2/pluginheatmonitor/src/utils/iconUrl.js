export const HEAT_MONITOR_ICON_URL = 'https://raw.githubusercontent.com/DzAvril/MoviePilot-Plugins/main/icons/heatmonitor.png'

const DEFAULT_API_BASE = 'api/v1/'

export function resolveApiBase(api) {
  const raw = typeof api?.defaults?.baseURL === 'string' ? api.defaults.baseURL.trim() : ''
  if (!raw) {
    return DEFAULT_API_BASE
  }
  return raw.endsWith('/') ? raw : `${raw}/`
}

export function isProxiedImageUrl(value) {
  if (typeof value !== 'string') return false
  return /^(?:https?:\/\/[^/]+)?\/?(?:.*\/)?system\/img\/[01](?:\?|$)/i.test(value.trim())
}

export function resolvePluginIconUrl(icon, api) {
  const text = typeof icon === 'string' ? icon.trim() : ''
  if (!text || /^mdi-/i.test(text)) {
    return ''
  }
  const apiBase = resolveApiBase(api)
  if (isProxiedImageUrl(text)) {
    const match = text.match(/^\/?api\/v1\/(system\/img\/.*)$/i)
    if (match) {
      return `${apiBase}${match[1]}`
    }
    return text
  }
  if (/^https?:\/\//i.test(text)) {
    return `${apiBase}system/img/1?imgurl=${encodeURIComponent(text)}&cache=true`
  }
  return text
}
