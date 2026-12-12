import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

const backend = process.env.DEV_BACKEND_URL

export default defineConfig({
  plugins: [react()],
  server: {
    port: 3000,
    open: !backend,
    ...(backend && {
      cors: false,
      watch: { usePolling: true, interval: 300 },
      proxy: {
        // The SPA and FastAPI share paths such as /login and /hr/employees.
        '^/(?!@|src/|node_modules/|favicon-g\\.svg|index\\.html)': {
          target: backend,
          bypass(req) {
            const path = req.url.split('?')[0]
            const html = req.headers.accept?.includes('text/html')
            const apiPage = /^\/(api|docs|redoc|openapi\.json)(\/|$)/.test(path)
            if (req.method === 'GET' && (path === '/' || (html && !apiPage))) return req.url
          },
        },
      },
    }),
  }
})
