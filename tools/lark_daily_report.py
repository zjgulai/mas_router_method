#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""lark_daily_report.py — 把「每日项目成果总结增量更新到飞书日报文档」变成可执行的东西

## 为什么要有这个工具

委托方 2026-11-05 指定：每日《Main-项目日报》要增量更新到飞书文档
「Main-Agent日报」（docx）。不落成命令，它就是 §2.4.2 点名的
「没有执行点的承诺」。

## 目标文档（委托方 2026-11-05 指定的固定链接）

    https://momcozy-in.feishu.cn/docx/IiBMdt2rOoBK7cxdvfJc74cinMf

★ 排查史（2026-11-05，别再踩）：委托方最初给的链接是
`/wiki/FzAdwjTWdiUcEOkRI0gcjEeknJb?table=ldx1pi1ml5tINeH3`，应用侧三路探测
（18 张表全量 / 视图逐张 / wiki get_node 131006）都证明那张表不存在——
链接里的 table= 参数指向已删对象。本仓落点直接是 docx「Main-Agent日报」，
Main（cli_aa68b5b3f8799cf6）已有协作者权限，读/写/删最小探针 2026-11-05 全通过。

## 文档式日报模版（每天一个日期节，按日期幂等 upsert）

    ## YYYY-MM-DD（周X）            ← 节标题（heading2，幂等键）
    一句话结论：…                    ← 节内 7 个段落，固定顺序
    规模读数（复现命令随文）：…
    自证读数（当日实跑，三态口径）：…
    生产读数：…
    未验证与未确认：…
    未决事项：…
    报告路径：…

幂等判据：按「日期节标题」查重 —— 同日重跑删除旧节、按固定顺序重写，
不会长出重复日期节。历史日期节不动（增量语义）。

## 用法

    # 看一眼将写什么（默认 dry-run，不发写入请求）
    python3 tools/lark_daily_report.py --file PMO/表格同步/20261105-项目日报.json

    # 真写（同日节有则替换、无则追加；写后回读核对）
    python3 tools/lark_daily_report.py --file PMO/表格同步/20261105-项目日报.json --apply

    # 离线自证
    python3 tools/lark_daily_report.py --selftest

## 输入 JSON（8 字段，缺一红）

    {
      "日期": "2026-11-05",
      "一句话结论": "…",
      "规模读数": "…",
      "自证读数": "…",
      "生产读数": "…",
      "未验证与未确认": "…",
      "未决事项": "…",
      "报告路径": "…"
    }

## 凭据

