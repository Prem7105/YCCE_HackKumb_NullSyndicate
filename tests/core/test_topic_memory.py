import unittest

from topic_memory import CapacityExhaustedError, TopicMemory, TopicMemoryError


REQUIRED_THREAD_KEYS = {
    "id",
    "domain",
    "label",
    "revision",
    "last_question",
    "recent",
    "summary",
    "variables",
    "formula",
    "math_request",
    "current_code",
    "code_version",
    "visual_cursor",
    "last_completed_step",
    "learning_ref",
}


class TopicMemoryTests(unittest.TestCase):
    def test_thread_shape_and_public_snapshot(self):
        mem = TopicMemory()
        snap0 = mem.public_snapshot()
        self.assertEqual(snap0, {"revision": 1, "active_id": None, "threads": []})
        self.assertIsNone(mem.active())
        self.assertIsNone(mem.get("missing"))

        t1 = mem.create(domain="circuits", label="Ohm's law")
        self.assertTrue(REQUIRED_THREAD_KEYS.issubset(t1.keys()))
        self.assertEqual(t1["domain"], "circuits")
        self.assertEqual(t1["label"], "Ohm's law")
        self.assertEqual(t1["revision"], 1)
        self.assertEqual(t1["code_version"], 0)
        self.assertEqual(t1["recent"], [])
        self.assertEqual(t1["variables"], {})

        snap1 = mem.public_snapshot()
        self.assertEqual(snap1["revision"], 2)
        self.assertEqual(snap1["active_id"], t1["id"])
        self.assertEqual(
            snap1["threads"],
            [{"id": t1["id"], "label": "Ohm's law", "domain": "circuits"}],
        )
        self.assertEqual(set(snap1["threads"][0].keys()), {"id", "label", "domain"})

    def test_student_session_isolation(self):
        student_a = TopicMemory()
        student_b = TopicMemory()
        ta = student_a.create("circuits", "Circuit A")
        student_a.update(
            ta["id"],
            variables={"V": {"value": 12, "unit": "volt"}},
            formula="V = I * R",
        )
        self.assertIsNone(student_b.active())
        self.assertEqual(student_b.public_snapshot()["threads"], [])
        tb = student_b.create("circuits", "Circuit B")
        student_b.update(tb["id"], variables={"V": {"value": 24, "unit": "volt"}})
        self.assertEqual(student_a.active()["variables"]["V"]["value"], 12)
        self.assertEqual(student_b.active()["variables"]["V"]["value"], 24)

    def test_same_subject_two_problems_and_switch_back(self):
        mem = TopicMemory()
        c1 = mem.create("circuits", "Circuit 1")
        mem.update(
            c1["id"],
            last_question="Explain Ohm's law",
            variables={"V": {"value": 12, "unit": "volt"}, "R": {"value": 4, "unit": "ohm"}},
            formula="V = I * R",
            math_request={"operation": "calculate", "target": "I"},
        )
        c2 = mem.create("circuits", "Circuit 2")
        mem.update(
            c2["id"],
            last_question="Series circuit 24V and 8 ohms",
            variables={"V": {"value": 24, "unit": "volt"}, "R": {"value": 8, "unit": "ohm"}},
            formula="R_eq = R1 + R2",
        )
        self.assertEqual(len(mem.public_snapshot()["threads"]), 2)
        restored = mem.select(c1["id"])
        self.assertEqual(restored["variables"]["V"]["value"], 12)
        self.assertEqual(restored["formula"], "V = I * R")
        self.assertEqual(mem.get(c2["id"])["variables"]["V"]["value"], 24)

    def test_lru_eviction_and_read_only_lookups(self):
        mem = TopicMemory(max_threads=3)
        t1 = mem.create("circuits", "T1")
        t2 = mem.create("graph", "T2")
        t3 = mem.create("algebra", "T3")

        # Reading t1 must not alter LRU order; t1 remains oldest and gets evicted.
        _ = mem.get(t1["id"])
        _ = mem.active()
        _ = mem.public_snapshot()
        t4 = mem.create("ml", "T4")
        self.assertIsNone(mem.get(t1["id"]))
        self.assertIsNotNone(mem.get(t2["id"]))
        self.assertEqual(mem.active()["id"], t4["id"])

        # Selecting t2 promotes it to MRU so t3 becomes LRU and gets evicted next.
        mem.select(t2["id"])
        t5 = mem.create("signals", "T5")
        self.assertIsNotNone(mem.get(t2["id"]))
        self.assertIsNone(mem.get(t3["id"]))
        self.assertEqual(mem.active()["id"], t5["id"])

    def test_protected_threads_and_capacity_exhaustion(self):
        mem = TopicMemory(max_threads=2)
        t1 = mem.create("circuits", "Active protected")
        mem.update(t1["id"], in_flight=True)
        t2 = mem.create("graph", "Pending clarification")
        mem.update(t2["id"], pending_clarification={"query": "node", "choices": []})
        mem.select(t1["id"])

        # Both threads are protected (t1 is active + in_flight, t2 has pending_clarification).
        self.assertFalse(mem.has_capacity())
        with self.assertRaises(CapacityExhaustedError):
            mem.create("ml", "Should fail")
        self.assertIsNotNone(mem.get(t1["id"]))
        self.assertIsNotNone(mem.get(t2["id"]))

        # Clearing protection on t2 allows eviction of t2 while preserving active t1.
        mem.update(t2["id"], pending_clarification=None)
        mem.select(t1["id"])
        self.assertTrue(mem.has_capacity())
        t3 = mem.create("calculus", "C1")
        self.assertIsNotNone(mem.get(t1["id"]))
        self.assertIsNone(mem.get(t2["id"]))
        self.assertEqual(mem.active()["id"], t3["id"])

    def test_protected_learning_ref_eviction_and_private_key_stripping(self):
        mem = TopicMemory(max_threads=2)
        t1 = mem.create("circuits", "Viva thread")
        mem.update(
            t1["id"],
            learning_ref={
                "id": "1:1",
                "mode": "viva",
                "status": "pending",
                "prompt": "Find current",
                "rubric": "SECRET_RUBRIC",
                "hint": "SECRET_HINT",
                "expected": {"value": 3, "unit": "ampere"},
                "transfer_misconception": "SECRET",
            },
        )
        t2 = mem.create("graph", "Idle graph")
        # t2 is active, t1 is LRU but has pending learning_ref -> t2 cannot be evicted if t2 is active!
        # Select t1, then make t2 unprotected; actually let's add t3 while t1 is LRU pending and t2 is active.
        mem.select(t1["id"])  # now t1 is active+pending, t2 is idle LRU
        t3 = mem.create("ml", "ML")
        self.assertIsNotNone(mem.get(t1["id"]))
        self.assertIsNone(mem.get(t2["id"]))

        ref = mem.get(t1["id"])["learning_ref"]
        self.assertEqual(ref["id"], "1:1")
        self.assertNotIn("rubric", ref)
        self.assertNotIn("hint", ref)
        self.assertNotIn("expected", ref)
        self.assertNotIn("transfer_misconception", ref)
        self.assertEqual(t3["domain"], "ml")

    def test_invalid_thread_ids_and_stale_revision_checks(self):
        mem = TopicMemory()
        t1 = mem.create("circuits", "C1")
        self.assertIsNone(mem.get(None))
        self.assertIsNone(mem.get(123))
        self.assertIsNone(mem.get("t999"))
        with self.assertRaises(ValueError):
            mem.select("t999")
        with self.assertRaises(ValueError):
            mem.select("")
        with self.assertRaises(ValueError):
            mem.update("t999", formula="V=IR")

        updated = mem.update(t1["id"], expected_revision=1, formula="V=IR")
        self.assertEqual(updated["revision"], 2)
        with self.assertRaises(ValueError):
            mem.update(t1["id"], expected_revision=1, formula="P=VI")

    def test_reset_clears_state_and_prevents_stale_id_reuse(self):
        mem = TopicMemory()
        t1 = mem.create("circuits", "Ohm")
        mem.update(t1["id"], interrupted=[{"turn": 1, "text": "Cut explanation"}])
        rev_before = mem.public_snapshot()["revision"]
        mem.reset()
        snap = mem.public_snapshot()
        self.assertIsNone(snap["active_id"])
        self.assertEqual(snap["threads"], [])
        self.assertGreater(snap["revision"], rev_before)
        self.assertIsNone(mem.active())
        self.assertIsNone(mem.get(t1["id"]))
        with self.assertRaises(ValueError):
            mem.select(t1["id"])
        t_new = mem.create("graph", "New")
        self.assertNotEqual(t_new["id"], t1["id"])

    def test_code_version_recent_bounds_and_interrupted_preservation(self):
        mem = TopicMemory()
        t1 = mem.create("complexity", "Binary search")
        code_v1 = {"title": "Python binary search", "language": "python", "lines": ["def bs(a, x):", "    return -1"], "line": 1}
        u1 = mem.update(t1["id"], current_code=code_v1)
        self.assertEqual(u1["code_version"], 1)
        self.assertEqual(u1["code_language"], "python")

        code_v2 = {"title": "Python binary search", "language": "python", "lines": ["def bs(a, x):", "    lo = 0", "    return lo"], "line": 2}
        u2 = mem.update(t1["id"], current_code=code_v2)
        self.assertEqual(u2["code_version"], 2)

        u3 = mem.update(
            t1["id"],
            recent=[
                {"question": "Q1", "answer": "A1"},
                {"question": "Q2", "answer": "A2"},
                {"question": "Q3", "answer": "A3"},
            ],
            interrupted=[{"turn": 4, "clause": 1, "text": "Partial step"}],
        )
        self.assertEqual([r["question"] for r in u3["recent"]], ["Q2", "Q3"])
        self.assertEqual(len(u3["interrupted"]), 1)

    def test_immutable_returned_snapshots(self):
        mem = TopicMemory()
        t1 = mem.create("circuits", "Circuit A")
        mem.update(
            t1["id"],
            variables={"V": {"value": 12, "unit": "volt"}},
            recent=[{"question": "Q1", "answer": "A1"}],
            summary={"concept": "Ohm's law", "points": ["V=IR"]},
            current_code={"title": "Code", "lines": ["x = 1"]},
        )
        snap = mem.active()
        snap["variables"]["V"]["value"] = 999
        snap["recent"].append({"question": "INJECTED"})
        snap["summary"]["points"].append("MUTATED")
        snap["current_code"]["lines"].append("import os")

        fresh = mem.get(t1["id"])
        self.assertEqual(fresh["variables"]["V"]["value"], 12)
        self.assertEqual(len(fresh["recent"]), 1)
        self.assertEqual(fresh["summary"]["points"], ["V=IR"])
        self.assertEqual(fresh["current_code"]["lines"], ["x = 1"])

        pub = mem.public_snapshot()
        pub["threads"].append({"id": "fake", "label": "fake", "domain": "ml"})
        self.assertEqual(len(mem.public_snapshot()["threads"]), 1)

    def test_forbidden_secrets_audio_and_byte_limits(self):
        mem = TopicMemory(max_threads=6, max_bytes=2048)
        t1 = mem.create("circuits", "Secure")
        for bad_kwargs in [
            {"api_key": "sk-123"},
            {"speaker_embedding": [0.1, 0.2]},
            {"raw_mic": b"\x00\x01"},
            {"variables": {"pcm": b"\x00\x01"}},
            {"summary": {"token": "secret"}},
        ]:
            with self.assertRaises(TopicMemoryError):
                mem.update(t1["id"], **bad_kwargs)

        # Oversized single thread payload exceeding total max_bytes fails gracefully.
        big_lines = [f"x_{i} = " + ("a" * 160) for i in range(24)]
        with self.assertRaises(CapacityExhaustedError):
            mem.update(t1["id"], current_code={"title": "Huge", "lines": big_lines})

        # Unrelated fields remain intact after failed update.
        self.assertIsNone(mem.get(t1["id"])["current_code"])


if __name__ == "__main__":
    unittest.main()
