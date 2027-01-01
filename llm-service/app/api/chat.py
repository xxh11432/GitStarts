from __future__ import annotations

import asyncio
import hashlib
import json
import time
import uuid
from collections.abc import AsyncIterator
from contextlib import suppress
from typing import Any

import structlog
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, StreamingResponse
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage
from langchain_core.runnables import RunnableBinding

from app.clients.backend import BackendClient, BackendError, QuotaExceededError
from app.clients.llm import LlmNotConfiguredError, build_chat_model
from app.clients.redis import CacheClient
from app.clients.rerank import RerankClient
from app.clients.vector import VectorStore
from app.core.config import Settings, get_settings
from app.graphs.chat_graph import SYSTEM_PROMPT, TIMEOUT_TEXT, ChatRunner
from app.graphs.chat_v2 import ChatV2Executor
from app.graphs.memory import create_checkpointer, thread_id_for
from app.graphs.react_executor import ReactChatExecutor, unwrap_chat_model
from app.graphs.state import ChatState
from app.schemas.chat import ChatRequest
from app.services.embedding import get_embedding_service
from app.services.metrics import report_request_metric
from app.services.persistence import (
    conversation_title,
    persist_conversation,
    persist_message,
)
from app.services.quota import (
    commit_ticket,
    release_ticket,
    settle_on_cancel,
    ticket_from,
)
from app.tools.repo_tools import RepoToolExecutor, build_langchain_tools, build_tool_schemas

logger = structlog.get_logger("chat")
router = APIRouter()

_CHAT_FAILED = "对话生成失败，请稍后重试"
_CONVERSATION_MISSING = "会话不存在或无权访问"


def build_backend(settings: Settings) -> BackendClient:
    return BackendClient(settings)


def build_llm(settings: Settings) -> Any:
    model = build_chat_model(settings)
    return model.bind_tools(build_tool_schemas(settings))


def tool_free_llm(llm: Any) -> Any:
    """剥掉 build_llm 预绑定的 TOOL_SCHEMAS，供工具内部的结构化输出 / 改写调用使用。

    MatchRunner 会直接 ``llm.ainvoke``（英文改写）与 ``with_structured_output``；若传入的是
    ``bind_tools`` 后的 RunnableBinding，模型可能返回 tool_calls 而非文本 / JSON。
    标准 BaseChatModel 走 unwrap_chat_model；非 BaseChatModel 测试替身剥离绑定后原样返回。
    """
    if not isinstance(llm, RunnableBinding):
        return llm
    unwrapped = unwrap_chat_model(llm)
    if isinstance(unwrapped, BaseChatModel) and type(unwrapped).__name__ != "_ScriptedChatModel":
        return unwrapped
    current: Any = llm
    while isinstance(current, RunnableBinding):
        current = current.bound
    return current


