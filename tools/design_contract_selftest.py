# -*- coding: utf-8 -*-
"""design_contract_selftest.py — design.schema.json 与 designkit.validate_design 的差分回归。

两者是同一份契约的两面：schema 给人/IDE 补全，validate_design 是执行器。历史上多次漂移
（music.mode=file 缺 file 时 schema 合法而 validator 拒绝、subtitle.align=null 相反、
music.file 描述在 4.1.0 后仍写“不生效”）。本脚本不重复实现两套规则，只钉住 4.2.0 修复后
的对称集合：对 fixture 逐字段变异，schema 与 validator 的接受/拒绝必须一致，且 fixture 本身两侧都合法。

需要 jsonschema（repo job 已装）；缺它时退出码 3 并打印 SKIP，不冒充通过。
用法：python tools/design_contract_selftest.py   # 0=全过 1=有漂移 3=缺 jsonschema
"""
from __future__ import annotations

import copy
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SCRIPTS = os.path.join(ROOT, "skills", "video-studio", "scripts")
if SCRIPTS not in sys.path:
    sys.path.insert(0, SCRIPTS)

import designkit as DK  # noqa: E402

def _setup_stdio():
    """Windows 非 tty（CI 管道）默认 cp1252 会在打印中文 PASS 行时 UnicodeEncodeError。"""
    for stream in (sys.stdout, sys.stderr):
        try:
            if stream is not None and not stream.isatty():
                stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:                                           # noqa: BLE001
            pass


def _mut_matrix():
    """返回 [(name, mutate, expect)]；expect=accept 两侧都必须通过，reject 两侧都必须拒绝。"""
    return [
        ("baseline_fixture", lambda d: None, "accept"),
        ("music_mode_file_with_file", lambda d: d["audio"]["music"].update({"mode": "file", "file": "work/music.wav"}), "accept"),
        ("music_mode_params_without_file", lambda d: d["audio"]["music"].update({"mode": "params"}), "accept"),
        ("subtitle_align_null", lambda d: d["visual"].__setitem__("subtitle", {"align": None}), "accept"),
        ("voice_wav_non_edge_id", lambda d: d["audio"].__setitem__("voice", {"mode": "wav", "id": "work/narration.wav"}), "accept"),
        ("music_mode_file_missing_file", lambda d: d["audio"]["music"].__setitem__("mode", "file"), "reject"),
        ("music_mode_file_empty_file", lambda d: d["audio"]["music"].update({"mode": "file", "file": ""}), "reject"),
        ("music_key_wrong_for_scale", lambda d: d["audio"]["music"].update({"scale": "major", "key": "Dm"}), "reject"),
        ("music_key_minor_with_C", lambda d: d["audio"]["music"].__setitem__("key", "C"), "reject"),
        ("subtitle_color_bad_string", lambda d: d["visual"].__setitem__("subtitle", {"color": "not-a-color"}), "reject"),
        ("subtitle_color_short_array", lambda d: d["visual"].__setitem__("subtitle", {"color": [1, 2]}), "reject"),
        ("voice_map_bad_value_type", lambda d: d["audio"]["voice"].__setitem__("map", {"hook": 123}), "reject"),
        ("voice_map_bad_edge_id", lambda d: d["audio"]["voice"].__setitem__("map", {"hook": "nope"}), "reject"),
        ("voice_map_object_bad_edge_id", lambda d: d["audio"]["voice"].__setitem__("map", {"hook": {"mode": "edge_id", "id": "nope"}}), "reject"),
        ("edge_voice_id_not_edge", lambda d: d["audio"]["voice"].__setitem__("id", "my-voice"), "reject"),
        ("label_empty_string", lambda d: d.__setitem__("label", ""), "reject"),
        ("pitch_whitespace_only", lambda d: d.__setitem__("pitch", "   "), "reject"),
        ("subtitle_align_invalid", lambda d: d["visual"].__setitem__("subtitle", {"align": "right"}), "reject"),
    ]


def main():
    try:
        from jsonschema import Draft7Validator
    except ImportError:
        print("SKIP design schema 差分自测：缺 jsonschema（未执行不等于通过）")
        return 3
    schema = json.load(open(os.path.join(ROOT, "schemas", "design.schema.json"), encoding="utf-8"))
    Draft7Validator.check_schema(schema)
    validator = Draft7Validator(schema)
    base = json.load(open(os.path.join(ROOT, "skills", "video-studio", "assets", "design_fixture.json"), encoding="utf-8"))
    failures = []
    checked = 0
    for name, mutate, expect in _mut_matrix():
        doc = copy.deepcopy(base)
        mutate(doc)
        schema_bad = bool(list(validator.iter_errors(doc)))
        design_bad = bool(DK.validate_design(doc))
        checked += 1
        if expect == "accept":
            if schema_bad or design_bad:
                failures.append("%s 应两侧都接受：schema_bad=%s design_bad=%s" % (name, schema_bad, design_bad))
        else:
            if not schema_bad or not design_bad:
                failures.append("%s 应两侧都拒绝：schema_bad=%s design_bad=%s" % (name, schema_bad, design_bad))
    # 明确的已知限制：JSON Schema 无法表达 motif.density=0 跨枚举约束；不写成假通过，列为说明。
    known_schema_subset_limits = ["visual.motif.density=0 仅允许 plain/minimal（跨字段规则只在 designkit）",
                                  "1.0/7.0 这类整数值浮点：JSON Schema 视为 integer，designkit 要求 Python int"]
    if failures:
        for msg in failures:
            print("FAIL design 契约自测：" + msg)
        print("FAIL %d / %d" % (len(failures), checked))
        return 1
    print("PASS design 契约自测：%d 个变异两侧一致（含 music.mode=file 缺/空 file、subtitle.align=null、voice.id/map、music key/scale）" % checked)
    print("已知 schema 子集限制（不计入失败）：" + "；".join(known_schema_subset_limits))
    return 0


if __name__ == "__main__":
    _setup_stdio()
    sys.exit(main())
