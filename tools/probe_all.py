"""AVC-A110 全データソース読み取りスイープ CLI。

実行例:
    uv run python tools/probe_all.py
    uv run python tools/probe_all.py --sections appcommand,telnet

出力: samples/probe_<timestamp>/ に snapshot.json / report.md / raw ファイル群。
制御コマンド(Set 系・PWON 等)は一切送信しない。
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

import requests
from dotenv import dotenv_values

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from avcon.snapshot import SECTIONS, collect_snapshot  # noqa: E402


def _dump_raws(snap: dict, host: str, out: Path) -> None:
    """スナップショットに含まれる raw データと静的 XML をファイル化。"""
    raw_dir = out / "raw"
    raw_dir.mkdir(parents=True, exist_ok=True)

    # Deviceinfo.xml(容量が大きいため単体保存)
    try:
        r = requests.get(f"http://{host}:8080/goform/Deviceinfo.xml", timeout=10)
        (raw_dir / "Deviceinfo.xml").write_text(r.text)
    except Exception as e:  # noqa: BLE001
        print(f"[WARN] Deviceinfo.xml 保存失敗: {e}")

    # ajax raw
    ajax = snap.get("ajax", {})
    if isinstance(ajax, dict) and "error" not in ajax:
        ajax_dir = raw_dir / "ajax"
        ajax_dir.mkdir(exist_ok=True)
        for key, entry in ajax.items():
            if isinstance(entry, dict) and "raw" in entry:
                fname = key.replace("/", "_") + ".xml"
                (ajax_dir / fname).write_text(entry["raw"])

    # telnet transcript
    telnet = snap.get("telnet", {})
    if isinstance(telnet, dict) and "error" not in telnet:
        lines = []
        for q, resp in telnet.items():
            lines.append(f"> {q}")
            lines.extend(f"< {line}" for line in resp)
        (raw_dir / "telnet_transcript.txt").write_text("\n".join(lines))

    # UPnP ディスクリプタ + SCPD
    upnp = snap.get("upnp", {})
    if isinstance(upnp, dict) and "error" not in upnp:
        upnp_dir = raw_dir / "upnp"
        upnp_dir.mkdir(exist_ok=True)
        base = f"http://{host}:60006"
        try:
            r = requests.get(f"{base}/upnp/desc/aios_device/aios_device.xml", timeout=10)
            (upnp_dir / "aios_device.xml").write_text(r.text)
        except Exception as e:  # noqa: BLE001
            print(f"[WARN] aios_device.xml 保存失敗: {e}")
        for svc in upnp.get("services", []):
            scpd = svc.get("scpd", "")
            if scpd.startswith("/"):
                try:
                    r = requests.get(base + scpd, timeout=10)
                    (upnp_dir / scpd.strip("/").replace("/", "_")).write_text(r.text)
                except Exception as e:  # noqa: BLE001
                    print(f"[WARN] SCPD 保存失敗 {scpd}: {e}")


def _section_stats(section: str, data: object) -> tuple[int, int]:
    """(成功数, 全数) を返す。"""
    if not isinstance(data, dict):
        return (1, 1)
    if "error" in data and len(data) == 1:
        return (0, 1)
    if section in ("appcommand", "ajax", "telnet"):
        total = len(data)
        if section == "telnet":
            ok = sum(1 for v in data.values() if v)
        else:
            ok = sum(1 for v in data.values()
                     if not (isinstance(v, dict) and "error" in v))
        return (ok, total)
    return (1, 1)


def _write_report(snap: dict, out: Path) -> None:
    meta = snap["meta"]
    status = snap.get("status", {}).get("zone1", {})
    lines = [
        "# AVC-A110 読み取りスナップショット レポート",
        "",
        f"- 収集日時: {meta['collected_at']}",
        f"- ホスト: {meta['host']}",
        f"- 収集時状態: 電源={status.get('power', '?')} / ソース={status.get('source', '?')}"
        f" / 音量={status.get('volume', '?')}dB",
        "",
        "## ソース別カバレッジ",
        "",
        "| セクション | 成功 / 対象 |",
        "|-----------|------------|",
    ]
    for section in meta["sections"]:
        data = snap.get(section)
        ok, total = _section_stats(section, data)
        mark = "OK" if ok == total else ("WARN" if ok else "FAIL")
        lines.append(f"| {section} | [{mark}] {ok} / {total} |")

    # エラー明細
    errors: list[str] = []
    for section in meta["sections"]:
        data = snap.get(section)
        if isinstance(data, dict):
            if "error" in data and len(data) == 1:
                errors.append(f"- {section}: {data['error']}")
            elif section in ("appcommand", "ajax"):
                for k, v in data.items():
                    if isinstance(v, dict) and "error" in v and ("raw" not in v):
                        errors.append(f"- {section}/{k}: {v['error']}")
    if errors:
        lines += ["", "## エラー明細", ""] + errors

    lines += [
        "",
        "## 備考",
        "",
        "- 全アクセスは読み取り照会のみ(Set/制御コマンド送信なし)",
        "- telnet の応答行はイベント混線により照会と一致しない場合がある",
        "- 0300 未解明コマンド: GetDynCompList / GetIMAXList / GetFirmware /"
        " GetIpScalerList / GetAudysseyEQCurveType(状態依存の可能性、"
        " ファームウェアは telnet SSINFFRM ? で取得可能)",
    ]
    (out / "report.md").write_text("\n".join(lines) + "\n")


def main() -> None:
    parser = argparse.ArgumentParser(description="AVC-A110 read-only probe")
    parser.add_argument("--host", default=None, help="AVR IP (default: .env D_AVAMP_IP)")
    parser.add_argument("--sections", default=",".join(SECTIONS),
                        help=f"comma-separated sections (default: all = {','.join(SECTIONS)})")
    parser.add_argument("--out", default="samples", help="output base dir")
    args = parser.parse_args()

    host = args.host or dotenv_values(".env").get("D_AVAMP_IP")
    if not host:
        print("[ERROR] ホスト未指定 (.env の D_AVAMP_IP か --host)")
        sys.exit(1)

    sections = tuple(s.strip() for s in args.sections.split(",") if s.strip())
    unknown = set(sections) - set(SECTIONS)
    if unknown:
        print(f"[ERROR] 不明なセクション: {sorted(unknown)}")
        sys.exit(1)

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    out = Path(args.out) / f"probe_{timestamp}"
    out.mkdir(parents=True, exist_ok=True)

    print(f"[OK] 収集開始: host={host} sections={','.join(sections)}")
    snap = collect_snapshot(host, sections=sections)

    (out / "snapshot.json").write_text(
        json.dumps(snap, ensure_ascii=False, indent=1, default=str))
    _dump_raws(snap, host, out)
    _write_report(snap, out)

    for section in sections:
        ok, total = _section_stats(section, snap.get(section))
        print(f"  {section:<13} {ok}/{total}")
    print(f"[OK] 出力: {out}/ (snapshot.json / report.md / raw/)")


if __name__ == "__main__":
    main()
