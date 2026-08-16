import { afterEach, describe, expect, it, vi } from 'vitest'
import { ApiError, api } from '../api/client'

describe('api client error extraction', () => {
  afterEach(() => vi.unstubAllGlobals())

  it('renders readable message from 422 detail array', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => new Response(
      JSON.stringify({ detail: [{ msg: 'Input should be a valid email' }] }),
      { status: 422, headers: { 'Content-Type': 'application/json' } },
    )))

    await expect(api.login('bad', 'x')).rejects.toMatchObject({ message: 'Input should be a valid email' })
    expect(ApiError).toBeDefined()
  })
})
