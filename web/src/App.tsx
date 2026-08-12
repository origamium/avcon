import { useCallback, useEffect, useState } from 'react'
import type { SourceEntry } from './types/avr'
import { getSources } from './api/client'
import { useStatus } from './hooks/useStatus'
import { useControl, zoneKey } from './hooks/useControl'
import type { SendFn } from './hooks/useControl'
import { Layout } from './components/Layout'
import { PowerControl } from './components/PowerControl'
import { VolumeControl } from './components/VolumeControl'
import { SourceSelector } from './components/SourceSelector'
import { SurroundModeSelector } from './components/SurroundModeSelector'
import { ChannelLevels } from './components/ChannelLevels'
import { InfoPanel } from './components/InfoPanel'
import { ChannelGrid } from './components/ChannelGrid'
import { HomeKitCard } from './components/HomeKitCard'

function ZoneCard({
  label,
  zone,
  power,
  volume,
  muted,
  source,
  sources,
  send,
  hideVolume = false,
}: {
  label: string
  zone: number
  power: string
  volume: { volume: number; limit: number; display_type: string; display_value: string }
  muted: boolean
  source: string
  sources: SourceEntry[]
  send: SendFn
  /** メインゾーンは音量を下部固定バーへ出すのでカード内には描画しない */
  hideVolume?: boolean
}) {
  const isOn = power === 'ON'

  return (
    <section className="rounded-xl border border-zinc-800 bg-zinc-900 p-4 space-y-4">
      <div className="flex items-center justify-between">
        <h2 className="font-semibold">{label}</h2>
        <PowerControl zone={zone} power={power} send={send} />
      </div>
      {isOn && (
        <>
          {!hideVolume && (
            <VolumeControl zone={zone} volume={volume} muted={muted} send={send} />
          )}
          <SourceSelector zone={zone} current={source} sources={sources} send={send} />
        </>
      )}
    </section>
  )
}

export default function App() {
  const { status, error, refresh, patch, holdPolling } = useStatus()
  const { send, busy } = useControl(refresh, patch, holdPolling)
  const [sources, setSources] = useState<SourceEntry[]>([])

  const fetchSources = useCallback(async () => {
    try {
      const { sources } = await getSources()
      setSources(sources)
    } catch {
      // ポーリングに影響させない
    }
  }, [])

  useEffect(() => {
    fetchSources()
  }, [fetchSources])

  if (error && !status) {
    return (
      <Layout name="avcon" connected={false}>
        <div className="rounded-xl border border-red-900 bg-red-950/50 p-6 text-center">
          <p className="text-red-400">AVRに接続できません</p>
          <p className="mt-1 text-xs text-red-500">{error}</p>
        </div>
      </Layout>
    )
  }

  if (!status) {
    return (
      <Layout name="avcon" connected={false}>
        <div className="flex justify-center py-12">
          <div className="h-8 w-8 animate-spin rounded-full border-2 border-zinc-700 border-t-blue-500" />
        </div>
      </Layout>
    )
  }

  const mainOn = status.power.zone1 === 'ON'
  const cardCls = 'rounded-xl border border-zinc-800 bg-zinc-900'
  const summaryCls =
    'cursor-pointer touch-manipulation select-none px-4 py-4 text-sm text-zinc-400'

  return (
    <Layout name={status.friendly_name} connected={!error} busy={busy}>
      {/* メインゾーン (音量は下部固定バー側) */}
      <ZoneCard
        label="メインゾーン"
        zone={1}
        power={status.power.zone1}
        volume={status.volume.zone1}
        muted={status.mute.zone1}
        source={status.source.zone1}
        sources={sources}
        send={send}
        hideVolume
      />

      {/* サブゾーン: 実機APIに「そのゾーンが未使用か」の情報が無いので隠さず畳む */}
      <details className={cardCls}>
        <summary className={summaryCls}>サブゾーン (Zone 2 / Zone 3)</summary>
        <div className="space-y-4 p-4 pt-0">
          {[2, 3].map((z) => {
            const zk = zoneKey(z)
            return (
              <ZoneCard
                key={zk}
                label={`Zone ${z}`}
                zone={z}
                power={status.power[zk]}
                volume={status.volume[zk]}
                muted={status.mute[zk]}
                source={status.source[zk]}
                sources={sources}
                send={send}
              />
            )
          })}
        </div>
      </details>

      {/* サラウンドモード */}
      <details className={cardCls}>
        <summary className={summaryCls}>サラウンド — {status.surround_mode}</summary>
        <div className="p-4 pt-0">
          <SurroundModeSelector currentMode={status.surround_mode} send={send} />
        </div>
      </details>

      {/* チャンネルレベル (ノーランモードへ1タップで届くよう畳まない) */}
      <section className={`${cardCls} p-4`}>
        <ChannelLevels send={send} />
      </section>

      {/* 詳細情報: 表示専用なのでまとめて畳む */}
      <details className={cardCls}>
        <summary className={summaryCls}>詳細情報 — {status.audio.signal || '---'}</summary>
        <div className="grid gap-6 p-4 pt-0 md:grid-cols-2">
          <InfoPanel
            title="オーディオ情報"
            rows={[
              ['入力', status.audio.input_mode],
              ['信号', status.audio.signal],
              ['出力', status.audio.output],
              ['サウンド', status.audio.sound],
              ['サンプルレート', status.audio.sample_rate],
            ]}
          />
          <InfoPanel
            title="ビデオ情報"
            rows={[
              ['HDMI入力', status.video.hdmi_in],
              ['HDMI出力', status.video.hdmi_out],
              ['出力モード', status.video.output],
            ]}
          />
          <ChannelGrid title="アクティブスピーカー" channels={status.active_speaker} activeColor="emerald" />
          <ChannelGrid title="入力信号" channels={status.input_signal} activeColor="blue" />
        </div>
      </details>

      <HomeKitCard />

      {/* 下部固定バー: 最頻操作の音量/MUTE を常に親指の下に置く */}
      {mainOn && (
        <div className="fixed inset-x-0 bottom-0 z-20 border-t border-zinc-800 bg-zinc-950/95 pt-2 pb-[calc(0.5rem+env(safe-area-inset-bottom))] pl-[max(1rem,env(safe-area-inset-left))] pr-[max(1rem,env(safe-area-inset-right))] backdrop-blur">
          <div className="mx-auto max-w-5xl">
            <VolumeControl
              zone={1}
              volume={status.volume.zone1}
              muted={status.mute.zone1}
              send={send}
            />
          </div>
        </div>
      )}
    </Layout>
  )
}
