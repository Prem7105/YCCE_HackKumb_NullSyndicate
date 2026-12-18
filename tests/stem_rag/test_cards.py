"""Unit tests for stem_rag reviewed card corpus, schema, and offline validation."""

from __future__ import annotations

import copy
import io
import json
import socket
import sys
import tempfile
import unittest
import urllib.request
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from stem_rag import schema, validate


def _sample_reviewed_card(**overrides) -> dict:
    card = {
        "card_id": "circuits.sample_test.v1",
        "domain": "circuits",
        "concept": "test_concept",
        "sense": "sample_test",
        "sense_label": {
            "en-IN": "Sample circuit card",
            "hi-IN": "नमूना परिपथ कार्ड",
            "mr-IN": "नमुना परिपथ कार्ड",
        },
        "aliases": {
            "en-IN": ["sample circuit", "test circuit term"],
            "hi-IN": ["नमूना परिपथ", "परीक्षण परिपथ"],
            "mr-IN": ["नमुना परिपथ", "चाचणी परिपथ"],
            "romanized": ["namuna paripath", "sample paripath"],
        },
        "symbols": ["V", "I"],
        "definition": {
            "en-IN": "Sample plain-text definition for schema verification in circuits.",
            "hi-IN": "परिपथ सत्यापन के लिए नमूना सरल पाठ परिभाषा।",
            "mr-IN": "परिपथ पडताळणीसाठी नमुना साधा मजकूर व्याख्या.",
        },
        "example": {
            "en-IN": "For 2 A and 5 Ω, voltage is 10 V.",
            "hi-IN": "2 A और 5 Ω के लिए वोल्टेज 10 V है।",
            "mr-IN": "2 A आणि 5 Ω साठी व्होल्टेज 10 V आहे.",
        },
        "exclusions": ["graph", "vertex"],
        "units": ["V", "A", "Ω"],
        "source_id": "openstax-up2-9-4",
        "source_label": "OpenStax University Physics Vol. 2",
        "citation": "OpenStax, University Physics Volume 2, Section 9.4: Ohm's Law",
        "source_url": "https://openstax.org/books/university-physics-volume-2/pages/9-4-ohms-law",
        "revision": 1,
        "review_status": "reviewed",
        "eligible": True,
    }
    card.update(overrides)
    return card


