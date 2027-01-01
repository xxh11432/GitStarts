"""Chat 对话链路并发压测：TTFT（首字 delta）/ 总耗时分位数 / 错误率 / 静默降级率 / 429 计数。

参考同目录 `load_match.py`，面向 `/ai/chat/stream` SSE 接口（Wave 1 W1-3）：

    # 离线 Mock 并发自检（零外部网络与付费 API 调用）
    cd llm-service
    uv run python -m tests.eval.load_chat --mode mock --concurrency 2 --requests 20

    # 预发布 / 容器内真实压测（直连 llm-service 8081，绕过 Nginx /ai/ 限流）
    cd llm-service
    uv run python -m tests.eval.load_chat \
        --mode live \
        --base-url http://127.0.0.1:8081 \
        --concurrency 2 \
        --requests 40 \
        --out /tmp/chat-load-summary.json \
        --report /tmp/chat-load-report.md

指标口径：
- TTFT（首字延迟）= 请求发出到客户端收到第一个非空 `event: delta` 文本块的耗时（ms）。
- 首事件延迟 = 请求发出到收到第一个 SSE 事件（通常为 `meta`）的耗时（ms）。
- 总耗时 = 请求发出到 SSE 流完整结束的耗时（ms）。
- 静默降级（Silent Degradation）= HTTP 200 且无 SSE `error` 事件，但出现以下任一情形：
  1) 回复命中兜底降级文案（`FALLBACK_TEXT` / `PARTIAL_FALLBACK_SUFFIX` / `TOOL_BUDGET_TEXT`）；
  2) 工具调用失败 `ok=false`；
  3) 流结束但无任何非空 `delta` 输出或缺失 `done` 事件。
- 显式 degraded=true / rerank_degraded=true 单独计入总降级，不重复计入静默降级。
- 有效样本 = 请求成功（`ok=True`）且未发生任何显式/静默降级；延迟分位数仅统计有效样本。
"""

from __future__ import annotations

import argparse
import asyncio
import json
import math
import sys
import time
import uuid
from collections.abc import AsyncIterator, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any, Literal

import httpx

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from app.graphs.chat_graph import FALLBACK_TEXT, PARTIAL_FALLBACK_SUFFIX, TOOL_BUDGET_TEXT

LoadMode = Literal["mock", "live"]

LLM_SERVICE_DIR = Path(__file__).resolve().parents[2]
DEFAULT_DATASET_PATH = LLM_SERVICE_DIR / "tests" / "eval" / "chat_eval.jsonl"

_DEGRADED_TEXT_MARKERS: tuple[str, ...] = (
    FALLBACK_TEXT,
    PARTIAL_FALLBACK_SUFFIX.strip(),
    TOOL_BUDGET_TEXT,
    "语义检索不可用，已降级为关键词检索",
)


@dataclass(frozen=True)
class LoadPromptCase:
    case_id: str
    messages: tuple[dict[str, str], ...]


@dataclass
class ChatLoadResult:
    stage: str
    case_id: str
    user_id: int
    turn_id: str
    ok: bool = False
    status: int = 0
    error: str = ""
    error_code: str = ""
    ttfb_ms: int = 0
    first_event_ms: int = 0
    ttft_ms: int = 0
    done_ms: int = 0
    total_ms: int = 0
    server_took_ms: int = 0
    tokens_in: int = 0
    tokens_out: int = 0
    tool_calls: int = 0
    tool_failures: int = 0
    refs_count: int = 0
    done_received: bool = False
    explicit_degraded: bool = False
    degraded: bool = False
    silent_degraded: bool = False
    rate_limited_429: bool = False
    answer_text: str = ""
    events: list[str] = field(default_factory=list)


def ms_since(started: float) -> int:
    return max(1, int((time.perf_counter() - started) * 1000))


def percentile(values: Sequence[float | int], p: float) -> float:
    """线性插值分位数（0.0 <= p <= 1.0）；空序列返回 0.0。"""
    if not 0.0 <= p <= 1.0:
        raise ValueError(f"Percentile p must be within [0.0, 1.0], got {p}")
    if not values:
        return 0.0
    ordered = sorted(float(v) for v in values)
    if len(ordered) == 1:
        return ordered[0]
    rank = (len(ordered) - 1) * p
    low = math.floor(rank)
    high = math.ceil(rank)
    if low == high:
        return ordered[low]
    return ordered[low] + (ordered[high] - ordered[low]) * (rank - low)


