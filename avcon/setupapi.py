"""Read-only client for the port-10443 web setup UI ajax API.

`GET /ajax/<section>/get_config?type=N` のみ使用(set_config は使わない)。
自己署名証明書のため verify=False。
"""

from __future__ import annotations

import time
import xml.etree.ElementTree as ET
from typing import Any

import requests
import urllib3

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

# Web UI の JS から抽出し、実機 AVC-A110 で 200 応答を確認済みの type のみ (2026-07)。
# speakers 15-19 / network 8 / general 12,18-21 / account 系などは
# 500 応答またはサーバーをハングさせるため除外している。
WORKING_TYPES: dict[str, dict[int, str]] = {
    "globals": {1: "Brand", 2: "Language", 3: "FriendlyName", 4: "ZonePower",
                5: "ModelType", 6: "ZoneRename", 7: "SourceList", 8: "SetupLock",
                9: "BtSingleUsed", 10: "SpeakerPreset", 11: "System"},
    "home": {1: "HomeMenu"},
    "audio": {3: "SubwooferLevelAdjust", 4: "SurroundParameter", 5: "Restorer",
              6: "AudioDelay", 7: "Volume", 8: "BilingualMode", 9: "Audyssey",
              10: "GraphicEQ", 11: "BassSync", 12: "DialogLevelAdjust"},
    "video": {2: "PictureAdjust", 3: "HdmiSetup", 4: "OutputSettings",
              6: "AnalogVideoOut", 7: "OnScreenDisplay", 8: "FourKSignalFormat",
              9: "TVFormat", 13: "HDMIScaler"},
    "inputs": {2: "InputAssign", 3: "SourceRename", 4: "HideSource",
               5: "SourceLevel", 6: "InputSelect"},
    "speakers": {2: "AmpAssign", 3: "SpeakerConfig", 4: "Distances", 5: "Levels",
                 6: "Crossovers", 7: "Bass", 8: "FrontSpeaker", 9: "Playback2Ch",
                 10: "Subwoofer2Ch"},
    "network": {2: "Information", 4: "Settings", 5: "NetworkControl",
                6: "FriendlyName", 7: "Diagnostics", 9: "AirPlay",
                10: "SpotifyConnect", 11: "RoonReady", 12: "TidalConnect",
                13: "QobuzConnect"},
    "general": {2: "Language", 3: "ECO", 4: "Zone2Setup", 5: "Zone3Setup",
                6: "ZoneRename", 7: "QuickSelectNames", 8: "TriggerOut1",
                9: "TriggerOut2", 10: "FrontDisplay", 11: "Firmware",
                14: "UsageData", 17: "AutoStandby"},
}


def _xml_to_dict(el: ET.Element) -> Any:
    """Convert an XML element to a plain dict/str structure."""
    d: dict[str, Any] = {f"@{k}": v for k, v in el.attrib.items()}
    children = list(el)
    if not children:
        text = (el.text or "").strip()
        if d:
            if text:
                d["#text"] = text
            return d
        return text
    for c in children:
        val = _xml_to_dict(c)
        if c.tag in d:
            if not isinstance(d[c.tag], list):
                d[c.tag] = [d[c.tag]]
            d[c.tag].append(val)
        else:
            d[c.tag] = val
    return d


class DenonSetupAPI:
    """Read-only ajax get_config client (port 10443, HTTPS self-signed)."""

    def __init__(self, host: str, port: int = 10443, timeout: float = 10.0,
                 inter_delay: float = 0.4) -> None:
        self._base = f"https://{host}:{port}"
        self._timeout = timeout
        self._inter_delay = inter_delay
        self._session = requests.Session()
        self._session.verify = False

    def get_config(self, section: str, type_id: int) -> str:
        """Fetch one get_config XML (raw text)."""
        r = self._session.get(
            f"{self._base}/ajax/{section}/get_config",
            params={"type": type_id}, timeout=self._timeout,
        )
        r.raise_for_status()
        return r.text.strip()

    def get_all(self) -> dict[str, dict[str, Any]]:
        """Fetch every verified working type.

        Returns {"section/Name": {"raw": str, "data": parsed}}. 失敗した項目は
        {"error": str}。ハング既知 type は WORKING_TYPES に含めていない。
        """
        out: dict[str, dict[str, Any]] = {}
        for section, types in WORKING_TYPES.items():
            for type_id, name in types.items():
                key = f"{section}/{name}"
                try:
                    raw = self.get_config(section, type_id)
                    data = _xml_to_dict(ET.fromstring(raw)) if raw.startswith("<?xml") else raw
                    out[key] = {"type": type_id, "raw": raw, "data": data}
                except Exception as e:  # noqa: BLE001
                    out[key] = {"type": type_id, "error": str(e)[:200]}
                time.sleep(self._inter_delay)
        return out
