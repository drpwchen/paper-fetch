"""Issue #8: APA Publishing journals (DOI prefix 10.1176, psychiatryonline.org) had no ROUTES
entry, so `library_session.py fetch` ended at exit 6. No network: requests.get and the
Playwright page are fakes."""
import importlib
import pathlib
import sys

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
pf = importlib.import_module("paper" + "_fetch")
import library_session as ls  # noqa: E402

DOI = "10.1176/ajp.2006.163.11.1905"
DOIS = [DOI, "10.1176/appi.ajp.163.1.28", "10.1176/ajp.2006.163.7.1161",
        "10.1176/ajp.2006.163.9.1519", "10.1176/ajp.2006.163.9.1531"]   # the five in the issue
PDF = b"%PDF-1.7\n" + b"x" * 5000


def test_route_is_a_tpl_on_psychiatryonline():
    r = ls.ROUTES["10.1176"]
    assert r["kind"] == "tpl"
    assert r["host"] == "psychiatryonline.org"
    assert r["path"].format(doi=DOI) == f"/doi/pdf/{DOI}"


def test_route_has_no_unverified_holdings_pub():
    # an unmatched pattern counts as a 0-journal platform → false "疑無訂閱" single attempt
    assert "holdings_pub" not in ls.ROUTES["10.1176"]


@pytest.mark.parametrize("doi", DOIS)
def test_resolve_route_picks_it_without_a_doi_org_lookup(monkeypatch, doi):
    import requests

    def no_network(*a, **kw):
        raise AssertionError("a prefix with a route must not need a landing lookup first")
    monkeypatch.setattr(requests, "get", no_network)
    monkeypatch.setattr(ls, "_log", lambda rec: None)
    # known prefix → _route_by_host still runs once (journals move); a failed lookup keeps the route
    monkeypatch.setattr(ls, "_route_by_host", lambda d, quiet=False: None)
    assert ls._resolve_route(doi) is ls.ROUTES["10.1176"]


def test_host_alias_maps_psychiatryonline_landing_to_the_route(monkeypatch):
    # a different prefix whose doi.org lands on psychiatryonline.org is routed the same way
    import requests

    class R:
        status_code = 200
        headers = {}

        def close(self):
            pass
    monkeypatch.setattr(requests, "get", lambda url, **kw: R())
    monkeypatch.setattr(ls, "_log", lambda rec: None)
    found = ls._route_by_host("10.1176/x", quiet=True)      # chain ends at doi.org itself
    assert found is None                                    # (no Location → lands on doi.org)
    hosts = {r["host"]: p for p, r in ls.ROUTES.items() if r.get("host")}
    assert hosts["psychiatryonline.org"] == "10.1176"


def test_proxy_pdf_requests_the_proxied_psychiatryonline_url(monkeypatch, tmp_path):
    monkeypatch.setattr(ls, "PROXY_SUFFIX", "ezproxy.example.edu")
    monkeypatch.setattr(ls, "_throttle", lambda: None)
    monkeypatch.setattr(ls, "_log", lambda rec: None)
    seen = []

    class Resp:
        status = 200
        headers = {"content-type": "application/pdf"}
        url = ""

        def body(self):
            return PDF

    class Req:
        def get(self, url, **kw):
            seen.append(url)
            return Resp()

    class Page:
        request = Req()
    out = tmp_path / "out.pdf"
    assert ls._proxy_pdf(Page(), DOI, out, allow_nav=False) == "pdf"
    assert seen == [f"https://psychiatryonline-org.ezproxy.example.edu/doi/pdf/{DOI}"]
    assert out.read_bytes() == PDF


def _fail_footer(monkeypatch, capsys, doi):
    """Run the ladder with every route empty and return what it printed."""
    for name in ("_BLOCKED", "_LAST_REJECT", "_SOURCE", "_LAST_GRAB_URL", "_FREE_AT_PUBLISHER"):
        monkeypatch.setattr(pf, name, [] if name == "_BLOCKED" else None)
    monkeypatch.setattr(pf, "_OA_CLAIMED", False)
    monkeypatch.setattr(pf, "SFX_BASE", None)
    monkeypatch.setattr(pf, "routes_for", lambda d: [])
    pf.run_ladder(doi, "unused.pdf")
    return capsys.readouterr().out


def test_wiley_hint_is_not_printed_for_apa(monkeypatch, capsys):
    assert "Wiley" not in _fail_footer(monkeypatch, capsys, DOI)


def test_wiley_hint_is_still_printed_for_wiley(monkeypatch, capsys):
    assert "Wiley 付費可直接" in _fail_footer(monkeypatch, capsys, "10.1002/14651858.CD000001")