def distribution(values: Sequence[int | float]) -> dict[str, float | int]:
    """计算样本分布统计（count / min / avg / p50 / p95 / p99 / max）。"""
    clean = [float(value) for value in values if value is not None and float(value) > 0]
    if not clean:
        return {
            "count": 0,
            "min": 0.0,
            "avg": 0.0,
            "p50": 0.0,
            "p95": 0.0,
            "p99": 0.0,
            "max": 0.0,
        }
    return {
        "count": len(clean),
        "min": round(min(clean), 1),
        "avg": round(sum(clean) / len(clean), 1),
        "p50": round(percentile(clean, 0.50), 1),
        "p95": round(percentile(clean, 0.95), 1),
        "p99": round(percentile(clean, 0.99), 1),
        "max": round(max(clean), 1),
    }


def is_silent_degradation(result: ChatLoadResult) -> bool:
    """判定 HTTP 200 无显式 error 事件下的静默降级。"""
    if result.status != 200 or bool(result.error):
        return False
    if result.explicit_degraded:
        return False
    if result.tool_failures > 0:
        return True
    if not result.done_received:
        return True
    stripped = result.answer_text.strip()
    if not stripped:
        return True
    return any(marker and marker in stripped for marker in _DEGRADED_TEXT_MARKERS)


def load_prompt_cases(path: Path) -> list[LoadPromptCase]:
    """支持多轮 `chat_eval.jsonl`（取首轮）与单轮 `dataset40*.jsonl`。"""
    cases: list[LoadPromptCase] = []
    with path.open(encoding="utf-8") as handle:
        for raw_line in handle:
            line = raw_line.strip()
            if not line:
                continue
            raw = json.loads(line)
            case_id = str(raw["id"])
            if isinstance(raw.get("turns"), list) and raw["turns"]:
                first_user = str(raw["turns"][0].get("user") or "").strip()
                messages = ({"role": "user", "content": first_user},)
            else:
                text = str(raw.get("text") or raw.get("query") or "").strip()
                messages = ({"role": "user", "content": text},)
            if messages[0]["content"]:
                cases.append(LoadPromptCase(case_id=case_id, messages=messages))
    if not cases:
        raise SystemExit(f"压测数据集为空：{path}")
    return cases


class _MockSseStream(httpx.AsyncByteStream):
    def __init__(
        self,
        frames: list[tuple[float, str]],
        on_close: Any = None,
    ) -> None:
        self._frames = frames
        self._on_close = on_close
        self._closed = False

    async def __aiter__(self) -> AsyncIterator[bytes]:
        try:
            for delay_s, payload in self._frames:
                if delay_s > 0:
                    await asyncio.sleep(delay_s)
                yield payload.encode("utf-8")
        finally:
            await self.aclose()

    async def aclose(self) -> None:
        if not self._closed:
            self._closed = True
            if self._on_close is not None:
                self._on_close()


