#!/usr/bin/env python3
"""pipeline.py - universal 解密管线编排（版本无关，无参考文件）。

LCTA 副本：在 upstream universal 基础上增加 on_log / cancel_check
回调钩子（WebUI 模态进度与取消支持），逻辑与上游一致。

用法：
  python -m webutils.metadata_recovery.universal.pipeline --dll <GameAssembly.dll>
      --metadata <global-metadata.dat> [--version 39] [--out-dir out] [--name steam]

阶段：
  0. detect   ：明文直通（2026-12-03 起官方 metadata 已是明文标准 IL2CPP）
  1. locate   ：xorshift 字节模板扫描 + 反汇编特征评分（无 IDA）
  2. extract  ：指令级参数提取（header_size/seed/表/7 节，无文本正则）
  3. verify   ：无参考结构验证（布局自动判定 + 解密结构门）
  4. solve    ：无参考 31 节映射（锚点间隙链拼装 + 内容签名）
  5. rebuild  ：标准文件重建 + 四重自验证

说明：第 1–5 阶段只在**密文** metadata 上执行。若文件头已是明文标准头
（magic 0xFAB11BAF），locate 必然 0 命中，管线会**原样复制**该文件并提前返回。
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

from .extract_disasm import extract_from_disasm
from .init_locator import function_start_of, locate
from .pe_loader import load_pe
from .rebuild_validate import rebuild_standard, validate_standard
from .solve_versioned import solve
from .verify_structural import verify
from .xorshift_scan import scan_pe

TRUTH_INIT = 0x18069C5E0  # 07-30/08-06/08-13 三版实测 init 地址（仅测试断言用）

#: 标准（未加密）IL2CPP metadata 的魔数（LE 0xFAB11BAF）与版本合理性上限。
METADATA_MAGIC = 0xFAB11BAF
METADATA_VERSION_MAX = 100


def detect_plaintext_metadata(metadata_path) -> dict:
    """按文件头判定 global-metadata.dat 是否**已经是明文标准** IL2CPP。

    只读 8 字节（魔数 + 版本号），不解密、不解析结构。2026-12-03 起官方把
    metadata 换回明文，此时五阶段解密管线会在 locate 阶段 0 命中而 FAIL；
    调用方应直接原样使用该文件，而不是"解密恢复"。

    返回 ``{"plaintext": bool, "magic": int|None, "version": int, "reason": str}``。
    """
    try:
        with Path(metadata_path).open("rb") as handle:
            head = handle.read(8)
    except OSError as exc:
        return {"plaintext": False, "magic": None, "version": -1,
                "reason": f"{type(exc).__name__}: {exc}"}
    if len(head) < 8:
        return {"plaintext": False, "magic": None, "version": -1,
                "reason": f"文件头不足 8 字节（实际 {len(head)}）"}
    magic = int.from_bytes(head[:4], "little")
    version = int.from_bytes(head[4:8], "little", signed=True)
    is_plain = magic == METADATA_MAGIC and 0 < version <= METADATA_VERSION_MAX
    return {
        "plaintext": is_plain,
        "magic": magic,
        "version": version,
        "reason": (f"明文标准 IL2CPP v{version}" if is_plain
                   else f"魔数 0x{magic:08X} / 版本 {version}，非明文标准头"),
    }


def copy_plaintext_metadata(metadata_path, out_dir: Path, name: str,
                            version: int, report: dict) -> dict:
    """明文直通：把 metadata **原样复制**为 ``<out>/<name>-standard.dat``。

    同时写 ``<name>-profile.json``（mode=plaintext），让消费方
    （WebUI / 脚本 / 审计）不必区分"解密重建"与"明文直通"两种来源。
    复制不改任何字节，产物与原文件逐字节相同。
    """
    data = Path(metadata_path).read_bytes()
    std_path = out_dir / f"{name}-standard.dat"
    std_path.write_bytes(data)
    profile = {
        "mode": "plaintext",
        "version": version,
        "source": str(metadata_path),
        "size": len(data),
    }
    profile_path = out_dir / f"{name}-profile.json"
    profile_path.write_text(
        json.dumps(profile, indent=1, ensure_ascii=False), encoding="utf-8")
    report["version"] = version
    report["stages"]["detect"] = dict(profile)
    report["verdicts"]["detect"] = "PASS"
    report["outputs"] = {"standard": str(std_path), "profile": str(profile_path)}
    return report


def run(dll_path: str, metadata_path: str, version: int = 39,
        out_dir: Path = Path("out"), name: str = "universal",
        on_log=None, cancel_check=None) -> dict:
    """运行管线。

    on_log(msg)      阶段日志回调（默认 print）
    cancel_check()   阶段边界取消检查（抛异常即中止）
    """
    if on_log is None:
        on_log = lambda msg: print(msg, flush=True)  # noqa: E731
    if cancel_check is None:
        cancel_check = lambda: None  # noqa: E731
    t0 = time.time()
    report: dict = {"version": version, "stages": {}, "verdicts": {}}
    out_dir.mkdir(parents=True, exist_ok=True)

    # ---- 0. 形态判定：明文直通 ---------------------------------------------
    # 明文标准 IL2CPP 没有可"解密"的东西，locate（xorshift 命中）必然失败；
    # 这里直接原样复制并返回，各调用方（CLI / WebUI / 守护脚本）无需改代码。
    plain = detect_plaintext_metadata(metadata_path)
    if plain["plaintext"]:
        on_log(f"阶段 0/5（形态判定）：{plain['reason']} → 明文直通，跳过解密恢复")
        cancel_check()
        report = copy_plaintext_metadata(metadata_path, out_dir, name,
                                         plain["version"], report)
        report["elapsed_sec"] = round(time.time() - t0, 1)
        return report
    on_log(f"阶段 0/5（形态判定）：{plain['reason']} → 走解密恢复")

    # ---- 1. 定位 -----------------------------------------------------------
    on_log("阶段 1/5（定位）：xorshift 字节模板扫描 + 反汇编特征评分 ...")
    cancel_check()
    image = load_pe(dll_path)
    hits = scan_pe(image)
    cands = locate(image, top_k=5)
    report["stages"]["locate"] = {
        "xorshift_hits": len(hits),
        "candidates": cands,
        "top1": cands[0]["ea"] if cands else None,
    }
    report["verdicts"]["locate"] = "PASS" if cands else "FAIL"
    on_log(f"  定位：xorshift 命中 {len(hits)} 处，候选 {len(cands)} 个，"
           f"top1=0x{cands[0]['ea']:X}" if cands else "  定位：无候选")
    if not cands:
        return report
    init_va = cands[0]["ea"]

    # ---- 2. 提取 -----------------------------------------------------------
    on_log(f"阶段 2/5（提取）：对 0x{init_va:X} 指令级参数提取 ...")
    cancel_check()
    ext = extract_from_disasm(image, init_va)
    profile = ext.to_profile()
    report["stages"]["extract"] = {
        "func_ea": init_va,
        "header_size": ext.header_size,
        "header_seed": ext.header_seed and f"0x{ext.header_seed:X}",
        "table_addr": ext.table_addr,
        "sections": ext.sections,
        "errors": ext.errors,
    }
    report["verdicts"]["extract"] = "PASS" if not ext.errors else "FAIL"
    on_log(f"  提取：header_size={ext.header_size} seed="
           f"{ext.header_seed and f'0x{ext.header_seed:X}'} table={ext.table_addr} "
           f"sections={len(ext.sections)} errors={ext.errors or '无'}")
    if ext.errors:
        return report

    # ---- 3. 验证 -----------------------------------------------------------
    on_log("阶段 3/5（验证）：header 解密 + 布局自动判定 + 节段结构门 ...")
    cancel_check()
    metadata = Path(metadata_path).read_bytes()
    vres = verify(metadata, profile)
    report["stages"]["verify"] = {
        "layout": vres.get("layout", {}).get("best"),
        "gates": vres.get("gates", []),
    }
    report["verdicts"]["verify"] = vres["verdict"]
    on_log(f"  验证：布局={report['stages']['verify']['layout']} 裁决={vres['verdict']}")

    # ---- 4. 求解 -----------------------------------------------------------
    on_log("阶段 4/5（求解）：31 节锚点间隙链拼装 ...")
    cancel_check()
    try:
        solution = solve(metadata, profile, version=version)
        report["stages"]["solve"] = {
            "layout": solution.get("layout"),
            "anchor_slots": solution.get("anchor_slots"),
            "protected": solution.get("protected"),
            "review": solution.get("review", []),
        }
        report["verdicts"]["solve"] = "PASS" if not solution.get("review") else "REVIEW"
    except Exception as e:  # noqa: BLE001
        report["stages"]["solve"] = {"error": str(e)}
        report["verdicts"]["solve"] = "FAIL"
        on_log(f"  求解失败：{e}")
        return report
    on_log(f"  求解：布局={solution.get('layout')} 受保护节={len(solution.get('protected', {}))} "
           f"review={report['stages']['solve']['review'] or '无'}")

    # ---- 5. 重建 + 自验证 --------------------------------------------------
    on_log("阶段 5/5（重建）：标准文件重建 + 四重自验证 ...")
    cancel_check()
    std = rebuild_standard(metadata, solution, profile["table_hex"], version=version)
    gates = validate_standard(std, solution, metadata, profile["table_hex"], version=version)
    report["stages"]["rebuild"] = {
        "size": len(std),
        "gates": gates,
    }
    report["verdicts"]["rebuild"] = "PASS" if all(g["passed"] for g in gates) else "FAIL"
    on_log(f"  重建：{len(std)} 字节，"
           + "；".join(f"{g['name']}={'PASS' if g['passed'] else 'FAIL'}" for g in gates))

    std_path = out_dir / f"{name}-standard.dat"
    std_path.write_bytes(std)
    (out_dir / f"{name}-profile.json").write_text(
        json.dumps({**profile, "solution": solution}, indent=1, ensure_ascii=False),
        encoding="utf-8")
    report["outputs"] = {
        "standard": str(std_path),
        "profile": str(out_dir / f"{name}-profile.json"),
    }
    report["elapsed_sec"] = round(time.time() - t0, 1)
    cancel_check()
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="universal metadata 解密管线")
    parser.add_argument("--dll", required=True, help="GameAssembly.dll 路径")
    parser.add_argument("--metadata", required=True,
                        help="global-metadata.dat（明文/密文均可：明文走原样复制直通）")
    parser.add_argument("--version", type=int, default=39, help="IL2CPP metadata 版本")
    parser.add_argument("--out-dir", type=Path, default=Path("out"))
    parser.add_argument("--name", default="universal")
    args = parser.parse_args()

    report = run(args.dll, args.metadata, args.version, args.out_dir, args.name)
    print(json.dumps(report, indent=1, ensure_ascii=False))
    verdicts = report.get("verdicts", {})
    ok = all(v in ("PASS", "REVIEW") for v in verdicts.values()) and bool(verdicts)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
