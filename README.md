# avcon

DENON AVC-A110 AVアンプ ネットワーク制御ツール。

## セットアップ

```bash
uv sync
cp .env.example .env  # D_AVAMP_IP を設定
```

## 使い方

```bash
uv run python main.py                # 導通チェック
uv run python tools/probe_all.py     # 全データソース読み取りスナップショット収集
```

サーバー起動後は `/api/snapshot`(全量・数十秒)と `/api/capabilities`
(Deviceinfo 機能カタログ)でも取得できます。

## curl で導通チェック

シェルだけで電源状態を確認できます。`192.168.1.23` は実際のアンプの IP に置き換えてください。

```bash
curl -s http://192.168.1.23:8080/goform/formMainZone_MainZoneXmlStatusLite.xml \
  | grep -oP '<Power><value>\K[^<]+'
```

> **注意**: 通常版 `MainZoneXmlStatus.xml` は AVC-A110 では 403 になります。必ず **Lite** 版を使ってください。

レスポンス例:

| 出力 | 意味 |
|------|------|
| `ON` | 電源オン |
| `OFF` | スタンバイ状態 |

## HomeKit 連携

Apple Home / Siri からメインゾーンを操作できます(電源・入力切替・音量・ミュート・任意でサラウンドモード)。

```bash
# .env に追記
HOMEKIT_ENABLED=1
HOMEKIT_SOUND_MODES=Stereo,Dolby Digital   # 省略可。Web UI のサラウンドモードボタンと同じ表示名で指定
```

サーバー起動後、ターミナルに表示される QR コード(または Web UI のカード)をホーム App の「アクセサリを追加」でスキャンしてください。「認定されていないアクセサリ」の警告が出ますが想定どおりです。

- **音量**: TV タイルではなくコントロールセンターのリモコン UI、または同居する「音量」ライトのスライダー(0-98 の絶対音量)で調整します。Siri で「アンプの音量を40にして」も使えます
- **サラウンドモード**: `HOMEKIT_SOUND_MODES` で指定した名前がスイッチとして並びます。信号によって選べないモードは自動で元に戻ります
- **再ペア**: ホーム App からアクセサリを削除し、**かつ** `HOMEKIT_STATE`(既定 `homekit.state`)を削除してからサーバーを再起動してください
- 開発時の `--reload` はリロードのたびに mDNS が再登録され iOS 側が一時的に「応答なし」になるため、コード変更中は `HOMEKIT_ENABLED=0` を推奨します

## ドキュメント

| ファイル | 内容 |
|----------|------|
| [API 呼び出しガイド](docs/api-notes.md) | 接続情報、リクエスト形式、エラーコード、注意事項、403 エンドポイント一覧 |
| [コマンドリファレンス](docs/api-reference.md) | 全コマンドのレスポンス例、パラメータ一覧、コマンドサマリー表 |

検証状況(AVC-A110, CommApiVers 0301):

- **AppCommand.xml**: 21 コマンド動作確認済み(ゾーン制御、オーディオ、ソース管理、システム設定)
- **AppCommand0300.xml**: 19 コマンドがデータ返却確認済み(信号情報、Audyssey、EQ、サラウンド等)
- **未解決**: 11 コマンドのパラメータ名が不明、3 コマンドが CMD ERR を返す