class MockChatSseTransport(httpx.AsyncBaseTransport):
    """离线压测传输层：模拟真实 `/ai/chat/stream` SSE 事件时序与并发上限（429 / 静默降级）。"""

    def __init__(
        self,
        *,
        ttft_ms: int = 18,
        stream_ms: int = 24,
        upstream_concurrency_limit: int = 0,
        over_limit_behavior: Literal["429", "silent_degrade"] = "silent_degrade",
    ) -> None:
        self._ttft_s = max(0.001, ttft_ms / 1000.0)
        self._stream_s = max(0.001, stream_ms / 1000.0)
        self._upstream_limit = max(0, upstream_concurrency_limit)
        self._over_limit_behavior = over_limit_behavior
        self._in_flight = 0

    @staticmethod
    def _sse(event: str, data: Mapping[str, Any]) -> str:
        return f"event: {event}\ndata: {json.dumps(dict(data), ensure_ascii=False)}\n\n"

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        if not request.headers.get("x-user-id"):
            return httpx.Response(
                status_code=401,
                json={"code": "unauthorized", "message": "请先登录"},
            )

        self._in_flight += 1
        over_limit = self._upstream_limit > 0 and self._in_flight > self._upstream_limit

        def _release() -> None:
            self._in_flight = max(0, self._in_flight - 1)

        if over_limit and self._over_limit_behavior == "429":
            _release()
            return httpx.Response(
                status_code=429,
                json={"code": "rate_limited", "message": "upstream RPM exceeded"},
            )

        half_ttft = self._ttft_s / 2.0
        half_stream = self._stream_s / 2.0
        took_ms = int((self._ttft_s + self._stream_s) * 1000)

        if over_limit and self._over_limit_behavior == "silent_degrade":
            frames = [
                (0.001, self._sse("meta", {"conversationId": 101, "requestId": "mock-req"})),
                (half_ttft, self._sse("status", {"stage": "thinking"})),
                (half_ttft, self._sse("delta", {"text": FALLBACK_TEXT})),
                (
                    half_stream,
                    self._sse(
                        "done",
                        {
                            "conversationId": 101,
                            "tookMs": took_ms,
                            "tokensIn": 0,
                            "tokensOut": 0,
                            "refs": 0,
                        },
                    ),
                ),
            ]
        else:
            frames = [
                (0.001, self._sse("meta", {"conversationId": 101, "requestId": "mock-req"})),
                (half_ttft * 0.5, self._sse("status", {"stage": "thinking"})),
                (
                    half_ttft * 0.5,
                    self._sse("tool", {"name": "search_repos", "ok": True, "tookMs": 6}),
                ),
                (
                    0.0,
                    self._sse(
                        "repos",
                        {
                            "items": [
                                {"fullName": "henrygd/beszel", "license": "MIT", "stars": 11000}
                            ]
                        },
                    ),
                ),
                (half_ttft, self._sse("delta", {"text": "推荐轻量监控方案 `henrygd/beszel`"})),
                (half_stream, self._sse("delta", {"text": "（MIT 协议，支持 Docker 部署）。"})),
                (
                    half_stream,
                    self._sse(
                        "done",
                        {
                            "conversationId": 101,
                            "tookMs": took_ms,
                            "tokensIn": 240,
                            "tokensOut": 48,
                            "refs": 1,
                        },
                    ),
                ),
            ]

        return httpx.Response(
            status_code=200,
            headers={"content-type": "text/event-stream"},
            stream=_MockSseStream(frames, on_close=_release),
        )


async def one_chat_request(
    client: httpx.AsyncClient,
    *,
    stage: str,
    case: LoadPromptCase,
    user_id: int,
    read_timeout: float,
) -> ChatLoadResult:
    turn_id = f"load-{stage}-{user_id}-{uuid.uuid4().hex[:8]}"
    result = ChatLoadResult(
        stage=stage,
        case_id=case.case_id,
        user_id=user_id,
        turn_id=turn_id,
    )
    payload = {
        "turnId": turn_id,
        "messages": list(case.messages),
    }
    headers = {
        "X-User-Id": str(user_id),
        "Accept": "text/event-stream",
    }
    started = time.perf_counter()
    delta_parts: list[str] = []

    try:
        async with (
            asyncio.timeout(read_timeout + 30.0),
            client.stream(
                "POST",
                "/ai/chat/stream",
                json=payload,
                headers=headers,
                timeout=httpx.Timeout(
                    connect=10.0,
                    read=read_timeout,
                    write=10.0,
                    pool=10.0,
                ),
            ) as response,
        ):
            result.ttfb_ms = ms_since(started)
            result.status = response.status_code
            if response.status_code == 429:
                result.rate_limited_429 = True
            if response.status_code != 200:
                body = await response.aread()
                try:
                    err_json = json.loads(body.decode("utf-8", errors="replace"))
                    if isinstance(err_json, Mapping):
                        result.error_code = str(err_json.get("code") or "")
                except ValueError:
                    result.error_code = "invalid_error_response"
                result.error = f"HTTP {response.status_code} {result.error_code}".strip()
                return result

            event = ""
            async for raw_line in response.aiter_lines():
                line = raw_line.strip()
                if not line:
                    event = ""
                    continue
                if line.startswith("event:"):
                    event = line[6:].strip()
                    result.events.append(event)
                    if not result.first_event_ms:
                        result.first_event_ms = ms_since(started)
                    continue
                if not line.startswith("data:"):
                    continue
                try:
                    data = json.loads(line[5:].strip())
                except ValueError:
                    continue
                if not isinstance(data, Mapping):
                    continue

                if data.get("degraded") is True or data.get("rerank_degraded") is True:
                    result.explicit_degraded = True

                if event == "tool":
                    result.tool_calls += 1
                    if not bool(data.get("ok", True)):
                        result.tool_failures += 1
                elif event == "repos":
                    items = data.get("items")
                    if isinstance(items, list):
                        result.refs_count = len(items)
                elif event == "delta":
                    text = str(data.get("text") or "")
                    if text:
                        if text.strip() and not result.ttft_ms:
                            result.ttft_ms = ms_since(started)
                        delta_parts.append(text)
                elif event == "done":
                    result.done_received = True
                    result.done_ms = ms_since(started)
                    result.server_took_ms = int(data.get("tookMs") or 0)
                    result.tokens_in = int(data.get("tokensIn") or 0)
                    result.tokens_out = int(data.get("tokensOut") or 0)
                    if not result.refs_count:
                        result.refs_count = int(data.get("refs") or 0)
                elif event == "error":
                    result.error_code = str(data.get("code") or "error")
                    result.error = result.error_code
                    if result.error_code in {"rate_limited", "quota_exceeded"}:
                        result.rate_limited_429 = True

    except Exception as exc:  # noqa: BLE001 - 压测须记录所有网络与超时异常
        result.error = type(exc).__name__
    finally:
        result.total_ms = ms_since(started)
        result.answer_text = "".join(delta_parts)
        result.silent_degraded = is_silent_degradation(result)
        result.degraded = result.explicit_degraded or result.silent_degraded
        result.ok = (
            result.status == 200
            and not result.error
            and result.done_received
            and bool(result.answer_text.strip())
        )

    return result


