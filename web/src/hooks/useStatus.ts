import { useCallback, useEffect, useRef, useState } from 'react'
import type { AVRStatus } from '../types/avr'
import { getStatus } from '../api/client'

const POLL_INTERVAL = 3000
// 楽観的更新の直後は、機器の反映ラグで古い値が返るためポーリングを抑止する
const SUPPRESS_MS = 2000

export type StatusPatch = (s: AVRStatus) => AVRStatus

export function useStatus() {
  const [status, setStatus] = useState<AVRStatus | null>(null)
  const [error, setError] = useState<string | null>(null)
  const timerRef = useRef<ReturnType<typeof setTimeout>>(undefined)
  // 楽観的更新の世代。取得開始時より進んでいたら古い応答として破棄する
  const epochRef = useRef(0)
  const suppressUntilRef = useRef(0)

  const refresh = useCallback(async () => {
    const epoch = epochRef.current
    try {
      const data = await getStatus()
      if (epoch !== epochRef.current) return
      setStatus(data)
      setError(null)
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e))
    }
  }, [])

  // 楽観的更新: サーバー応答を待たず即時反映する
  const patch = useCallback((p: StatusPatch) => {
    epochRef.current += 1
    suppressUntilRef.current = Date.now() + SUPPRESS_MS
    setStatus((s) => (s ? p(s) : s))
  }, [])

  // 指定時間ポーリングを抑止する (明示的な refresh 呼び出しは対象外)
  const holdPolling = useCallback((ms: number) => {
    suppressUntilRef.current = Math.max(suppressUntilRef.current, Date.now() + ms)
  }, [])

  useEffect(() => {
    let active = true

    const poll = async () => {
      if (!active) return
      if (Date.now() >= suppressUntilRef.current) {
        await refresh()
      }
      if (active) {
        timerRef.current = setTimeout(poll, POLL_INTERVAL)
      }
    }

    // 復帰直後は最大3秒古い状態を掴んでいる。古い power のまま電源を押すと逆コマンドが飛ぶので即取り直す
    // (抑止窓中は楽観的更新を巻き戻してしまうため poll と同じガードを通す)
    const onVisible = () => {
      if (document.visibilityState === 'visible' && Date.now() >= suppressUntilRef.current) {
        refresh()
      }
    }
    document.addEventListener('visibilitychange', onVisible)

    poll()
    return () => {
      active = false
      clearTimeout(timerRef.current)
      document.removeEventListener('visibilitychange', onVisible)
    }
  }, [refresh])

  return { status, error, refresh, patch, holdPolling }
}
