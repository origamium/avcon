import { useCallback } from 'react'

const REFRESH_DELAY = 300

export function useControl(refresh: () => Promise<void>) {
  const send = useCallback(
    async (fn: () => Promise<unknown>) => {
      await fn()
      // コマンド反映待ち後にステータス再取得
      await new Promise((r) => setTimeout(r, REFRESH_DELAY))
      await refresh()
    },
    [refresh],
  )

  return { send }
}
