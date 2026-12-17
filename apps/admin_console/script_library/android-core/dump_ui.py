#!/usr/bin/env python3
"""原子能力：dump 当前界面节点（text/desc/中心坐标），只读。参数：--filter 关键词（可选）。"""
import sys
import android_core as ac

def main(argv):
    serial, rest = ac.serial_arg(argv)
    kw = None
    if "--filter" in rest:
        i = rest.index("--filter"); kw = rest[i + 1] if i + 1 < len(rest) else None
    nodes = [n for n in ac.parse_nodes(ac.ui_dump(serial)) if n["text"] or n["desc"]]
    if kw:
        nodes = [n for n in nodes if kw in n["text"] or kw in n["desc"]]
    return ac.emit({"tool": "android.dump_ui", "result": "ok", "focus": ac.focus_pkg(serial),
                    "count": len(nodes), "nodes": nodes[:120]})

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