@router.post("/chat/stream")
async def chat_stream(request: Request, body: ChatRequest) -> Any:
    settings = get_settings()
    request_id = getattr(request.state, "request_id", "")

    user_id = _user_id(request)
    if user_id is None:
        return JSONResponse(
            status_code=401,
            content={"code": "unauthorized", "message": "请先登录"},
        )

    if not body.messages:
        return JSONResponse(
            status_code=400,
            content={"code": "empty_messages", "message": "消息不能为空"},
        )

    try:
        llm = build_llm(settings)
    except LlmNotConfiguredError:
        logger.warning("llm_not_configured")
        return JSONResponse(
            status_code=503,
            content={"code": "llm_not_configured", "message": "AI 服务尚未配置模型，请联系管理员"},
        )

    backend = build_backend(settings)
    user_text = _last_user_text(body)

    # 扣费前先做会话归属校验：非法 conversationId 不能白扣一次额度
    if body.conversation_id is not None:
        try:
            await backend.get_conversation(body.conversation_id, user_id=user_id)
        except BackendError as exc:
            if exc.status == 404:
                return JSONResponse(
                    status_code=404,
                    content={"code": "conversation_not_found", "message": _CONVERSATION_MISSING},
                )
            logger.warning("chat_conversation_check_failed", error=str(exc))
            return JSONResponse(
                status_code=503,
                content={"code": "backend_unavailable", "message": "服务暂时不可用，请稍后重试"},
            )

    turn_id = body.turn_id or request_id or uuid.uuid4().hex
    fingerprint = hashlib.sha256(user_text.encode("utf-8")).hexdigest()[:32]
    try:
        quota = await backend.reserve_chat_quota(
            user_id,
            client_key=turn_id,
            fingerprint=fingerprint,
            request_id=request_id,
        )
    except QuotaExceededError as exc:
        return JSONResponse(
            status_code=429,
            content={
                "code": exc.code,
                "message": str(exc),
                "used": exc.used,
                "limit": exc.limit,
                "resetAt": exc.reset_at,
            },
        )
    except BackendError as exc:
        logger.warning("quota_reserve_failed", error=str(exc))
        return JSONResponse(
            status_code=503,
            content={"code": "backend_unavailable", "message": "服务暂时不可用，请稍后重试"},
        )

    ticket = ticket_from(quota, user_id=user_id, kind="chat")

    conversation_id = body.conversation_id
    if conversation_id is None:
        conversation_id = await persist_conversation(
            backend,
            user_id=user_id,
            idea_id=body.idea_id,
            title=conversation_title(user_text),
            attempts=settings.chat_persist_retries + 1,
        )

    use_react = settings.chat_graph_engine == "react"
    use_v2 = settings.chat_graph_engine == "v2"
    need_vector = settings.chat_retrieve_enabled or settings.chat_doc_tool_enabled
    vector: VectorStore | None = VectorStore(settings) if need_vector else None
    cache: CacheClient | None = CacheClient(settings) if settings.chat_retrieve_enabled else None
    checkpointer = create_checkpointer(settings) if use_react else None
    embedding = get_embedding_service(settings) if vector is not None else None
    reranker = RerankClient(settings) if settings.chat_retrieve_enabled else None

    raw_llm = tool_free_llm(llm)
    tool_executor = RepoToolExecutor(
        backend,
        settings=settings,
        vector=vector,
        embedding=embedding,
        reranker=reranker,
        cache=cache,
        llm=raw_llm,
        disable_intent_hijack=use_v2,
        user_query=user_text,
        user_id=user_id,
    )

    react_executor = None
    v2_executor = None
    legacy_runner: ChatRunner | None = None
    legacy_state: ChatState | None = None
    if use_react:
        lc_tools = build_langchain_tools(tool_executor, settings)
        react_executor = ReactChatExecutor(
            raw_llm=llm,
            tools=lc_tools,
            settings=settings,
            checkpointer=checkpointer,
            retries=settings.llm_max_retries,
        )
    elif use_v2:
        v2_executor = ChatV2Executor(
            raw_llm=raw_llm,
            tools=tool_executor,
            settings=settings,
            conversation_id=conversation_id,
            request_id=request_id,
        )
    else:
        legacy_state = ChatState(
            messages=_build_legacy_messages(body, settings.chat_history_limit),
            tool_budget=settings.chat_tool_round_limit,
        )
        legacy_runner = ChatRunner(
            llm=llm,
            tools=tool_executor,
            state=legacy_state,
            retries=settings.llm_max_retries,
        )

    executor = react_executor or v2_executor
    thread_id = thread_id_for(conversation_id, user_id=user_id, turn_id=turn_id)
    user_dedup = f"{turn_id}:user"
    assistant_dedup = f"{turn_id}:assistant"

    async def _persist_user() -> None:
        if not body.persist_user:
            return
        await persist_message(
            backend,
            conversation_id=conversation_id,
            user_id=user_id,
            role="user",
            content=user_text,
            attempts=settings.chat_persist_retries + 1,
            dedup_key=user_dedup,
        )

    async def event_source() -> AsyncIterator[str]:
        started = time.perf_counter()
        first_token_ms: int | None = None
        resumed = False
        replay = False
        resume_state: dict[str, Any] | None = None

        if react_executor is not None:
            resumed, replay, resume_state = await react_executor.prepare_resume(
                thread_id=thread_id, turn_id=turn_id
            )

        meta_payload: dict[str, Any] = {
            "conversationId": conversation_id,
            "requestId": request_id,
            "quota": quota,
        }
        if resumed:
            meta_payload["resumed"] = True
            if replay:
                meta_payload["replay"] = True
        yield _sse("meta", meta_payload)

        # 用户消息落库与首轮 LLM 调用并发，降低首包延迟
        user_persist_task = asyncio.create_task(_persist_user())

        failed = False
        status = "ok"
        try:
            async with asyncio.timeout(settings.request_timeout_seconds):
                if react_executor is not None:
                    history = _build_react_messages(body)
                    stream = react_executor.run(
                        history=history,
                        thread_id=thread_id,
                        turn_id=turn_id,
                        resume_state=resume_state,
                    )
                elif v2_executor is not None:
                    stream = v2_executor.run(history=_build_react_messages(body), turn_id=turn_id)
                else:
                    assert legacy_runner is not None
                    stream = legacy_runner.run()

                async for event in stream:
                    # Legacy 文档工具只持久化引用，保持其原有 SSE 序列。
                    if (
                        legacy_state is not None
                        and event.name == "repos"
                        and legacy_state.tool_trace[-1]["name"] == "search_repo_docs"
                    ):
                        continue
                    if event.name == "delta" and first_token_ms is None:
                        first_token_ms = int((time.perf_counter() - started) * 1000)
                    yield _sse(event.name, event.data)
        except TimeoutError:
            failed = True
            status = "timeout"
            logger.warning("chat_timeout", conversation_id=conversation_id)
            yield _sse("error", {"code": "timeout", "message": TIMEOUT_TEXT})
        except asyncio.CancelledError:
            logger.info("chat_cancelled", conversation_id=conversation_id)
            if executor is not None:
                answer_now = executor.answer
                t_in = executor.tokens_in
                t_out = executor.tokens_out
            else:
                assert legacy_runner is not None and legacy_state is not None
                answer_now = legacy_runner.answer
                t_in = legacy_state.tokens_in
                t_out = legacy_state.tokens_out
            await settle_on_cancel(
                backend,
                ticket,
                commit=bool(answer_now.strip()),
                tokens_in=t_in,
                tokens_out=t_out,
                reason="cancelled",
            )
            with suppress(Exception):
                await asyncio.shield(user_persist_task)
            await _close_resources(vector, cache, checkpointer)
            raise
        except Exception as exc:
            failed = True
            status = "error"
            logger.exception("chat_failed", error=type(exc).__name__)
            yield _sse("error", {"code": "chat_failed", "message": _CHAT_FAILED})

        try:
            with suppress(Exception):
                await user_persist_task

            took_ms = int((time.perf_counter() - started) * 1000)
            if executor is not None:
                answer = executor.answer
                tokens_in = executor.tokens_in
                tokens_out = executor.tokens_out
                refs = executor.refs
                tool_trace = executor.tool_trace
                rounds = executor.rounds
                rewritten = executor.rewritten
            else:
                assert legacy_runner is not None and legacy_state is not None
                answer = legacy_runner.answer
                tokens_in = legacy_state.tokens_in
                tokens_out = legacy_state.tokens_out
                refs = legacy_state.refs
                tool_trace = legacy_state.tool_trace
                rounds = len(tool_trace)
                rewritten = False

            logger.info(
                "chat_turn_stats",
                turn_id=turn_id,
                conversation_id=conversation_id,
                rounds=rounds,
                tool_calls=len(tool_trace),
                tool_failures=sum(1 for t in tool_trace if not t.get("ok")),
                resumed=resumed,
                rewritten=rewritten,
                tokens_in=tokens_in,
                tokens_out=tokens_out,
                first_token_ms=first_token_ms,
                took_ms=took_ms,
            )

            await report_request_metric(
                backend,
                kind="chat",
                status=status,
                latency_ms=took_ms,
                tokens_in=tokens_in,
                tokens_out=tokens_out,
            )
            # 有产出（含部分回答）即 commit；完全没产出才归还，避免超时/失败白扣
            if answer.strip():
                await commit_ticket(
                    backend,
                    ticket,
                    tokens_in=tokens_in,
                    tokens_out=tokens_out,
                    request_id=request_id,
                )
            else:
                await release_ticket(backend, ticket, reason=status)

            if not failed:
                yield _sse(
                    "done",
                    {
                        "conversationId": conversation_id,
                        "tookMs": took_ms,
                        "tokensIn": tokens_in,
                        "tokensOut": tokens_out,
                        "refs": len(refs),
                    },
                )

            await persist_message(
                backend,
                conversation_id=conversation_id,
                user_id=user_id,
                role="assistant",
                content=answer,
                attempts=settings.chat_persist_retries + 1,
                tool_trace=tool_trace,
                refs=refs,
                tokens_in=tokens_in or None,
                tokens_out=tokens_out or None,
                dedup_key=assistant_dedup,
            )
        finally:
            await _close_resources(vector, cache, checkpointer)

    return StreamingResponse(
        event_source(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive",
        },
    )


