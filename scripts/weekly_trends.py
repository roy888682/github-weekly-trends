#!/usr/bin/env python3
"""신규 인기 프로그램 TOP 10 — 매일 보내는 메일.

지난 7일 동안 새로 만들어진 GitHub 공개 저장소를 별(스타) 수 순으로 세우고, 아직 소개하지 않은 10개를 골라
초등학생도 이해할 수 있는 설명, 예제, 인기 이유(추측)를 붙여 보냅니다. 설명 쓰기와 발송은 digest.py 가 합니다.

    python scripts/weekly_trends.py              # 고르기 → 설명 쓰기 → 메일 발송
    python scripts/weekly_trends.py --dry-run    # 시험: 메일 없이 reports/test.md 만 만들기

설정(환경 변수)은 README.md 의 '환경 변수' 표를 참고하세요.
"""

from __future__ import annotations

import re
import sys
from datetime import datetime, timedelta, timezone
from typing import Callable, Iterator, Optional

import digest
from common import log, warn
from digest import KST, TOP_N, WINDOW_DAYS, Candidate, Config
from github_api import github_get, parse_github_time

PAGE = digest.Page(
    sender="GitHub 데일리 트렌드",
    subject=f"[GitHub 데일리 트렌드] {{}} 신규 인기 프로그램 TOP {TOP_N}",
    title=f"오늘의 신규 인기 프로그램 TOP {TOP_N}",
    intro=[f"지난 {WINDOW_DAYS}일 동안 GitHub에 새로 올라온 프로그램 가운데 별(★)을 많이 받은 {TOP_N}개예요. "
           "이미 소개한 프로그램은 빼고 골라서 날마다 새로운 프로그램이 나와요."],
)


# ── 모으기 ───────────────────────────────────────────────────────────────
def build_search_query(since: datetime, until: datetime) -> str:
    """기간 내 생성된 공개·비보관 저장소 검색 쿼리. 포크는 GitHub 검색 기본값으로 제외됩니다."""
    fmt = "%Y-%m-%dT%H:%M:%S+00:00"
    start = since.astimezone(timezone.utc).strftime(fmt)
    end = until.astimezone(timezone.utc).strftime(fmt)
    return f"created:{start}..{end} is:public archived:false"


def iter_candidates(since: datetime, until: datetime, token: str = "",
                    fetch: Callable = github_get, max_pages: int = 5) -> Iterator[dict]:
    """스타 수 내림차순으로 후보 저장소를 한 페이지(100개)씩 가져옵니다. 필요할 때만 다음 페이지를 요청합니다."""
    query = build_search_query(since, until)
    log(f"검색 쿼리: {query}")
    for page in range(1, max_pages + 1):
        data = fetch("/search/repositories",
                     {"q": query, "sort": "stars", "order": "desc", "per_page": 100, "page": page}, token) or {}
        if data.get("incomplete_results"):
            warn("GitHub 검색이 불완전한 결과(incomplete_results)를 반환했습니다. 순위가 일부 달라질 수 있습니다.")
        items = data.get("items") or []
        yield from items
        if len(items) < 100:
            return


# ── 거르기 ───────────────────────────────────────────────────────────────
_CURATED_RE = re.compile(r"\b(curated list|awesome list|list of awesome|collection of awesome|"
                         r"interview questions|cheat ?sheet)\b", re.I)


def exclusion_reason(repo: dict, cfg: Config) -> Optional[str]:
    """'프로그램'이 아닌 저장소(포크, 보관, 코드 없음, 큐레이션 목록, 제외 키워드)를 걸러냅니다."""
    if repo.get("fork"):
        return "포크"
    if repo.get("archived") or repo.get("disabled"):
        return "보관/비활성 저장소"
    if cfg.require_language and not repo.get("language"):
        return "코드 언어 미검출(문서·목록 저장소)"
    name = repo.get("name") or ""
    description = repo.get("description") or ""
    if re.match(r"awesome(?:[-_.]|$)", name, re.I) or _CURATED_RE.search(description):
        return "큐레이션 목록"
    haystack = f"{repo.get('full_name', '')} {description}".lower()
    for keyword in cfg.exclude_keywords:
        if keyword in haystack:
            return f"제외 키워드({keyword})"
    return None


def collect(cfg: Config, now: datetime, fetch: Callable) -> tuple[Iterator[Candidate], Callable]:
    """별 수 순으로 후보를 내놓습니다."""
    def candidates() -> Iterator[Candidate]:
        for repo in iter_candidates(now - timedelta(days=WINDOW_DAYS), now, cfg.github_token, fetch):
            if reason := exclusion_reason(repo, cfg):
                log(f"  - 제외 {repo['full_name']}: {reason}")
                continue
            stars = int(repo.get("stargazers_count") or 0)
            created = parse_github_time(repo["created_at"]).astimezone(KST)
            yield Candidate(repo, stars, [f"별(★) {stars:,}개", f"{created.month}월 {created.day}일에 처음 공개"])

    return candidates(), lambda entries: []


if __name__ == "__main__":
    sys.exit(digest.main(PAGE, collect))
