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

  it('does not prefill demo credentials', () => {
    render(
      <MemoryRouter>
        <Login />
      </MemoryRouter>,
    )

    // 生产界面不得预填公开已知的 demo 账号/密码
    expect(screen.queryByDisplayValue('admin@acme.com')).not.toBeInTheDocument()
    expect(screen.queryByDisplayValue('Admin@123')).not.toBeInTheDocument()
    expect(screen.getAllByDisplayValue('')).toHaveLength(2)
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
