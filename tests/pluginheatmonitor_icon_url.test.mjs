import test from 'node:test'
import assert from 'node:assert/strict'
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

import {
  HEAT_MONITOR_ICON_URL,
  resolvePluginIconUrl,
} from '../plugins.v2/pluginheatmonitor/src/utils/iconUrl.js'

const __dirname = path.dirname(fileURLToPath(import.meta.url))
const DIST_ASSETS = path.resolve(__dirname, '../plugins.v2/pluginheatmonitor/dist/assets')

test('external URLs are rewritten through host image proxy with optional subpath baseURL', () => {
  const defaultProxied = resolvePluginIconUrl(HEAT_MONITOR_ICON_URL)
  assert.equal(
    defaultProxied,
    `api/v1/system/img/1?imgurl=${encodeURIComponent(HEAT_MONITOR_ICON_URL)}&cache=true`,
  )

  const subpathApi = { defaults: { baseURL: '/mp/api/v1' } }
  assert.equal(
    resolvePluginIconUrl(HEAT_MONITOR_ICON_URL, subpathApi),
    `/mp/api/v1/system/img/1?imgurl=${encodeURIComponent(HEAT_MONITOR_ICON_URL)}&cache=true`,
  )
  // Already proxied backend value adapts to subpath deployment without double-encoding.
  assert.equal(
    resolvePluginIconUrl(defaultProxied, subpathApi),
    `/mp/api/v1/system/img/1?imgurl=${encodeURIComponent(HEAT_MONITOR_ICON_URL)}&cache=true`,
  )
})

test('local icons are preserved and empty or mdi-* values return empty string', () => {
  assert.equal(resolvePluginIconUrl('./plugin_icon/signin.png'), './plugin_icon/signin.png')
  assert.equal(resolvePluginIconUrl(''), '')
  assert.equal(resolvePluginIconUrl(null), '')
  assert.equal(resolvePluginIconUrl('mdi-puzzle'), '')
  assert.equal(resolvePluginIconUrl('mdi-puzzle-outline'), '')
})

test('built federation Dashboard and Page bundles route icons through proxy and define error slots', () => {
  const files = fs.readdirSync(DIST_ASSETS)
  const dashboardJs = files.find(f => f.startsWith('__federation_expose_Dashboard-') && f.endsWith('.js'))
  const pageJs = files.find(f => f.startsWith('__federation_expose_Page-') && f.endsWith('.js'))
  const sharedJs = files.find(f => f.startsWith('TrendChart-') && f.endsWith('.js'))
  assert.ok(dashboardJs, 'Dashboard federation bundle missing')
  assert.ok(pageJs, 'Page federation bundle missing')
  assert.ok(sharedJs, 'Shared chunk missing')

  const dashboardCode = fs.readFileSync(path.join(DIST_ASSETS, dashboardJs), 'utf8')
  const pageCode = fs.readFileSync(path.join(DIST_ASSETS, pageJs), 'utf8')
  const sharedCode = fs.readFileSync(path.join(DIST_ASSETS, sharedJs), 'utf8')

  // No raw hardcoded src="https://raw.githubusercontent.com/..." directly on v-img
  assert.doesNotMatch(dashboardCode, /src:\s*["']https:\/\/raw\.githubusercontent\.com/)
  assert.match(dashboardCode, /resolvePluginIconUrl\(/)
  assert.match(dashboardCode, /error:\s*_?withCtx/)
  assert.match(pageCode, /resolvePluginIconUrl\(/)
  assert.match(pageCode, /error:\s*_?withCtx/)
  assert.match(sharedCode, /system\/img\/1\?imgurl=/)
})
