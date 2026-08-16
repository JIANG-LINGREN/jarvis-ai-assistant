import { useCallback, useEffect, useRef, useState } from 'react'

export interface SpeechApi {
  supported: boolean
  listening: boolean
  speaking: boolean
  transcript: string
  start: () => void
  stop: () => void
  cancel: () => void
  speak: (text: string, lang?: string) => void
}

type RecognitionCtor = new () => {
  lang: string
  interimResults: boolean
  continuous: boolean
  onresult: ((e: { results: { length: number; [i: number]: { [j: number]: { transcript: string } } }; resultIndex: number }) => void) | null
  onend: (() => void) | null
  onerror: ((e: { error: string }) => void) | null
  start: () => void
  stop: () => void
  abort: () => void
}

function getRecognitionCtor(): RecognitionCtor | undefined {
  const w = window as unknown as { webkitSpeechRecognition?: RecognitionCtor; SpeechRecognition?: RecognitionCtor }
  return w.SpeechRecognition ?? w.webkitSpeechRecognition
}

export function useSpeech(locale: string): SpeechApi {
  const [listening, setListening] = useState(false)
  const [speaking, setSpeaking] = useState(false)
  const [transcript, setTranscript] = useState('')
  const recRef = useRef<InstanceType<RecognitionCtor> | null>(null)
  const supported = typeof window !== 'undefined' && !!getRecognitionCtor()

  const start = useCallback(() => {
    const Ctor = getRecognitionCtor()
    if (!Ctor) return
    const rec = new Ctor()
    rec.lang = locale
    rec.interimResults = false
    rec.continuous = false
    rec.onresult = (e) => {
      let text = ''
      for (let i = e.resultIndex; i < e.results.length; i++) {
        text += e.results[i]?.[0]?.transcript ?? ''
      }
      if (text) setTranscript((prev) => (prev + text).trim())
    }
    rec.onend = () => { setListening(false); recRef.current = null }
    rec.onerror = () => { setListening(false); recRef.current = null }
    recRef.current = rec
    setListening(true)
    rec.start()
  }, [locale])

  const stop = useCallback(() => {
    recRef.current?.stop()
    setListening(false)
  }, [])

  const cancel = useCallback(() => {
    recRef.current?.abort()
    setListening(false)
    setTranscript('')
  }, [])

  const speak = useCallback((text: string, lang?: string) => {
    if (!('speechSynthesis' in window)) return
    const utterance = new SpeechSynthesisUtterance(text)
    utterance.lang = lang ?? locale
    utterance.onstart = () => setSpeaking(true)
    utterance.onend = () => setSpeaking(false)
    window.speechSynthesis.speak(utterance)
  }, [locale])

  useEffect(() => () => { window.speechSynthesis?.cancel() }, [])

  return { supported, listening, speaking, transcript, start, stop, cancel, speak }
}
