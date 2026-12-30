"""weekly_trends.py 단위 테스트 — 후보를 모으고 거르는 부분과 워크플로 설정을 검증합니다.

    python -m unittest discover -s tests -v
"""

from __future__ import annotations

import unittest
from datetime import datetime, timedelta, timezone

from helpers import ROOT, quiet

import digest
import weekly_trends as wt

NOW = datetime(2026, 12, 1, 18, 0, tzinfo=timezone.utc)  # = 2026-12-02(수) 03:00 KST


def make_repo(i: int, **overrides) -> dict:
    owner = overrides.pop("owner", f"owner{i}")
    name = overrides.pop("name", f"tool-{i}")
    return {"full_name": f"{owner}/{name}", "name": name, "html_url": f"https://github.com/{owner}/{name}",
            "description": f"A fast command line tool number {i} that automates boring tasks.", "language": "Python",
            "stargazers_count": 5000 - i * 10, "created_at": "2026-11-30T16:00:00Z", "homepage": "",
            "fork": False, "archived": False, "disabled": False, **overrides}


def fake_fetch(repos: list[dict]):
    calls: list[str] = []

    def fetch(path, params=None, token="", **kwargs):
        calls.append(path)
        page = params["page"]
        return {"incomplete_results": False, "items": repos[(page - 1) * 100: page * 100]}

    fetch.calls = calls
    return fetch


class SearchTests(unittest.TestCase):
    def test_query_covers_last_seven_days_in_utc(self):
        self.assertEqual(wt.build_search_query(NOW - timedelta(days=7), NOW),
                         "created:2026-11-24T18:00:00+00:00..2026-12-01T18:00:00+00:00 is:public archived:false")

    def test_iter_candidates_requests_next_page_only_when_needed(self):
        fetch = fake_fetch([make_repo(i) for i in range(150)])
        with quiet():
            self.assertEqual(len(list(wt.iter_candidates(NOW - timedelta(days=7), NOW, fetch=fetch))), 150)
        self.assertEqual(len(fetch.calls), 2)


class CollectTests(unittest.TestCase):
    def test_non_programs_are_dropped_and_star_order_is_kept(self):
        repos = [make_repo(0, fork=True), make_repo(1, archived=True), make_repo(2, language=None),
                 make_repo(3, name="awesome-agents"), make_repo(4, description="A curated list of agent resources."),
                 make_repo(5, description="An awesome CLI for logs"), make_repo(6)]
        with quiet():
            candidates, notes = wt.collect(digest.Config(), NOW, fake_fetch(repos))
            candidates = list(candidates)
        self.assertEqual([c.repo["full_name"] for c in candidates], ["owner5/tool-5", "owner6/tool-6"])
        self.assertEqual(candidates[0].score, 4950)
        self.assertEqual(candidates[0].meta, ["별(★) 4,950개", "12월 1일에 처음 공개"])   # 한국 날짜 기준
        self.assertEqual(notes([]), [])

    def test_exclude_keywords(self):
        cfg = digest.Config(exclude_keywords=("proxy",))
        self.assertIsNotNone(wt.exclusion_reason(make_repo(1, description="Free proxy node list"), cfg))
        self.assertIsNone(wt.exclusion_reason(make_repo(2), cfg))

    def test_subject(self):
        self.assertEqual(wt.PAGE.subject.format("2026-12-02"), "[GitHub 데일리 트렌드] 2026-12-02 신규 인기 프로그램 TOP 10")


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        self.text = (ROOT / ".github" / "workflows" / "weekly-trends.yml").read_text(encoding="utf-8")

    def test_wakes_every_hour_and_starts_at_three(self):
        self.assertRegex(self.text, r"(?m)^\s*- cron: '\d+ \* \* \* \*'")
        self.assertIn("START: '03:00'", self.text)
        self.assertEqual(digest.SCHEDULE_LABEL, "매일 오전 3시(KST)")

    def test_report_is_saved_before_the_mail_goes_out(self):
        save, send = self.text.index("git push"), self.text.index("--send")
        self.assertLess(save, send)

    def test_triggers_and_secrets(self):
        for needed in ("workflow_dispatch:", "data/run-now.txt"):
            self.assertIn(needed, self.text)
        for secret in ("MAIL_FROM", "MAIL_TO", "GMAIL_APP_PASSWORD", "GEMINI_API_KEY"):
            self.assertIn(f"secrets.{secret}", self.text)


if __name__ == "__main__":
    unittest.main()