读 `~/.dsh/credentials/main-lark.json`（Main 应用凭据，仓外 0600）。本文件
不落任何密钥；凭据路径在 `tools/lark_progress.py` 的 `CRED`。
"""

from __future__ import annotations

import argparse
import datetime
import json
import os
import re
import sys
import urllib.parse
from typing import Any, Dict, List, Optional, Tuple

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lark_progress as lp  # 复用 _req / token / CRED，不引入第二份凭据路径

#: 目标文档（委托方 2026-11-05 指定的固定链接）
DOC_ID = "IiBMdt2rOoBK7cxdvfJc74cinMf"
DOC_URL = f"https://momcozy-in.feishu.cn/docx/{DOC_ID}"

#: 模版（2026-11-05 委托方定稿）：日期 H2 + 三板块 H3。目录里按日期直达、展开看板块。
#: 板块白话名是导航的一部分，不改措辞（改了目录就变）。
SECTION_ORDER = [
    "今日进展",
    "验证结果",
    "没做完的",
]
#: 规模读数（文件/提交数等八项）不进日报 —— 委托方裁定：平时是复读，跳变明显时
#: 在「今日进展」里带一句即可。
REQUIRED_FIELDS = ("日期",) + tuple(SECTION_ORDER)  # 输入 JSON 必须恰好给全这 4 项

DATE_HEADING_RE = re.compile(r"^(\d{4}-\d{2}-\d{2})")
WEEKDAY_CN = "一二三四五六日"


class ReportError(RuntimeError):
    pass


# ---------- 基础 API ----------

def _docx(url_path: str, tok: str, payload: Any = None, *,
          method: Optional[str] = None, query: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    q = "?document_revision_id=-1"
    if query:
        q = "?" + urllib.parse.urlencode(query)
    return lp._req(f"{lp.BASE_URL}/docx/v1/documents/{DOC_ID}{url_path}{q}",
                   tok, payload=payload, method=method)


def fetch_doc_title(tok: str) -> str:
    d = _docx("", tok)
    if "_http" in d:
        raise ReportError(f"读文档失败 HTTP {d['_http']}（先确认 Main 有该文档协作者权限）")
    return ((d.get("data") or {}).get("document") or {}).get("title") or ""


def fetch_blocks(tok: str) -> List[Dict[str, Any]]:
    out, token = [], ""
    while True:
        q = {"page_size": 500}
        if token:
            q["page_token"] = token
        d = _docx("/blocks", tok, query=q)
        if "_http" in d:
            raise ReportError(f"读块失败 HTTP {d['_http']}")
        dd = d.get("data") or {}
        out.extend(dd.get("items") or [])
        if not dd.get("has_more"):
            return out
        token = dd.get("page_token") or ""


def block_text(b: Dict[str, Any]) -> str:
    """取文本块/标题块的纯文本。其余类型返回可辨认的占位。"""
    bt = b.get("block_type")
    key = {2: "text", 3: "heading1", 4: "heading2", 5: "heading3",
           6: "heading4", 7: "heading5", 8: "heading6", 9: "heading7",
           10: "heading8", 11: "heading9"}.get(bt)
    if not key:
        return ""
    els = (b.get(key) or {}).get("elements") or []
    return "".join(e.get("text_run", {}).get("content", "") for e in els)


# ---------- 模版 ----------

def date_heading_text(date_str: str) -> str:
    dt = datetime.datetime.strptime(date_str, "%Y-%m-%d")
    return f"{date_str}（周{WEEKDAY_CN[dt.weekday()]}）"


def build_blocks(item: Dict[str, str]) -> List[Dict[str, Any]]:
    """输入 4 字段 → 块序列：日期 H2 + 每板块 H3 + 条目化正文。

    ★ 板块名必须是标题（heading3）—— 目录导航（委托方 2026-11-05）。
    ★ 板块内容按行拆开，每行一个段落块（2026-11-05 追加要求：1 / 1.1 条理化）。
      输入 JSON 里用 \n 分行；行首的「1.」「1.1」编号原样保留，不再加前缀。
    """
    children: List[Dict[str, Any]] = [{
        "block_type": 4,
        "heading2": {"elements": [{"text_run": {"content": date_heading_text(item["日期"])}}]},
    }]
    for key in SECTION_ORDER:
        children.append({
            "block_type": 5,
            "heading3": {"elements": [{"text_run": {"content": key}}]},
        })
        for line in item[key].splitlines():
            line = line.strip()
            if line:
                children.append({"block_type": 2, "text": {
                    "elements": [{"text_run": {"content": line}}]}})
    return children


def validate(item: Dict[str, Any]) -> Dict[str, str]:
    missing = [k for k in REQUIRED_FIELDS if not str(item.get(k) or "").strip()]
    if missing:
        raise ReportError(f"缺必填字段: {missing}")
    date = str(item["日期"]).strip()
    try:
        datetime.datetime.strptime(date, "%Y-%m-%d")
    except ValueError as e:
        raise ReportError(f"日期 {date!r} 不符合 YYYY-MM-DD: {e}")
    clean = {k: str(item[k]).strip() for k in REQUIRED_FIELDS}
    return clean


# ---------- 定位与幂等 ----------

def locate_date_section(blocks: List[Dict[str, Any]], date_str: str) -> Optional[Tuple[int, int]]:
    """在块列表里定位日期节。返回 (heading索引, 节尾索引(不含))；找不到返回 None。

    节 = 该 heading2（或 heading1）日期标题起，到下一个同级/更高级标题或文档尾。
    """
    target = date_heading_text(date_str)
    byid = {b.get("block_id"): b for b in blocks}
    root = next((b for b in blocks if b.get("block_type") == 1), None)
    if root is None:
        return None
    kids = root.get("children") or []
    start = None
    for i, bid in enumerate(kids):
        b = byid.get(bid) or {}
        if b.get("block_type") in (3, 4) and block_text(b).strip() == target:
            start = i
            break
    if start is None:
        return None
    end = len(kids)
    for j in range(start + 1, len(kids)):
        b = byid.get(kids[j]) or {}
        if b.get("block_type") in (3, 4):  # 下一个标题 = 上一节结束
            end = j
            break
    return (start, end)


# ---------- dry-run 预览 ----------

def preview(item: Dict[str, str], exists: bool) -> str:
    lines = [f"[dry-run] 将{'替换' if exists else '追加'}日期节：{date_heading_text(item['日期'])}"]
    for b in build_blocks(item):
        lines.append("  " + block_text(b)[:76] + ("…" if len(block_text(b)) > 76 else ""))
    lines.append("加 --apply 真写")
    return "\n".join(lines)


# ---------- 写入 ----------

def upsert(tok: str, item: Dict[str, str], *, apply: bool) -> Dict[str, Any]:
    item = validate(item)
    blocks = fetch_blocks(tok)
    loc = locate_date_section(blocks, item["日期"])
    if not apply:
        return {"dry_run": True, "exists": loc is not None,
                "preview": preview(item, loc is not None)}
    root = next(b for b in blocks if b.get("block_type") == 1)
    kids = root.get("children") or []
    # 1) 同日节已存在 → 先删旧节（保证固定段序，不留残留段）
    if loc:
        start, end = loc
        d = _docx(f"/blocks/{DOC_ID}/children/batch_delete", tok,
                  payload={"start_index": start, "end_index": end}, method="DELETE")
        if d.get("code") != 0:
            raise ReportError(f"删旧节失败: {json.dumps(d, ensure_ascii=False)[:250]}")
    # 2) 追加新节到文档末尾（index 缺省 = 末尾）
    d = _docx(f"/blocks/{DOC_ID}/children", tok,
              payload={"children": build_blocks(item), "index": len(kids) if not loc else None},
              method="POST")
    if d.get("code") != 0:
        raise ReportError(f"写入失败: {json.dumps(d, ensure_ascii=False)[:250]}")
    # 3) 回读核对：日期节必须能定位到，且形状符合模版（H2 + 3×(H3板块名+正文)）
    blocks2 = fetch_blocks(tok)
    loc2 = locate_date_section(blocks2, item["日期"])
    if loc2 is None:
        raise ReportError("写入后回读不到日期节 —— 往返不恒等，按失败处理")
    byid = {b.get("block_id"): b for b in blocks2}
    kids2 = next(b for b in blocks2 if b.get("block_type") == 1).get("children") or []
    sect = [byid[bid] for bid in kids2[loc2[0]:loc2[1]]]
    # 形状：H2 + 每板块 (H3 + n 条正文段)；n 与输入行数一致且每条非空
    got_heads = [block_text(b).strip() for b in sect if b.get("block_type") == 5]
    if got_heads != SECTION_ORDER:
        raise ReportError(f"回读板块与模版不符\n heads={got_heads}")
    # 形状：H2 + 每板块 (H3 + n 条正文段)。按「H3 边界」切段核对 ——
    # ★ 别用单个迭代器混着走（首版在这里吃掉下一个 H3，后半全错位，--apply 当场红）。
    body_by_head: Dict[str, List[str]] = {}
    cur: Optional[str] = None
    for b in sect[1:]:  # 跳过 H2
        bt = b.get("block_type")
        if bt == 5:
            cur = block_text(b).strip()
            body_by_head[cur] = []
        elif bt == 2 and cur is not None:
            body_by_head[cur].append(block_text(b).strip())
    for key in SECTION_ORDER:
        lines = [ln.strip() for ln in item[key].splitlines() if ln.strip()]
        got_lines = body_by_head.get(key)
        if got_lines is None:
            raise ReportError(f"回读缺 H3 板块：{key}")
        if got_lines != lines:
            raise ReportError(f"回读条目与输入不符（{key}）\n got={got_lines}\nwant={lines}")
    empties = [i for i, b in enumerate(sect)
               if b.get("block_type") == 2 and not block_text(b).strip()]
    if empties:
        raise ReportError(f"回读发现空正文段（位置 {empties}）")
    return {"dry_run": False, "action": "replaced" if loc else "appended",
            "date": item["日期"], "blocks": loc2[1] - loc2[0]}


# ---------- 自证（离线，不联网） ----------

def _selftest() -> int:
    failures: List[str] = []

    def ok(name: str, cond: bool, detail: str = "") -> None:
        print(("  ✓ " if cond else "  ✗ ") + name + (f"\n        {detail}" if detail and not cond else ""))
        if not cond:
            failures.append(name)

    sample = {k: f"{k}测试内容" for k in SECTION_ORDER}
    sample["日期"] = "2026-11-05"

    # T1 模版：4 必填（日期+三板块）、顺序固定（2026-11-05 委托方定稿）
    ok("T1 必填恰好 4 项", len(REQUIRED_FIELDS) == 4 and REQUIRED_FIELDS[0] == "日期"
       and len(set(REQUIRED_FIELDS)) == 4)
    ok("T2 板块 3 项固定", len(SECTION_ORDER) == 3 and SECTION_ORDER[0] == "今日进展")

    # T3 标题文本形状（2026-11-05 实际是周四；11-09 是周一 —— 用 datetime 真值断言）
    ok("T3 日期节标题", date_heading_text("2026-11-05") == "2026-11-05（周四）",
       date_heading_text("2026-11-05"))
    ok("T4 跨周正确", date_heading_text("2026-11-09") == "2026-11-09（周一）",
       date_heading_text("2026-11-09"))

    # T5 validate：缺字段/坏日期被拦
    for bad, desc in [({k: v for k, v in sample.items() if k != "没做完的"}, "缺没做完的"),
                      ({**sample, "日期": "2026-13-05"}, "月份越界"),
                      ({**sample, "日期": "bad"}, "非日期")]:
        try:
            validate(bad)
            ok(f"T5 被拦 {desc}", False)
        except ReportError:
            ok(f"T5 被拦 {desc}", True)
    try:
        validate(sample)
        ok("T6 好样本放行", True)
    except ReportError as e:
        ok("T6 好样本放行", False, str(e))

    # T7 build_blocks：形状 = 日期H2 + 3×(板块H3+正文段) = 7 块；板块必须是标题（委托方：
    # 「连基础的标题分层都没有，别人怎么通过目录导航」）
    bs = build_blocks(sample)
    ok("T7 7 块 = H2+3×(H3+段)", len(bs) == 7 and bs[0]["block_type"] == 4)
    ok("T8 板块名是 H3 标题（目录可导航）",
       [bs[i]["block_type"] for i in (1, 3, 5)] == [5, 5, 5]
       and [block_text(bs[i]) for i in (1, 3, 5)] == SECTION_ORDER)
    ok("T9 正文跟在各自 H3 后", [bs[i]["block_type"] for i in (2, 4, 6)] == [2, 2, 2]
       and block_text(bs[2]) == "今日进展测试内容")

    # T10 locate：构造假块树，同日节能找到、异日找不到
    fake = [{"block_id": "root", "block_type": 1, "children": []}]
    built = build_blocks(sample)
    for i, b in enumerate(built):
        fake.append({**b, "block_id": f"b{i}", "parent_id": "root"})
    fake[0]["children"] = [f"b{i}" for i in range(len(built))]
    loc = locate_date_section(fake, "2026-11-05")
    ok("T10 定位同日节", loc == (0, 7), str(loc))
    ok("T11 异日节找不到", locate_date_section(fake, "2026-11-04") is None)

    # T12 节边界：下一个标题截断
    other = build_blocks({**sample, "日期": "2026-11-04"})
    for i, b in enumerate(other):
        fake.append({**b, "block_id": f"c{i}", "parent_id": "root"})
    fake[0]["children"] += [f"c{i}" for i in range(len(other))]
    loc2 = locate_date_section(fake, "2026-11-05")
    ok("T12 节止于下一标题", loc2 == (0, 7), str(loc2))

    # T13 dry-run 零网络：validate/preview/build_blocks 不碰 lp._req
    orig = lp._req
    def bomb(*a, **k):
        raise AssertionError("离线路径发起了网络请求")
    lp._req = bomb
    try:
        validate(sample)
        build_blocks(sample)
        ok("T13 离线路径零网络", True)
    except AssertionError as e:
        ok("T13 离线路径零网络", False, str(e))
    finally:
        lp._req = orig

    print(f"\n自证：{13 - len(failures)}/13 过" + (f" · {len(failures)} 红" if failures else ""))  # noqa: T001
    if failures:
        print("失败项：" + "；".join(failures))
    return 1 if failures else 0


def main(argv: List[str]) -> int:
    ap = argparse.ArgumentParser(add_help=False)
    ap.add_argument("--file", help="日报 JSON（8 字段，见模版）")
    ap.add_argument("--apply", action="store_true", help="真写（默认 dry-run）")
    ap.add_argument("--selftest", action="store_true", help="离线自证")
    ap.add_argument("--list", action="store_true", help="只读：列出文档里现有日期节")
    a = ap.parse_args(argv)
    if a.selftest:
        return _selftest()
    if not a.file and not a.list:
        print(__doc__)
        return 0
    try:
        tok = lp.token()
        title = fetch_doc_title(tok)
        if a.list:
            blocks = fetch_blocks(tok)
            locs = []
            byid = {b.get("block_id"): b for b in blocks}
            root = next((b for b in blocks if b.get("block_type") == 1), None)
            for bid in ((root or {}).get("children") or []):
                b = byid.get(bid) or {}
                if b.get("block_type") in (3, 4):
                    m = DATE_HEADING_RE.match(block_text(b).strip())
                    if m:
                        locs.append(m.group(1))
            print(f"文档「{title}」{DOC_URL} 现有日期节：{locs or '无'}")
            return 0
        with open(a.file, encoding="utf-8") as f:
            item = json.load(f)
        blocks = fetch_blocks(tok)
        loc = locate_date_section(blocks, str(item.get("日期", "")))
        if not a.apply:
            print(preview(validate(item), loc is not None))
            return 0
        r = upsert(tok, item, apply=True)
        print(f"✅ 已{'替换' if r['action'] == 'replaced' else '追加'} {r['date']} "
              f"（{r['blocks']} 个块），回读段序与模版一致\n{DOC_URL}")
        return 0
    except ReportError as e:
        print(f"红：{e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
