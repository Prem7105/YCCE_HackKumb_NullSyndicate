"""Synthetic v1 tests. Run as a module with --benchmark for the development report."""

import asyncio
import copy
import importlib.util
import json
import math
import os
import subprocess
import sys
import tempfile
import unittest
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Event
from time import perf_counter_ns
from unittest.mock import patch

from stem_rag import _hit, build_index, dense, lexical, rank, retrieve, schema, warmup


def request(query, language="en-IN", **changes):
    return {"v": 1, "query": query, "language": language, "domain_hint": None,
            "explicit_domain": None, "recent_concepts": [], "limit": 2, **changes}


# Independently authored development contrasts. Each row is English, Hindi,
# Marathi and a Romanized/code-mixed paraphrase of the same subject.
CONTRASTS = [
    ("circuits.junction", "node at a resistor", "परिपथ में नोड", "सर्किटमधील नोड", "paripath ka node"),
    ("graph.vertex", "node in BFS", "ग्राफ का नोड", "ग्राफमधील नोड", "graphs madhla node"),
    ("signals.discrete_sample", "audio sample", "सिग्नल का सैंपल", "विविक्त नमुना", "signal madhla sample"),
    ("probability.statistical_sample", "survey sample", "जनसंख्या का नमूना", "यादृच्छिक नमुना", "random namuna"),
    ("algebra.exponent", "power of 3", "घातांक", "पाया आणि घातांक", "ghatank samjhao"),
    ("circuits.electric_power", "battery power", "विद्युत शक्ति", "विजेची शक्ती", "vidyut shakti kya hai"),
    ("signals.signal_power", "mean-square power", "सिग्नल पावर", "सरासरी सिग्नल शक्ती", "signal ki shakti"),
    ("circuits.dc_bias", "diode bias", "फॉरवर्ड बायस", "रिव्हर्स बायस", "diode mein bias"),
    ("ml.model_bias", "bias of a neuron", "मॉडल बायस", "मॉडेल बायस", "model ka bias"),
    ("probability.estimator_bias", "bias of an estimator", "आकलक पक्षपात", "अंदाजक पक्षपात", "statistics mein bias"),
    ("graph.edge_weight", "weight on an edge", "किनारे का भार", "कडेचे वजन", "graph mein vajan"),
    ("ml.model_weight", "neural weight", "फीचर भार", "शिकलेले वेट", "model ka wajan"),
    ("calculus.vector_gradient", "gradient of a scalar field", "ग्रेडियंट सदिश", "आंशिक व्युत्पन्न सदिश", "nabla f sanga"),
    ("ml.loss_gradient", "gradient of training loss", "हानि प्रवणता", "लॉसचा ग्रेडियंट", "loss ka gradient"),
    ("complexity.halving_recurrence", "binary search complexity", "लघुगणकीय समय जटिलता",
     "लॉगरिदमिक काल जटिलता", "halving recurrence kya hai"),
]

AMBIGUOUS = {
    "node": {"junction", "vertex"},
    "sample": {"statistical_sample", "discrete_sample"},
    "power": {"electric_power", "signal_power", "exponent"},
    "bias": {"model_bias", "estimator_bias", "dc_bias"},
    "weight": {"model_weight", "edge_weight"},
    "gradient": {"vector_gradient", "loss_gradient"},
}
MISSES = ("quasar redshift", "weight in newtons", "lymph node", "political power",
          "Laplace transform", "mutual inductance", "मौसम कैसा है", "आजचा दिवस")


def examples():
    for expected, *questions in CONTRASTS:
        for group, locale, query in zip(("en", "hi", "mr", "romanized"),
                                        ("en-IN", "hi-IN", "mr-IN", "hi-IN"), questions):
            yield group, request(query, locale), expected
    for term, senses in AMBIGUOUS.items():
        yield "ambiguous", request("Explain " + term), senses
    for query in MISSES:
        yield "unknown", request(query), None


def correct(result, expected):
    if isinstance(expected, set):
        return result["status"] == "clarify" and {c["sense"] for c in result["choices"]} == expected
    if expected is None:
        return result["status"] == "miss"
    if result["status"] != "resolved":
        return False
    top = result["hits"][0]
    return f"{top['domain']}.{top['sense']}" == expected


class RetrievalTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, AAROH_RAG_MODE="lexical"))

    def test_multilingual_contrasts(self):
        for group, data, expected in examples():
            with self.subTest(group=group, query=data["query"]):
                result = retrieve(data)
                self.assertTrue(correct(result, expected), result)

    def test_contract_fixture_and_domain_override(self):
        data = request("अब graph में node क्या है?", "hi-IN", domain_hint="circuits",
                       explicit_domain="graphs", recent_concepts=["junction"])
        original = copy.deepcopy(data)
        result = retrieve(data)
        self.assertEqual(data, original)
        self.assertEqual(set(result), {"v", "status", "domain", "sense", "hits", "choices",
                                       "method", "corpus_version"})
        self.assertEqual(result["v"], 1)
        self.assertEqual(result["domain"], "graph")
        self.assertEqual(result["sense"], "vertex")
        self.assertEqual(result["choices"], [])
        self.assertIn("शीर्ष", result["hits"][0]["text"])
        self.assertEqual(result, retrieve(dict(data, explicit_domain="graph")))
        self.assertEqual(retrieve(dict(data, query="node"))["sense"], "vertex")
        self.assertEqual(retrieve(request("node", explicit_domain="ml"))["status"], "miss")

    def test_localized_choices_and_soft_hint(self):
        for locale in schema.SUPPORTED_LANGUAGES:
            for term in ("node", "power", "bias"):
                result = retrieve(request(term, locale, domain_hint="circuits"))
                self.assertEqual(result["status"], "clarify")
                self.assertEqual(result["hits"], [])
                self.assertIsNone(result["domain"])
                self.assertIsNone(result["sense"])
                self.assertEqual(result["choices"][0]["domain"], "circuits")
                for choice in result["choices"]:
                    self.assertEqual(set(choice), {"domain", "sense", "label"})
                    if locale != "en-IN":
                        self.assertRegex(choice["label"], r"[\u0900-\u097f]")
        self.assertEqual(retrieve(request("node with edges", domain_hint="circuits"))["sense"], "vertex")
        self.assertEqual(retrieve(request("What is a node?"))["choices"][0]["sense"], "junction")

    def test_language_only_followup_requires_supplied_subject(self):
        for query in ("in Marathi", "मराठीत उदाहरण द्या", "हिंदी में समझाओ", "marathi madhe sanga"):
            data = request(query, "mr-IN", recent_concepts=["vertex"], domain_hint="circuits")
            self.assertIn("शिरोबिंदू", retrieve(data)["hits"][0]["text"])
            self.assertEqual(retrieve(dict(data, recent_concepts=[]))["status"], "miss")
        data = request("explain in Hindi", "hi-IN", recent_concepts=["node"], domain_hint="graphs")
        self.assertEqual(retrieve(data)["sense"], "vertex")
        self.assertEqual(retrieve(dict(data, query="Explain nebulae in Hindi"))["status"], "miss")

    def test_symbols_unit_case_and_incompatible_measurements(self):
        for query, sense in (
            ("  ＢＩＧ－Ｏ    notation ", "asymptotic_upper_bound"), ("∇f", "vector_gradient"),
            ("∇L(θ)", "loss_gradient"), ("x[n]", "discrete_sample"), ("P(A | B)", "conditioned_event_probability"),
            ("O(log n)", "halving_recurrence"), ("f_s < 2·f_max", "spectral_folding"),
            ("sample at 8kHz", "discrete_sample"), ("current २ µA", "electric_current"),
            ("power in dBm", "signal_power"), ("power 5kW", "electric_power"),
            ("अॅलियसिंग", "spectral_folding"), ("a node at 20 mA", "junction"),
            ("P = VI", "electric_power"), ("V=I·R", "linear_resistance_law"),
            ("ΔQ/Δt", "electric_current"), ("power at 10 A and 5 V", "electric_power"),
        ):
            with self.subTest(query=query):
                self.assertEqual(retrieve(request(query))["sense"], sense)
        for query in ("power 5 Hz", "current in MA", "sample at 12 V", "weight in kg", "∇F", "X[n]"):
            with self.subTest(query=query):
                self.assertEqual(retrieve(request(query))["status"], "miss")
        self.assertEqual(retrieve(request("power 3 W"))["status"], "clarify")

    def test_code_mixed_and_noisy_followups_across_domains(self):
        for query, sense in (
            ("BFS node", "vertex"), ("sarkit me nod kya hai", "junction"),
            ("ग्राफमधला node", "vertex"), ("कॅल्क्युलस मध्ये gradient", "vector_gradient"),
            ("model madhla bias", "model_bias"), ("डीसी bias", "dc_bias"),
            ("edge ka weight", "edge_weight"), ("neural ग्रेडियंट", "loss_gradient"),
        ):
            with self.subTest(query=query):
                self.assertEqual(retrieve(request(query, "mr-IN"))["sense"], sense)

    def test_negative_clues_and_unrelated_senses(self):
        for query in ("memory limit", "loan interest amortized cost", "CSS gradient",
                      "power politics", "blood sample", "what is a blockchain node"):
            with self.subTest(query=query):
                self.assertNotEqual(retrieve(request(query))["status"], "resolved")
        for query in ("graph node, not a circuit", "not circuit, graph node", "graph node circuit nahi"):
            self.assertEqual(retrieve(request(query))["sense"], "vertex")
        for query in ("graph node and circuit node", "node in graph or circuit",
                      "edge weight vs model weight", "electrical power and signal power"):
            self.assertEqual(retrieve(request(query))["status"], "clarify")
        for query in ("current account", "pressure gradient", "weight of an object", "node in calculus"):
            self.assertEqual(retrieve(request(query))["status"], "miss")

    def test_every_reviewed_alias_and_public_hit_fields(self):
        cards = schema.load_cards()
        self.assertEqual({c["domain"] for c in cards}, set(schema.CANONICAL_DOMAINS))
        for card in cards:
            for group, aliases in card["aliases"].items():
                locale = "en-IN" if group == "romanized" else group
                for alias in aliases:
                    with self.subTest(card=card["card_id"], alias=alias):
                        result = retrieve(request(alias, locale, limit=1))
                        if result["status"] == "clarify":
                            self.assertEqual({c["sense"] for c in result["choices"]}, AMBIGUOUS[card["concept"]])
                            continue
                        self.assertEqual(len(result["hits"]), 1)
                        hit = result["hits"][0]
                        self.assertEqual(set(hit), {"card_id", "domain", "sense", "text",
                                                   "source_id", "source_label", "source_url"})
                        self.assertEqual(hit["card_id"], card["card_id"])
                        self.assertEqual(hit["source_id"], card["source_id"])
                        self.assertEqual(hit["source_url"], card["source_url"])
                        self.assertIn(card["definition"][locale], hit["text"])
                        self.assertLessEqual(len(hit["text"]), schema.MAX_HIT_TEXT_CHARS)

    def test_invalid_requests_are_empty(self):
        base = request("node")
        invalid = [None, {}, "node", [], *({k: v for k, v in base.items() if k != omit} for omit in base)]
        for field, values in {
            "query": ["", "   ", "\x00node", "x" * 1025, 1, None, ["node"]],
            "language": [None, [], "de-DE"], "limit": [0, 3, 1.0, True],
            "v": [2, True], "domain_hint": ["physics", []], "explicit_domain": [True, "none"],
            "recent_concepts": ["node", ["node"] * 5, [{}], [""]],
        }.items():
            invalid.extend(dict(base, **{field: value}) for value in values)
        for data in invalid:
            with self.subTest(data=data):
                result = retrieve(data)
                self.assertEqual(result["status"], "miss")
                self.assertEqual((result["hits"], result["choices"]), ([], []))
                self.assertIsNone(result["domain"])
                self.assertIsNone(result["sense"])

    def test_corpus_unavailable_and_unsafe_sources_fail_closed(self):
        self.addCleanup(lexical.corpus.cache_clear)
        card = next(c for c in schema.load_cards() if c["sense"] == "vertex")
        for override in ({"source_url": "javascript:alert(1)"}, {"review_status": "draft", "eligible": False},
                         {"source_label": "unsafe\nlabel"}, {"rubric": "private"}):
            lexical.corpus.cache_clear()
            with patch.object(schema, "load_cards", return_value=[dict(card, **override)]):
                self.assertEqual(retrieve(request("vertex"))["status"], "unavailable")
                self.assertEqual(warmup()["method"], "none")
        lexical.corpus.cache_clear()
        with patch.object(schema, "load_cards", return_value=[dict(card, source_url="https://other.invalid/x")]):
            result = retrieve(request("vertex", answer_key="private"))
            self.assertIsNone(result["hits"][0]["source_url"])
            self.assertNotIn("private", str(result))

    def test_warmup_and_off_mode(self):
        os.environ.pop("AAROH_RAG_MODE", None)
        self.assertEqual(warmup(), {"method": "none", "corpus_version": schema.corpus_version()})
        self.assertEqual(retrieve(request("vertex"))["status"], "unavailable")
        with patch.dict(os.environ, AAROH_RAG_MODE="off"):
            self.assertEqual(warmup()["method"], "none")
            self.assertEqual(retrieve(request("vertex"))["status"], "unavailable")

    def test_invalid_modes_fail_closed(self):
        for mode in ("dense", "typo", "", "LEXICAL", " hybrid "):
            with self.subTest(mode=mode), patch.dict(os.environ, AAROH_RAG_MODE=mode):
                result = retrieve(request("vertex"))
                self.assertEqual((result["status"], result["method"]), ("unavailable", "none"))
                self.assertEqual(warmup()["method"], "none")

    def test_rejects_controls_and_preserves_devanagari(self):
        for code in (*range(0x7f, 0xa0), *range(0x202a, 0x202f), *range(0x2066, 0x206a)):
            with self.subTest(code=code):
                result = retrieve(request("ग्राफ नोड" + chr(code), "hi-IN"))
                self.assertEqual((result["status"], result["method"]), ("miss", "none"))
        for locale, query in (("hi-IN", "ग्राफ में नोड"), ("mr-IN", "ग्राफमधील नोड")):
            self.assertEqual(retrieve(request(query, locale))["hits"][0]["card_id"], "graph.vertex.v1")

    def test_audit_regressions(self):
        for query, card_id in (
            ("10 Ω resistor में power कितनी होती है?", "circuits.electric_power.v1"),
            ("circuit mein current kitna hai if 6 C in 2 s", "circuits.electric_current.v1"),
            ("50 Hz वर RLC इम्पीडन्स काय आहे?", "circuits.impedance.v1"),
            ("परिपथातील नोड म्हणजे काय?", "circuits.junction.v1"),
            ("What is a circuit node?", "graph.vertex.v1"),
            ("सांख्यिकीमधील नमुना म्हणजे काय?", "probability.statistical_sample.v1"),
            ("Why is power not measured in watts in algebra?", "algebra.exponent.v1"),
            ("डायक्स्ट्रा मध्ये negative edge weight का चालत नाही?", "graph.dijkstra.v1"),
            ("2000 छात्रों में 100 का नमूना क्या कहलाता है?", "probability.statistical_sample.v1"),
            ("Explain Ohm's law vs impedance", None),
        ):
            with self.subTest(query=query):
                data = request(query)
                if query == "What is a circuit node?":
                    data.update(domain_hint="circuits", explicit_domain="graph", recent_concepts=["junction"])
                result = retrieve(data)
                if card_id:
                    self.assertEqual(result["status"], "resolved")
                    self.assertEqual([hit["card_id"] for hit in result["hits"]], [card_id])
                else:
                    self.assertEqual((result["status"], result["hits"]), ("clarify", []))
                    self.assertEqual({choice["sense"] for choice in result["choices"]},
                                     {"linear_resistance_law", "ac_impedance"})

    def test_calculus_typo_is_scoped_to_the_exact_token(self):
        result = retrieve(request("calculus में derivativ क्या है?", "hi-IN"))
        self.assertEqual(result["status"], "resolved")
        self.assertEqual(result["hits"][0]["card_id"], "calculus.derivative.v1")
        for query in ("financial derivativ", "calculus में derivatix", "calculus में nonderivativ"):
            self.assertEqual(retrieve(request(query))["status"], "miss")

    def test_complete_relations_outrank_their_component_symbols(self):
        for query, expected in (
            ("Explain f_s < 2·f_max aliasing", "signals.aliasing.v1"),
            ("Explain T(n) = T(n/2) + O(1)", "complexity.binary_search_complexity.v1"),
            ("Explain T(n) = T(n / 2) + O(1)", "complexity.binary_search_complexity.v1"),
            ("Explain T(n)", "complexity.time_space.v1"),
            ("Explain f_s", "signals.nyquist_sampling.v1"),
        ):
            with self.subTest(query=query):
                result = retrieve(request(query))
                self.assertEqual(result["status"], "resolved")
                self.assertEqual(result["hits"][0]["card_id"], expected)

    def test_marathi_question_ending_preserves_the_full_phrase(self):
        for query in ("लॉगरिदमिक काल जटिलता", "लॉगरिदमिक काल जटिलता म्हणजे काय?",
                      "लॉगरिदमिक काल जटिलता काय आहे?"):
            result = retrieve(request(query, "mr-IN"))
            self.assertEqual(result["status"], "resolved")
            self.assertEqual(result["hits"][0]["card_id"], "complexity.binary_search_complexity.v1")

    def test_hit_requires_https_and_an_allowed_hostname(self):
        card = schema.load_cards()[0]
        for url in ("https://OPENSTAX.ORG/books/test", "https://openstax.org:443/books/test",
                    "https://openstax.org./books/test"):
            self.assertEqual(_hit(dict(card, source_url=url), "en-IN")["source_url"], url)
        for url in ("http://openstax.org/books/test", "//openstax.org/books/test",
                    "https://openstax.org.evil.example", "https://openstax.org@evil.example",
                    "https://user@openstax.org", "https://openstax.org:444", "https://openstax.org:bogus",
                    "https://[broken", "https://openstax.org\\@evil.example",
                    "https://openstax.org/\npath"):
            self.assertIsNone(_hit(dict(card, source_url=url), "en-IN")["source_url"])

    def test_parameter_units_and_target_units_have_different_roles(self):
        self.assertEqual(retrieve(request("RLC impedance at 60 Hz in ohms"))["sense"], "ac_impedance")
        self.assertEqual(retrieve(request("RLC impedance measured in Hz"))["status"], "miss")
        self.assertEqual(retrieve(request("current from 4 C in 2 s, measured in watts"))["status"], "miss")
        self.assertEqual(retrieve(request("power never expressed in W in algebra"))["sense"], "exponent")
        self.assertEqual(retrieve(request("node at 3 V", explicit_domain="graph"))["status"], "miss")

    def test_no_network_or_providers_on_fresh_import(self):
        code = """
import socket, sys
def deny(*args, **kwargs):
    raise AssertionError("network access")
socket.create_connection = socket.socket = socket.getaddrinfo = deny
from stem_rag import retrieve, warmup
assert warmup()["method"] == "lexical"
assert retrieve(%r)["sense"] == "vertex"
assert not ({"app", "session", "providers", "tutor", "stt", "httpx", "onnxruntime", "tokenizers"} & set(sys.modules))
""" % request("graph node")
        subprocess.run([sys.executable, "-B", "-c", code], check=True, timeout=15)

    def test_concurrent_requests_do_not_share_results_or_state(self):
        data = [request("node", explicit_domain=d) for d in ("graphs", "circuits", None)] * 32
        expected = [retrieve(r) for r in data]
        with ThreadPoolExecutor(max_workers=8) as workers:
            actual = list(workers.map(retrieve, data))
        self.assertEqual(actual, expected)
        actual[0]["hits"][0]["text"] = "mutated"
        actual[2]["choices"].clear()
        self.assertEqual([retrieve(r) for r in data], expected)

    def test_cancelled_caller_cannot_change_a_later_subject(self):
        started, release = Event(), Event()
        analyze = lexical.analyze

        def delayed(query, entries, explicit):
            if query == "circuit node":
                started.set()
                release.wait(5)
            return analyze(query, entries, explicit)

        async def exercise():
            worker = asyncio.create_task(asyncio.to_thread(retrieve, request("circuit node")))
            try:
                self.assertTrue(await asyncio.to_thread(started.wait, 2))
                worker.cancel()
                with self.assertRaises(asyncio.CancelledError):
                    await worker
                self.assertEqual(retrieve(request("graph node"))["sense"], "vertex")
            finally:
                release.set()

        with patch.object(lexical, "analyze", side_effect=delayed):
            asyncio.run(exercise())  # joins the executor, including the late worker
        self.assertEqual(retrieve(request("node"))["status"], "clarify")
        self.assertEqual(retrieve(request("in Marathi"))["status"], "miss")

    def test_phase4_contextual_disambiguation_pairs(self):
        # 1-4: in-corpus contrast pairs (comparisons, domain clues, explicit overrides, prior context)
        for query, expected in (
            ("electrical node vs graph node", {"junction", "vertex"}),
            ("electrical power vs mathematical power", {"electric_power", "exponent"}),
            ("electronic bias vs machine learning bias", {"dc_bias", "model_bias"}),
            ("calculus gradient vs ML gradient", {"vector_gradient", "loss_gradient"}),
        ):
            with self.subTest(comparison=query):
                result = retrieve(request(query))
                self.assertEqual((result["status"], result["hits"]), ("clarify", []))
                self.assertEqual({c["sense"] for c in result["choices"]}, expected)
        for query, expected in (
            ("electronic bias", "dc_bias"),
            ("math power", "exponent"),
            ("electric current in amperes", "electric_current"),
        ):
            with self.subTest(resolved=query):
                result = retrieve(request(query))
                self.assertEqual(result["status"], "resolved")
                self.assertEqual(result["sense"], expected)
        # Phrase clue "mathematical power" must not pull "mathematical gradient" into algebra.
        math_grad = retrieve(request("mathematical gradient"))
        self.assertEqual(math_grad["status"], "clarify")
        self.assertEqual({c["sense"] for c in math_grad["choices"]}, {"vector_gradient", "loss_gradient"})
        # Explicit domain overrides conflicting hint and prior context.
        self.assertEqual(
            retrieve(request("bias", domain_hint="ml", explicit_domain="circuits",
                             recent_concepts=["model_bias"]))["sense"],
            "dc_bias",
        )
        self.assertEqual(
            retrieve(request("bias", domain_hint="circuits", explicit_domain="ml",
                             recent_concepts=["dc_bias"]))["sense"],
            "model_bias",
        )
        # Ambiguous term stays clarify even with prior context (prior only orders choices).
        with_prior = retrieve(request("Explain bias", recent_concepts=["dc_bias"]))
        without_prior = retrieve(request("Explain bias"))
        self.assertEqual(with_prior["status"], "clarify")
        self.assertEqual(without_prior["status"], "clarify")
        self.assertEqual(with_prior["choices"][0]["sense"], "dc_bias")
        # 5: electrical current vs ordinary-language collocations
        for query in ("current affairs", "ocean current", "current president", "current weather",
                      "current year", "current status", "current version", "current price",
                      "current month", "current situation", "current trend", "current temperature"):
            with self.subTest(ordinary_current=query):
                self.assertEqual(retrieve(request(query))["status"], "miss")
        # 6-7: out-of-taxonomy pairs abstain cleanly (no dedicated frequency/function cards).
        for query, explicit in (
            ("What is signal frequency?", None),
            ("What is frequency?", "signals"),
            ("What is statistical frequency in a histogram?", None),
            ("What is frequency?", "probability"),
            ("What is a mathematical function f(x)?", None),
            ("What is a function?", "calculus"),
            ("What is a programming function def foo()?", None),
            ("What is a function?", "complexity"),
        ):
            with self.subTest(out_of_taxonomy=query, explicit=explicit):
                self.assertEqual(retrieve(request(query, explicit_domain=explicit))["status"], "miss")

    def test_phase5_cross_session_isolation_and_timeout(self):
        session_a = request("node", language="mr-IN", domain_hint="circuits",
                            explicit_domain="circuits", recent_concepts=["junction"])
        session_b = request("node", language="hi-IN", domain_hint="graph",
                            explicit_domain="graph", recent_concepts=["vertex"])
        session_c = request("in Marathi", language="mr-IN", recent_concepts=[])
        for _ in range(10):
            res_a = retrieve(session_a)
            res_b = retrieve(session_b)
            res_c = retrieve(session_c)
            self.assertEqual((res_a["domain"], res_a["sense"]), ("circuits", "junction"))
            self.assertEqual((res_b["domain"], res_b["sense"]), ("graph", "vertex"))
            self.assertEqual(res_c["status"], "miss")

        started, release = Event(), Event()
        analyze = lexical.analyze

        def slow_call(query, entries, explicit):
            if query == "slow circuit node":
                started.set()
                release.wait(5)
            return analyze(query, entries, explicit)

        async def exercise_timeout():
            task = asyncio.create_task(asyncio.to_thread(retrieve, request("slow circuit node")))
            try:
                self.assertTrue(await asyncio.to_thread(started.wait, 2))
                with self.assertRaises(asyncio.TimeoutError):
                    await asyncio.wait_for(asyncio.shield(task), timeout=0.05)
                self.assertEqual(retrieve(request("graph node"))["sense"], "vertex")
            finally:
                release.set()
            await task

        with patch.object(lexical, "analyze", side_effect=slow_call):
            asyncio.run(exercise_timeout())

    def test_bounded_typo_and_bm25_generalization(self):
        # OSA distance-1 typo recovery with corroborating evidence
        for query, expected in (
            ("dijksta shortest path algorithm", "graph.dijkstra.v1"),
            ("nyqist samplng theorem", "signals.nyquist_sampling.v1"),
            ("fourire transform spectrum", "signals.fourier_transform.v1"),
            ("amortisd runtime cost", "complexity.amortized_cost.v1"),
            ("polynmial degree and coefficients", "algebra.polynomial.v1"),
        ):
            with self.subTest(typo=query):
                res = retrieve(request(query))
                self.assertEqual(res["status"], "resolved")
                self.assertEqual(res["hits"][0]["card_id"], expected)
        # British/American spelling normalization helper
        self.assertEqual(lexical._normalize_spelling("amortised"), "amortized")
        self.assertEqual(lexical._normalize_spelling("regularisation"), "regularization")
        self.assertTrue(lexical._is_osa_distance_one("fourire", "fourier"))
        self.assertFalse(lexical._is_osa_distance_one("derivatix", "derivative"))
        # BM25 paraphrase fallback with zero-FCR unknown abstention
        for query, expected in (
            ("FIFO queue explores a graph level by level", "graph.breadth_first_search.v1"),
            ("false high frequencies caused by sampling too slowly", "signals.aliasing.v1"),
            ("updating belief about an event after seeing evidence", "probability.bayes_theorem.v1"),
            ("average cost per operation over a sequence of insertions", "complexity.amortized_cost.v1"),
            ("number telling whether a square matrix is invertible", "algebra.determinant.v1"),
            ("voltage equals current times resistance", "circuits.ohms_law.v1"),
        ):
            with self.subTest(paraphrase=query):
                res = retrieve(request(query))
                self.assertEqual(res["status"], "resolved")
                self.assertEqual(res["hits"][0]["card_id"], expected)
        # Hindi paraphrase via stemmed field-weighted BM25
        hi_res = retrieve(request("मॉडल ट्रेनिंग डेटा रट ले तो क्या करें?", "hi-IN"))
        self.assertEqual((hi_res["status"], hi_res["hits"][0]["card_id"]),
                         ("resolved", "ml.overfitting_regularization.v1"))
        # Unknown queries still abstain cleanly
        for query in (
            "Explain photosynthesis in green plants",
            "How do tectonic plates cause earthquakes?",
        ):
            with self.subTest(unknown=query):
                self.assertEqual(retrieve(request(query))["status"], "miss")

    def test_generic_words_and_cross_domain_fuzzy_collisions_do_not_misresolve(self):
        # High-specificity 2-term BM25 recovers rare eponym/typo phrasing
        bayes = retrieve(request("bayesin posterior theorem"))
        self.assertEqual((bayes["status"], bayes["hits"][0]["card_id"]),
                         ("resolved", "probability.bayes_theorem.v1"))
        # First-letter fuzzy collisions ("function" vs "junction") and generic words
        # ("point", "value", "change", "rate", "field") must not misresolve to circuits
        # or override domain evidence.
        for query in (
            "How fast a function changes at a point",
            "change of value at a point",
            "rate of change of a field",
            "sound of a moving car at a point",
            "place in a room with a value",
        ):
            with self.subTest(negative_generic=query):
                res = retrieve(request(query))
                self.assertNotEqual(res["status"], "resolved", res)
        # Single-word generic terms remain ambiguous or miss, never forcing circuits.junction.v1
        for query in ("point", "value", "change", "rate", "field"):
            with self.subTest(bare_generic=query):
                self.assertNotEqual(retrieve(request(query))["status"], "resolved")
        # Generic terms cannot pull an explicit domain query into circuits.junction.v1
        self.assertEqual(
            retrieve(request("How fast a function changes at a point",
                             explicit_domain="circuits"))["status"],
            "miss",
        )
        # Tied multi-term Hindi paraphrase safely abstains instead of guessing
        self.assertEqual(
            retrieve(request("धीमी सैंपलिंग से गलत आवृत्ति क्यों बनती है?", "hi-IN"))["status"],
            "miss",
        )

    def test_cross_domain_safety_all_contrast_pairs_and_context_precedence(self):
        # 1. Resistance: non-electrical/mechanical/medical/social senses abstain across locales
        for locale, query in (
            ("en-IN", "Air resistance in physics"),
            ("en-IN", "How does air resistance affect a falling ball?"),
            ("en-IN", "What is wind resistance on a cyclist?"),
            ("en-IN", "Explain aerodynamic drag and resistance"),
            ("en-IN", "What is antibiotic resistance in bacteria?"),
            ("en-IN", "Explain thermal resistance of insulation"),
            ("en-IN", "corrosion resistance of stainless steel"),
            ("en-IN", "vascular resistance in cardiology"),
            ("hi-IN", "भौतिकी में हवा का प्रतिरोध क्या है?"),
            ("hi-IN", "वायु प्रतिरोध गिरती गेंद पर क्या प्रभाव डालता है?"),
            ("mr-IN", "भौतिकशास्त्रात हवेचा रोध म्हणजे काय?"),
            ("hi-IN", "hawa ka pratirodh kya hota hai"),
            # Mixed-language paraphrase outside existing benchmarks
            ("mr-IN", "falling ball var air resistance kasa kaam karto"),
        ):
            with self.subTest(resistance_negative=query):
                self.assertEqual(retrieve(request(query, locale))["status"], "miss")
        # Soft domain_hint must not force an unsupported physics query into circuits
        self.assertEqual(
            retrieve(request("Air resistance in physics", domain_hint="circuits"))["status"],
            "miss",
        )
        # Positive electrical resistance still resolves accurately
        for query in (
            "What is electrical resistance in ohms?",
            "resistance of a wire in a circuit",
            "What is Ohm's law for a 10 ohm resistor?",
        ):
            with self.subTest(resistance_positive=query):
                res = retrieve(request(query))
                self.assertEqual((res["status"], res["hits"][0]["card_id"]),
                                 ("resolved", "circuits.ohms_law.v1"))

        # 2. Current, 3. Power, 4. Force, 5. Bias, 6. Node, 7. Function, 8. Frequency, 9. Weight, 10. Root
        for locale, query in (
            ("en-IN", "Explain current developments in AI policy"),
            ("en-IN", "Who is the current prime minister?"),
            ("en-IN", "What is the current exchange rate?"),
            ("hi-IN", "समुद्र की धारा कैसे बहती है?"),
            ("mr-IN", "नदीचा प्रवाह आणि धारा म्हणजे काय?"),
            ("mr-IN", "वर्तमान समाचार और चालू घडामोडी"),
            ("en-IN", "Explain muscle power and willpower"),
            ("en-IN", "What is horsepower of a car engine?"),
            ("en-IN", "Explain electrical force between two charges"),
            ("en-IN", "What is Coulomb force between charges?"),
            ("en-IN", "What is mechanical force in newtons?"),
            ("en-IN", "Explain implicit bias in hiring decisions"),
            ("en-IN", "What is selection bias in clinical trials?"),
            ("mr-IN", "समाजातील पक्षपात म्हणजे काय?"),
            ("hi-IN", "समाज में पक्षपात क्या होता है?"),
            ("en-IN", "What is a Kubernetes worker node?"),
            ("en-IN", "Explain a cluster node in Docker Swarm"),
            ("en-IN", "What is a continuous function in calculus?"),
            ("en-IN", "What is a programming function in Python?"),
            ("en-IN", "What is signal frequency in hertz?"),
            ("en-IN", "What is cumulative frequency of exam scores?"),
            ("en-IN", "What is my weight in pounds?"),
            ("en-IN", "Explain weight of a barbell in grams"),
            ("hi-IN", "शरीर का वजन कैसे कम करें?"),
            ("mr-IN", "शरीराचे वजन कमी कसे करावे?"),
            ("en-IN", "What is the square root of 16?"),
            ("en-IN", "What is the root of a binary tree?"),
            ("mr-IN", "झाडाची मुळे आणि पाण्याचे शोषण"),
            ("hi-IN", "पेड़ की जड़ क्या करती है?"),
            ("en-IN", "blood sugar level and limit"),
            ("en-IN", "acid and base reaction in chemistry"),
            ("en-IN", "court order in law"),
        ):
            with self.subTest(cross_domain_negative=query):
                res = retrieve(request(query, locale))
                self.assertEqual(res["status"], "miss", res)

        # Phase 2 context precedence (Contract v1):
        # - soft domain_hint orders choices without suppressing genuine ambiguity
        soft = retrieve(request("What is power?", domain_hint="circuits"))
        self.assertEqual(soft["status"], "clarify")
        self.assertEqual(soft["choices"][0]["domain"], "circuits")
        # - explicit_domain (or confirmed active lesson mapped by M1) resolves deterministically
        hard = retrieve(request("What is power?", explicit_domain="circuits"))
        self.assertEqual((hard["status"], hard["hits"][0]["card_id"]),
                         ("resolved", "circuits.electric_power.v1"))
        # - conflicting new subject evidence overrides soft hint and recent concept
        switched = retrieve(request("What is a node in a graph?", domain_hint="circuits",
                                    recent_concepts=["junction"]))
        self.assertEqual((switched["status"], switched["hits"][0]["card_id"]),
                         ("resolved", "graph.vertex.v1"))


class DenseTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name)
        self.enterContext(patch.dict(os.environ, AAROH_RAG_MODE="hybrid", AAROH_E5_DIR=directory.name))
        self.enterContext(patch.object(dense, "_index", None))
        self.version = schema.corpus_version()
        self.index = dense.index_path(self.path, self.version)
        self.paraphrase = request("exploring a graph outward in concentric rings")

    def test_missing_or_corrupt_assets_keep_deterministic_lexical_results(self):
        for content in (None, b"not a vector archive"):
            if content:
                self.index.write_bytes(content)
            self.assertEqual(warmup(), {"corpus_version": self.version, "method": "lexical"})
            for data in (request("graph node"), request("power"), self.paraphrase):
                with patch.dict(os.environ, AAROH_RAG_MODE="lexical"):
                    expected = retrieve(data)
                self.assertEqual(retrieve(data), expected)

    def test_missing_dependency_and_no_implicit_warmup(self):
        self.index.write_bytes(b"fixture")
        with patch.dict(sys.modules, {"numpy": None}):
            self.assertEqual(warmup()["method"], "lexical")
            self.assertEqual(retrieve(request("graph node"))["method"], "lexical")
        with patch.object(dense, "warmup", side_effect=AssertionError):
            self.assertEqual(retrieve(self.paraphrase)["method"], "lexical")

    def test_dense_only_multilingual_paraphrase_and_confidence_guard(self):
        data = request("मूल्य कसे बदलत जाते हे सांगा", "mr-IN")
        _, evidence = lexical.analyze(data["query"], lexical.corpus()[1])
        self.assertTrue(all(item.overlap < 2 for item in evidence))
        with patch.object(dense, "similarities", return_value={
            "calculus.derivative.v1": .92, "calculus.limit.v1": .80,
        }) as search:
            result = retrieve(data)
            self.assertEqual((result["status"], result["method"]), ("resolved", "hybrid"))
            self.assertEqual(result["hits"][0]["card_id"], "calculus.derivative.v1")
            search.return_value["calculus.limit.v1"] = .91
            self.assertEqual(retrieve(data)["status"], "miss")
            search.return_value = {"calculus.derivative.v1": .3}
            self.assertEqual(retrieve(data)["status"], "miss")

    def test_rrf_ties_and_independent_rank_lists(self):
        ranks = rank._reciprocal_ranks({"a": 4, "b": 4, "c": 1})
        self.assertEqual(ranks, {"a": 1 / 61, "b": 1 / 61, "c": 1 / 63})
        candidates = [
            lexical.Evidence({"card_id": key, "domain": "calculus"}, 0, False, False, False, overlap)
            for key, overlap in (("a", 0), ("b", 5), ("c", 1))
        ]
        # The second semantic result wins when it leads the lexical list.
        result = rank.fuse(candidates, {"a": .95, "b": .91, "c": .85}, None)
        self.assertEqual([card["card_id"] for card in result], ["b"])

    def test_requests_continue_during_optional_warmup(self):
        self.index.touch()
        started, release = Event(), Event()

        def load(*args):
            started.set()
            release.wait(5)
            raise OSError("missing weights")

        with patch.object(dense, "read_vectors", side_effect=load), ThreadPoolExecutor(2) as pool:
            pending = pool.submit(warmup)
            try:
                self.assertTrue(started.wait(2))
                response = pool.submit(retrieve, self.paraphrase).result(timeout=2)
                self.assertEqual(response["method"], "lexical")
                self.assertFalse(pending.done())
            finally:
                release.set()
            self.assertEqual(pending.result()["method"], "lexical")
            self.assertIsNone(dense._index)

    def test_reject_invalid_model_snapshot_and_git_output(self):
        (self.path / "onnx").mkdir()
        (self.path / "onnx/tokenizer.json").write_text("{}")
        with self.assertRaisesRegex(ValueError, "checksum"):
            dense.Encoder(self.path)
        (self.path / ".git").mkdir()
        with self.assertRaisesRegex(ValueError, "outside Git"):
            build_index.build(self.path)

    @unittest.skipUnless(importlib.util.find_spec("numpy"), "optional NumPy unavailable")
    def test_local_index_round_trip_with_synthetic_encoder(self):
        import numpy as np

        cards = schema.load_cards()
        count = len(cards)
        vectors = np.eye(count, 384, dtype=np.float32)
        target = next(i for i, c in enumerate(cards) if c["sense"] == "level_order_traversal")
        passages = []
        queries = []

        def encode(texts):
            if texts[0].startswith("query: "):
                queries.extend(texts)
                return vectors[[target]]
            start = len(passages)
            passages.extend(texts)
            return vectors[start:len(passages)]

        with patch.object(dense, "Encoder") as encoder:
            encoder.return_value.encode.side_effect = encode
            self.assertEqual(build_index.build(self.path), self.index)
            self.assertEqual(build_index.build(self.path), self.index)
            self.assertEqual(len(passages), count)
            self.assertTrue(all(text.startswith("passage: ") for text in passages))
            with self.assertRaisesRegex(ValueError, "Stale"):
                dense.read_vectors(self.index, tuple(c["card_id"] for c in reversed(cards)))
            self.assertEqual(warmup()["method"], "hybrid")
            with patch.dict(os.environ, AAROH_E5_DIR=str(self.path / "unused" / "..")):
                self.assertEqual(warmup()["method"], "hybrid")
                self.assertEqual(retrieve(self.paraphrase)["method"], "hybrid")
            queries.clear()
            self.assertEqual(encoder.call_count, 2)
            self.assertEqual(retrieve(request("vertex"))["method"], "lexical")
            self.assertEqual(retrieve(request("node"))["status"], "clarify")
            result = retrieve(self.paraphrase)
            self.assertEqual(result["method"], "hybrid")
            self.assertEqual(result["sense"], "level_order_traversal")
            self.assertEqual(queries, ["query: " + self.paraphrase["query"]])
            self.assertEqual(retrieve(self.paraphrase | {"explicit_domain": "circuits"})["status"], "miss")
            encoder.return_value.encode.side_effect = lambda _: vectors[[0]]
            self.assertEqual(retrieve(self.paraphrase)["status"], "miss")
            encoder.return_value.encode.side_effect = RuntimeError("inference failed")
            self.assertEqual(retrieve(self.paraphrase)["method"], "lexical")

    @unittest.skipUnless(importlib.util.find_spec("numpy"), "optional NumPy unavailable")
    def test_masked_mean_normalization_and_invalid_vectors(self):
        import numpy as np

        pooled = dense._pool(np.array([[[6, 0], [0, 8], [900, 400]]]), np.array([[1, 1, 0]]))
        np.testing.assert_allclose(pooled, [[0.6, 0.8]])
        for vectors in (np.zeros((1, 384), np.float32), np.full((1, 384), np.nan, np.float32)):
            np.savez(self.index, key=self.index.stem, ids=["card"], vectors=vectors)
            with self.assertRaises(ValueError):
                dense.read_vectors(self.index, ("card",))


