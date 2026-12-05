import { existsSync, readFileSync, statSync, writeFileSync } from 'node:fs'
import { fileURLToPath, URL } from 'node:url'
import { gzipSync } from 'node:zlib'
import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'

/**
 * Die Demo-Daten werden nur im Mock-Modus geladen. Als komprimiertes Asset
 * bleibt der eigene Lazy-Chunk klein (< 200 kB statt ~2,8 MB). Die Datei wird
 * beim Start von Vite aus src/mock/data.json erzeugt.
 */
function ensureMockGzip() {
  const source = fileURLToPath(new URL('./src/mock/data.json', import.meta.url))
  const target = `${source}.gz`
  try {
    if (!existsSync(source)) return
    if (!existsSync(target) || statSync(target).mtimeMs < statSync(source).mtimeMs) {
      writeFileSync(target, gzipSync(readFileSync(source), { level: 9 }))
    }
  } catch (error) {
    // Kein harter Build-Fehler: der Loader meldet dann einen klaren Fehler.
    console.warn(`Mock-Daten konnten nicht komprimiert werden: ${error.message}`)
  }
}

ensureMockGzip()

/**
 * Ersetzt die Build-Defines bereits vor Vites internem Define-Plugin.
 * So benötigt der Build keinen esbuild-Service – hilfreich in eng
 * abgeschotteten CI-/Sandbox-Umgebungen, ohne das Ergebnis zu verändern.
 */
function earlyDefinePlugin() {
  return {
    name: 'solarsicht-early-define',
    enforce: 'pre',
    transform(code, id) {
      if (!/\.(?:[cm]?js|jsx|ts|tsx|vue)(?:\?|$)/.test(id)) return null
      if (!/(?:process\.env|import\.meta\.(?:env|hot)|__VUE_)/.test(code)) return null
      let next = code
        .replace(/globalThis\.process\.env\.NODE_ENV/g, '"production"')
        .replace(/global\.process\.env\.NODE_ENV/g, '"production"')
        .replace(/process\.env\.NODE_ENV/g, '"production"')
        .replace(/\b(?:globalThis\.|global\.)?process\.env\b/g, '({})')
        .replace(/import\.meta\.env/g, '({})')
        .replace(/import\.meta\.hot/g, 'undefined')
        .replace(/__VUE_OPTIONS_API__/g, 'true')
        .replace(/__VUE_PROD_DEVTOOLS__/g, 'false')
        .replace(/__VUE_PROD_HYDRATION_MISMATCH_DETAILS__/g, 'false')
      if (next === code) return null
      return { code: next, map: null }
    },
  }
}

export default defineConfig({
  base: './',
  plugins: [earlyDefinePlugin(), vue()],
  resolve: {
    alias: {
      '@': fileURLToPath(new URL('./src', import.meta.url)),
    },
  },
  server: {
    host: '0.0.0.0',
    port: 5173,
    proxy: {
      '/api': {
        target: 'http://localhost:8000',
        changeOrigin: true,
      },
    },
  },
  build: {
    outDir: 'dist',
    assetsDir: 'assets',
    chunkSizeWarningLimit: 1600,
  },
})