class CardCorpusTests(unittest.TestCase):
    def test_valid_reviewed_card_passes_schema(self):
        card = _sample_reviewed_card()
        self.assertEqual(schema.validate_card(card), [])
        self.assertEqual(schema.validate_cards([card]), [])

    def test_production_corpus_is_valid_and_covers_domains_and_contrasts(self):
        self.assertEqual(schema.validate_corpus(), [])
        self.assertEqual(validate.validate_corpus(), [])

        eligible = schema.load_cards()
        all_cards = schema.load_cards(include_ineligible=True)
        self.assertGreater(len(all_cards), len(eligible))

        counts = {domain: 0 for domain in schema.CANONICAL_DOMAINS}
        concepts_seen: dict[str, set[str]] = {}
        for card in eligible:
            self.assertEqual(card["review_status"], "reviewed")
            self.assertTrue(card["eligible"])
            counts[card["domain"]] += 1
            concepts_seen.setdefault(card["concept"], set()).add(card["domain"])
            for lang in schema.SUPPORTED_LANGUAGES:
                combined = f"{card['definition'][lang]} {card['example'][lang]}"
                self.assertLessEqual(len(combined), schema.MAX_HIT_TEXT_CHARS)

        for domain, count in counts.items():
            self.assertGreaterEqual(count, 3, f"Domain {domain} has only {count} reviewed cards")

        for concept in ("node", "sample", "power", "bias", "weight", "gradient"):
            self.assertGreaterEqual(
                len(concepts_seen.get(concept, set())),
                2,
                f"Expected multi-domain contrast for {concept}",
            )

    def test_duplicate_card_ids_are_rejected(self):
        first = _sample_reviewed_card()
        second = _sample_reviewed_card(sense="another_sense")
        errors = schema.validate_cards([first, second])
        self.assertTrue(any("duplicate card_id" in err for err in errors), errors)

    def test_duplicate_json_keys_in_file_are_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "dup.json"
            path.write_text(
                '[{"card_id": "circuits.a.v1", "card_id": "circuits.b.v1"}]',
                encoding="utf-8",
            )
            errors = schema.validate_corpus(tmp)
            self.assertTrue(any("Duplicate JSON key" in err for err in errors), errors)

    def test_missing_language_aliases_and_missing_translations_are_rejected(self):
        missing_mr = _sample_reviewed_card()
        del missing_mr["aliases"]["mr-IN"]
        errors = schema.validate_card(missing_mr)
        self.assertTrue(any("aliases missing required group 'mr-IN'" in err for err in errors), errors)

        missing_romanized = _sample_reviewed_card()
        missing_romanized["aliases"]["romanized"] = []
        errors = schema.validate_card(missing_romanized)
        self.assertTrue(any("aliases[romanized]" in err for err in errors), errors)

        english_in_hindi_alias = _sample_reviewed_card()
        english_in_hindi_alias["aliases"]["hi-IN"] = ["only english words"]
        errors = schema.validate_card(english_in_hindi_alias)
        self.assertTrue(any("Devanagari" in err for err in errors), errors)

        missing_def_lang = _sample_reviewed_card()
        del missing_def_lang["definition"]["hi-IN"]
        errors = schema.validate_card(missing_def_lang)
        self.assertTrue(any("definition missing language 'hi-IN'" in err for err in errors), errors)

    def test_invalid_and_unsupported_domains_are_rejected(self):
        for bad_domain in ("physics", "mechanics", "biology", "", None):
            with self.subTest(domain=bad_domain):
                card = _sample_reviewed_card(domain=bad_domain)
                errors = schema.validate_card(card)
                self.assertTrue(any("domain" in err for err in errors), errors)

        for unsupported in ("physics", "chemistry", "", "   "):
            with self.subTest(unsupported=unsupported):
                with self.assertRaises(ValueError):
                    schema.normalize_domain(unsupported)

    def test_canonical_graph_versus_graphs_normalization(self):
        self.assertEqual(schema.normalize_domain("graphs"), "graph")
        self.assertEqual(schema.normalize_domain("  GRAPHS  "), "graph")
        self.assertEqual(schema.normalize_domain("Graph"), "graph")
        self.assertIsNone(schema.normalize_domain(None))

        card_with_graphs = _sample_reviewed_card(
            card_id="graph.vertex_test.v1",
            domain="graphs",
            sense="vertex_test",
        )
        errors = schema.validate_card(card_with_graphs)
        self.assertTrue(any("canonical 'graph'" in err for err in errors), errors)

    def test_missing_or_placeholder_citation_and_source_metadata_are_rejected(self):
        missing_cit = _sample_reviewed_card(citation="")
        self.assertTrue(any("citation" in err for err in schema.validate_card(missing_cit)))

        placeholder_cit = _sample_reviewed_card(citation="TBD")
        self.assertTrue(any("placeholder" in err for err in schema.validate_card(placeholder_cit)))

        missing_source = _sample_reviewed_card(source_id="", source_label=None)
        errors = schema.validate_card(missing_source)
        self.assertTrue(any("source_id" in err for err in errors), errors)
        self.assertTrue(any("source_label" in err for err in errors), errors)

    def test_invalid_urls_rejected_and_null_url_allowed(self):
        null_url_card = _sample_reviewed_card(source_url=None)
        self.assertEqual(schema.validate_card(null_url_card), [])

        bad_urls = [
            "http://openstax.org/books/university-physics-volume-2",
            "javascript:alert(1)",
            "https://localhost/card",
            "https://example.com/fabricated",
            "https://openstax.org/has space",
            "https://user@openstax.org/books",
            "/relative/path",
            "https://invalidhost",
        ]
        for bad_url in bad_urls:
            with self.subTest(url=bad_url):
                errors = schema.validate_card(_sample_reviewed_card(source_url=bad_url))
                self.assertTrue(any("source_url" in err for err in errors), errors)

    def test_unreviewed_card_exclusion_and_ineligible_enforcement(self):
        draft = _sample_reviewed_card(
            card_id="circuits.draft_only.v1",
            sense="draft_only",
            review_status="unreviewed",
            eligible=False,
            source_id=None,
            source_label=None,
            citation=None,
            source_url=None,
            exclusions=[],
        )
        self.assertEqual(schema.validate_card(draft), [])

        bad_eligible_draft = _sample_reviewed_card(
            card_id="circuits.bad_draft.v1",
            sense="bad_draft",
            review_status="unreviewed",
            eligible=True,
        )
        errors = schema.validate_card(bad_eligible_draft)
        self.assertTrue(any("cannot be marked eligible=True" in err for err in errors), errors)

        with tempfile.TemporaryDirectory() as tmp:
            reviewed = _sample_reviewed_card()
            Path(tmp, "cards.json").write_text(
                json.dumps([reviewed, draft], ensure_ascii=False),
                encoding="utf-8",
            )
            self.assertEqual(schema.validate_corpus(tmp), [])
            loaded_default = schema.load_cards(cards_dir=tmp)
            loaded_all = schema.load_cards(include_ineligible=True, cards_dir=tmp)
            self.assertEqual([c["card_id"] for c in loaded_default], [reviewed["card_id"]])
            self.assertEqual(len(loaded_all), 2)

        for card in schema.load_cards():
            self.assertEqual(card["review_status"], "reviewed")
            self.assertTrue(card["eligible"])

    def test_bad_control_characters_rejected_while_devanagari_zwj_allowed(self):
        for bad_text in (
            "Bad\x00null",
            "Bad\nnewline",
            "Bad\ttab",
            "Bad\x7fdel",
            "Bad\u202ebidi",
            "Bad\ufeffbom",
        ):
            with self.subTest(bad_text=ascii(bad_text)):
                card = _sample_reviewed_card()
                card["definition"]["en-IN"] = bad_text
                errors = schema.validate_card(card)
                self.assertTrue(any("disallowed Unicode" in err for err in errors), errors)

        # Marathi conjuncts legitimately use ZWJ (\u200d), e.g., अ‍ॅलियसिंग.
        zwj_card = _sample_reviewed_card()
        zwj_card["aliases"]["mr-IN"] = ["अ\u200dॅलियसिंग", "वारंवारता भ्रम"]
        self.assertEqual(schema.validate_card(zwj_card), [])

    def test_missing_revision_and_invalid_structure_rejected(self):
        for bad_rev in (None, 0, -1, "1", True):
            with self.subTest(revision=bad_rev):
                errors = schema.validate_card(_sample_reviewed_card(revision=bad_rev))
                self.assertTrue(any("revision" in err for err in errors), errors)

        non_dict_errors = schema.validate_card(["not", "a", "dict"])
        self.assertTrue(any("JSON object" in err for err in non_dict_errors))

        bad_prefix = _sample_reviewed_card(card_id="graph.wrong_prefix.v1", domain="circuits")
        self.assertTrue(any("domain prefix" in err for err in schema.validate_card(bad_prefix)))

        too_long = _sample_reviewed_card()
        too_long["definition"]["en-IN"] = "A" * 300
        too_long["example"]["en-IN"] = "B" * 200
        self.assertTrue(any("exceeds 480 chars" in err for err in schema.validate_card(too_long)))

        markup_card = _sample_reviewed_card()
        markup_card["definition"]["en-IN"] = "Use **bold** or \\frac{a}{b}."
        self.assertTrue(any("markup" in err for err in schema.validate_card(markup_card)))

    def test_validation_and_loading_are_deterministic_and_pure(self):
        first_errors = validate.validate_corpus()
        second_errors = validate.validate_corpus()
        self.assertEqual(first_errors, [])
        self.assertEqual(first_errors, second_errors)

        cards_a = validate.load_cards()
        cards_b = validate.load_cards()
        self.assertEqual(cards_a, cards_b)
        self.assertEqual(schema.corpus_version(cards_a), schema.corpus_version(list(reversed(cards_b))))

        # Mutating caller's returned card must not affect subsequent load_cards() calls.
        cards_a[0]["definition"]["en-IN"] = "mutated"
        self.assertNotEqual(schema.load_cards()[0]["definition"]["en-IN"], "mutated")

    def test_no_network_or_provider_imports_during_load_and_validate(self):
        forbidden = {"app", "session", "tutor", "providers", "stt", "httpx", "websockets"}
        imported_forbidden = forbidden & set(sys.modules)
        self.assertEqual(imported_forbidden, set())

        def deny_network(*args, **kwargs):
            raise AssertionError("Offline corpus validation attempted network I/O")

        with (
            patch.object(socket, "create_connection", side_effect=deny_network),
            patch.object(socket, "socket", side_effect=deny_network),
            patch.object(urllib.request, "urlopen", side_effect=deny_network),
        ):
            self.assertEqual(validate.validate_corpus(), [])
            self.assertGreaterEqual(len(validate.load_cards()), 24)
            stdout_buf, stderr_buf = io.StringIO(), io.StringIO()
            with redirect_stdout(stdout_buf), redirect_stderr(stderr_buf):
                rc = validate.main([])
            self.assertEqual(rc, 0)
            self.assertIn("Validation passed:", stdout_buf.getvalue())
            self.assertEqual(stderr_buf.getvalue(), "")

        self.assertEqual(forbidden & set(sys.modules), set())

    def test_validate_cli_returns_nonzero_on_invalid_corpus(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad_card = copy.deepcopy(_sample_reviewed_card(domain="unsupported_domain"))
            Path(tmp, "bad.json").write_text(json.dumps([bad_card]), encoding="utf-8")
            stdout_buf, stderr_buf = io.StringIO(), io.StringIO()
            with redirect_stdout(stdout_buf), redirect_stderr(stderr_buf):
                rc = validate.main(["--cards-dir", tmp])
            self.assertEqual(rc, 1)
            self.assertIn("Validation failed", stderr_buf.getvalue())

    def test_corpus_qa_corrections_regressions(self):
        by_id = {card["card_id"]: card for card in schema.load_cards()}
        self.assertEqual(len(by_id), 37)
        self.assertEqual(len(schema.load_cards(include_ineligible=True)), 39)

        # 1. graph.dijkstra.v1 must not penalize legitimate negative-weight or BFS comparison queries.
        dijkstra_excl = {item.casefold() for item in by_id["graph.dijkstra.v1"]["exclusions"]}
        self.assertNotIn("negative edge weights", dijkstra_excl)
        self.assertNotIn("unweighted bfs", dijkstra_excl)

        # 2. circuits.impedance.v1 uses ohm-family units, not Hz.
        imp_units = by_id["circuits.impedance.v1"]["units"]
        self.assertEqual(imp_units, ["Ω", "kΩ"])
        self.assertNotIn("Hz", imp_units)

        # 3. probability.estimator_bias.v1 cites MIT 18.650 and separates from circuits/ML.
        est_bias = by_id["probability.estimator_bias.v1"]
        self.assertEqual(est_bias["source_id"], "mit-ocw-18650-bias")
        self.assertIn("18-650", est_bias["source_url"])
        self.assertNotEqual(
            {a.casefold() for a in est_bias["aliases"]["romanized"]},
            {a.casefold() for a in est_bias["aliases"]["en-IN"]},
        )
        for term in ("डायोड", "परिपथ", "मशीन लर्निंग", "मॉडल", "मॉडेल"):
            self.assertIn(term, est_bias["exclusions"])

        # 4. ml.model_bias.v1 has distinct Romanized aliases and circuit/stats exclusions.
        ml_bias = by_id["ml.model_bias.v1"]
        self.assertTrue(
            {a.casefold() for a in ml_bias["aliases"]["romanized"]}
            - {a.casefold() for a in ml_bias["aliases"]["en-IN"]}
        )
        for term in ("परिपथ", "वोल्टेज", "व्होल्टेज", "सांख्यिकी", "प्रायिकता", "संभाव्यता"):
            self.assertIn(term, ml_bias["exclusions"])

        # 5. circuits.dc_bias.v1 drops unsupported I_Q symbol and distinguishes stats/ML bias.
        dc_bias = by_id["circuits.dc_bias.v1"]
        self.assertNotIn("I_Q", dc_bias["symbols"])
        for term in ("सांख्यिकी", "प्रायिकता", "संभाव्यता", "मशीन लर्निंग", "मॉडल", "मॉडेल"):
            self.assertIn(term, dc_bias["exclusions"])

        # 6. ml.loss_gradient.v1 excludes calculus cues without colliding with own definitions.
        loss_grad = by_id["ml.loss_gradient.v1"]
        self.assertIn("कैलकुलस", loss_grad["exclusions"])
        self.assertIn("कॅल्क्युलस", loss_grad["exclusions"])
        self.assertNotIn("अवकलज", loss_grad["exclusions"])
        self.assertNotIn("व्युत्पन्न", loss_grad["exclusions"])

        # 7. Symmetric Hindi/Marathi exclusions between graph.edge_weight.v1 and ml.model_weight.v1.
        edge_excl = set(by_id["graph.edge_weight.v1"]["exclusions"])
        model_excl = set(by_id["ml.model_weight.v1"]["exclusions"])
        self.assertTrue({"मशीन लर्निंग", "मॉडल", "मॉडेल"}.issubset(edge_excl))
        self.assertTrue({"ग्राफ", "एज", "डायक्स्ट्रा", "कडेचे वजन"}.issubset(model_excl))

        # 8. circuits.electric_power.v1 excludes signal-power cues without excluding watts.
        ep_excl = set(by_id["circuits.electric_power.v1"]["exclusions"])
        self.assertTrue({"signal power", "SNR", "dBW", "dBm", "सिग्नल"}.issubset(ep_excl))
        self.assertNotIn("W", ep_excl)
        self.assertNotIn("mW", ep_excl)

        # 9. circuits.ohms_law.v1 excludes close electrical distractors rather than distant topics.
        ohm_excl = set(by_id["circuits.ohms_law.v1"]["exclusions"])
        for distant in ("Big O", "amortized", "Fourier", "gradient descent"):
            self.assertNotIn(distant, ohm_excl)
        self.assertTrue({"reactance", "capacitance", "डायोड"}.issubset(ohm_excl))

        # Guard: no reviewed card excludes one of its own definition/example substrings or aliases.
        for card in by_id.values():
            own_aliases = {a.casefold() for grp in card["aliases"].values() for a in grp}
            own_text = " ".join([*card["definition"].values(), *card["example"].values()]).casefold()
            for excl in card["exclusions"]:
                folded = excl.casefold()
                self.assertNotIn(folded, own_aliases, f"{card['card_id']} excludes own alias {excl!r}")
                self.assertNotIn(folded, own_text, f"{card['card_id']} excludes own text {excl!r}")


if __name__ == "__main__":
    unittest.main()
