"""Test the staging workflow without a provider account, network or model usage."""

import contextlib
import importlib.util
import io
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, call, patch

SCRIPTS = Path(__file__).resolve().parents[1]


def load(name):
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


with patch.dict(
    sys.modules,
    {
        "requests": SimpleNamespace(Response=object, RequestException=OSError),
        "readiness": load("readiness"),
    },
):
    smoke = load("live_smoke")
diagnostics = load("smoke_diagnostics")

API = "http://127.0.0.1:8000/api/v1"
PRIVATE = "private-fixture-content"


def response(data, status=200):
    return SimpleNamespace(
        status_code=status, json=Mock(return_value=data), text=PRIVATE
    )


def demo_responses(verdict="passed"):
    return [
        response({"mode": "live", "full_name": PRIVATE}),
        response({"mode": "live", "text": PRIVATE, "qa_status": verdict}),
        response({"mode": "live", "text": PRIVATE}),
    ]


class SmokeTests(unittest.TestCase):
    def setUp(self):
        self.output = io.StringIO()
        self.enterContext(contextlib.redirect_stdout(self.output))
        self.post = self.enterContext(patch.object(smoke.requests, "post", create=True))
        self.sleep = self.enterContext(patch.object(smoke.time, "sleep"))

    def tearDown(self):
        self.assertNotIn(PRIVATE, self.output.getvalue())

    def test_accepted_review_states_and_sample_spacing(self):
        for verdict in ("passed", "flagged"):
            with self.subTest(verdict=verdict):
                self.post.reset_mock()
                self.sleep.reset_mock()
                self.post.side_effect = demo_responses(verdict)
                smoke.check_demo(API, pause=60)
                self.assertEqual(self.sleep.call_args_list, [call(60)] * 3)
                self.assertEqual(
                    [c.args[0] for c in self.post.call_args_list],
                    [
                        f"{API}/demo/resume",
                        f"{API}/demo/letter",
                        f"{API}/demo/tailored-resume",
                    ],
                )
                self.assertTrue(
                    all(
                        c.kwargs["allow_redirects"] is False
                        for c in self.post.call_args_list
                    )
                )
                self.assertIn(f"demo letter QA: {verdict}", self.output.getvalue())

    def test_live_letter_without_review_fails_and_stops(self):
        self.post.side_effect = demo_responses("unavailable")
        with self.assertRaises(SystemExit):
            smoke.check_demo(API)
        text = self.output.getvalue()
        self.assertIn("demo letter: live output available", text)
        self.assertIn("FAIL at demo letter QA", text)
        self.assertNotIn("tailored-resume", text)
        self.assertEqual(self.post.call_count, 2)
        self.sleep.assert_not_called()

    def test_saved_output_never_passes_and_reason_is_allowlisted(self):
        for reason, expected in (
            ("daily_limit", "daily_limit"),
            (PRIVATE, "unknown"),
            ([], "unknown"),
        ):
            self.post.return_value = response(
                {"mode": "saved", "full_name": PRIVATE, "reason": reason}
            )
            with self.assertRaises(SystemExit):
                smoke.check_demo(API)
            self.assertIn(f"saved fallback ({expected})", self.output.getvalue())

    def test_no_replay_after_timeout_or_redirect(self):
        for first in (
            TimeoutError(PRIVATE),
            response({}, 307),
            response({}, 308),
            response({}, 429),
        ):
            self.post.reset_mock()
            self.post.side_effect = [first]
            with self.assertRaises(SystemExit):
                smoke.check_demo(API)
            self.post.assert_called_once()
            self.assertFalse(self.post.call_args.kwargs["allow_redirects"])

    def test_reject_empty_and_malformed_output(self):
        invalid = response(None)
        invalid.json.side_effect = ValueError(PRIVATE)
        for sample in (
            response([]),
            invalid,
            response({"mode": "live", "full_name": "  "}),
            response({"mode": "live", "full_name": [PRIVATE]}),
        ):
            self.post.return_value = sample
            with self.assertRaises(SystemExit):
                smoke.check_demo(API)

    def test_signed_in_review_needs_two_valid_scores(self):
        smoke.check_review({"honesty_score": 1, "tone_score": 10})
        for verdict in (
            None,
            PRIVATE,
            {"honesty_score": 9},
            {"honesty_score": 0, "tone_score": 8},
            {"honesty_score": True, "tone_score": 8},
            {"honesty_score": 9, "tone_score": 11},
            {"honesty_score": 9, "tone_score": PRIVATE},
        ):
            with self.subTest(verdict=verdict), self.assertRaises(SystemExit):
                smoke.check_review(verdict)

    def test_disabled_redis_blocks_model_calls(self):
        health = {key: "ok" for key in ("api", "db", "vector", "semantic")}
        with (
            patch.object(
                smoke.requests,
                "get",
                return_value=response({**health, "redis": "disabled"}),
                create=True,
            ) as get,
            self.assertRaises(SystemExit),
        ):
            smoke.wait_for_health("http://127.0.0.1:8000")
        self.assertEqual(get.call_count, 3)
        self.post.assert_not_called()

    def test_unavailable_review_and_malformed_response_are_distinct(self):
        valid = {"honesty_score": 7, "tone_score": 8}
        for status in ("passed", "flagged"):
            smoke.check_review(valid, status)
        for status, review, expected in (
            ("unavailable", None, "review reported unavailable by API"),
            ("unavailable", valid, "review reported unavailable by API"),
            ("passed", None, "review scores missing"),
            ("flagged", {"tone_score": PRIVATE}, "invalid review scores"),
            (PRIVATE, valid, "invalid review status"),
            ([], valid, "invalid review status"),
        ):
            with self.subTest(expected=expected), self.assertRaises(SystemExit):
                smoke.check_review(review, status)
            self.assertTrue(self.output.getvalue().rstrip().endswith(expected))

    def test_review_warnings_allow_only_known_reasons(self):
        for label in (
            "rate_limited",
            "invalid_response",
            "provider_connection",
            "unexpected_error",
        ):
            warning = f"WARNING:app.services.qa_service:Cover-letter QA unavailable (reason={label})"
            self.assertEqual(
                diagnostics.summarize([warning, warning, PRIVATE]),
                [f"Signed-in review failure category: {label}"],
            )
        self.assertEqual(
            diagnostics.summarize(
                [
                    "Cover-letter QA unavailable (reason=secret_text)",
                    f"Cover-letter QA unavailable (reason=rate_limited) {PRIVATE}",
                    "Demo letter review unavailable: ValidationError",
                ]
            ),
            [
                "Demo letter review failure category: validation",
                "Signed-in review failure category: unknown",
            ],
        )

    def test_signed_in_and_guest_flow_with_fictional_data(self):
        self.post.side_effect = [
            response({}, 201),
            response({"access_token": PRIVATE}),
            response({"id": PRIVATE}, 201),
            response({"score": 80, "breakdown": {"semantic_weight": 0.35}}),
            response({"task_id": PRIVATE}, 202),
            *demo_responses(),
        ]
        replies = [
            response(
                {key: "ok" for key in ("api", "db", "redis", "vector", "semantic")}
            ),
            response(
                {"result": PRIVATE * 20, "qa": {"honesty_score": 8, "tone_score": 9}}
            ),
        ]
        with (
            patch.object(smoke.requests, "get", create=True, side_effect=replies),
            patch.object(
                sys,
                "argv",
                [
                    "live_smoke.py",
                    "--base-url",
                    "http://127.0.0.1:8000",
                    "--check-demo",
                    "--demo-pause",
                    "60",
                ],
            ),
        ):
            smoke.main()
        self.assertEqual(self.post.call_count, 8)
        self.assertTrue(
            all(c.kwargs["allow_redirects"] is False for c in self.post.call_args_list)
        )
        self.assertIn("PASS —", self.output.getvalue())
        self.assertNotIn("@example.com", self.output.getvalue())

    def test_api_output_is_classified_without_raw_logs(self):
        logs = [
            f"Authorization: {PRIVATE}",
            "WARNING:app.services.demo:Demo letter review unavailable: RateLimitError\n",
            "Demo operation unavailable: APITimeoutError",
            f"Demo model budget unavailable: {PRIVATE}",
            "Demo letter review unavailable: UnrecognizedClass",
            "Demo letter review unavailable: InstructorRetryException",
            "Demo letter review unavailable: RateLimitError",
        ]
        self.assertEqual(
            diagnostics.summarize(logs),
            [
                "Demo letter review failure category: rate_limited",
                "Demo letter review failure category: structured_request_failed",
                "Demo letter review failure category: unknown",
                "Demo operation failure category: timeout",
            ],
        )
        self.assertEqual(
            diagnostics.summarize([PRIVATE]),
            ["No classified review or demo warning available"],
        )


if __name__ == "__main__":
    unittest.main()
