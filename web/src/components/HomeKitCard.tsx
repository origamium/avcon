import { useEffect, useState } from 'react'
import type { HomeKitInfo } from '../types/avr'
import { getHomeKit } from '../api/client'

const POLL_INTERVAL = 5000

export function HomeKitCard() {
  const [info, setInfo] = useState<HomeKitInfo | null>(null)

  useEffect(() => {
    let active = true
    let timer: ReturnType<typeof setTimeout>

    const poll = async () => {
      try {
        const data = await getHomeKit()
        if (active) setInfo(data)
        // ペア済みになったらポーリング終了(以降は状態が変わらないため)
        if (active && !data.paired) {
          timer = setTimeout(poll, POLL_INTERVAL)
        }
      } catch {
        // ステータスポーリングに影響させない
      }
    }

    poll()
    return () => {
      active = false
      clearTimeout(timer)
    }
  }, [])

  if (!info || !info.enabled || !info.running) return null

  return (
    <section className="rounded-xl border border-zinc-800 bg-zinc-900 p-4 space-y-3">
      <h3 className="text-sm font-semibold text-zinc-400">HomeKit 連携</h3>
      {info.paired ? (
        <p className="text-sm text-emerald-400">ペアリング済みです</p>
      ) : (
        <div className="flex items-center gap-4">
          <img
            src="/api/homekit/qr.svg"
            alt="HomeKit ペアリング用 QR コード"
            className="h-32 w-32 rounded-lg bg-white p-2"
          />
          <div className="text-sm text-zinc-300">
            <p>ホーム App →「アクセサリを追加」で QR をスキャンしてください</p>
            {info.pincode && (
              <p className="mt-1 font-mono text-xs text-zinc-500">コード: {info.pincode}</p>
            )}
          </div>
        </div>
      )}
    </section>
  )
}
