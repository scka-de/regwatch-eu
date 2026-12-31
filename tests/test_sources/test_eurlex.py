from datetime import date, timedelta

import httpx
import pytest

from regwatch import RegWatch
from regwatch.models import RawChange
from regwatch.regulations import ALL_REGULATIONS
from regwatch.regulations.dora import dora
from regwatch.sources import eurlex
from regwatch.sources.eurlex import EurLexSource


def test_eurlex_source_has_id():
    source = EurLexSource()
    assert source.id == "eurlex"
    assert source.name == "EUR-Lex"


def test_eurlex_builds_sparql_query():
    source = EurLexSource()
    query = source._build_query(since=date(2026, 3, 1), regulations=[dora])
    assert "2026-03-01" in query
    assert "FILTER" in query
    assert "DORA" in query or "dora" in query.lower()


def test_eurlex_parses_sparql_response():
    source = EurLexSource()
    mock_response = {
        "results": {
            "bindings": [
                {
                    "cellarURI": {"value": "http://publications.europa.eu/resource/cellar/abc123"},
                    "title": {"value": "Commission Delegated Regulation on DORA"},
                    "date": {"value": "2026-03-15"},
                    "celex": {"value": "32022R2554"},
                },
                {
                    "cellarURI": {"value": "http://publications.europa.eu/resource/cellar/def456"},
                    "title": {"value": "DORA technical standards"},
                    "date": {"value": "2026-03-10"},
                    "celex": {"value": "32026R0001"},
                },
            ]
        }
    }
    results = source._parse_response(mock_response)
    assert len(results) == 2
    assert isinstance(results[0], RawChange)
    assert results[0].title == "Commission Delegated Regulation on DORA"
    assert results[0].date == date(2026, 3, 15)
    assert results[0].source == "eurlex"
    assert results[0].celex_id == "32022R2554"


def test_eurlex_handles_empty_response():
    source = EurLexSource()
    mock_response = {"results": {"bindings": []}}
    results = source._parse_response(mock_response)
    assert results == []


def test_eurlex_handles_missing_celex():
    source = EurLexSource()
    mock_response = {
        "results": {
            "bindings": [
                {
                    "cellarURI": {"value": "http://publications.europa.eu/resource/cellar/xyz"},
                    "title": {"value": "Some regulation"},
                    "date": {"value": "2026-03-20"},
                },
            ]
        }
    }
    results = source._parse_response(mock_response)
    assert len(results) == 1
    assert results[0].celex_id == ""


def test_eurlex_query_uses_correct_cdm_predicates():
    """Regression: query must use expression_belongs_to_work, not work_has_expression."""
    source = EurLexSource()
    query = source._build_query(since=date(2026, 1, 1), regulations=ALL_REGULATIONS)
    assert "expression_belongs_to_work" in query
    assert "work_has_expression" not in query
    assert "expression_uses_language" in query
    assert "LANG(?title)" not in query  # Must use URI, not LANG() function
    assert "language/ENG" in query


def test_eurlex_fetch_empty_regulations():
    """Regression: empty regulations list should return [], not crash with invalid SPARQL."""
    source = EurLexSource()
    result = source.fetch(since=date(2026, 1, 1), regulations=[])
    assert result == []


def test_eurlex_parses_datetime_string_in_date_field():
    """Edge: EUR-Lex may return datetime strings, not just dates."""
    source = EurLexSource()
    mock_response = {
        "results": {
            "bindings": [
                {
                    "title": {"type": "literal", "value": "Test Act"},
                    "date": {"type": "literal", "value": "2026-03-15T00:00:00"},
                    "cellarURI": {"type": "uri", "value": "http://example.com/work"},
                }
            ]
        }
    }
    changes = source._parse_response(mock_response)
    assert len(changes) == 1
    assert changes[0].date == date(2026, 3, 15)  # Should truncate to date


def test_eurlex_skips_entries_without_url():
    """Edge: entries with missing URL should be skipped."""
    source = EurLexSource()
    mock_response = {
        "results": {
            "bindings": [
                {
                    "title": {"type": "literal", "value": "No URL"},
                    "date": {"type": "literal", "value": "2026-03-15"},
                    "cellarURI": {"type": "uri", "value": ""},
                }
            ]
        }
    }
    changes = source._parse_response(mock_response)
    assert len(changes) == 0


def test_eurlex_skips_entries_without_title():
    """Edge: entries with missing title should be skipped."""
    source = EurLexSource()
    mock_response = {
        "results": {
            "bindings": [
                {
                    "title": {"type": "literal", "value": ""},
                    "date": {"type": "literal", "value": "2026-03-15"},
                    "cellarURI": {"type": "uri", "value": "http://example.com"},
                }
            ]
        }
    }
    changes = source._parse_response(mock_response)
    assert len(changes) == 0


@pytest.mark.integration
def test_eurlex_fetch_live():
    source = EurLexSource()
    results = source.fetch(since=date(2026, 1, 1), regulations=[dora])
    assert isinstance(results, list)
    if len(results) > 0:
        r = results[0]
        assert isinstance(r, RawChange)
        assert r.source == "eurlex"
        assert r.title
        assert r.url
        assert r.date


def _bindings(start, stop, day):
    return [
        {
            "cellarURI": {"value": f"https://example.com/doc/{i:05d}"},
            "date": {"value": day.isoformat()},
            "title": {"value": f"DORA document {i:05d}"},
        }
        for i in range(start, stop)
    ]


def _page(bindings, status=200):
    return httpx.Response(
        status,
        json={"results": {"bindings": bindings}},
        request=httpx.Request("POST", eurlex.SPARQL_ENDPOINT),
    )


