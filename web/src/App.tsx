import { useCallback, useEffect, useState } from 'react'
import type { SourceEntry } from './types/avr'
import { getSources } from './api/client'
import { useStatus } from './hooks/useStatus'
import { useControl } from './hooks/useControl'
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
}: {
  label: string
  zone: number
  power: string
  volume: { volume: number; limit: number; display_type: string; display_value: string }
  muted: boolean
  source: string
  sources: SourceEntry[]
  send: SendFn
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
          <VolumeControl zone={zone} volume={volume} muted={muted} send={send} />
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

  const zones = [
    { key: 'zone1' as const, label: 'メインゾーン', zone: 1 },
    { key: 'zone2' as const, label: 'Zone 2', zone: 2 },
    { key: 'zone3' as const, label: 'Zone 3', zone: 3 },
  ]

  return (
    <Layout name={status.friendly_name} connected={!error} busy={busy}>
      {/* ゾーンカード */}
      {zones.map((z) => (
        <ZoneCard
          key={z.key}
          label={z.label}
          zone={z.zone}
          power={status.power[z.key]}
          volume={status.volume[z.key]}
          muted={status.mute[z.key]}
          source={status.source[z.key]}
          sources={sources}
          send={send}
        />
      ))}

      {/* オーディオ / ビデオ情報 */}
      <div className="grid gap-6 md:grid-cols-2">
        <section className="rounded-xl border border-zinc-800 bg-zinc-900 p-4">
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
        </section>
        <section className="rounded-xl border border-zinc-800 bg-zinc-900 p-4">
          <InfoPanel
            title="ビデオ情報"
            rows={[
              ['HDMI入力', status.video.hdmi_in],
              ['HDMI出力', status.video.hdmi_out],
              ['出力モード', status.video.output],
            ]}
          />
        </section>
      </div>

      {/* サラウンドモード */}
      <section className="rounded-xl border border-zinc-800 bg-zinc-900 p-4">
        <SurroundModeSelector currentMode={status.surround_mode} send={send} />
      </section>

      {/* チャンネルレベル */}
      <section className="rounded-xl border border-zinc-800 bg-zinc-900 p-4">
        <ChannelLevels send={send} />
      </section>

      {/* スピーカー / シグナル グリッド */}
      <div className="grid gap-6 md:grid-cols-2">
        <section className="rounded-xl border border-zinc-800 bg-zinc-900 p-4">
          <ChannelGrid title="アクティブスピーカー" channels={status.active_speaker} activeColor="emerald" />
        </section>
        <section className="rounded-xl border border-zinc-800 bg-zinc-900 p-4">
          <ChannelGrid title="入力信号" channels={status.input_signal} activeColor="blue" />
        </section>
      </div>

      <HomeKitCard />
    </Layout>
  )
}
