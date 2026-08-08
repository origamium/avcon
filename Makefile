# avcon 開発コマンド一覧。`make` または `make help` で一覧表示。

.DEFAULT_GOAL := help
PORT ?= 8000

.PHONY: help install dev dev-api dev-api-mock dev-web serve serve-mock build lint status probe

help: ## コマンド一覧を表示
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-14s\033[0m %s\n", $$1, $$2}'

install: ## 依存関係をインストール (uv + npm)
	uv sync
	cd web && npm install

dev: ## 開発: API (--reload) + フロントエンド (vite) を同時起動
	@echo "APIサーバーとフロントエンドを起動..."
	$(MAKE) dev-api &
	$(MAKE) dev-web
	@wait

dev-api: ## API サーバーのみ起動 (--reload, 実機接続)
	uv run uvicorn avcon.server:app --reload --port $(PORT)

dev-api-mock: ## API サーバーのみモックで起動 (--reload, 実機不要)
	D_AVAMP_MOCK=1 uv run uvicorn avcon.server:app --reload --port $(PORT)

dev-web: ## フロントエンド開発サーバーのみ起動 (vite, ホットリロード)
	cd web && npm run dev

serve: build ## 本番配信: Web UI をビルドして起動 (実機接続, 0.0.0.0:8000)
	uv run uvicorn avcon.server:app --host 0.0.0.0 --port $(PORT)

serve-mock: build ## 本番配信をモックで起動 (実機不要)
	D_AVAMP_MOCK=1 uv run uvicorn avcon.server:app --host 0.0.0.0 --port $(PORT)

build: ## フロントエンドをビルド (tsc + vite)
	cd web && npm run build

lint: ## フロントエンドの lint
	cd web && npm run lint

status: ## 実機のステータスを CLI で表示
	uv run python main.py

probe: ## 実機の全データソースを採取して samples/ に保存 (数十秒かかる)
	uv run python tools/probe_all.py
