import { act, renderHook } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { useSpeech } from '../components/voice/useSpeech'

class FakeRecognition {
  lang = ''
  interimResults = false
  onresult: ((e: unknown) => void) | null = null
  onend: (() => void) | null = null
  onerror: ((e: { error: string }) => void) | null = null
  start = vi.fn(() => { setTimeout(() => this.onend?.(), 0) })
  stop = vi.fn()
  abort = vi.fn()
}

let fakeRec: FakeRecognition | null = null

function installSpeechMock() {
  fakeRec = new FakeRecognition()
  vi.stubGlobal('webkitSpeechRecognition', class { constructor() { return fakeRec! } })
  vi.stubGlobal('SpeechRecognition', class { constructor() { return fakeRec! } })
  vi.stubGlobal('speechSynthesis', {
    speak: vi.fn(), cancel: vi.fn(),
    getVoices: () => [{ lang: 'zh-CN', name: 'Huihui' }],
  })
  vi.stubGlobal('SpeechSynthesisUtterance', class { lang = ''; text = '' })
}

beforeEach(() => {
  vi.restoreAllMocks()
  installSpeechMock()
})

describe('useSpeech', () => {
  it('reports unsupported when API missing', () => {
    vi.stubGlobal('webkitSpeechRecognition', undefined)
    vi.stubGlobal('SpeechRecognition', undefined)
    const { result } = renderHook(() => useSpeech('zh-CN'))
    expect(result.current.supported).toBe(false)
  })

  it('collects final transcript from recognition results', async () => {
    const { result } = renderHook(() => useSpeech('zh-CN'))
    await act(async () => {
      result.current.start()
      fakeRec!.onresult?.({ results: [[{ transcript: '帮我查' }], [{ transcript: '销售数据' }]], resultIndex: 0 })
      fakeRec!.onend?.()
    })
    expect(result.current.transcript).toBe('帮我查销售数据')
    expect(result.current.listening).toBe(false)
  })
})
