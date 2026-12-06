"""Idempotency, session locks, retry/rewind and concurrency isolation."""
from __future__ import annotations

import sys
import threading
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from lexflow.agent import ConsultationAgent
from lexflow.corpus import StatuteCorpus
from lexflow.elements import ElementSchema
from lexflow.llm import NullLLM
from lexflow.memory import MemoryStore

TEXT = "公司把我辞退了，月薪15000元，2026年1月1日解除，入职2022年1月1日，理由是严重违纪"


class TestIdempotency(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.corpus = StatuteCorpus()
        cls.schema = ElementSchema()

    def make(self):
        store = MemoryStore(":memory:")
        self.addCleanup(store.close)
        agent = ConsultationAgent(self.corpus, self.schema, store,
                                  llm=NullLLM(), today="2026-11-27")
        return agent, store

    def test_same_request_id_returns_same_result_without_duplicate_rows(self):
        agent, store = self.make()
        first = agent.handle("s", TEXT, force_memo=True, request_id="req-42")
        turns_after_first = store.next_turn("s") - 1
        facts_after_first = len(store.load("s").facts)
        second = agent.handle("s", TEXT, force_memo=True, request_id="req-42")
        self.assertEqual(second.turn, first.turn)
        self.assertEqual(second.status, first.status)
        self.assertEqual(second.reply, first.reply)
        self.assertEqual(second.request_id, "req-42")
        self.assertEqual(store.next_turn("s") - 1, turns_after_first)
        self.assertEqual(len(store.load("s").facts), facts_after_first)
        user_rows = store.db.execute(
            "SELECT COUNT(*) FROM turns WHERE session='s' AND role='user'").fetchone()[0]
        assistant_rows = store.db.execute(
            "SELECT COUNT(*) FROM turns WHERE session='s' AND role='assistant'").fetchone()[0]
        self.assertEqual((user_rows, assistant_rows), (1, 1))

    def test_new_request_id_advances_the_turn(self):
        agent, _ = self.make()
        first = agent.handle("s", TEXT, force_memo=True, request_id="a")
        second = agent.handle("s", TEXT, force_memo=True, request_id="b")
        self.assertEqual(second.turn, first.turn + 1)

    def test_rewind_then_retry_with_same_request_id_is_not_treated_as_duplicate(self):
        agent, store = self.make()
        store.prepare_request("s", TEXT, force_memo=True)
        first = agent.handle("s", TEXT, force_memo=True, request_id="retry-1")
        retry = store.rewind_request("s")
        replayed = agent.handle("s", retry["text"], force_memo=retry["force_memo"],
                                skip_keys=retry["skip_keys"], request_id="retry-1")
        self.assertEqual(replayed.turn, first.turn)
        self.assertEqual(replayed.status, "answered")
        self.assertEqual(replayed.reply, first.reply)

    def test_concurrent_sessions_keep_turn_numbers_separate(self):
        agent, store = self.make()
        sessions = [f"session-{i}" for i in range(4)]
        rounds = 5
        errors = []

        def worker(session):
            try:
                for i in range(rounds):
                    result = agent.handle(
                        session,
                        f"公司把我辞退了，月薪{15000 + i}元，2026年1月1日解除，"
                        "入职2022年1月1日，理由是严重违纪",
                        force_memo=True, request_id=f"{session}:{i}")
                    if result.turn != i + 1:
                        errors.append((session, i, result.turn))
            except Exception as exc:  # surfaced by the assertion below
                errors.append((session, "exception", repr(exc)))

        threads = [threading.Thread(target=worker, args=(s,)) for s in sessions]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(errors, [])
        for session in sessions:
            turns = [row[0] for row in store.db.execute(
                "SELECT turn FROM turns WHERE session=? AND role='user' ORDER BY rowid",
                (session,)).fetchall()]
            self.assertEqual(turns, list(range(1, rounds + 1)))
            self.assertEqual(store.load(session).session, session)

    def test_session_lock_serializes_one_session(self):
        _, store = self.make()
        order = []

        def worker(name):
            with store.session_lock("s"):
                order.append(f"{name}-enter")
                order.append(f"{name}-exit")

        threads = [threading.Thread(target=worker, args=(name,)) for name in ("a", "b")]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(order[:2], [order[0], order[0].replace("enter", "exit")])


if __name__ == "__main__":
    unittest.main()
