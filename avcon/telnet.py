"""Read-only telnet query client for DENON control protocol (port 23).

照会(`?` 付き)コマンドのみ送信可能。Set/制御コマンドは拒否する。
telnetlib は Python 3.13 で削除されたため生ソケットで実装。
"""

from __future__ import annotations

import socket
import time

# 実機 AVC-A110 で応答確認済みの照会カタログ (2026-07 スイープ)。
# 「応答なし」だったものも状態依存の可能性があるため一部残している。
DEFAULT_QUERIES: tuple[str, ...] = (
    # 基本ステータス
    "PW?", "ZM?", "MV?", "CV?", "MU?", "SI?", "SV?", "SD?", "MS?",
    "SLP?", "STBY?", "ECO?",
    # ゾーン 2/3
    "Z2?", "Z2MU?", "Z2CS?", "Z2CV?", "Z2HPF?", "Z2SLP?", "Z2STBY?",
    "Z3?", "Z3MU?", "Z3CS?", "Z3CV?", "Z3HPF?", "Z3SLP?", "Z3STBY?",
    # サウンドパラメータ (PS)
    "PSTONE CTRL ?", "PSCINEMA EQ. ?", "PSLOM ?", "PSMULTEQ: ?",
    "PSDYNEQ ?", "PSREFLEV ?", "PSDYNVOL ?", "PSLFC ?", "PSCNTAMT ?",
    "PSDIL ?", "PSDEH ?", "PSNEURAL ?", "PSDIC ?", "PSCES ?", "PSVSS ?",
    "PSDEL ?", "PSDRC ?", "PSMDAX ?", "PSBSC ?", "PSLFE ?", "PSBAS ?",
    "PSTRE ?", "PSDELAY ?", "PSEFF ?", "PSRSZ ?",
    "PSSWL ?", "PSSWL2 ?", "PSSWR ?",
    "PSAUROPR ?", "PSAUROST ?", "PSAUROMODE ?", "PSGEQ ?",
    # ビデオ (VS)
    "VSASP ?", "VSSC ?", "VSSCH ?", "VSAUDIO ?", "VSVPM ?", "VSVST ?",
    "VSMONI ?",
    # システム情報 (SS) / その他
    "SSSOD ?", "SSFUN ?", "SSLOC ?", "SSINFAISSIG ?", "SSINFAISFSV ?",
    "SSINFSIGRES ?", "SSSPC ?", "SSQSNZMA ?", "SSSMG ?", "SSINFFRM ?",
    "NSFRN ?", "MNMEN?", "MNZST?",
)


class DenonTelnet:
    """Query-only telnet client. 同時1接続制限があるため使い捨てで使う。"""

    def __init__(self, host: str, port: int = 23, timeout: float = 5.0,
                 drain_timeout: float = 0.25, inter_delay: float = 0.05) -> None:
        self._host = host
        self._port = port
        self._timeout = timeout
        self._drain_timeout = drain_timeout
        self._inter_delay = inter_delay
        self._sock: socket.socket | None = None

    def __enter__(self) -> DenonTelnet:
        self.connect()
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def connect(self) -> None:
        """Connect. 公式アプリ接続中は拒否されることがある。"""
        self._sock = socket.create_connection((self._host, self._port), timeout=self._timeout)
        self._sock.settimeout(self._drain_timeout)
        self._drain()  # 接続直後の残留イベントを捨てる

    def close(self) -> None:
        if self._sock is not None:
            self._sock.close()
            self._sock = None

    def _drain(self) -> list[str]:
        """応答を無音まで読み切り、CR 区切り行のリストを返す。"""
        assert self._sock is not None
        buf = b""
        while True:
            try:
                chunk = self._sock.recv(4096)
                if not chunk:
                    break
                buf += chunk
            except socket.timeout:
                break
        return [line for line in buf.decode("utf-8", "replace").split("\r") if line]

    def query(self, cmd: str) -> list[str]:
        """Send one query command and return response lines.

        イベント混線があるため、応答行は照会プレフィックスと一致しない
        場合がある(生の観測行をそのまま返す)。
        """
        if "?" not in cmd:
            raise ValueError(f"照会(?)以外の telnet コマンドは禁止: {cmd!r}")
        if self._sock is None:
            self.connect()
        assert self._sock is not None
        self._sock.sendall((cmd + "\r").encode())
        time.sleep(self._inter_delay)
        return self._drain()

    def query_all(self, queries: tuple[str, ...] = DEFAULT_QUERIES) -> dict[str, list[str]]:
        """Run the full read-only query sweep on one connection."""
        results: dict[str, list[str]] = {}
        for q in queries:
            results[q] = self.query(q)
        return results