def test_eurlex_fetch_all_pages_counts_raw_bindings(monkeypatch):
    """A skipped malformed row must not make a full raw page look complete."""
    day = date(2026, 3, 15)
    first = _bindings(0, 200, day)
    first[10]["title"]["value"] = ""
    pages = iter([_page(first), _page(_bindings(200, 207, day))])
    queries = []

    def post(url, **kwargs):
        assert url == eurlex.SPARQL_ENDPOINT
        queries.append(kwargs["data"]["query"])
        return next(pages)

    monkeypatch.setattr(eurlex.httpx, "post", post)
    changes = EurLexSource().fetch(day, [dora])

    assert len(changes) == 206
    assert {r.url for r in changes} == {
        f"https://example.com/doc/{i:05d}" for i in range(207) if i != 10
    }
    assert len(queries) == 2
    for query in queries:
        assert 'FILTER(?date >= "2026-03-15"^^xsd:date)' in query
        assert 'ORDER BY DESC(?date) ASC(STR(?cellarURI)) ASC(STR(?title))' in query
        assert 'ASC(COALESCE(STR(?celex), ""))' in query
        assert "LIMIT 200" in query
    assert "OFFSET 0" in queries[0]
    assert "OFFSET 200" in queries[1]


def test_eurlex_fetch_exact_page_requests_empty_page(monkeypatch):
    day = date(2026, 3, 15)
    pages = iter([_page(_bindings(0, 200, day)), _page([])])
    queries = []

    def post(url, **kwargs):
        queries.append(kwargs["data"]["query"])
        return next(pages)

    monkeypatch.setattr(eurlex.httpx, "post", post)
    assert len(EurLexSource().fetch(day, [dora])) == 200
    assert len(queries) == 2
    assert "OFFSET 200" in queries[1]


def test_eurlex_update_includes_late_same_day_document(monkeypatch, tmp_path):
    day = date.today() - timedelta(days=1)
    documents = _bindings(0, 1, day)
    queries = []

    def post(url, **kwargs):
        query = kwargs["data"]["query"]
        queries.append(query)
        # Emulate endpoint date-boundary semantics on the second update.
        exclusive = f'FILTER(?date > "{day.isoformat()}"^^xsd:date)' in query
        return _page([] if exclusive else documents)

    monkeypatch.setattr(eurlex.httpx, "post", post)
    with RegWatch(cache_dir=str(tmp_path / "cache")) as rw:
        assert rw.update(source="eurlex")["eurlex"] == 1
        documents.extend(_bindings(1, 2, day))
        assert rw.update(source="eurlex")["eurlex"] >= 0
        results = rw.check(since=day.isoformat(), sources=["eurlex"])
        assert set(results["url"]) == {row["cellarURI"]["value"] for row in documents}
        assert rw._cache.last_update("eurlex") == day
    assert f'FILTER(?date >= "{day.isoformat()}"^^xsd:date)' in queries[1]


def test_eurlex_update_later_page_failure_preserves_cache(monkeypatch, tmp_path):
    old_day = date.today() - timedelta(days=2)
    new_day = old_day + timedelta(days=1)
    pages = iter([
        _page(_bindings(0, 1, old_day)),
        _page(_bindings(1, 201, new_day)),
        _page([], 503),
    ])
    monkeypatch.setattr(eurlex.httpx, "post", lambda *args, **kwargs: next(pages))
    with RegWatch(cache_dir=str(tmp_path / "cache")) as rw:
        assert rw.update(source="eurlex")["eurlex"] == 1
        assert rw.update(source="eurlex")["eurlex"] == -1
        assert rw._cache.last_update("eurlex") == old_day
        assert len(rw.check(since=old_day.isoformat(), sources=["eurlex"])) == 1


def test_eurlex_fetch_page_cap_fails_instead_of_returning_partial(monkeypatch):
    day = date(2026, 3, 15)
    monkeypatch.setattr(eurlex, "SPARQL_MAX_PAGES", 2)
    pages = iter([_page(_bindings(0, 200, day)), _page(_bindings(200, 400, day))])
    monkeypatch.setattr(eurlex.httpx, "post", lambda *args, **kwargs: next(pages))
    with pytest.raises(RuntimeError, match="page limit"):
        EurLexSource().fetch(day, [dora])


def test_eurlex_fetch_repeated_page_fails_instead_of_returning_partial(monkeypatch):
    day = date(2026, 3, 15)
    repeated = _page(_bindings(0, 200, day))
    monkeypatch.setattr(eurlex.httpx, "post", lambda *args, **kwargs: repeated)
    with pytest.raises(RuntimeError, match="overlap"):
        EurLexSource().fetch(day, [dora])


def test_eurlex_fetch_missing_bindings_is_failure(monkeypatch):
    response = httpx.Response(
        200, json={}, request=httpx.Request("POST", eurlex.SPARQL_ENDPOINT)
    )
    monkeypatch.setattr(eurlex.httpx, "post", lambda *args, **kwargs: response)
    with pytest.raises(RuntimeError, match="bindings"):
        EurLexSource().fetch(date(2026, 3, 15), [dora])



def test_eurlex_fetch_rejects_reported_partial_response(monkeypatch):
    day = date(2026, 3, 15)
    response = httpx.Response(
        200,
        json={"results": {"bindings": _bindings(0, 1, day)}},
        headers={"X-SQL-State": "S1TAT"},
        request=httpx.Request("POST", eurlex.SPARQL_ENDPOINT),
    )
    monkeypatch.setattr(eurlex.httpx, "post", lambda *args, **kwargs: response)
    with pytest.raises(RuntimeError, match="incomplete"):
        EurLexSource().fetch(day, [dora])
