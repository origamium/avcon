"""In-memory mock of DenonAVR for development without the real amplifier.

Enabled via D_AVAMP_MOCK=1. Keeps zone/volume/mute/source/surround/channel
state in memory and returns the same dataclasses as the real client.
"""

from __future__ import annotations

from avcon.client import DenonAPIError
from avcon.models import (
    AudioInfo,
    ChannelLevel,
    DeviceCapabilities,
    SignalChannel,
    SoundModeEntry,
    SourceEntry,
    SpeakerChannel,
    Status,
    VideoInfo,
    ZoneMute,
    ZonePower,
    ZoneSource,
    ZoneVolume,
    ZoneVolumeInfo,
)

# 実機 (AVC-A110) のアクティブ14チャンネル構成
_CHANNELS = ("C", "SW", "FL", "FR", "SL", "SR", "SBL", "SBR",
             "FHL", "FHR", "TML", "TMR", "RHL", "RHR")
_LARGE_SPEAKERS = {"FL", "FR", "C"}  # sptype 2 = Large

# (表示名, funcname)
_SOURCES = (
    ("Blu-ray", "BD"),
    ("CBL/SAT", "SAT/CBL"),
    ("Media Player", "MPLAY"),
    ("TV Audio", "TV"),
    ("Game", "GAME"),
    ("HEOS Music", "NET"),
)

_SOUND_MODES = (
    "Stereo",
    "Dolby Atmos",
    "Dolby Digital",
    "DTS Surround",
    "Auro-3D",
    "Multi Ch Stereo",
    "Direct",
    "Pure Direct",
)


def _level_str(value: int) -> str:
    """Format channel trim value (0-48, 24=0dB) as display string."""
    db = (value - 24) / 2
    return "0.0dB" if db == 0 else f"{db:+.1f}dB"


class MockDenonAVR:
    """Drop-in stand-in for DenonAVR without network access."""

    def __init__(self) -> None:
        self._power = {1: "ON", 2: "STANDBY", 3: "STANDBY"}
        self._volume_db = {1: -36.5, 2: -40.0, 3: -40.0}
        self._mute = {1: False, 2: False, 3: False}
        self._source = {1: "Blu-ray", 2: "CBL/SAT", 3: "HEOS Music"}
        self._surround = "Dolby Atmos"
        self._levels = {name: 24 for name in _CHANNELS}

    # --- 読み取り ---

    def get_friendly_name(self) -> str:
        return "AVC-A110 (mock)"

    def get_all_zone_power(self) -> ZonePower:
        return ZonePower(self._power[1], self._power[2], self._power[3])

    def get_all_zone_volume(self) -> ZoneVolume:
        def info(zone: int) -> ZoneVolumeInfo:
            absolute = self._volume_db[zone] + 80
            return ZoneVolumeInfo(
                volume=self._volume_db[zone],
                limit=-10.0,
                display_type="ABSOLUTE",
                display_value=f"{absolute:g}",
            )

        return ZoneVolume(info(1), info(2), info(3))

    def get_all_zone_mute(self) -> ZoneMute:
        return ZoneMute(self._mute[1], self._mute[2], self._mute[3])

    def get_all_zone_source(self) -> ZoneSource:
        return ZoneSource(self._source[1], self._source[2], self._source[3])

    def get_surround_mode(self) -> str:
        return self._surround

    def get_audio_info(self) -> AudioInfo:
        return AudioInfo(
            input_mode="AUTO",
            output="Dolby Atmos",
            signal="Dolby TrueHD",
            sound="Dolby Atmos",
            sample_rate="48kHz",
        )

    def get_video_info(self) -> VideoInfo:
        return VideoInfo(output="AUTO", hdmi_in="4K60", hdmi_out="4K60")

    def get_input_signal(self) -> list[SignalChannel]:
        names = ("FL", "FR", "C", "LFE", "SL", "SR", "SBL", "SBR")
        return [SignalChannel(name=n, control=1) for n in names]

    def get_active_speaker(self) -> list[SpeakerChannel]:
        return [SpeakerChannel(name=n, control=1) for n in _CHANNELS]

    def get_sound_mode_list(self) -> tuple[int, list[SoundModeEntry]]:
        modes = [
            SoundModeEntry(
                number=i,
                name=name,
                selected=name.lower() == self._surround.lower(),
            )
            for i, name in enumerate(_SOUND_MODES, start=1)
        ]
        return 2, modes

    def get_deleted_sources(self) -> list[SourceEntry]:
        return [SourceEntry(name=n, func_name=f, enabled=True) for n, f in _SOURCES]

    def get_rename_source(self) -> dict[str, str]:
        return {n: n for n, _ in _SOURCES}

    def get_channel_levels(self) -> list[ChannelLevel]:
        return [
            ChannelLevel(
                name=name,
                active=True,
                speaker_type=2 if name in _LARGE_SPEAKERS else 1,
                level=_level_str(value),
                value=value,
            )
            for name, value in self._levels.items()
        ]

    def get_device_capabilities(self) -> DeviceCapabilities:
        return DeviceCapabilities(
            basics={"ModelName": "AVC-A110", "mock": "1"},
            setup={},
            operation={},
            zones=[],
        )

    def get_status(self, zone: int = 1) -> Status:
        # HomeKit 連携用 (MainZoneXmlStatusLite 相当)
        return Status(
            power=self._power[zone],
            source=self._source[zone],
            volume=self._volume_db[zone],
            mute="on" if self._mute[zone] else "off",
            volume_display="Absolute",
        )

    # --- 制御 ---

    def power_on(self, zone: int = 1) -> None:
        self._power[zone] = "ON"

    def power_standby(self, zone: int = 1) -> None:
        self._power[zone] = "STANDBY"

    def volume_up(self, zone: int = 1) -> None:
        self._volume_db[zone] = min(18.0, self._volume_db[zone] + 0.5)

    def volume_down(self, zone: int = 1) -> None:
        self._volume_db[zone] = max(-80.0, self._volume_db[zone] - 0.5)

    def volume_set(self, level: float, zone: int = 1) -> None:
        if not 0 <= level <= 98:
            raise ValueError(f"音量レベルが範囲外です: {level}")
        self._volume_db[zone] = level - 80

    def mute_on(self, zone: int = 1) -> None:
        self._mute[zone] = True

    def mute_off(self, zone: int = 1) -> None:
        self._mute[zone] = False

    def select_source(self, source: str, zone: int = 1) -> None:
        self._source[zone] = source

    def select_surround_mode(self, mode: str) -> None:
        self._surround = mode

    def set_channel_level(self, channel: str, value: int) -> None:
        if channel not in self._levels:
            raise DenonAPIError(f"不明なチャンネル: {channel}")
        if not 0 <= value <= 48:
            raise ValueError(f"チャンネルレベルが範囲外です: {value}")
        self._levels[channel] = value

    def channel_level_reset(self) -> None:
        self._levels = {name: 24 for name in _CHANNELS}
