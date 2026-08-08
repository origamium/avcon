"""HomeKit (HAP-python) integration.

Exposes the AVR main zone as a standalone HomeKit Television accessory
(power, input, relative volume, mute) plus a "volume light" (Brightness =
absolute volume 0-98) and optional surround-mode switches. Runs its own
AccessoryDriver in a daemon thread so pairing / mDNS / characteristic I/O
never blocks the FastAPI event loop. Enabled via HOMEKIT_ENABLED=1 (see
server.py's lifespan handler).
"""

from __future__ import annotations

import os
import threading
from typing import Any

from pyhap.accessory import Accessory
from pyhap.accessory_driver import AccessoryDriver
from pyhap.const import CATEGORY_TELEVISION

from avcon.client import DenonAVR
from avcon.models import SoundModeEntry, Status

# --- 音量変換 ---

_LEVEL_MAX = 98  # アンプの絶対音量上限 (MV コマンド 0-98)
_DB_OFFSET = 80  # 絶対値 = dB + 80

# HAP InputSourceType の一部; 未知の func_name は HDMI(3) 扱い
_SOURCE_TYPE = {"TUNER": 2, "NET": 10, "BT": 0, "PHONO": 0, "CD": 0}


def db_to_level(db: float) -> int:
    """Convert dB volume to the amp's absolute level (0-98)."""
    return max(0, min(_LEVEL_MAX, round(db + _DB_OFFSET)))


def clamp_level(value: int) -> int:
    """Clamp a HomeKit-side write (e.g. Brightness 0-100) to 0-98."""
    return max(0, min(_LEVEL_MAX, int(value)))


