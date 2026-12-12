"""Check in Sentry itself what the Plone sites of docker-compose.yml reported."""

from pathlib import Path

import json
import pytest
import requests
import time
import uuid

SENTRY = "http://localhost:9000"
API = f"{SENTRY}/api/0"
PARENT_SPAN = "1234567890abcdef"
REPORTS = Path(__file__).parent / "reports"
TIMEOUT = 180

SITES = {
    "sdk2": "http://localhost:8092/Plone",
    "sdk3": "http://localhost:8093/Plone",
}


@pytest.fixture(scope="session")
def sentry():
    """A session logged in to Sentry, the way its login page does it."""
    session = requests.Session()
    session.headers["Referer"] = f"{SENTRY}/auth/login/"
    session.get(SENTRY).raise_for_status()
    session.get(f"{API}/auth/config/").raise_for_status()
    session.post(
        f"{API}/auth/login/",
        json={"username": "admin@example.com", "password": "admin"},
        headers={"X-CSRFToken": session.cookies["sc"]},
    ).raise_for_status()
    return session


class Request:
    """One request to a Plone site, with a trace ID of its own."""

    def __init__(self, sentry, site, path):
        self.sentry = sentry
        self.site = site
        self.trace = uuid.uuid4().hex
        self.response = requests.get(
            f"{SITES[site]}{path}",
            headers={"sentry-trace": f"{self.trace}-{PARENT_SPAN}-1"},
        )

    def poll(self, url, params, ready=bool):
        """The data Sentry has for this request, once it is processed."""
        deadline = time.monotonic() + TIMEOUT
        while True:
            response = self.sentry.get(f"{API}/{url}", params=params)
            if response.status_code == 400:
                pytest.fail(f"{response.url}: {response.text}")
            if response.ok:
                data = response.json()
                data = data.get("data", data.get("chunk"))
                if ready(data):
                    return data
            if time.monotonic() > deadline:
                pytest.fail(
                    f"Not in Sentry after {TIMEOUT} seconds: {response.url}\n"
                    f"{response.status_code} {response.text[:2000]}"
                )
            time.sleep(2)

    def events(self, dataset, fields, ready=bool):
        rows = self.poll(
            "organizations/sentry/events/",
            {
                "dataset": dataset,
                "field": fields,
                "query": f"trace:{self.trace}",
                "project": 1,
                "statsPeriod": "1h",
            },
            ready,
        )
        REPORTS.mkdir(exist_ok=True)
        report = REPORTS / f"{self.site}-{dataset}-{self.trace}.json"
        report.write_text(json.dumps(rows, indent=2))
        return rows

    def root_span(self):
        fields = [
            "id",
            "parent_span",
            "transaction",
            "span.op",
            "span.duration",
            "http.response_status_code",
            "environment",
            "is_transaction",
            "profiler.id",
            "timestamp",
        ]
        rows = self.events("spans", fields)
        (root,) = (row for row in rows if row["is_transaction"])
        return root


@pytest.fixture(params=SITES)
def visit(request, sentry):
    def visit(path):
        return Request(sentry, request.param, path)

    visit.site = request.param
    return visit


def test_trace(visit):
    """A request is a root span that continues the trace of the caller."""
    request = visit("")
    assert request.response.status_code == 200
    span = request.root_span()
    assert span["transaction"] == "/Plone"
    assert span["span.op"] == "http.server"
    assert span["environment"] == visit.site
    assert span["parent_span"] == PARENT_SPAN
    assert span["span.duration"] > 0
    assert span["http.response_status_code"] == 200


def test_trace_not_found(visit):
    request = visit("/no-such-page")
    assert request.response.status_code == 404
    span = request.root_span()
    assert span["transaction"] == "/Plone/no-such-page"
    assert span["http.response_status_code"] == 404


def test_error_in_trace(visit):
    """The error and the span of a failed request share the trace."""
    request = visit("/@@sentry-test-boom")
    assert request.response.status_code == 500
    assert request.root_span()["http.response_status_code"] == 500
    (error,) = request.events("errors", ["id", "title", "transaction", "environment"])
    assert error["title"] == "RuntimeError: sentry-test boom"
    assert error["transaction"] == "/Plone/@@sentry-test-boom"
    assert error["environment"] == visit.site


def test_logs(visit):
    """Log records arrive as logs, from SENTRY_LOGS_LEVEL, in the trace."""
    request = visit("/@@sentry-test-log")
    assert request.response.text == "logged"
    expected = {"sentry-test log": "error"}
    if visit.site == "sdk3":
        # plone-sdk2 has SENTRY_LOGS_LEVEL=WARNING.
        expected["sentry-test info"] = "info"
    logs = request.events(
        "ourlogs",
        ["message", "severity", "trace", "timestamp"],
        ready=lambda rows: len(rows) >= len(expected),
    )
    assert {log["message"]: log["severity"] for log in logs} == expected


def test_profile(visit):
    """The profile of a request shows the function that took the time."""
    request = visit("/@@sentry-test-slow")
    assert request.response.text == "done"
    span = request.root_span()
    assert span["profiler.id"]
    chunk = request.poll(
        "organizations/sentry/profiling/chunks/",
        {
            "project": 1,
            "profiler_id": span["profiler.id"],
            "statsPeriod": "1h",
        },
    )
    functions = {frame["function"] for frame in chunk["profile"]["frames"]}
    assert any("SlowView" in name or "burn" in name for name in functions)