async def run_stage(
    stage: str,
    concurrency: int,
    requests: int,
    cases: Sequence[LoadPromptCase],
    *,
    base_url: str,
    user_base: int,
    read_timeout: float,
    transport: httpx.AsyncBaseTransport | None = None,
) -> list[ChatLoadResult]:
    results: list[ChatLoadResult] = []
    queue: asyncio.Queue[int] = asyncio.Queue()
    for idx in range(requests):
        queue.put_nowait(idx)

    limits = httpx.Limits(
        max_connections=max(4, concurrency + 2),
        max_keepalive_connections=max(2, concurrency),
    )
    async with httpx.AsyncClient(
        base_url=base_url,
        limits=limits,
        transport=transport,
    ) as client:

        async def _worker() -> None:
            while True:
                try:
                    index = queue.get_nowait()
                except asyncio.QueueEmpty:
                    return
                case = cases[index % len(cases)]
                user_id = user_base + index
                res = await one_chat_request(
                    client,
                    stage=stage,
                    case=case,
                    user_id=user_id,
                    read_timeout=read_timeout,
                )
                results.append(res)
                tag = "SILENT_DEG" if res.silent_degraded else ("OK" if res.ok else "FAIL")
                print(
                    f"[{stage}] {index + 1}/{requests} {case.case_id} {tag} "
                    f"status={res.status} ttft={res.ttft_ms}ms total={res.total_ms}ms "
                    f"err={res.error[:80]}",
                    flush=True,
                )

        await asyncio.gather(*[_worker() for _ in range(max(1, concurrency))])
    return results


def summarize_stage(
    stage: str,
    concurrency: int,
    results: Sequence[ChatLoadResult],
) -> dict[str, Any]:
    total_count = len(results)
    ok_items = [item for item in results if item.ok]
    failed_items = [item for item in results if not item.ok]
    silent_deg_items = [item for item in results if item.silent_degraded]
    degraded_items = [item for item in results if item.degraded]
    rate_limited_count = sum(1 for item in results if item.rate_limited_429)
    valid_items = [item for item in ok_items if not item.degraded]

    return {
        "stage": stage,
        "concurrency": concurrency,
        "requests": total_count,
        "success": len(ok_items),
        "valid": len(valid_items),
        "failed": len(failed_items),
        "errorRate": round(len(failed_items) / max(total_count, 1), 4),
        "silentDegradedCount": len(silent_deg_items),
        "silentDegradedRate": round(len(silent_deg_items) / max(total_count, 1), 4),
        "degradedCount": len(degraded_items),
        "rateLimit429Count": rate_limited_count,
        "ttfb": distribution([item.ttfb_ms for item in valid_items]),
        "firstEvent": distribution([item.first_event_ms for item in valid_items]),
        "ttft": distribution([item.ttft_ms for item in valid_items]),
        "total": distribution([item.total_ms for item in valid_items]),
        "serverTook": distribution([item.server_took_ms for item in valid_items]),
        "statusCodes": sorted({item.status for item in results}),
        "errors": [
            {"case": item.case_id, "status": item.status, "error": item.error}
            for item in failed_items[:10]
        ],
        "silentDegradedCases": [item.case_id for item in silent_deg_items[:10]],
    }


