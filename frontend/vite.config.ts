/// <reference types="vitest/config" />
import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { cpSync, existsSync, readdirSync, readFileSync, writeFileSync } from 'node:fs'
import path from 'node:path'
import { defineConfig, type Plugin } from 'vite'

const RECORDINGS = path.resolve(__dirname, '../data/recordings')
const STATIC_DATA = path.resolve(__dirname, 'static-data')

/** Static demo build: ships the recordings and the eval snapshot next to the app, plus
 * `static-data/recordings.json` (the gallery list). See src/static/staticApi.ts. */
function staticDemoFiles(outDir: string): Plugin {
  return {
    name: 'static-demo-files',
    apply: 'build',
    closeBundle() {
      cpSync(RECORDINGS, path.join(outDir, 'recordings'), { recursive: true })
      cpSync(STATIC_DATA, path.join(outDir, 'static-data'), { recursive: true })
      const list = readdirSync(RECORDINGS)
        .filter((slug) => existsSync(path.join(RECORDINGS, slug, 'recording.json')))
        .map((slug) => JSON.parse(readFileSync(path.join(RECORDINGS, slug, 'recording.json'), 'utf8')))
      writeFileSync(path.join(outDir, 'static-data/recordings.json'), JSON.stringify(list))
      // GitHub Pages: serve files as they are (no Jekyll processing).
      writeFileSync(path.join(outDir, '.nojekyll'), '')
    },
  }
}

export default defineConfig(({ mode }) => {
  const isStatic = mode === 'static'
  const outDir = path.resolve(__dirname, isStatic ? 'dist-static' : 'dist')
  return {
    // Relative paths, so the site works under https://<user>.github.io/<repo>/.
    base: isStatic ? './' : '/',
    // Static demo switch, set here rather than in a .env file (.env.* files are gitignored).
    define: isStatic ? { 'import.meta.env.VITE_STATIC': JSON.stringify('true') } : {},
    build: { outDir },
    plugins: [react(), tailwindcss(), ...(isStatic ? [staticDemoFiles(outDir)] : [])],
    server: {
      port: 5173,
      proxy: {
        // Backend API (FastAPI). Same-origin in dev, so no CORS setup is needed in the browser.
        '/api': process.env.API_PROXY_TARGET ?? 'http://localhost:8000',
      },
    },
    test: {
      environment: 'jsdom',
      setupFiles: ['./src/test/setup.ts'],
    },
  }
})
