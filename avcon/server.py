"""FastAPI server for DENON AVR web control."""

from __future__ import annotations

import dataclasses
import os
import threading
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Any

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from avcon.client import DenonAPIError, DenonAVR
from avcon.snapshot import SECTIONS, collect_snapshot

load_dotenv()

_HOST = os.getenv("D_AVAMP_IP", "192.168.1.23")
_MOCK = os.getenv("D_AVAMP_MOCK", "0") == "1"
if _MOCK:
    from avcon.mock import MockDenonAVR

    print("[WARN] モックモードで起動します (D_AVAMP_MOCK=1): 実機には接続しません")
    _avr: Any = MockDenonAVR()
else:
    _avr = DenonAVR(_HOST)
_lock = threading.Lock()
_HOMEKIT_ENABLED = os.getenv("HOMEKIT_ENABLED", "0") == "1"


@asynccontextmanager
async def _lifespan(app: FastAPI):
    """HOMEKIT_ENABLED=1 のとき HomeKit 連携を起動/停止する。"""
    if _HOMEKIT_ENABLED:
        from avcon.homekit import start_homekit

        start_homekit(_avr, _lock)
    yield
    if _HOMEKIT_ENABLED:
        from avcon.homekit import stop_homekit

        stop_homekit()


app = FastAPI(title="avcon", version="0.1.0", lifespan=_lifespan)

# 開発時 CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173"],
    allow_methods=["*"],
    allow_headers=["*"],
)


# --- ヘルパー ---


def _dc_to_dict(obj: Any) -> Any:
    """Convert dataclass (or list of dataclasses) to dict."""
    if dataclasses.is_dataclass(obj) and not isinstance(obj, type):
        return dataclasses.asdict(obj)
    if isinstance(obj, list):
        return [_dc_to_dict(item) for item in obj]
    return obj


def _call(fn: Any, *args: Any, **kwargs: Any) -> Any:
    """Execute AVR function with lock, convert DenonAPIError to 502."""
    with _lock:
        try:
            return fn(*args, **kwargs)
        except DenonAPIError as e:
            raise HTTPException(status_code=502, detail=str(e))
        except Exception as e:
            raise HTTPException(status_code=502, detail=f"AVR通信エラー: {e}")


# --- 読み取り API ---


@app.get("/api/status")
def get_status() -> dict:
    """全ゾーンステータス集約（メインポーリング用）。"""
    with _lock:
        try:
            power = _avr.get_all_zone_power()
            volume = _avr.get_all_zone_volume()
            mute = _avr.get_all_zone_mute()
            source = _avr.get_all_zone_source()
            surround = _avr.get_surround_mode()
            audio = _avr.get_audio_info()
            video = _avr.get_video_info()
            input_signal = _avr.get_input_signal()
            active_speaker = _avr.get_active_speaker()
            friendly_name = _avr.get_friendly_name()
        except DenonAPIError as e:
            raise HTTPException(status_code=502, detail=str(e))
        except Exception as e:
            raise HTTPException(status_code=502, detail=f"AVR通信エラー: {e}")

    return {
        "friendly_name": friendly_name,
        "power": _dc_to_dict(power),
        "volume": _dc_to_dict(volume),
        "mute": _dc_to_dict(mute),
        "source": _dc_to_dict(source),
        "surround_mode": surround,
        "audio": _dc_to_dict(audio),
        "video": _dc_to_dict(video),
        "input_signal": _dc_to_dict(input_signal),
        "active_speaker": _dc_to_dict(active_speaker),
    }


@app.get("/api/sound-modes")
def get_sound_modes() -> dict:
    """利用可能サラウンドモード一覧。"""
    genre, modes = _call(_avr.get_sound_mode_list)
    return {"genre": genre, "modes": _dc_to_dict(modes)}


@app.get("/api/sources")
def get_sources() -> dict:
    """ソース一覧（カスタム名付き）。"""
    deleted = _call(_avr.get_deleted_sources)
    rename = _call(_avr.get_rename_source)
    sources = []
    for entry in deleted:
        if entry.enabled:
            sources.append({
                "name": entry.name,
                "func_name": entry.func_name,
                "display_name": rename.get(entry.name, entry.name),
            })
    return {"sources": sources}


@app.get("/api/homekit")
def get_homekit() -> dict:
    """HomeKit ペアリング状態。無効時は enabled=false のみ返す。"""
    if not _HOMEKIT_ENABLED:
        return {"enabled": False}
    from avcon.homekit import pairing_info

    return {"enabled": True, **pairing_info()}


@app.get("/api/homekit/qr.svg")
def get_homekit_qr() -> Response:
    """ペアリング用 QR コード(SVG)。未ペア稼働中のみ 200。"""
    if not _HOMEKIT_ENABLED:
        raise HTTPException(status_code=404, detail="HomeKit 連携が無効です")
    import io

    import pyqrcode

    from avcon.homekit import pairing_info

    info = pairing_info()
    if not info["running"] or info["paired"] or not info["setup_uri"]:
        raise HTTPException(status_code=404, detail="ペアリング用 QR は現在利用できません")
    buf = io.BytesIO()
    pyqrcode.create(info["setup_uri"]).svg(buf, scale=5)
    return Response(content=buf.getvalue(), media_type="image/svg+xml")


# --- 制御 API ---