def render_report(summary: Mapping[str, Any]) -> str:
    mode = str(summary["mode"])
    stages = list(summary.get("stages") or [])
    mode_desc = (
        "离线 Mock SSE 传输层自检（未连接真实外部服务）"
        if mode == "mock"
        else f"真实在线服务 `{summary['baseUrl']}`"
    )
    lines: list[str] = [
        "# Chat 对话链路并发压测报告",
        "",
        f"- 日期：{summary['date']}",
        f"- 代码版本：`{summary['commit']}`",
        f"- 运行模式：`{mode}`（{mode_desc}）",
        f"- 数据集：`{summary['dataset']}`",
        "",
    ]
    if mode == "mock":
        lines.extend(
            [
                "> **评测纪律声明（AGENT.md §10）**：本次运行使用 `--mode mock` 内存模拟传输层，",
                (
                    "> 仅用于验证并发采样、SSE TTFT 解析、429 与静默降级统计算法，"
                    "**非真实线上延迟指标**。"
                ),
                "",
            ]
        )

    lines.extend(["## 1. 结论摘要", ""])
    for st in stages:
        lines.append(
            f"- `{st['stage']}`（并发 {st['concurrency']}，请求 {st['requests']}，"
            f"有效 {st['valid']}，失败 {st['failed']}，错误率 **{st['errorRate']:.1%}**，"
            f"静默降级 {st['silentDegradedCount']} / **{st['silentDegradedRate']:.1%}**，"
            f"429 计数 {st['rateLimit429Count']}，总 degraded {st['degradedCount']}）："
            f"TTFT P50 **{st['ttft']['p50']:.0f} ms** / P95 **{st['ttft']['p95']:.0f} ms**；"
            f"总耗时 P50 **{st['total']['p50']:.0f} ms** / P95 **{st['total']['p95']:.0f} ms**。"
        )

    lines.extend(
        [
            "",
            "## 2. 分位数与降级统计表",
            "",
            "| 档位 | 并发 | 请求 | 有效 | 错误率 | 静默降级率 | 429数 | degraded数 "
            "| TTFT P50 | TTFT P95 | 总耗时 P50 | 总耗时 P95 | 总耗时 P99 |",
            "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: "
            "| ---: | ---: | ---: | ---: | ---: |",
        ]
    )
    for st in stages:
        lines.append(
            f"| {st['stage']} | {st['concurrency']} | {st['requests']} | {st['valid']} | "
            f"{st['errorRate']:.1%} | {st['silentDegradedRate']:.1%} | "
            f"{st['rateLimit429Count']} | {st['degradedCount']} | "
            f"{st['ttft']['p50']:.0f} | {st['ttft']['p95']:.0f} | "
            f"{st['total']['p50']:.0f} | {st['total']['p95']:.0f} | {st['total']['p99']:.0f} |"
        )

    lines.extend(["", "## 3. 错误与静默降级样本", ""])
    for st in stages:
        if st["errors"]:
            lines.append(f"- `{st['stage']}` 请求失败样例：")
            for err in st["errors"]:
                lines.append(
                    f"  - `{err['case']}` → HTTP {err['status']} / {str(err['error'])[:160]}"
                )
        else:
            lines.append(f"- `{st['stage']}` 无显式失败请求。")
        if st["silentDegradedCases"]:
            joined = "、".join(f"`{cid}`" for cid in st["silentDegradedCases"])
            lines.append(f"- `{st['stage']}` 静默降级样例：{joined}")
    lines.append("")
    return "\n".join(lines)


def _parse_stage_specs(args: argparse.Namespace) -> list[tuple[str, int, int]]:
    if args.stages:
        specs: list[tuple[str, int, int]] = []
        for raw in str(args.stages).split(","):
            name, conc, reqs = raw.strip().split(":")
            if int(conc) < 1 or int(reqs) < 1:
                raise SystemExit("并发与请求数必须为正整数")
            specs.append((name, int(conc), int(reqs)))
        return specs
    if args.requests < 1:
        raise SystemExit("--requests 必须为正整数")
    conc = args.concurrency
    reqs = args.requests
    return [(f"chat_c{conc}", conc, reqs)]


