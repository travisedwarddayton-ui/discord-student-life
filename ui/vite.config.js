import { defineConfig } from 'vite'
import { resolve } from 'path'

// Builds the Activity client into a single self-contained module the FastAPI
// service serves from /static. Nothing is fetched from a CDN, because the
// Activity sandbox CSP blocks every host that is not the app's own proxy.
export default defineConfig({
  build: {
    outDir: resolve(import.meta.dirname, '../app/static'),
    emptyOutDir: false,
    target: 'esnext',
    lib: {
      entry: resolve(import.meta.dirname, 'src/main.js'),
      formats: ['es'],
      fileName: () => 'bundle.js',
    },
  },
})
