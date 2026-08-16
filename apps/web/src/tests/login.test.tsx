import { fireEvent, render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import Login from '../pages/Login'
import { useAuthStore } from '../stores/auth'

describe('Login page', () => {
  beforeEach(() => {
    localStorage.clear()
    useAuthStore.setState({ user: null, initialized: false })
    vi.unstubAllGlobals()
  })

  it('shows readable error for 422 detail array (not [object Object])', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => new Response(
      JSON.stringify({ detail: [{ msg: 'Input should be a valid email' }] }),
      { status: 422, headers: { 'Content-Type': 'application/json' } },
    )))

    render(
      <MemoryRouter>
        <Login />
      </MemoryRouter>,
    )

    fireEvent.click(screen.getByRole('button', { name: /接 入 系 统/ }))

    const errorText = await screen.findByText('Input should be a valid email')
    expect(errorText).toBeInTheDocument()
    expect(screen.queryByText('[object Object]')).not.toBeInTheDocument()
  })
})
