import { useEffect, useRef, useState } from 'react'

/** 打字机效果：文本变化时逐字显示（用于流式渲染兜底） */
export default function TypeWriter({ text, speed = 8 }: { text: string; speed?: number }) {
  const [shown, setShown] = useState('')
  const idx = useRef(0)

  useEffect(() => {
    setShown('')
    idx.current = 0
    const timer = setInterval(() => {
      idx.current += 1
      setShown(text.slice(0, idx.current))
      if (idx.current >= text.length) clearInterval(timer)
    }, speed)
    return () => clearInterval(timer)
  }, [text, speed])

  return <span>{shown}</span>
}