def benchmark(fixture_path=None):
    """Measure synchronous calls on synthetic inputs, separately from cold warmup."""
    cases = list(examples())
    if fixture_path:
        fixture = json.loads(Path(fixture_path).read_text(encoding="utf-8"))
        target = fixture["response"]
        cases.append(("kit", fixture["request"], f"{target['domain']}.{target['sense']}"))
        alternatives = {c["sense"] for c in fixture["ambiguous_response"]["choices"]}
        cases.append(("kit", fixture["ambiguous_request"], alternatives))

    start = perf_counter_ns()
    report = warmup()
    report["cold_warmup_ms"] = round((perf_counter_ns() - start) / 1e6, 3)
    reviewed = {card["card_id"]: card for card in schema.load_cards()}
    outcomes = Counter()
    methods = Counter()
    groups = Counter()
    passed = Counter()
    targets = top_correct = wrong_resolved = sourced = 0
    for group, data, expected in cases:
        result = retrieve(data)
        success = correct(result, expected)
        groups[group] += 1
        passed[group] += success
        outcomes[result["status"]] += 1
        methods[result["method"]] += 1
        if isinstance(expected, str):
            targets += 1
            top_correct += success
        if result["status"] == "resolved":
            wrong_resolved += not success
            hit = result["hits"][0]
            card = reviewed[hit["card_id"]]
            sourced += all(hit[key] == card[key] for key in ("source_id", "source_label", "source_url"))

    times = []
    for _ in range(20):
        for _, data, _ in cases:
            start = perf_counter_ns()
            retrieve(data)
            times.append((perf_counter_ns() - start) / 1e6)
    times.sort()
    report.update(
        cases=len(cases), outcomes=outcomes, methods=methods, top_correct=top_correct,
        resolution_targets=targets, wrong_resolved=wrong_resolved, sourced=sourced,
        correct_by_group={key: f"{passed[key]}/{groups[key]}" for key in groups},
        warm_calls=len(times), warm_p50_ms=round(times[math.ceil(len(times) * .50) - 1], 4),
        warm_p95_ms=round(times[math.ceil(len(times) * .95) - 1], 4),
    )
    print(json.dumps(report, indent=2))
    return int(sum(passed.values()) != len(cases))


if __name__ == "__main__":
    if sys.argv[1:2] == ["--benchmark"]:
        sys.exit(benchmark(*sys.argv[2:]))
    unittest.main()