async def _close_resources(
    vector: VectorStore | None,
    cache: CacheClient | None,
    checkpointer: Any,
) -> None:
    if vector is not None:
        with suppress(Exception):
            await vector.close()
    if cache is not None:
        with suppress(Exception):
            await cache.close()
    if checkpointer is not None:
        with suppress(Exception):
            await checkpointer.close()


def _user_id(request: Request) -> int | None:
    raw = request.headers.get("x-user-id")
    if not raw:
        return None
    try:
        return int(raw)
    except ValueError:
        return None


def _build_legacy_messages(body: ChatRequest, history_limit: int) -> list[BaseMessage]:
    trimmed = body.messages[-history_limit:]
    messages: list[BaseMessage] = [SystemMessage(content=SYSTEM_PROMPT)]
    for message in trimmed:
        if message.role == "assistant":
            messages.append(AIMessage(content=message.content))
        else:
            messages.append(HumanMessage(content=message.content))
    return messages


def _build_react_messages(body: ChatRequest) -> list[BaseMessage]:
    messages: list[BaseMessage] = []
    for message in body.messages:
        if message.role == "assistant":
            messages.append(AIMessage(content=message.content))
        else:
            messages.append(HumanMessage(content=message.content))
    return messages


def _last_user_text(body: ChatRequest) -> str:
    for message in reversed(body.messages):
        if message.role == "user":
            return message.content
    return ""


def _sse(event: str, data: dict[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"
