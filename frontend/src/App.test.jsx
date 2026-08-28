import '@testing-library/jest-dom/vitest'
import { render, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'

vi.mock('./supabase', () => ({
  supabase: null,
  authenticatedSession: vi.fn(),
  tenantFor: vi.fn(),
}))

import App from './App'
import { AuthProvider } from './AuthContext'

describe('authentication boundary', () => {
  it('shows sign-in before rendering application routes', async () => {
    render(
      <AuthProvider>
        <App />
      </AuthProvider>,
    )
    expect(await screen.findByRole('button', { name: 'Sign in' })).toBeInTheDocument()
    expect(screen.queryByText('Conversation Logs')).not.toBeInTheDocument()
  })
})
