import { useState } from 'react'
import type { ZoneVolumeInfo } from '../types/avr'
import type { StatusPatch } from '../hooks/useStatus'
import { setMute, setVolume, volumeDown, volumeUp } from '../api/client'
import { zoneKey } from '../hooks/useControl'
import type { SendFn } from '../hooks/useControl'

export function VolumeControl({
  zone,
  volume,
  muted,
  send,
}: {
  zone: number
  volume: ZoneVolumeInfo
  muted: boolean
  send: SendFn
}) {
  // volume.volume は dB (例: -34.5)。絶対値スケール(0-98)は +80
  const [absolute, setAbsolute] = useState(volume.volume + 80)
  // props 変化時に render 中で同期する (effect 内 setState を避ける)
  const [lastVolume, setLastVolume] = useState(volume.volume)
  if (volume.volume !== lastVolume) {
    setLastVolume(volume.volume)
    setAbsolute(volume.volume + 80)
  }

  const db = volume.volume
  const dbStr = absolute <= 0 ? '---' : `${db > 0 ? '+' : ''}${db.toFixed(1)} dB`

  // 楽観的更新パッチ: 該当ゾーンの dB 値を書き換える
  const patchDb =
    (f: (v: number) => number): StatusPatch =>
    (s) => {
      const zk = zoneKey(zone)
      return {
        ...s,
        volume: { ...s.volume, [zk]: { ...s.volume[zk], volume: f(s.volume[zk].volume) } },
      }
    }

  // コミットは onPointerUp/onKeyUp のみ (onChange 毎の送信はマスターボリュームで危険)
  const commit = () =>
    send(
      () => setVolume(zone, absolute),
      patchDb(() => absolute - 80),
    )

  return (
    <div className="space-y-2">
      {/* touch-none: 斜めドラッグをブラウザのスクロールに奪われて pointercancel になるのを防ぐ */}
      <input
        type="range"
        min={0}
        max={98}
        step={0.5}
        value={absolute}
        onChange={(e) => setAbsolute(Number(e.target.value))}
        onPointerUp={commit}
        // ジェスチャを奪われたら送信せず実機値へ戻す (中途半端な音量が飛ぶより安全)
        onPointerCancel={() => setAbsolute(volume.volume + 80)}
        onKeyUp={commit}
        aria-label="音量"
        className="h-8 w-full touch-none cursor-pointer accent-blue-500"
      />
      <div className="flex items-center gap-2">
        <button
          onClick={() => send(() => volumeDown(zone), patchDb((v) => v - 0.5))}
          aria-label="音量を下げる"
          className="h-12 w-14 shrink-0 touch-manipulation select-none rounded-lg bg-zinc-800 text-xl hover:bg-zinc-700 active:bg-zinc-700"
        >
          −
        </button>
        <span className="min-w-0 flex-1 text-center font-mono text-base text-zinc-100">
          {dbStr}
        </span>
        <button
          onClick={() => send(() => volumeUp(zone), patchDb((v) => v + 0.5))}
          aria-label="音量を上げる"
          className="h-12 w-14 shrink-0 touch-manipulation select-none rounded-lg bg-zinc-800 text-xl hover:bg-zinc-700 active:bg-zinc-700"
        >
          +
        </button>
        <button
          onClick={() =>
            send(
              () => setMute(zone, 'toggle'),
              (s) => ({ ...s, mute: { ...s.mute, [zoneKey(zone)]: !muted } }),
            )
          }
          className={`h-12 shrink-0 touch-manipulation select-none rounded-lg px-4 text-sm font-medium ${
            muted
              ? 'bg-red-600 text-white'
              : 'bg-zinc-800 text-zinc-400 hover:bg-zinc-700 active:bg-zinc-700'
          }`}
        >
          {muted ? 'MUTED' : 'MUTE'}
        </button>
      </div>
    </div>
  )
}
