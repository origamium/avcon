"""Read-only full snapshot aggregation across all AVC-A110 data sources.

全ソース(AppCommand/0300, Lite XML, Deviceinfo, 10443 ajax, telnet, UPnP,
HEOS)を読み取り専用で集約する。個別の失敗は {"error": ...} として記録し、
全体は止めない。
"""

from __future__ import annotations

import dataclasses
import json
import socket
import xml.etree.ElementTree as ET
from datetime import datetime
from typing import Any, Callable

import requests

from avcon.client import DenonAVR
from avcon.setupapi import DenonSetupAPI
from avcon.telnet import DenonTelnet

SECTIONS = ("device", "status", "appcommand", "capabilities", "ajax", "telnet",
            "upnp", "heos")


def _safe(fn: Callable[[], Any]) -> Any:
    """Run getter; failures become {"error": str}."""
    try:
        result = fn()
        if dataclasses.is_dataclass(result) and not isinstance(result, type):
            return dataclasses.asdict(result)
        if isinstance(result, list):
            return [dataclasses.asdict(x) if dataclasses.is_dataclass(x) else x
                    for x in result]
        if isinstance(result, tuple):
            return [dataclasses.asdict(x) if dataclasses.is_dataclass(x) else _safe(lambda: x)
                    for x in result]
        return result
    except Exception as e:  # noqa: BLE001
        return {"error": str(e)[:200]}


def _collect_appcommand(avr: DenonAVR) -> dict[str, Any]:
    """全 Get 系 AppCommand/0300 ゲッターを実行。"""
    getters: list[tuple[str, Callable[[], Any]]] = [
        ("all_zone_power", avr.get_all_zone_power),
        ("all_zone_source", avr.get_all_zone_source),
        ("all_zone_volume", avr.get_all_zone_volume),
        ("all_zone_mute", avr.get_all_zone_mute),
        ("all_zone_stereo", avr.get_all_zone_stereo),
        ("zone_name", avr.get_zone_name),
        ("surround_mode", avr.get_surround_mode),
        ("tone_control", avr.get_tone_control),
        ("subwoofer_level", avr.get_subwoofer_level),
        ("channel_levels", avr.get_channel_levels),
        ("channel_indicators", avr.get_channel_indicators),
        ("rename_source", avr.get_rename_source),
        ("deleted_sources", avr.get_deleted_sources),
        ("friendly_name", avr.get_friendly_name),
        ("quick_select", avr.get_quick_select),
        ("auto_standby", avr.get_auto_standby),
        ("dimmer", avr.get_dimmer),
        ("eco", avr.get_eco),
        ("eco_meter", avr.get_eco_meter),
        ("picture_mode", avr.get_picture_mode),
        ("video_select", avr.get_video_select),
        ("audio_info", avr.get_audio_info),
        ("video_info", avr.get_video_info),
        ("input_signal", avr.get_input_signal),
        ("active_speaker", avr.get_active_speaker),
        ("sound_mode", avr.get_sound_mode),
        ("sound_mode_list", avr.get_sound_mode_list),
        ("surround_parameter", avr.get_surround_parameter),
        ("audyssey", avr.get_audyssey),
        ("audyssey_info", avr.get_audyssey_info),
        ("restorer_mode", avr.get_restorer_mode),
        ("audio_delay", avr.get_audio_delay),
        ("bass_sync", avr.get_bass_sync),
        ("bass_treble", avr.get_bass_treble),
        ("output_settings", avr.get_output_settings),
        ("lr_channel_level", avr.get_lr_channel_level),
        ("hide_sources", avr.get_hide_sources),
        ("source_rename_0300", avr.get_source_rename_0300),
        ("network_info", avr.get_network_info),
        ("hdmi_setup", avr.get_hdmi_setup),
        ("update_info", avr.get_update_info),
        ("dialog_enhancer", avr.get_dialog_enhancer),
        ("eq_speaker_selection", avr.get_eq_speaker_selection),
        ("eq_curve_copy", avr.get_eq_curve_copy),
        ("setup_lock", avr.get_setup_lock),
        ("input_select_mode", avr.get_input_select_mode),
        ("eq_parameter", avr.get_eq_parameter),
        ("eq_adjust_channels", avr.get_eq_adjust_channels),
        ("resolution_hdmi_list", avr.get_resolution_hdmi_list),
        ("resolution_analog_list", avr.get_resolution_analog_list),
    ]
    return {name: _safe(fn) for name, fn in getters}


