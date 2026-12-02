"""Semantic readiness exercises the shared encoder and rejects unusable vectors."""

import sys
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from app.services import ats_scorer as scorer


class SemanticHealthTests(unittest.TestCase):
    def test_success_exercises_inference(self):
        model = Mock()
        model.encode.return_value = [[1.0] * 384]
        with patch.object(scorer, "_get_model", return_value=model):
            state = scorer.semantic_healthcheck()
        self.assertEqual(state, {"status": "ok", "model": scorer.MODEL_NAME, "detail": None})
        model.encode.assert_called_once_with(
            ["Career Hub readiness probe"], show_progress_bar=False
        )

    def test_zero_components_with_nonzero_output_are_valid(self):
        model = Mock()
        model.encode.return_value = [[0.0] * 383 + [0.1]]
        with patch.object(scorer, "_get_model", return_value=model):
            self.assertEqual(scorer.semantic_healthcheck()["status"], "ok")

    def test_invalid_vectors_fail_readiness(self):
        for embedding in (
            [],
            [1.0],
            [0.0] * 384,
            [float("nan")] * 384,
            [float("inf")] * 384,
            ["invalid"] * 384,
            None,
        ):
            with self.subTest(embedding_type=type(embedding).__name__):
                model = Mock()
                model.encode.return_value = [embedding]
                with (
                    self.assertLogs(scorer.logger, level="ERROR"),
                    patch.object(scorer, "_get_model", return_value=model),
                ):
                    state = scorer.semantic_healthcheck()
                self.assertEqual(state["status"], "down")
                self.assertIn(state["detail"], ("TypeError", "ValueError"))

    def test_empty_batch_fails_readiness(self):
        model = Mock()
        model.encode.return_value = []
        with (
            self.assertLogs(scorer.logger, level="ERROR"),
            patch.object(scorer, "_get_model", return_value=model),
        ):
            state = scorer.semantic_healthcheck()
        self.assertEqual(state["status"], "down")
        self.assertEqual(state["detail"], "IndexError")

    def test_model_load_error_is_redacted(self):
        with (
            self.assertLogs(scorer.logger, level="ERROR"),
            patch.object(scorer, "_get_model", side_effect=OSError("private model path")),
        ):
            state = scorer.semantic_healthcheck()
        self.assertEqual(state["detail"], "OSError")
        self.assertNotIn("private", str(state))

    def test_inference_error_is_redacted(self):
        model = Mock()
        model.encode.side_effect = RuntimeError("private provider secret")
        with (
            self.assertLogs(scorer.logger, level="ERROR"),
            patch.object(scorer, "_get_model", return_value=model),
        ):
            state = scorer.semantic_healthcheck()
        self.assertEqual(state["status"], "down")
        self.assertEqual(state["detail"], "RuntimeError")
        self.assertNotIn("private", str(state))

    def test_repeated_health_checks_reuse_the_shared_encoder(self):
        model = Mock()
        model.encode.return_value = [[1.0] * 384]
        constructor = Mock(return_value=model)
        scorer._get_model.cache_clear()
        try:
            with patch.dict(
                sys.modules,
                {
                    "sentence_transformers": SimpleNamespace(SentenceTransformer=constructor),
                },
            ):
                self.assertEqual(scorer.semantic_healthcheck()["status"], "ok")
                self.assertEqual(scorer.semantic_healthcheck()["status"], "ok")
            constructor.assert_called_once_with(scorer.MODEL_NAME)
            self.assertEqual(model.encode.call_count, 2)
        finally:
            scorer._get_model.cache_clear()


if __name__ == "__main__":
    unittest.main()