class AvrTelevision(Accessory):
    """HomeKit Television accessory backed by a DenonAVR client (zone 1 only)."""

    category = CATEGORY_TELEVISION

    def __init__(
        self,
        driver: AccessoryDriver,
        display_name: str,
        *,
        avr: DenonAVR,
        lock: threading.Lock,
        sources: list[tuple[int, str, str]],
        sound_modes: list[str],
        model: str,
        serial: str,
    ) -> None:
        """Build all HAP services. sources: (identifier, func_name, display_name)."""
        super().__init__(driver, display_name)
        self._avr = avr
        self._lock = lock
        self._sources = sources
        self._announced = False
        self._offline = False
        self._unknown_source_warned = False

        self.set_info_service(
            manufacturer="Denon", model=model, serial_number=serial, firmware_revision="1.0",
        )

        tv = self.add_preload_service("Television", ["Name", "ConfiguredName", "RemoteKey"])
        self._char_active = tv.configure_char(
            "Active", value=0, setter_callback=self._set_power,
        )
        self._char_input = tv.configure_char(
            "ActiveIdentifier",
            value=sources[0][0] if sources else 1,
            setter_callback=self._set_input,
        )
        tv.configure_char("RemoteKey", setter_callback=self._set_remote_key)
        tv.configure_char("Name", value=display_name)
        # iOS からの改名は永続化されない (HAP-python 本体の既知の制限)
        tv.configure_char("ConfiguredName", value=display_name)
        tv.configure_char("SleepDiscoveryMode", value=1)  # ALWAYS_DISCOVERABLE

        for ident, func, disp in sources:
            src = self.add_preload_service("InputSource", ["Name", "Identifier"])
            src.configure_char("Identifier", value=ident)
            src.configure_char("Name", value=disp)
            src.configure_char("ConfiguredName", value=disp)
            src.configure_char("InputSourceType", value=_SOURCE_TYPE.get(func, 3))
            src.configure_char("IsConfigured", value=1)
            src.configure_char("CurrentVisibilityState", value=0)  # SHOWN
            tv.add_linked_service(src)

        spk = self.add_preload_service(
            "TelevisionSpeaker", ["Active", "VolumeControlType", "VolumeSelector"],
        )
        spk.configure_char("Active", value=1)
        spk.configure_char("VolumeControlType", value=1)  # RELATIVE
        self._char_mute = spk.configure_char(
            "Mute", value=False, setter_callback=self._set_mute,
        )
        spk.configure_char("VolumeSelector", setter_callback=self._set_volume_selector)
        tv.add_linked_service(spk)

        # 「音量ライト」: Apple Home の TV は音量スライダー/Siri 音量に非対応なため、
        # 絶対音量(0-98) を調光ライトの明るさとして公開する定番の代替手段。
        bulb = self.add_preload_service("Lightbulb", ["Brightness", "Name"])
        bulb.configure_char("Name", value=f"{display_name} 音量")
        self._char_bulb_on = bulb.configure_char(
            "On", value=False, setter_callback=self._set_bulb_on,
        )
        self._char_brightness = bulb.configure_char(
            "Brightness", value=0, setter_callback=self._set_brightness,
        )

        self._mode_chars: dict[str, Any] = {}
        for name in sound_modes:
            sw = self.add_preload_service("Switch", ["Name"])
            sw.configure_char("Name", value=name)
            self._mode_chars[name] = sw.configure_char(
                "On", value=False, setter_callback=self._make_mode_setter(name),
            )

    # --- アンプ呼び出しヘルパー ---

    def _amp(self, fn: Any, *args: Any) -> bool:
        """Call an amp method under the shared lock; log-and-swallow on failure."""
        with self._lock:
            try:
                fn(*args)
                return True
            except Exception as e:
                print(f"[WARN] HomeKit→アンプ呼び出し失敗: {e}")
                return False

    # --- セッターコールバック (HAP ループ/executor スレッドから同期呼び出し) ---

    def _set_power(self, value: bool) -> None:
        self._amp(self._avr.power_on if value else self._avr.power_standby, 1)

    def _set_input(self, value: int) -> None:
        func = next((f for i, f, _ in self._sources if i == value), None)
        if func is not None:
            self._amp(self._avr.select_source, func, 1)

    def _set_remote_key(self, value: int) -> None:
        # client.py にカーソル/決定系コマンドが無いため未対応。
        print(f"[WARN] HomeKit RemoteKey({value}) は未対応のため無視します")

    def _set_mute(self, value: bool) -> None:
        self._amp(self._avr.mute_on if value else self._avr.mute_off, 1)
        self._char_bulb_on.set_value(not value)

    def _set_volume_selector(self, value: int) -> None:
        # 0 = INCREMENT, 1 = DECREMENT (HAP 仕様)
        self._amp(self._avr.volume_up if value == 0 else self._avr.volume_down, 1)

    def _set_bulb_on(self, value: bool) -> None:
        # ライトの On/Off はミュート切替のみ担当し、電源は落とさない。
        self._amp(self._avr.mute_off if value else self._avr.mute_on, 1)
        self._char_mute.set_value(not value)

    def _set_brightness(self, value: int) -> None:
        self._amp(self._avr.volume_set, clamp_level(value), 1)

    def _make_mode_setter(self, name: str) -> Any:
        """Build a radio-button-style setter for one sound-mode Switch."""

        def _setter(value: bool) -> None:
            if not value:
                return  # OFF 書き込みは無視 (ポーラーが実際の状態を反映する)
            self._amp(self._avr.select_surround_mode, name)
            for other, char in self._mode_chars.items():
                if other != name:
                    char.set_value(False)

        return _setter

    # --- 状態ポーリング ---

    @Accessory.run_at_interval(5)
    def run(self) -> None:
        """Periodic sync tick (executed in pyhap's executor thread).

        Note: pyhap's own async_start() already prints the setup QR/pincode
        when unpaired, so this only needs to log once and poll.
        """
        if not self._announced:
            self._announced = True
            print(f"[OK] HomeKit アクセサリ公開中 (port {self.driver.state.port})")
        self._poll_once()

    def _poll_once(self) -> None:
        """Fetch amp state. Replace this method to switch transport (e.g. telnet push)."""
        try:
            with self._lock:
                st = self._avr.get_status(1)
                modes = self._avr.get_sound_mode_list()[1] if self._mode_chars else []
        except Exception as e:
            if not self._offline:
                print(f"[WARN] HomeKit ポーリング失敗、直近状態を保持します: {e}")
                self._offline = True
            return
        self._offline = False
        self._apply_state(st, modes)

    def _apply_state(self, st: Status, modes: list[SoundModeEntry]) -> None:
        """Push fetched amp state into HAP characteristics (diff-only notify)."""
        active = st.power == "ON"
        muted = st.mute.lower() == "on"
        if bool(self._char_active.value) != active:
            self._char_active.set_value(active)
        if bool(self._char_mute.value) != muted:
            self._char_mute.set_value(muted)

        bulb_on = active and not muted
        if bool(self._char_bulb_on.value) != bulb_on:
            self._char_bulb_on.set_value(bulb_on)
        level = db_to_level(st.volume)
        if self._char_brightness.value != level:
            self._char_brightness.set_value(level)

        source_lower = st.source.strip().lower()
        matched = next(
            (i for i, f, d in self._sources if f.lower() == source_lower or d.lower() == source_lower),
            None,
        )
        if matched is not None and self._char_input.value != matched:
            self._char_input.set_value(matched)
        elif matched is None and not self._unknown_source_warned and st.source:
            print(f"[WARN] HomeKit: 未知のソース '{st.source}' のため入力表示は更新しません")
            self._unknown_source_warned = True

        listed = {entry.name: entry.selected for entry in modes}
        for name, char in self._mode_chars.items():
            selected = listed.get(name, False)  # リストに無いモードは false (信号依存)
            if bool(char.value) != selected:
                char.set_value(selected)


