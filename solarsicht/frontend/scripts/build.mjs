/**
 * Build-Wrapper für SolarSicht.
 *
 * In stark eingeschränkten Windows-Sandboxes kann Vite den Windows-Befehl
 * `net use` nicht per child_process starten. Der Wrapper beantwortet genau
 * diesen internen Aufruf ohne Prozess-Start. Minifiziert wird mit Terser
 * (läuft im Node-Prozess), damit der Build auch ohne esbuild-Service
 * funktioniert. In normalen Umgebungen funktioniert `vite build` identisch.
 */
import { createRequire } from 'node:module'

const require = createRequire(import.meta.url)
const childProcess = require('node:child_process')
const originalExec = childProcess.exec

childProcess.exec = function patchedExec(command, ...args) {
  if (typeof command === 'string' && command.trim() === 'net use') {
    const callback = args.findLast((arg) => typeof arg === 'function')
    if (callback) process.nextTick(() => callback(null, '', ''))
    return {
      on() { return this },
      once() { return this },
      kill() {},
    }
  }
  return originalExec.call(this, command, ...args)
}

const { build } = await import('vite')

await build({
  configFile: './vite.config.js',
  configLoader: 'native',
  esbuild: false,
  build: {
    minify: 'terser',
    cssMinify: false,
    // optional: build into another folder (e.g. for a test copy)
    ...(process.env.SOLARSICHT_OUTDIR ? { outDir: process.env.SOLARSICHT_OUTDIR, emptyOutDir: true } : {}),
  },
})
