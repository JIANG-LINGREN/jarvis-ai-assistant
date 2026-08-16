import { act, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import ChatPanel from '../components/hud/ChatPanel'
import VoiceButton from '../components/voice/VoiceButton'
import { useSpeech, type SpeechApi } from '../components/voice/useSpeech'
import { useHologramStore } from '../stores/hologram'

// useSpeech 包装为可控 mock：默认委托真实实现（C1 识别链路），I1 用例可直接驱动 speaking 状态。
const holder = vi.hoisted(() => ({ real: null as null | ((locale: string) => SpeechApi) }))

vi.mock('../components/voice/useSpeech', async (importOriginal) => {
  const actual = await importOriginal<typeof import('../components/voice/useSpeech')>()
  holder.real = actual.useSpeech
  return { ...actual, useSpeech: vi.fn(actual.useSpeech) }
})

const mockUseSpeech = vi.mocked(useSpeech)

// ---- 复用 speech.test.ts 的 fake recognition / TTS 模式 ----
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

function makeSpeechApi(over: Partial<SpeechApi> = {}): SpeechApi {
  return {
    supported: true, listening: false, speaking: false, transcript: '',
    start: vi.fn(), stop: vi.fn(), cancel: vi.fn(), speak: vi.fn(),
    ...over,
  }
}

beforeEach(() => {
  vi.restoreAllMocks()
  installSpeechMock()
  mockUseSpeech.mockImplementation(holder.real!) // 默认走真实实现
  useHologramStore.setState({ mode: 'idle' })
  // jsdom 未实现 canvas 2D：getContext 返回 null 即走 Waveform 的降级分支（抑制 not-implemented 噪音）
  Object.defineProperty(HTMLCanvasElement.prototype, 'getContext', {
    configurable: true, writable: true, value: vi.fn(() => null),
  })
})

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('VoiceButton · C1 陈旧 transcript 防回注', () => {
  it('识别结果送达 onResult 恰一次；无关重渲染不再触发', async () => {
    const onResult = vi.fn()
    const { rerender } = render(<VoiceButton onResult={onResult} />)

    await act(async () => { fireEvent.click(screen.getByRole('button', { name: 'voice input' })) })
    await act(async () => {
      fakeRec!.onresult?.({ results: [[{ transcript: '打开空调' }]], resultIndex: 0 })
      fakeRec!.onend?.()
    })
    expect(onResult).toHaveBeenCalledTimes(1)
    expect(onResult).toHaveBeenLastCalledWith('打开空调')

    // 无关重渲染（transcript 未变、onResult 引用未变）→ 不得再次回注
    await act(async () => { rerender(<VoiceButton onResult={onResult} />) })
    expect(onResult).toHaveBeenCalledTimes(1)
  })
})

describe('ChatPanel · C1 集成回归（语音后键盘输入不被回注覆盖）', () => {
  beforeEach(() => {
    // jsdom 未实现 Element.scrollTo，ChatPanel 的滚动 effect 需要它
    Object.defineProperty(Element.prototype, 'scrollTo', { configurable: true, writable: true, value: vi.fn() })
  })

  it('识别后输入框可继续键盘输入，且无关重渲染不回注陈旧语音文本', async () => {
    vi.stubGlobal('fetch', vi.fn(async (_url: string | URL, init?: RequestInit) => {
      if (init?.method === 'POST') {
        return new Response(JSON.stringify({ id: 's1', title: '会话' }), { status: 200 })
      }
      return new Response('[]', { status: 200 })
    }))
    const { rerender } = render(<ChatPanel />)
    await act(async () => {}) // 等 initSession 落定

    // 语音输入送达输入框
    await act(async () => { fireEvent.click(screen.getByRole('button', { name: 'voice input' })) })
    await act(async () => {
      fakeRec!.onresult?.({ results: [[{ transcript: '打开空调' }]], resultIndex: 0 })
      fakeRec!.onend?.()
    })
    const input = screen.getByRole('textbox') as HTMLInputElement
    expect(input.value).toBe('打开空调')

    // 识别后键盘继续输入：必须叠加而非被重置
    fireEvent.change(input, { target: { value: '打开空调x' } })
    expect(input.value).toBe('打开空调x')

    // 无关重渲染（SSE delta / streaming 翻转等场景的等价物）→ 输入保持用户键入内容
    await act(async () => { rerender(<ChatPanel />) })
    expect(input.value).toBe('打开空调x')
  })
})

describe('VoiceButton · I1 hologram 模式守卫 + I2 波形呈现', () => {
  it('speaking=true 置 speaking 并呈现波形；结束后仅当 mode 仍为 speaking 时恢复 idle 并收起波形', async () => {
    mockUseSpeech.mockReturnValue(makeSpeechApi({ speaking: true }))
    const { rerender } = render(<VoiceButton onResult={() => {}} />)
    expect(useHologramStore.getState().mode).toBe('speaking')
    expect(screen.getByTestId('waveform')).toBeTruthy()

    mockUseSpeech.mockReturnValue(makeSpeechApi({ speaking: false }))
    await act(async () => { rerender(<VoiceButton onResult={() => {}} />) })
    expect(useHologramStore.getState().mode).toBe('idle')
    expect(screen.queryByTestId('waveform')).toBeNull()
  })

  it('speaking=false 且 mode 被外部抢占为其他值（如 data）时不动', async () => {
    mockUseSpeech.mockReturnValue(makeSpeechApi({ speaking: true }))
    const { rerender } = render(<VoiceButton onResult={() => {}} />)
    useHologramStore.setState({ mode: 'data' }) // 外部事件抢占（task/data 流）
    mockUseSpeech.mockReturnValue(makeSpeechApi({ speaking: false }))
    await act(async () => { rerender(<VoiceButton onResult={() => {}} />) })
    expect(useHologramStore.getState().mode).toBe('data')
  })
})