# --- ライフサイクル ---

_driver: AccessoryDriver | None = None
_thread: threading.Thread | None = None
_stop_event = threading.Event()


def start_homekit(avr: DenonAVR, lock: threading.Lock) -> None:
    """Start the HomeKit driver in a daemon thread (returns immediately)."""
    global _thread
    _stop_event.clear()
    _thread = threading.Thread(target=_run, args=(avr, lock), name="homekit", daemon=True)
    _thread.start()


def stop_homekit() -> None:
    """Stop the driver thread. Safe to call even if never started."""
    _stop_event.set()
    if _driver is not None:
        _driver.stop()  # スレッドセーフ (call_soon_threadsafe)
    if _thread is not None:
        _thread.join(timeout=10)
        if _thread.is_alive():
            print("[WARN] HomeKit スレッドが10秒以内に停止しませんでした")


def _run(avr: DenonAVR, lock: threading.Lock) -> None:
    """Worker thread entry point: wait for the amp, then own & run the driver."""
    global _driver

    sources: list[tuple[int, str, str]] = []
    info = None
    while not _stop_event.is_set():
        try:
            with lock:
                info = avr.get_device_info()
            sources = _load_sources(avr, lock)
            break
        except Exception as e:
            print(f"[WARN] HomeKit: アンプ未応答、5秒後に再試行します: {e}")
            if _stop_event.wait(5):
                return
    if _stop_event.is_set() or info is None:
        return

    try:
        # loop= は渡さない: このスレッド内でデフォルト生成させることで
        # AccessoryDriver.stop() が正しくループを停止できる (loop= 指定時は
        # tid/executor が本スレッド外を指し、stop() がハングする)。
        driver = AccessoryDriver(
            port=int(os.getenv("HOMEKIT_PORT", "51826")),
            persist_file=os.getenv("HOMEKIT_STATE", "homekit.state"),
        )
        accessory = AvrTelevision(
            driver,
            "avcon",
            avr=avr,
            lock=lock,
            sources=sources,
            sound_modes=_parse_sound_modes(),
            model=info.model or "AVC-A110",
            serial=info.mac_address or "unknown",
        )
        driver.add_accessory(accessory=accessory)
    except Exception as e:
        print(f"[ERROR] HomeKit アクセサリ初期化に失敗しました: {e}")
        return

    _driver = driver
    if _stop_event.is_set():
        return
    try:
        driver.start()  # driver.stop() が呼ばれるまでブロック
    except Exception as e:
        print(f"[ERROR] HomeKit 起動に失敗しました(ポート競合等): {e}")


def _load_sources(avr: DenonAVR, lock: threading.Lock) -> list[tuple[int, str, str]]:
    """Load enabled sources using the same convention as /api/sources."""
    with lock:
        deleted = avr.get_deleted_sources()
        rename = avr.get_rename_source()
    return [
        (i + 1, entry.func_name, rename.get(entry.name) or entry.name)
        for i, entry in enumerate(e for e in deleted if e.enabled)
    ]


def _parse_sound_modes() -> list[str]:
    """Parse HOMEKIT_SOUND_MODES (comma-separated GetSoundModeList dispnames)."""
    return [s.strip() for s in os.getenv("HOMEKIT_SOUND_MODES", "").split(",") if s.strip()]


def pairing_info() -> dict:
    """Pairing state for GET /api/homekit."""
    if _driver is None:
        return {"running": False, "paired": None, "pincode": None, "setup_uri": None}
    paired = _driver.state.paired
    return {
        "running": True,
        "paired": paired,
        "pincode": None if paired else _driver.state.pincode.decode(),
        "setup_uri": None if paired else _driver.accessory.xhm_uri(),
    }


if __name__ == "__main__":
    assert db_to_level(-80.0) == 0
    assert db_to_level(0.0) == 80
    assert db_to_level(-35.0) == 45
    assert db_to_level(99.0) == 98  # clamp
    assert db_to_level(-999.0) == 0  # clamp
    assert clamp_level(100) == 98
    assert clamp_level(-1) == 0
    print("[OK] homekit self-check passed")
