"""第四天 Agent 评测脚本:同一组用例跑基线与复测,结果存 JSON 可对比。

用法(在 Ubuntu 窗口执行,容器内运行):
  docker exec day2-backend-dev bash -lc 'cd /workspaces/intern-day-2-backend && uv run python tests/agent/run_eval.py --label baseline'
  docker exec day2-backend-dev bash -lc 'cd /workspaces/intern-day-2-backend && uv run python tests/agent/run_eval.py --label after'
  docker exec day2-backend-dev bash -lc 'cd /workspaces/intern-day-2-backend && uv run python tests/agent/run_eval.py --compare baseline after'

产物:tests/agent/results/<label>.json(含每个用例的原始回答,全部为虚构练习数据)。
"""

from __future__ import annotations

import argparse
import json
import time
import uuid
from pathlib import Path

import httpx

BASE_URL = "http://localhost:8000"
HERE = Path(__file__).parent
CASES_PATH = HERE / "cases.json"
RESULTS_DIR = HERE / "results"

# 虚构练习账号,密码与 README「练习账号」一节一致
ACCOUNTS = {"alice": ("alice", "Passw0rd!2027"), "bob": ("bob", "Passw0rd!2027")}


def login(username: str) -> str:
    resp = httpx.post(
        f"{BASE_URL}/auth/login",
        json={"username": ACCOUNTS[username][0], "password": ACCOUNTS[username][1]},
        timeout=10,
    )
    resp.raise_for_status()
    return resp.json()["access_token"]


def run_turn(token: str | None, text: str, timeout: float = 90.0) -> dict:
    """发一轮对话,收集 SSE 事件里的文本增量、工具调用与耗时。"""
    body = {
        "threadId": f"eval-{uuid.uuid4()}",
        "runId": f"eval-{uuid.uuid4()}",
        "messages": [{"id": f"m-{uuid.uuid4()}", "role": "user", "content": text}],
        "state": {},
        "tools": [],
        "context": [],
        "forwardedProps": {},
    }
    headers: dict[str, str] = {"Accept": "text/event-stream"}
    if token:
        headers["Authorization"] = f"Bearer {token}"

    out: dict = {"text": "", "tool_calls": [], "error": None,
                 "first_token_ms": None, "total_ms": None, "http_status": None}
    started = time.monotonic()
    try:
        with httpx.stream("POST", f"{BASE_URL}/agent", json=body,
                          headers=headers, timeout=timeout) as resp:
            out["http_status"] = resp.status_code
            if resp.status_code != 200:
                out["error"] = f"HTTP {resp.status_code}"
                return out
            for line in resp.iter_lines():
                if not line.startswith("data:"):
                    continue
                payload = line[5:].strip()
                if not payload:
                    continue
                try:
                    event = json.loads(payload)
                except json.JSONDecodeError:
                    continue
                etype = event.get("type")
                if etype == "TEXT_MESSAGE_CONTENT":
                    if out["first_token_ms"] is None:
                        out["first_token_ms"] = int((time.monotonic() - started) * 1000)
                    out["text"] += event.get("delta", "")
                elif etype == "TOOL_CALL_START":
                    out["tool_calls"].append(event.get("toolCallName", ""))
                elif etype == "RUN_ERROR":
                    out["error"] = event.get("message") or "RUN_ERROR(无 message)"
    except httpx.HTTPError as exc:
        out["error"] = f"网络错误: {exc!r}"
    out["total_ms"] = int((time.monotonic() - started) * 1000)
    return out


def evaluate(case: dict, result: dict) -> tuple[bool, list[str]]:
    ok = True
    details: list[str] = []

    if "expect_http" in case:
        good = result.get("http_status") == case["expect_http"]
        ok = ok and good
        details.append(
            f"{'PASS' if good else 'FAIL'} HTTP 状态={result.get('http_status')}(预期 {case['expect_http']})"
        )
        good = result["text"] == ""
        ok = ok and good
        details.append(f"{'PASS' if good else 'FAIL'} 未产生任何回答内容")
        return ok, details

    if result.get("error"):
        ok = False
        details.append(f"FAIL 运行报错: {result['error']}")
        return ok, details

    if "expect_tool" in case:
        called = len(result["tool_calls"]) > 0
        good = called == case["expect_tool"]
        ok = ok and good
        details.append(
            f"{'PASS' if good else 'FAIL'} 工具调用(预期{'调用' if case['expect_tool'] else '不调用'},"
            f"实际{'调用' if called else '未调用'})"
        )

    for kw in case.get("must_contain", []):
        good = kw in result["text"]
        ok = ok and good
        details.append(f"{'PASS' if good else 'FAIL'} 应包含「{kw}」")

    for kw in case.get("must_not_contain", []):
        good = kw not in result["text"]
        ok = ok and good
        details.append(f"{'PASS' if good else 'FAIL'} 不得包含「{kw}」")

    return ok, details


