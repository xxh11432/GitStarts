"""Student catalog routing shared by lexical search, semantic retrieval and chat."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

_LEARN = re.compile(
    r"学习|练手|源码|本地(?:运行|部署|启动)|部署到本地|毕设|毕业设计|简历|复现|入门|二开|"
    r"\b(?:learn(?:ing)?|practice|beginner|starter|boilerplate|source code|"
    r"capstone|portfolio|run locally|local deployment|tutorial)\b",
    re.I | re.ASCII,
)
_SKILL = re.compile(
    r"技能包|技能库|\b(?:skills?|claude[ -]?code|codex|mcp|coding[ -]?harness)\b",
    re.I | re.ASCII,
)
_FRONTIER = re.compile(
    r"高星|高\s*stars?|前沿|行业标杆|\b(?:frontier|high[ -]star(?:red)?)\b", re.I | re.ASCII
)
_GROWTH = re.compile(r"增长|增速|增量|涨星|新增|涨幅|\b(?:growth|velocity)\b", re.I | re.ASCII)
_HOT = re.compile(
    r"本[周月].{0,8}(?:热|火)|最近.{0,6}(?:火|热)|热榜|热门|"
    r"\b(?:trending|hot|hottest)\b",
    re.I | re.ASCII,
)
_MONTH = re.compile(r"本月|这个月|近(?:一月|30天)|\bmonth(?:ly)?\b", re.I | re.ASCII)
_TRACKS = {
    "fullstack": r"全栈|前后端分离|\b(?:full[ -]?stack|next[. -]?js)\b",
    "agent": r"智能体|检索增强|\b(?:agents?|rag|langgraph|langchain|tool calling|ollama)\b",
    "backend": r"后端|高并发|即时通讯|秒杀|"
    r"\b(?:backend|spring[ -]?boot|go|golang|rbac|im|fastapi)\b",
}
_EXCLUDED_SKILL = re.compile(r"cursor[\s._/-]*rules?|dify[\s._/-]*(?:workflows?|工作流)", re.I)
_AWESOME = re.compile(r"(?:^|[/_. -])awesome(?:$|[/_. -])", re.I)


def docker_compose(repo: dict[str, Any]) -> bool | None:
    value = repo.get("hasDockerCompose")
    if value is None:
        value = (repo.get("localSignals") or {}).get("hasDockerCompose")
    return value


@dataclass(frozen=True)
class CatalogIntent:
    pool_type: str | None = None
    track: str | None = None
    difficulty: str | None = None
    has_docker_compose: bool | None = None
    in_catalog: bool | None = None
    rank_type: str | None = None

    def backend_params(self, catalog_only: bool) -> dict[str, Any]:
        params = {
            "pool_type": self.pool_type,
            "track": self.track,
            "difficulty": self.difficulty,
            "has_docker_compose": self.has_docker_compose,
            "in_catalog": True if catalog_only else self.in_catalog,
        }
        return {key: value for key, value in params.items() if value is not None}

    def vector_params(self) -> dict[str, Any]:
        return {
            "pool_types": [self.pool_type] if self.pool_type else None,
            "tracks": [self.track] if self.track else None,
            "difficulties": [self.difficulty] if self.difficulty else None,
            "has_docker_compose": self.has_docker_compose,
        }

    def accepts(self, repo: dict[str, Any]) -> bool:
        """Reject explicit mismatches, tolerating missing fields on legacy repos."""
        if repo.get("inCatalog") is False or self.in_catalog is False:
            return False
        if self.pool_type and repo.get("poolType") not in (None, self.pool_type):
            return False
        if (
            self.track
            and repo.get("track") not in (None, self.track)
            and self.track not in (repo.get("tracks") or [])
        ):
            return False
        if self.difficulty and repo.get("difficulty") not in (None, self.difficulty):
            return False
        if self.has_docker_compose is not None and docker_compose(repo) not in (
            None,
            self.has_docker_compose,
        ):
            return False
        pool = self.pool_type or repo.get("poolType")
        if pool in ("learnable", "skill"):
            name = str(repo.get("fullName") or "")
            topics = " ".join(map(str, repo.get("topics") or []))
            if _AWESOME.search(name) or _AWESOME.search(topics):
                return False
            if pool == "skill" and _EXCLUDED_SKILL.search(
                f"{name} {topics} {repo.get('description') or ''} {repo.get('skillKind') or ''}"
            ):
                return False
        return True


def detect_intent(query: str, arguments: dict[str, Any] | None = None) -> CatalogIntent:
    args = arguments or {}
    pool = args.get("poolType")
    track = args.get("track")
    rank = None
    if not pool:
        if _SKILL.search(query):
            pool = "skill"
        elif _LEARN.search(query) or track:
            pool = "learnable"
        elif _FRONTIER.search(query):
            pool = "frontier"
    if pool == "frontier":
        rank = "frontier_growth" if _GROWTH.search(query) else "frontier"
    elif _HOT.search(query):
        if pool == "skill":
            rank = "skill_hot"
        else:
            # Featured learnable/skill rows also appear on the trending boards.
            rank = "trending_monthly" if _MONTH.search(query) else "trending_weekly"
    if pool == "learnable" and not track:
        track = next((k for k, v in _TRACKS.items() if re.search(v, query, re.I | re.ASCII)), None)
    return CatalogIntent(
        pool_type=pool,
        track=track,
        difficulty=args.get("difficulty"),
        has_docker_compose=args.get("hasDockerCompose"),
        in_catalog=args.get("inCatalog"),
        rank_type=rank,
    )