async def main_async(args: argparse.Namespace) -> dict[str, Any]:
    cases = load_prompt_cases(Path(args.dataset))
    stage_specs = _parse_stage_specs(args)

    transport: httpx.AsyncBaseTransport | None = None
    if args.mode == "mock":
        transport = MockChatSseTransport(
            ttft_ms=args.mock_ttft_ms,
            stream_ms=args.mock_stream_ms,
            upstream_concurrency_limit=args.mock_upstream_limit,
            over_limit_behavior=args.mock_over_limit,
        )

    all_results: list[ChatLoadResult] = []
    stage_summaries: list[dict[str, Any]] = []
    user_offset = 0

    for stage_name, concurrency, req_count in stage_specs:
        print(
            f"=== stage {stage_name}: mode={args.mode} "
            f"concurrency={concurrency} requests={req_count}",
            flush=True,
        )
        results = await run_stage(
            stage_name,
            concurrency,
            req_count,
            cases,
            base_url=args.base_url,
            user_base=args.user_base + user_offset,
            read_timeout=args.read_timeout,
            transport=transport,
        )
        user_offset += max(1, req_count) * 10
        if stage_name != "warmup":
            stage_summaries.append(summarize_stage(stage_name, concurrency, results))
        all_results.extend(results)

    summary: dict[str, Any] = {
        "date": args.date,
        "commit": args.commit,
        "mode": args.mode,
        "baseUrl": str(
            httpx.URL(args.base_url).copy_with(username=None, password=None, query=None)
        ),
        "dataset": str(args.dataset),
        "userBase": args.user_base,
        "stages": stage_summaries,
        "results": [
            {
                "stage": item.stage,
                "caseId": item.case_id,
                "userId": item.user_id,
                "ok": item.ok,
                "status": item.status,
                "ttfbMs": item.ttfb_ms,
                "firstEventMs": item.first_event_ms,
                "ttftMs": item.ttft_ms,
                "totalMs": item.total_ms,
                "serverTookMs": item.server_took_ms,
                "tokensIn": item.tokens_in,
                "tokensOut": item.tokens_out,
                "toolCalls": item.tool_calls,
                "toolFailures": item.tool_failures,
                "refsCount": item.refs_count,
                "degraded": item.degraded,
                "silentDegraded": item.silent_degraded,
                "rateLimited429": item.rate_limited_429,
                "error": item.error,
            }
            for item in all_results
        ],
    }

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")

    report_path = Path(args.report)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(render_report(summary), encoding="utf-8")
    print(f"summary written to {out_path}", flush=True)
    print(f"report written to {report_path}", flush=True)
    return summary


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Chat 对话链路并发压测")
    parser.add_argument(
        "--base-url",
        "--base",
        dest="base_url",
        default="http://127.0.0.1:8081",
        help="llm-service 基础地址（默认 http://127.0.0.1:8081）",
    )
    parser.add_argument(
        "--mode",
        choices=("mock", "live"),
        default="mock",
        help="mock=离线内存 SSE 自检；live=压测真实 llm-service",
    )
    parser.add_argument(
        "--concurrency",
        type=int,
        default=2,
        choices=(2, 3),
        help="并发度（推荐验证 2 与 3）",
    )
    parser.add_argument(
        "--requests",
        type=int,
        default=20,
        help="总请求数 N",
    )
    parser.add_argument(
        "--stages",
        default="",
        help="可选多档位覆盖（如 warmup:1:2,c2:2:40,c3:3:20）；留空则使用 --concurrency/--requests",
    )
    parser.add_argument(
        "--dataset",
        default=str(DEFAULT_DATASET_PATH),
        help="压测输入 JSONL（支持 chat_eval.jsonl 或 dataset40-optimized.jsonl）",
    )
    parser.add_argument("--user-base", type=int, default=910000, help="虚拟用户 ID 起始值")
    parser.add_argument("--read-timeout", type=float, default=120.0, help="单请求读超时（秒）")
    parser.add_argument("--mock-ttft-ms", type=int, default=18, help="mock 模式模拟首字延迟(ms)")
    parser.add_argument("--mock-stream-ms", type=int, default=24, help="mock 模式模拟流式生成(ms)")
    parser.add_argument(
        "--mock-upstream-limit",
        type=int,
        default=0,
        help="mock 模式模拟上游并发阈值（0 表示不限流；设为 2 可验证并发 3 降级检测）",
    )
    parser.add_argument(
        "--mock-over-limit", choices=("429", "silent_degrade"), default="silent_degrade"
    )
    parser.add_argument("--out", default="/tmp/chat-load-summary.json", help="JSON 结果输出路径")
    parser.add_argument("--report", default="/tmp/chat-load-report.md", help="Markdown 报告路径")
    parser.add_argument("--commit", default="HEAD", help="被测代码版本标识")
    parser.add_argument("--date", default=date.today().isoformat(), help="压测日期")
    return parser


def main() -> None:
    parser = build_arg_parser()
    args = parser.parse_args()
    asyncio.run(main_async(args))


if __name__ == "__main__":
    main()
