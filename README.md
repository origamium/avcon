# avcon

DENON AVC-A110 AVアンプ ネットワーク制御ツール。

## セットアップ

```bash
uv sync
cp .env.example .env  # D_AVAMP_IP を設定
```

## 使い方

```bash
uv run python main.py
```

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

## ドキュメント

| ファイル | 内容 |
|----------|------|
| [API 呼び出しガイド](docs/api-notes.md) | 接続情報、リクエスト形式、エラーコード、注意事項、403 エンドポイント一覧 |
| [コマンドリファレンス](docs/api-reference.md) | 全コマンドのレスポンス例、パラメータ一覧、コマンドサマリー表 |

検証状況(AVC-A110, CommApiVers 0301):

- **AppCommand.xml**: 21 コマンド動作確認済み(ゾーン制御、オーディオ、ソース管理、システム設定)
- **AppCommand0300.xml**: 19 コマンドがデータ返却確認済み(信号情報、Audyssey、EQ、サラウンド等)
- **未解決**: 11 コマンドのパラメータ名が不明、3 コマンドが CMD ERR を返す