class PowerRequest(BaseModel):
    zone: int = 1
    state: str  # "on" | "standby"


class VolumeSetRequest(BaseModel):
    zone: int = 1
    level: Annotated[float, Field(ge=0, le=98)]


class ZoneRequest(BaseModel):
    zone: int = 1


class MuteRequest(BaseModel):
    zone: int = 1
    state: str  # "on" | "off" | "toggle"


class SourceRequest(BaseModel):
    zone: int = 1
    source: str


class SurroundRequest(BaseModel):
    mode: str


class ChannelLevelsRequest(BaseModel):
    levels: dict[str, Annotated[int, Field(ge=0, le=48)]] = {}
    reset: bool = False


@app.post("/api/power")
def set_power(req: PowerRequest) -> dict:
    """電源制御。"""
    if req.state == "on":
        _call(_avr.power_on, req.zone)
    else:
        _call(_avr.power_standby, req.zone)
    return {"ok": True}


@app.post("/api/volume")
def set_volume(req: VolumeSetRequest) -> dict:
    """絶対音量設定。"""
    _call(_avr.volume_set, req.level, req.zone)
    return {"ok": True}


@app.post("/api/volume/up")
def volume_up(req: ZoneRequest) -> dict:
    """音量+。"""
    _call(_avr.volume_up, req.zone)
    return {"ok": True}


@app.post("/api/volume/down")
def volume_down(req: ZoneRequest) -> dict:
    """音量-。"""
    _call(_avr.volume_down, req.zone)
    return {"ok": True}


@app.post("/api/mute")
def set_mute(req: MuteRequest) -> dict:
    """ミュート制御。"""
    if req.state == "on":
        _call(_avr.mute_on, req.zone)
    elif req.state == "off":
        _call(_avr.mute_off, req.zone)
    else:
        # トグル: 現在の状態を確認して反転
        mute = _call(_avr.get_all_zone_mute)
        current = {1: mute.zone1, 2: mute.zone2, 3: mute.zone3}.get(req.zone, False)
        if current:
            _call(_avr.mute_off, req.zone)
        else:
            _call(_avr.mute_on, req.zone)
    return {"ok": True}


@app.post("/api/source")
def set_source(req: SourceRequest) -> dict:
    """ソース切替。"""
    _call(_avr.select_source, req.source, req.zone)
    return {"ok": True}


@app.post("/api/surround")
def set_surround(req: SurroundRequest) -> dict:
    """サラウンドモード切替。"""
    _call(_avr.select_surround_mode, req.mode)
    return {"ok": True}


@app.get("/api/channel-levels")
def get_channel_levels() -> dict:
    """全チャンネルレベル (トリム) 取得。"""
    return {"channels": _dc_to_dict(_call(_avr.get_channel_levels))}


@app.post("/api/channel-levels")
def set_channel_levels(req: ChannelLevelsRequest) -> dict:
    """チャンネルレベル一括設定。reset=True で全チャンネル CVZRL リセット。"""
    if req.reset:
        _call(_avr.channel_level_reset)
        return {"ok": True}
    active_names = {c.name for c in _call(_avr.get_channel_levels) if c.active}
    unknown = set(req.levels) - active_names
    if unknown:
        raise HTTPException(status_code=400, detail=f"不明なチャンネル名: {sorted(unknown)}")
    for name, value in req.levels.items():
        _call(_avr.set_channel_level, name, value)
    return {"ok": True}


# --- 全量スナップショット API (読み取り専用) ---

_caps_cache: dict | None = None


@app.get("/api/capabilities")
def get_capabilities() -> dict:
    """Deviceinfo.xml 機能カタログ(デコード辞書・値域・ゾーン能力)。初回取得後キャッシュ。"""
    global _caps_cache
    if _caps_cache is None:
        caps = _call(_avr.get_device_capabilities)
        _caps_cache = _dc_to_dict(caps)
    return _caps_cache


@app.get("/api/snapshot")
def get_snapshot(sections: str = "") -> dict:
    """全データソース読み取りスナップショット。

    全セクションで数十秒かかる(telnet/ajax を含むため)。
    ?sections=appcommand,status のように絞り込み可能。
    """
    if _MOCK:
        raise HTTPException(status_code=503, detail="モックモードではスナップショットは利用できません")
    selected = tuple(s.strip() for s in sections.split(",") if s.strip()) or SECTIONS
    unknown = set(selected) - set(SECTIONS)
    if unknown:
        raise HTTPException(status_code=400, detail=f"不明なセクション: {sorted(unknown)}")
    with _lock:
        return collect_snapshot(_HOST, sections=selected)


# --- 静的ファイル配信 (本番用) ---

_DIST = Path(__file__).resolve().parent.parent / "web" / "dist"

if _DIST.is_dir():
    app.mount("/assets", StaticFiles(directory=_DIST / "assets"), name="assets")

    @app.get("/{full_path:path}")
    def spa_fallback(full_path: str) -> FileResponse:
        """SPA fallback: 未マッチパスは index.html を返す。"""
        file_path = _DIST / full_path
        if file_path.is_file():
            return FileResponse(file_path)
        # ホーム画面から standalone 起動するとリロード手段が無いため常に取り直す
        return FileResponse(_DIST / "index.html", headers={"Cache-Control": "no-store"})
