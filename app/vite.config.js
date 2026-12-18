import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// base: './' makes every asset URL relative. The built site then works
// under any path, e.g. https://<user>.github.io/bank-recon-dwh/ on GitHub
// Pages, without hard-coding the repository name here.
export default defineConfig({
  base: './',
  plugins: [react()],
})
