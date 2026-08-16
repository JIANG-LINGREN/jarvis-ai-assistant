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

let fakeUtterance: {
  lang: string
  text: string
  onstart: (() => void) | null
  onend: (() => void) | null
  onerror: (() => void) | null
} | null = null

function installSpeechMock() {
  fakeRec = new FakeRecognition()
  fakeUtterance = null
  vi.stubGlobal('webkitSpeechRecognition', class { constructor() { return fakeRec! } })
  vi.stubGlobal('SpeechRecognition', class { constructor() { return fakeRec! } })
  vi.stubGlobal('speechSynthesis', {
    speak: vi.fn(), cancel: vi.fn(),
    getVoices: () => [{ lang: 'zh-CN', name: 'Huihui' }],
  })
  vi.stubGlobal('SpeechSynthesisUtterance', class {
    lang = ''
    text = ''
    onstart: (() => void) | null = null
    onend: (() => void) | null = null
    onerror: (() => void) | null = null
    constructor() { fakeUtterance = this }
  })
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

  it('B1: resets transcript on each start (no cross-session accumulation)', async () => {
    const { result } = renderHook(() => useSpeech('zh-CN'))
    await act(async () => {
      result.current.start()
      fakeRec!.onresult?.({ results: [[{ transcript: '帮我查' }]], resultIndex: 0 })
      fakeRec!.onend?.()
    })
    expect(result.current.transcript).toBe('帮我查')
    await act(async () => {
      result.current.start()
      fakeRec!.onresult?.({ results: [[{ transcript: '销售数据' }]], resultIndex: 0 })
      fakeRec!.onend?.()
    })
    expect(result.current.transcript).toBe('销售数据')
  })

  it('T7: start is a no-op without a recognition engine', () => {
    vi.stubGlobal('webkitSpeechRecognition', undefined)
    vi.stubGlobal('SpeechRecognition', undefined)
    const { result } = renderHook(() => useSpeech('zh-CN'))
    expect(result.current.supported).toBe(false)
    expect(() => act(() => { result.current.start() })).not.toThrow()
    expect(result.current.listening).toBe(false)
    expect(result.current.transcript).toBe('')
  })

  it('T4: stop halts recognition and clears the active session ref', () => {
    const { result } = renderHook(() => useSpeech('zh-CN'))
    act(() => {
      result.current.start()
      result.current.stop()
    })
    expect(fakeRec!.stop).toHaveBeenCalledTimes(1)
    expect(result.current.listening).toBe(false)
    // recRef cleared: a second stop must not reach the stale instance
    act(() => { result.current.stop() })
    expect(fakeRec!.stop).toHaveBeenCalledTimes(1)
  })

  it('T5: cancel aborts recognition, clears transcript and the active session ref', () => {
    const { result } = renderHook(() => useSpeech('zh-CN'))
    act(() => {
      result.current.start()
      fakeRec!.onresult?.({ results: [[{ transcript: '帮我查' }]], resultIndex: 0 })
    })
    expect(result.current.transcript).toBe('帮我查')
    act(() => {
      result.current.cancel()
      result.current.cancel()
    })
    expect(result.current.transcript).toBe('')
    expect(result.current.listening).toBe(false)
    // recRef cleared: the second cancel must not reach the stale instance
    expect(fakeRec!.abort).toHaveBeenCalledTimes(1)
  })

  it('B2: aborts an in-flight recognition on unmount', () => {
    const { result, unmount } = renderHook(() => useSpeech('zh-CN'))
    act(() => { result.current.start() })
    expect(result.current.listening).toBe(true)
    unmount()
    expect(fakeRec!.abort).toHaveBeenCalledTimes(1)
  })

  it('T2: flips speaking back off when TTS emits an error', () => {
    const { result } = renderHook(() => useSpeech('zh-CN'))
    act(() => { result.current.speak('你好') })
    expect(fakeUtterance).not.toBeNull()
    act(() => { fakeUtterance!.onstart?.() })
    expect(result.current.speaking).toBe(true)
    act(() => { fakeUtterance!.onerror?.() })
    expect(result.current.speaking).toBe(false)
  })

  it('T3: swallows TTS engine failures', () => {
    const synth = {
      speak: vi.fn(() => { throw new Error('synthesis-failed') }),
      cancel: vi.fn(),
      getVoices: () => [],
    }
    vi.stubGlobal('speechSynthesis', synth)
    const { result } = renderHook(() => useSpeech('zh-CN'))
    expect(() => act(() => { result.current.speak('你好') })).not.toThrow()
    expect(result.current.speaking).toBe(false)
  })
})
