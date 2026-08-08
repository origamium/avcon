import { useCallback, useEffect, useRef, useState } from 'react'
import type { StatusPatch } from './useStatus'

// 機器がコマンドを反映するまでのラグ (実測 ~1s) を待ってから照合する
const RECONCILE_DELAY = 1200

export type SendFn = (
  fn: () => Promise<unknown>,
  optimistic?: StatusPatch,
) => Promise<void>

export const zoneKey = (zone: number) => `zone${zone}` as 'zone1' | 'zone2' | 'zone3'

export function useControl(
  refresh: () => Promise<void>,
  patch: (p: StatusPatch) => void,
  holdPolling: (ms: number) => void,
) {
  const timerRef = useRef<ReturnType<typeof setTimeout>>(undefined)
  // 同期中表示: 最後の操作の照合が完了するまで true
  const [busy, setBusy] = useState(false)
  const opIdRef = useRef(0)

  useEffect(() => () => clearTimeout(timerRef.current), [])

  const send: SendFn = useCallback(
    async (fn, optimistic) => {
      const opId = ++opIdRef.current
      setBusy(true)
      // 楽観的更新: 送信前に即時反映し、リフレッシュ完了を待たない
      if (optimistic) patch(optimistic)
      try {
        await fn()
      } catch (e) {
        console.error('[FAIL] 制御コマンド送信失敗:', e)
        await refresh() // 楽観的更新を実状態へ巻き戻す
        if (opIdRef.current === opId) setBusy(false)
        return
      }
      // 反映ラグ後に1回だけ照合。連打時はデバウンス
      holdPolling(RECONCILE_DELAY + 800)
      clearTimeout(timerRef.current)
      timerRef.current = setTimeout(async () => {
        const opAtStart = opIdRef.current
        await refresh()
        // 照合中に新たな操作が入っていなければ完了扱い
        if (opIdRef.current === opAtStart) setBusy(false)
      }, RECONCILE_DELAY)
    },
    [refresh, patch, holdPolling],
  )

  return { send, busy }
}
