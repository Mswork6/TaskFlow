import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { HomePage } from './pages/HomePage'
import './styles/index.css'

const root = document.getElementById('root')

if (!root) {
  throw new Error('Missing SPA root')
}

createRoot(root).render(
  <StrictMode>
    <HomePage />
  </StrictMode>,
)
