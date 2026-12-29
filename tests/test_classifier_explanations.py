"""Check that feature explanations account for the fitted classifier score."""

from copy import deepcopy
import unittest
from unittest import mock

from requirementlint.classifier import (
    NumericSignalExtractor, create_pipeline, explain_predictions, feature_tokens, load_model,
)
from requirementlint.cli import lint_text
from train_model import read_examples


class ClassifierExplanationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # A small in-memory fixture; never reads or modifies the saved model.
        cls.model = create_pipeline()
        cls.model.fit(
            [
                "vague uncertain", "uncertain ambiguous", "vague subjective",
                "clear exact", "exact defined", "clear measurable",
            ],
            ["vague", "vague", "vague", "clear", "clear", "clear"],
        )

    def test_labels_match_pipeline_and_all_score_parts_add_up(self):
        texts = ["vague uncertain", "clear exact", "vague exact"]
        explanations = explain_predictions(self.model, texts, top_n=1)
        expected_labels = self.model.predict(texts).tolist()
        expected_scores = self.model.decision_function(texts)
        self.assertEqual([item.label for item in explanations], expected_labels)
        for explanation, expected_score in zip(explanations, expected_scores):
            total = (
                explanation.intercept
                + sum(item.score for item in explanation.contributions)
                + explanation.remaining_contribution
            )
            self.assertAlmostEqual(total, float(expected_score), places=10)
            self.assertAlmostEqual(explanation.decision_score, float(expected_score), places=10)
            self.assertLessEqual(len(explanation.contributions), 1)

    def test_features_come_from_input_and_include_both_directions(self):
        explanation = explain_predictions(self.model, ["vague exact"], top_n=10)[0]
        self.assertEqual({item.feature for item in explanation.contributions}, {"vague", "exact"})
        self.assertEqual({item.supports for item in explanation.contributions}, {"clear", "vague"})
        magnitudes = [abs(item.score) for item in explanation.contributions]
        self.assertEqual(magnitudes, sorted(magnitudes, reverse=True))

    def test_unknown_vocabulary_has_no_invented_feature_explanation(self):
        explanation = explain_predictions(self.model, ["zzzxxyy"])[0]
        self.assertEqual(explanation.known_feature_count, 0)
        self.assertEqual(explanation.contributions, [])
        self.assertEqual(explanation.remaining_contribution, 0)
        self.assertAlmostEqual(explanation.decision_score, explanation.intercept)

    def test_class_order_does_not_reverse_displayed_meaning(self):
        reversed_model = deepcopy(self.model)
        classifier = reversed_model.named_steps["classifier"]
        classifier.classes_ = classifier.classes_[::-1]
        classifier.coef_ *= -1
        classifier.intercept_ *= -1
        text = ["vague uncertain"]
        original = explain_predictions(self.model, text)[0]
        reversed_explanation = explain_predictions(reversed_model, text)[0]
        self.assertEqual(original.label, reversed_explanation.label)
        self.assertEqual(original.contributions, reversed_explanation.contributions)
        self.assertAlmostEqual(original.decision_score, reversed_explanation.decision_score)

    def test_empty_batch_returns_no_explanations(self):
        self.assertEqual(explain_predictions(self.model, []), [])

    def test_nonpositive_feature_limit_is_rejected(self):
        with self.assertRaises(ValueError):
            explain_predictions(self.model, ["vague"], top_n=0)


class NumericFeatureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        training = read_examples("train.json")
        cls.model = create_pipeline().fit(
            [item["text"] for item in training], [item["label"] for item in training]
        )

    def test_numeric_signals_are_binary_and_ignore_identifiers(self):
        features = NumericSignalExtractor().transform([
            "REQ-2026-000123: Run under workload W1.",
            "Support 7 users.",
            "Keep the chamber below -20 degrees.",
            "Support 1000000 users on 10 machines.",
            "Keep rates >= 95% and <= 99%.",
        ])
        self.assertEqual(features.toarray().tolist(), [
            [0, 0, 0], [1, 0, 0], [1, 0, 0], [1, 0, 0], [1, 1, 1],
        ])

    def test_old_feature_layouts_require_retraining(self):
        old_model = deepcopy(self.model)
        del old_model.named_steps["features"].named_transformers["numeric"].binary_signals_
        tfidf_only = mock.Mock(named_steps={"tfidf": mock.Mock()})
        for model in (old_model, tfidf_only):
            with mock.patch("requirementlint.classifier.joblib.load", return_value=model):
                with self.assertRaisesRegex(ValueError, "train_model.py"):
                    load_model()

    def test_requirement_ids_do_not_change_dev_predictions(self):
        texts = [item["text"] for item in read_examples("dev.json")]
        baseline = explain_predictions(self.model, texts)
        for prefix in ("REQ-7: ", "REQ-42: ", "REQ-0123: ", "REQ-2026-000123: "):
            with self.subTest(prefix=prefix):
                actual = explain_predictions(self.model, [prefix + text for text in texts])
                self.assertEqual([e.label for e in actual], [e.label for e in baseline])
                self.assertEqual([e.decision_score for e in actual], [e.decision_score for e in baseline])

    def test_numeric_cues_alone_do_not_establish_familiar_wording(self):
        for suffix in ("2026", "100", ">= 95%", "W1"):
            text = f"Pretty nice ergonomic vibes {suffix}."
            with self.subTest(text=text):
                explanation = explain_predictions(self.model, [text])[0]
                self.assertEqual(explanation.known_feature_count, 0)
                self.assertAlmostEqual(
                    explanation.intercept + sum(c.score for c in explanation.contributions)
                    + explanation.remaining_contribution,
                    explanation.decision_score,
                )
                finding, = lint_text(text, self.model)
                self.assertIn("not enough familiar wording", finding.explanation)

    def test_long_user_count_does_not_silence_vague_wording(self):
        text = "The interface should be pleasant for 1000000 users."
        finding, = lint_text(text, self.model)
        self.assertEqual(finding.rule_id, "classifier")


class QuotedTextFeatureTests(unittest.TestCase):
    def test_tfidf_features_replace_quoted_content_with_placeholder(self):
        self.assertEqual(
            feature_tokens('Display "vague 99% >" on the button.'),
            ["display", "literal_string", "on", "the", "button"],
        )

    def test_numeric_features_ignore_digits_percentages_and_operators_in_quotes(self):
        extractor = NumericSignalExtractor()
        actual = extractor.transform(['Limit is 100 ms; label: "99% >= 50".'])
        expected = extractor.transform(["Limit is 100 ms; label: LITERAL_STRING."])
        self.assertEqual((actual != expected).nnz, 0)


if __name__ == "__main__":
    unittest.main()