def _collect_upnp(host: str, timeout: float = 8.0) -> dict[str, Any]:
    """UPnP ルートディスクリプタ(60006)のデバイス概要とサービス一覧。"""
    url = f"http://{host}:60006/upnp/desc/aios_device/aios_device.xml"
    r = requests.get(url, timeout=timeout)
    r.raise_for_status()
    ns = {"u": "urn:schemas-upnp-org:device-1-0"}
    root = ET.fromstring(r.text)
    info: dict[str, Any] = {}
    main_dev = root.find("u:device", ns)
    if main_dev is not None:
        for tag in ("friendlyName", "modelName", "modelNumber", "serialNumber",
                    "UDN", "manufacturer"):
            info[tag] = main_dev.findtext(f"u:{tag}", "", ns)
        for child in main_dev:
            if "dmglobal" in child.tag:
                info[child.tag.split("}")[-1]] = (child.text or "").strip()
    services: list[dict[str, str]] = []
    for svc in root.iter("{urn:schemas-upnp-org:device-1-0}service"):
        entry = {"type": svc.findtext("u:serviceType", "", ns),
                 "scpd": svc.findtext("u:SCPDURL", "", ns)}
        if entry not in services:
            services.append(entry)
    info["services"] = services
    return info


# HEOS CLI の読み取り専用コマンド(get 系 / heart_beat のみ)
_HEOS_PLAYER_QUERIES = ("get_play_state", "get_now_playing_media", "get_volume",
                        "get_mute", "get_play_mode")


def _collect_heos(host: str, timeout: float = 5.0) -> dict[str, Any]:
    """HEOS CLI (1255) の読み取り専用情報。"""
    out: dict[str, Any] = {}
    sock = socket.create_connection((host, 1255), timeout=timeout)
    try:
        sock.settimeout(timeout)
        f = sock.makefile("rb")

        def cmd(command: str) -> dict:
            if not ("get_" in command or command.endswith("heart_beat")):
                raise ValueError(f"読み取り以外の HEOS コマンドは禁止: {command}")
            sock.sendall((f"heos://{command}" + "\r\n").encode())
            line = f.readline().decode("utf-8", "replace").strip()
            return json.loads(line) if line else {}

        out["heart_beat"] = cmd("system/heart_beat")
        players = cmd("player/get_players")
        out["players"] = players.get("payload", [])
        out["player_status"] = {}
        for p in out["players"]:
            pid = p.get("pid")
            status = {}
            for sub in _HEOS_PLAYER_QUERIES:
                try:
                    resp = cmd(f"player/{sub}?pid={pid}")
                    status[sub] = resp.get("payload") or resp.get("heos", {}).get("message", "")
                except Exception as e:  # noqa: BLE001
                    status[sub] = {"error": str(e)[:120]}
            out["player_status"][str(pid)] = status
    finally:
        sock.close()
    return out


def collect_snapshot(host: str, sections: tuple[str, ...] = SECTIONS) -> dict[str, Any]:
    """Collect a read-only snapshot from every requested data source.

    telnet/ajax を含む全セクションで数十秒かかる。制御コマンドは一切
    送信しない。
    """
    avr = DenonAVR(host)
    snap: dict[str, Any] = {
        "meta": {
            "host": host,
            "collected_at": datetime.now().astimezone().isoformat(),
            "sections": list(sections),
        },
    }
    if "device" in sections:
        snap["device"] = _safe(avr.get_device_info)
    if "status" in sections:
        snap["status"] = {f"zone{z}": _safe(lambda z=z: avr.get_status(z)) for z in (1, 2, 3)}
    if "appcommand" in sections:
        snap["appcommand"] = _collect_appcommand(avr)
    if "capabilities" in sections:
        snap["capabilities"] = _safe(avr.get_device_capabilities)
    if "ajax" in sections:
        snap["ajax"] = _safe(lambda: DenonSetupAPI(host).get_all())
    if "telnet" in sections:
        def _telnet() -> dict[str, list[str]]:
            with DenonTelnet(host) as t:
                return t.query_all()
        snap["telnet"] = _safe(_telnet)
    if "upnp" in sections:
        snap["upnp"] = _safe(lambda: _collect_upnp(host))
    if "heos" in sections:
        snap["heos"] = _safe(lambda: _collect_heos(host))
    return snap
