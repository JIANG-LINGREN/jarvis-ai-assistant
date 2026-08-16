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
    // I1: every start opens a fresh, discrete utterance segment (continuous=false);
    // reset the accumulated transcript so results never splice across sessions.
    setTranscript('')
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
    try {
      rec.start()
    } catch {
      // I3: some engines throw (e.g. InvalidStateError) if a session is already active;
      // never let that bubble into consumer handlers.
      setListening(false)
      recRef.current = null
    }
  }, [locale])

  const stop = useCallback(() => {
    recRef.current?.stop()
    // I3: drop the stale instance immediately; a late onend/onerror from it must not
    // flip a newer session's listening state.
    recRef.current = null
    setListening(false)
  }, [])

  const cancel = useCallback(() => {
    recRef.current?.abort()
    recRef.current = null
    setListening(false)
    setTranscript('')
  }, [])

  const speak = useCallback((text: string, lang?: string) => {
    if (!('speechSynthesis' in window)) return
    const utterance = new SpeechSynthesisUtterance(text)
    utterance.lang = lang ?? locale
    utterance.onstart = () => setSpeaking(true)
    utterance.onend = () => setSpeaking(false)
    // I4: engines that fail may emit only onerror (synthesis-failed / not-allowed /
    // interrupted); leaving speaking=true would pin the UI to "talking".
    utterance.onerror = () => setSpeaking(false)
    try {
      window.speechSynthesis.speak(utterance)
    } catch {
      // I4: swallow engine failures instead of throwing into consumers; also clear
      // speaking so the state stays consistent.
      setSpeaking(false)
    }
  }, [locale])

  useEffect(() => () => {
    // I2: abort an in-flight session on unmount so the mic indicator does not stay
    // lit by an orphaned native recognition.
    recRef.current?.abort()
    if ('speechSynthesis' in window) window.speechSynthesis.cancel()
  }, [])

  return { supported, listening, speaking, transcript, start, stop, cancel, speak }
}
