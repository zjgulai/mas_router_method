#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""mas_router_method/tools/lark_progress.py — Main 日报工具的飞书请求/凭据底座

从 audit_multi_content/tools/lark_progress.py 抽出 _req / token 两个函数，
去掉多维表格部分（本仓用不到）。凭据换成 Main 应用（cli_aa68b5b3f8799cf6），
仓外 0600 文件，与守衡的 shouheng-lark.json 同一目录同一形状。
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from typing import Any, Dict, Optional

BASE_URL = "https://open.feishu.cn/open-apis"
CRED = os.path.expanduser("~/.dsh/credentials/main-lark.json")


class TableError(RuntimeError):
    """飞书返回非 0 code，或凭据/网络问题。"""


def _req(url: str, token: Optional[str] = None,
         payload: Any = None, *, method: Optional[str] = None) -> Dict[str, Any]:
    """发一个请求。`method` 不给时：有 payload 就 POST，没有就 GET。"""
    data = json.dumps(payload).encode() if payload is not None else None
    if method is None:
        method = "POST" if data else "GET"
    req = urllib.request.Request(url, data=data, method=method)
    if token:
        req.add_header("Authorization", "Bearer " + token)
    if data:
        req.add_header("Content-Type", "application/json; charset=utf-8")
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.loads(resp.read())
    except urllib.error.HTTPError as exc:
        return {"_http": exc.code, "body": exc.read().decode()[:600]}
    except Exception as exc:  # noqa: BLE001
        return {"_err": "%s: %s" % (type(exc).__name__, exc)}


def token() -> str:
    if not os.path.exists(CRED):
        raise TableError(
            "凭据不存在：%s（仓外 0600；本工具不读别的路径）" % CRED)
    cred = json.load(open(CRED))
    got = _req(BASE_URL + "/auth/v3/tenant_access_token/internal", None,
               {"app_id": cred["app_id"], "app_secret": cred["app_secret"]})
    if got.get("code") != 0:
        raise TableError("取 token 失败：%r" % (got,))
    return got["tenant_access_token"]
