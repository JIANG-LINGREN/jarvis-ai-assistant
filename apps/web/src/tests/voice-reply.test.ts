import { renderHook } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { useAuthStore } from '../stores/auth'
import { useVoiceReply } from '../components/voice/useVoiceReply'
import { useSpeech, type SpeechApi } from '../components/voice/useSpeech'

// useSpeech 包装为可控 mock：默认委托真实实现（I1 用例用真实实现证明 TTS 探测独立于 ASR）。
const holder = vi.hoisted(() => ({ real: null as null | ((locale: string) => SpeechApi) }))

vi.mock('../components/voice/useSpeech', async (importOriginal) => {
  const actual = await importOriginal<typeof import('../components/voice/useSpeech')>()
  holder.real = actual.useSpeech
  return { ...actual, useSpeech: vi.fn(actual.useSpeech) }
})

const mockUseSpeech = vi.mocked(useSpeech)

function makeSpeechApi(over: Partial<SpeechApi> = {}): SpeechApi {
  return {
    supported: true, listening: false, speaking: false, transcript: '',
    start: vi.fn(), stop: vi.fn(), cancel: vi.fn(), speak: vi.fn(),
    ...over,
  }
}

function setLocale(locale: string) {
  useAuthStore.setState({
    user: { id: 'u1', email: 'tester@jarvis.local', display_name: 'Tester', role: 'user', locale },
  })
}

// 复用 speech.test.ts 的 TTS 假件模式：jsdom 无 speechSynthesis，默认装上使 ttsSupported=true。
let fakeUtterance: { text: string; lang: string } | null = null

function installTtsMock() {
  fakeUtterance = null
  vi.stubGlobal('speechSynthesis', { speak: vi.fn(), cancel: vi.fn(), getVoices: () => [] })
  vi.stubGlobal('SpeechSynthesisUtterance', class {
    text = ''
    lang = ''
    onstart: (() => void) | null = null
    onend: (() => void) | null = null
    onerror: (() => void) | null = null
    constructor(text: string) { fakeUtterance = this; this.text = text }
  })
}

type Props = { enabled: boolean; text: string | undefined }

function renderReply(initial: Props) {
  return renderHook(({ enabled, text }: Props) => useVoiceReply(enabled, text), { initialProps: initial })
}

beforeEach(() => {
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
  setLocale('zh-CN')
  installTtsMock()
  mockUseSpeech.mockImplementation(holder.real!) // 默认走真实实现
})

describe('useVoiceReply · C1 播报触发时机 + I1 TTS 探测 + 参数契约', () => {
  it('C1 回归：enabled 翻 true 而文本不变 → speak 恰好 1 次且参数正确', () => {
    const speak = vi.fn()
    mockUseSpeech.mockReturnValue(makeSpeechApi({ speak }))
    const { rerender } = renderReply({ enabled: false, text: '最终回复' })
    // done（替换 content）与 finally（streaming=false）合并渲染的等价场景：
    // 文本与上一渲染完全相同，仅 enabled false→true
    rerender({ enabled: true, text: '最终回复' })
    expect(speak).toHaveBeenCalledTimes(1)
    expect(speak).toHaveBeenCalledWith('最终回复', 'zh-CN')
    // 无关重渲染（enabled 未变）不得重复播报
    rerender({ enabled: true, text: '最终回复' })
    expect(speak).toHaveBeenCalledTimes(1)
  })

  it('文本变化但 enabled=false → 0 次', () => {
    const speak = vi.fn()
    mockUseSpeech.mockReturnValue(makeSpeechApi({ speak }))
    const { rerender } = renderReply({ enabled: false, text: '旧文本' })
    rerender({ enabled: false, text: '新文本' })
    expect(speak).not.toHaveBeenCalled()
  })

  it('TTS 能力探测失败（无 speechSynthesis）→ 0 次', () => {
    // 模拟 TTS 完全缺失：删除属性（stubGlobal(..., undefined) 会留下 key，'in' 探测仍为 true）
    const g = globalThis as Record<string, unknown>
    delete g.speechSynthesis
    delete g.SpeechSynthesisUtterance
    const speak = vi.fn()
    mockUseSpeech.mockReturnValue(makeSpeechApi({ speak }))
    const { rerender } = renderReply({ enabled: false, text: '你好' })
    rerender({ enabled: true, text: '你好' })
    expect(speak).not.toHaveBeenCalled()
  })

  it('500 字符截断生效', () => {
    const speak = vi.fn()
    mockUseSpeech.mockReturnValue(makeSpeechApi({ speak }))
    const long = '甲'.repeat(600)
    const { rerender } = renderReply({ enabled: false, text: long })
    rerender({ enabled: true, text: long })
    expect(speak).toHaveBeenCalledTimes(1)
    const [text, lang] = speak.mock.calls[0] as [string, string]
    expect(text.length).toBe(500)
    expect(text).toBe(long.slice(0, 500))
    expect(lang).toBe('zh-CN')
  })

  it('locale 透传（user.locale → speak lang 参数）', () => {
    setLocale('en-US')
    const speak = vi.fn()
    mockUseSpeech.mockReturnValue(makeSpeechApi({ speak }))
    const { rerender } = renderReply({ enabled: false, text: 'hello' })
    rerender({ enabled: true, text: 'hello' })
    expect(speak).toHaveBeenCalledWith('hello', 'en-US')
  })

  it('连续两轮（enabled true→false→true）各播 1 次', () => {
    const speak = vi.fn()
    mockUseSpeech.mockReturnValue(makeSpeechApi({ speak }))
    const { rerender } = renderReply({ enabled: false, text: '第一轮回复' })
    rerender({ enabled: true, text: '第一轮回复' })
    expect(speak).toHaveBeenCalledTimes(1)
    // 用户关闭播报：不触发、计数不增长
    rerender({ enabled: false, text: '第一轮回复' })
    expect(speak).toHaveBeenCalledTimes(1)
    // 第二轮：文本变化且 enabled 翻 true → 第二次播报
    rerender({ enabled: true, text: '第二轮回复' })
    expect(speak).toHaveBeenCalledTimes(2)
    expect(speak).toHaveBeenLastCalledWith('第二轮回复', 'zh-CN')
  })

  it('I1 回归：仅 speechSynthesis、无 SpeechRecognition（Firefox 类）→ 仍调用 speak', () => {
    vi.stubGlobal('webkitSpeechRecognition', undefined)
    vi.stubGlobal('SpeechRecognition', undefined)
    const synthSpeak = vi.fn()
    vi.stubGlobal('speechSynthesis', { speak: synthSpeak, cancel: vi.fn(), getVoices: () => [] })
    vi.stubGlobal('SpeechSynthesisUtterance', class {
      text = ''
      lang = ''
      onstart: (() => void) | null = null
      onend: (() => void) | null = null
      onerror: (() => void) | null = null
      constructor(text: string) { fakeUtterance = this; this.text = text }
    })
    // 真实 useSpeech：无识别引擎时 supported=false，但不得阻塞 TTS 播报
    const { rerender } = renderReply({ enabled: false, text: '你好' })
    rerender({ enabled: true, text: '你好' })
    expect(fakeUtterance).not.toBeNull()
    expect(fakeUtterance!.text).toBe('你好')
    expect(synthSpeak).toHaveBeenCalledTimes(1)
  })
})
