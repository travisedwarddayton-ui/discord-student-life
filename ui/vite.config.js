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
      // Two entries, one build. The overlay is the personal upload-and-ask
      // panel; the classroom is the shared room. They share the SDK, so vite
      // hoists it into a chunk both import rather than shipping it twice.
      entry: {
        // entry.js runs on the Activity's launch URL and is the only place the
        // Discord SDK can complete its handshake. bundle.js is the personal
        // upload-and-ask overlay. classroom.js is the room, and carries no SDK
        // at all because entry.js already left it a session.
        entry: resolve(import.meta.dirname, 'src/entry.js'),
        bundle: resolve(import.meta.dirname, 'src/main.js'),
        classroom: resolve(import.meta.dirname, 'src/classroom.js'),
      },
      formats: ['es'],
      fileName: (_format, name) => `${name}.js`,
    },
  },
})