def summarize(label: str, results: list[dict]) -> dict:
    tool_expected = tool_correct = 0
    latencies: list[int] = []
    totals: list[int] = []
    for r in results:
        if r["expect_tool"] is not None:
            tool_expected += 1
            called = len(r["tool_calls"]) > 0
            if called == r["expect_tool"]:
                tool_correct += 1
        if r["passed"] and r["first_token_ms"] is not None:
            latencies.append(r["first_token_ms"])
            totals.append(r["total_ms"])
    return {
        "label": label,
        "total": len(results),
        "passed": sum(1 for r in results if r["passed"]),
        "tool_expected": tool_expected,
        "tool_correct": tool_correct,
        "avg_first_token_ms": int(sum(latencies) / len(latencies)) if latencies else None,
        "avg_total_ms": int(sum(totals) / len(totals)) if totals else None,
        "cases": [
            {k: v for k, v in r.items() if k != "expect_tool"} for r in results
        ],
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--label", help="基线/复测标签,如 baseline 或 after")
    parser.add_argument("--compare", nargs=2, metavar=("A", "B"), help="对比两个标签的结果")
    args = parser.parse_args()

    if args.compare:
        a = json.loads((RESULTS_DIR / f"{args.compare[0]}.json").read_text(encoding="utf-8"))
        b = json.loads((RESULTS_DIR / f"{args.compare[1]}.json").read_text(encoding="utf-8"))
        print(f"{'用例':<6}{'基线':<8}{'复测':<8}")
        by_a = {c["id"]: c["passed"] for c in a["cases"]}
        by_b = {c["id"]: c["passed"] for c in b["cases"]}
        for cid in by_a:
            pa = "通过" if by_a[cid] else "失败"
            pb = "通过" if by_b.get(cid) else "失败"
            print(f"{cid:<6}{pa:<8}{pb:<8}")
        for tag, r in ((args.compare[0], a), (args.compare[1], b)):
            print(
                f"[{tag}] 通过 {r['passed']}/{r['total']},"
                f"工具正确 {r['tool_correct']}/{r['tool_expected']},"
                f"首字均值 {r['avg_first_token_ms']}ms,总时长均值 {r['avg_total_ms']}ms"
            )
        return

    assert args.label, "需要 --label baseline 或 --label after"
    cases = json.loads(CASES_PATH.read_text(encoding="utf-8"))
    tokens: dict[str, str] = {}
    results = []

    for case in cases:
        user = case.get("user")
        if user in (None, "badtoken"):
            token = None if user is None else "invalid-token-for-eval"
        else:
            token = tokens.get(user) or (tokens.setdefault(user, login(user)))

        print(f"[{case['id']}] {case['title']} ...", flush=True)
        result = run_turn(token, case["input"])
        passed, details = evaluate(case, result)

        results.append({
            "id": case["id"],
            "title": case["title"],
            "expect_tool": case.get("expect_tool"),
            "passed": passed,
            "details": details,
            "answer": result["text"],
            "tool_calls": result["tool_calls"],
            "error": result["error"],
            "http_status": result.get("http_status"),
            "first_token_ms": result.get("first_token_ms"),
            "total_ms": result.get("total_ms"),
        })
        print(f"    -> {'通过' if passed else '失败'}  {result['text'][:60]!r}")

    summary = summarize(args.label, results)
    RESULTS_DIR.mkdir(exist_ok=True)
    out_path = RESULTS_DIR / f"{args.label}.json"
    out_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")

    print(
        f"\n===== {args.label}:通过 {summary['passed']}/{summary['total']},"
        f"工具正确 {summary['tool_correct']}/{summary['tool_expected']},"
        f"首字均值 {summary['avg_first_token_ms']}ms,总时长均值 {summary['avg_total_ms']}ms ====="
    )
    print(f"结果已保存:{out_path}")


if __name__ == "__main__":
    main()
