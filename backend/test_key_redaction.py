"""API keys go in headers only and never show up in errors or tracebacks."""

import os
import traceback
import unittest
from unittest.mock import MagicMock, patch

os.environ.setdefault(
    "DATABASE_URL",
    "postgresql://postgres:postgres@localhost:5432/politmus_test",
)

import requests

import congress_client
import fec_client
import openstates_client
from key_redaction import redact, safe_request_error, strip_key_params

FAKE_KEY = "fake-key-0123456789abcdef"


def _response(status, url):
    response = requests.Response()
    response.status_code = status
    response.url = url
    response.reason = "Not Found" if status == 404 else "OK"
    response._content = b"{}"
    return response


def _connection_error(url):
    """A ConnectionError shaped like requests raises one: URL in the message
    and a chained urllib3-style cause that repeats it."""
    try:
        raise OSError(f"Max retries exceeded with url: {url}")
    except OSError as cause:
        try:
            raise requests.ConnectionError(cause) from cause
        except requests.ConnectionError as exc:
            return exc


def _formatted(exc):
    return "".join(traceback.format_exception(type(exc), exc, exc.__traceback__))


# (module, call, header the key goes in)
CLIENTS = [
    (congress_client, lambda: congress_client.congress_get("/bill/119/hr/1"), "X-Api-Key"),
    (fec_client, lambda: fec_client.fec_get("/candidate/S4VT00033/totals/"), "X-Api-Key"),
    (openstates_client, lambda: openstates_client.openstates_get("/people"), "X-API-KEY"),
]


class HelperTests(unittest.TestCase):
    def test_redact_is_case_insensitive(self):
        text = f"404 for url: https://x.test/a?API_KEY={FAKE_KEY}&apikey={FAKE_KEY}&page=2"
        result = redact(text)
        self.assertNotIn(FAKE_KEY, result)
        self.assertIn("page=2", result)

    def test_strip_key_params_from_pagination_link(self):
        url = f"https://api.congress.gov/v3/bill?offset=250&api_key={FAKE_KEY}&format=json"
        stripped = strip_key_params(url)
        self.assertNotIn(FAKE_KEY, stripped)
        self.assertIn("offset=250", stripped)
        self.assertIn("format=json", stripped)

    def test_strip_key_params_leaves_other_urls_alone(self):
        url = "https://v3.openstates.org/people?include=offices,links&page=1"
        self.assertEqual(strip_key_params(url), url)

    def test_safe_error_keeps_type_and_response(self):
        response = _response(404, f"https://x.test/?api_key={FAKE_KEY}")
        safe = safe_request_error(requests.HTTPError(f"404 for {response.url}", response=response))
        self.assertIsInstance(safe, requests.HTTPError)
        self.assertIs(safe.response, response)
        self.assertNotIn(FAKE_KEY, str(safe))


class ClientKeyTests(unittest.TestCase):
    def setUp(self):
        for module, _, _ in CLIENTS:
            for patcher in (
                patch.object(module, "API_KEY", FAKE_KEY),
                patch.object(module.time, "sleep"),
            ):
                patcher.start()
                self.addCleanup(patcher.stop)
        fec_client.set_request_budget(None)

    def test_key_sent_in_header_only(self):
        for module, call, header in CLIENTS:
            with self.subTest(client=module.__name__), patch.object(module.requests, "get") as get:
                get.return_value = _response(200, "https://x.test/")
                call()
                kwargs = get.call_args.kwargs
                self.assertEqual(kwargs["headers"][header], FAKE_KEY)
                self.assertNotIn(FAKE_KEY, get.call_args.args[0])
                self.assertNotIn(FAKE_KEY, repr(kwargs.get("params")))

    def test_key_dropped_from_a_returned_pagination_link(self):
        next_link = f"https://api.congress.gov/v3/bill?offset=250&api_key={FAKE_KEY}"
        with patch.object(congress_client.requests, "get") as get:
            get.return_value = _response(200, "https://x.test/")
            congress_client.congress_get(next_link)
        self.assertNotIn(FAKE_KEY, get.call_args.args[0])

    def test_404_message_and_traceback_carry_no_key(self):
        # Even if a key were in the URL, raise_for_status's message is redacted.
        url = f"https://x.test/bill?apikey={FAKE_KEY}&api_key={FAKE_KEY}"
        for module, call, _ in CLIENTS:
            with self.subTest(client=module.__name__), patch.object(module.requests, "get") as get:
                get.return_value = _response(404, url)
                with self.assertRaises(requests.HTTPError) as raised:
                    call()
                self.assertEqual(raised.exception.response.status_code, 404)
                self.assertNotIn(FAKE_KEY, str(raised.exception))
                self.assertNotIn(FAKE_KEY, _formatted(raised.exception))

    def test_connection_error_print_and_traceback_carry_no_key(self):
        url = f"https://x.test/bill?api_key={FAKE_KEY}"
        for module, call, _ in CLIENTS:
            with self.subTest(client=module.__name__), patch.object(
                module.requests, "get", side_effect=_connection_error(url)
            ), patch("builtins.print") as printed:
                with self.assertRaises(requests.ConnectionError) as raised:
                    call()
                output = " ".join(str(c) for c in printed.call_args_list)
                self.assertIn("Request error", output)
                self.assertNotIn(FAKE_KEY, output)
                self.assertNotIn(FAKE_KEY, str(raised.exception))
                self.assertNotIn(FAKE_KEY, _formatted(raised.exception))

    def test_server_error_after_retries_carries_no_key(self):
        url = f"https://x.test/bill?api_key={FAKE_KEY}"
        for module, call, _ in CLIENTS:
            with self.subTest(client=module.__name__), patch.object(module.requests, "get") as get:
                get.return_value = _response(503, url)
                with self.assertRaises(requests.HTTPError) as raised:
                    call()
                self.assertEqual(raised.exception.response.status_code, 503)
                self.assertNotIn(FAKE_KEY, _formatted(raised.exception))


if __name__ == "__main__":
    unittest.main()
