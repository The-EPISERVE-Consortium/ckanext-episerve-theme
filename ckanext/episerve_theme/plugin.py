import json
import os
import urllib.error
import urllib.parse
import urllib.request

import ckan.plugins as plugins
import flask
import ckan.plugins.toolkit as toolkit
from flask import Blueprint, Response
from flask import g as flask_g

from ckanext.episerve_theme import (
    card_diff, data_overview, dates, entry_head, extra_links, hide_models, labels, leaderboard, lineage, model_card, model_inputs, pathogen_card, publication, run_header, run_overview, scenario_card, signing, simulation, versions,
)


def _entries(qids):
    """The catalog entries with these QIDs that the visitor may see."""
    query = publication.search_query(qids)
    if not query:
        return []
    try:
        return toolkit.get_action('package_search')(
            {'user': toolkit.current_user.name}, {'q': query, 'rows': min(len(qids), 100)}).get('results', [])
    except (toolkit.ObjectNotFound, toolkit.NotAuthorized):
        return []


def episerve_hidden_models():
    """The models whose runs the visitor hides on the dataset search page (URL parameter ``ext_hide_model``)."""
    return hide_models.hidden(toolkit.request.args.getlist(hide_models.PARAM))


def episerve_hide_rows(search_facets):
    """The rows of the sidebar section "Hide runs from model" for the current search (see hide_models.py).

    The shown models follow CKAN's facet limit: the 10 with the most runs, all of them after "Show More".
    """
    facet_items = toolkit.h.get_facet_items_dict(hide_models.FIELD, search_facets) if search_facets else []
    return hide_models.items(facet_items, episerve_hidden_models())


def episerve_hidden_runs(dataset_type):
    """How many runs the hidden models leave out of the current search; None if it cannot be counted.

    Repeats the page's search (text, filters, dataset type) for the hidden models only, counting without rows.
    """
    names = episerve_hidden_models()
    if not names:
        return 0
    if toolkit.request.endpoint != f"{dataset_type}.search":   # e.g. an organization page: its own filters
        return None
    from ckan.views.dataset import _get_search_details
    fq = f"{_get_search_details()['fq']} +dataset_type:{dataset_type} {hide_models.only(names)}"
    try:
        return toolkit.get_action('package_search')({'user': toolkit.current_user.name}, {
            'q': toolkit.request.args.get('q', ''), 'fq': fq.strip(), 'rows': 0,
            'include_private': toolkit.config.get('ckan.search.default_include_private')})['count']
    except Exception:
        return None


def episerve_cited_publications(pkg):
    """The publications an entry cites, from its ``cites_publications`` extra (see publication.py)."""
    wanted = publication.index_qids(pkg, publication.CITES)
    if not wanted:
        return {'entries': [], 'missing': 0}
    cited = publication.cited(_entries(wanted), wanted)
    qid = pathogen_card.qid_for(pkg)
    if qid and cited['entries']:
        # a pathogen card also names what it takes from each paper (read from the API, like its card tab)
        commit = versions.valid_commit(toolkit.request.args.get('version'))
        path = f"/pathogen-cards/{qid.upper()}" + (f"?version={commit}" if commit else "")
        try:
            with urllib.request.urlopen(f"{API_INTERNAL_URL.rstrip('/')}{path}", timeout=10) as r:
                answer = json.loads(r.read())
        except Exception:
            answer = None
        cited['entries'] = pathogen_card.with_parameters(cited['entries'], answer)
        cited['card'] = True
    return cited


def episerve_citing_entries(pkg):
    """The entries that cite a publication (its ``cited_by`` extra), for the "Related EPISERVE resources" box.

    A citing pathogen card is read from the API, like its card tab, to list the parameters it takes from the
    paper; if that fails the entry is listed without them.
    """
    packages = _entries(publication.index_qids(pkg, publication.CITED_BY))
    doi = {e.get('key'): e.get('value') for e in pkg.get('extras') or []}.get('doi') or ''
    heads, cards = {}, {}
    for p in packages:
        head = entry_head.head(p, p.get('title') or '')
        heads[p.get('name')] = head
        qid = pathogen_card.qid_for(p) if head['kind'] == 'pathogen-card' else None
        if qid and doi:
            try:
                with urllib.request.urlopen(f"{API_INTERNAL_URL.rstrip('/')}/pathogen-cards/{qid.upper()}", timeout=10) as r:
                    found = pathogen_card.cited_parameters(json.loads(r.read()), doi)
            except Exception:
                found = None
            if found:
                cards[p.get('name')] = found
    return publication.related(packages, heads, cards)


def episerve_run_header(pkg):
    """Build run header links using source titles visible to the current visitor.

    Args:
        pkg: Metadata for the displayed catalog entry and version.

    Returns:
        Run header fields, or None when the original header should be retained.
    """
    header = run_header.header(pkg)
    if header:
        qid = (pkg.get('name') or '').upper()
        commit = episerve_request_version() or (_fetch_newest(qid) if lineage.valid_qid(qid) else None)
        fdo = _fetch_fdo(qid, commit) if commit and lineage.valid_qid(qid) else None
        # the run's Overview (episerve_run_overview) uses the same version and record
        flask_g.episerve_run = {'qid': qid, 'commit': commit, 'fdo': fdo}
        header = run_header.pin_links(header, fdo, DOIP_NAMESPACE)
        for source in header['sources']:
            try:
                entry = toolkit.get_action('package_show')(
                    {'user': toolkit.current_user.name}, {'id': source['qid'].lower()})
                source['title'] = entry.get('title') or source['qid']
                source['benchmark'] = any(g.get('name') == 'type-benchmark-data' for g in entry.get('groups') or [])
                if source['version']:
                    recorded = _fetch_fdo(source['qid'], source['version'])
                    profile = (recorded or {}).get('profile') or {}
                    source['title'] = profile.get('display_name') or profile.get('name') or source['title']
            except (toolkit.ObjectNotFound, toolkit.NotAuthorized):
                pass
    return header


def episerve_run_overview(pkg, header):
    """Template helper: the Overview of a model run (see ``run_overview.view``).

    Uses the version and FDO record ``episerve_run_header`` read, the run's ``config.json`` at that version and the
    model card from the model's catalog entry.
    """
    qid = (pkg.get('name') or '').upper()
    run = getattr(flask_g, 'episerve_run', None) or {}
    if run.get('qid') != qid:
        commit = episerve_request_version() or (_fetch_newest(qid) if lineage.valid_qid(qid) else None)
        run = {'commit': commit, 'fdo': _fetch_fdo(qid, commit) if commit and lineage.valid_qid(qid) else None}
    config = {}
    if lineage.valid_qid(qid):
        query = f"?{urllib.parse.urlencode({'version': run['commit']})}" if run.get('commit') else ''
        config = _get_json(f"{DOIP_INTERNAL_URL}/doip/retrieve/{qid}/input/config.json{query}") or {}
    extras = {e.get('key'): e.get('value') for e in pkg.get('extras') or []}
    model_extras = {}
    if extras.get('model_qid'):
        try:
            model = toolkit.get_action('package_show')(
                {'user': getattr(toolkit.current_user, 'name', None)}, {'id': str(extras['model_qid']).lower()})
            model_extras = {e['key']: e['value'] for e in model.get('extras', [])}
        except Exception:
            pass
    return run_overview.view(pkg, header, run.get('fdo'), model_extras, config, run.get('commit'))


def episerve_signed_url(url):
    """Template helper: sign a DOIP component URL for the current visitor.

    Only logged-in users get a signed link (valid for ``DOIP_LINK_TTL`` seconds,
    default one hour); anonymous visitors, non-DOIP URLs, and deployments without
    ``DOIP_LINK_SECRET`` get the URL unchanged. The DOIP server accepts the link for
    restricted datasets only, for exactly that component.
    """
    if not toolkit.current_user.is_authenticated:
        return url
    doip_public_url = os.environ.get("DOIP_PUBLIC_URL", "https://doip.episerve.zib.de").rstrip("/")
    return signing.sign_doip_url(
        url,
        retrieve_base=f"{doip_public_url}/doip/retrieve/",
        secret=os.environ.get("DOIP_LINK_SECRET", ""),
        ttl=int(os.environ.get("DOIP_LINK_TTL", "3600")),
    )


# How to report a vulnerability (RFC 9116), served at /.well-known/security.txt.
SECURITY_TXT = """Contact: mailto:conrad@zib.de
Expires: 2027-12-09T00:00:00.000Z
Preferred-Languages: en, de
Canonical: https://data.episerve.zib.de/.well-known/security.txt
"""


def security_txt():
    return Response(SECURITY_TXT, content_type="text/plain; charset=utf-8")


def metabase_proxy(card_id):
    url = f"http://metabase.default.svc.cluster.local/api/public/card/{card_id}/query/json?"
    try:
        with urllib.request.urlopen(url, timeout=10) as r:
            data = r.read()
        return Response(data, content_type="application/json")
    except Exception:
        return Response("[]", status=502, content_type="application/json")


# The API server inside the cluster (for the lineage tab) and its public address (for the "as JSON" link).
API_INTERNAL_URL = os.environ.get("EPISERVE_API_INTERNAL_URL", "http://episerve-api-server.default.svc.cluster.local")
API_PUBLIC_URL = os.environ.get("EPISERVE_API_PUBLIC_URL", "https://api.episerve.zib.de")
DOIP_NAMESPACE = os.environ.get("DOIP_PUBLIC_URL", "https://doip.episerve.zib.de").rstrip("/")
# The DOIP server inside the cluster, for reading an entry's versions and its FDO at a version.
DOIP_INTERNAL_URL = os.environ.get("DOIP_INTERNAL_URL", "http://doip-server.default.svc.cluster.local").rstrip("/")


def _get_json(url, timeout=15):
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            return json.loads(r.read())
    except Exception:
        return None


def _fetch_newest(qid):
    """The object's newest commit, or None."""
    body = _get_json(f"{DOIP_INTERNAL_URL}/doip/versions/{qid}?limit=1")
    versions = body.get("versions") if isinstance(body, dict) else None
    return versions[0].get("commit_id") if versions else None


def _fetch_fdo(qid, commit):
    body = _get_json(f"{DOIP_INTERNAL_URL}/doip/retrieve/{qid}?{urllib.parse.urlencode({'version': commit})}")
    # an FDO missing at that commit comes back as {"error": ...}
    return body if isinstance(body, dict) and "kernel" in body and "error" not in body else None


def episerve_request_version():
    """Template helper: the ``?version=`` of this request when it is a full commit ID, else None."""
    return versions.valid_commit(toolkit.request.args.get("version"))


def episerve_version(pkg):
    """Template helper: the version the dataset page shows (see versions.version_view); None without ``?version=``."""
    if "version" not in toolkit.request.args:
        return None
    # asked several times per page (banner, blocks): read DOIP once per request
    cache = getattr(flask_g, "episerve_versions", None)
    if cache is None:
        cache = flask_g.episerve_versions = {}
    key = (pkg.get("name"), toolkit.request.args.get("version"))
    if key not in cache:
        cache[key] = versions.version_view(pkg, key[1], _fetch_newest, _fetch_fdo)
    return cache[key]


def episerve_file_url(res, pkg):
    """Template helper: the link of a resource for this visitor and this page's version.

    Signed for logged-in users (restricted files); at ``?version=`` a DOIP file links to that version and
    ``fdo.json`` to the FDO record at that version.
    """
    commit = episerve_request_version()
    if commit and versions.is_fdo_resource(res):
        return versions.fdo_url(pkg, commit, DOIP_NAMESPACE)
    return versions.with_version(episerve_signed_url(res.get("url") or ""), commit, DOIP_NAMESPACE)


def _json(data, status=200):
    return Response(json.dumps(data), status=status, content_type="application/json",
                    headers={"Cache-Control": "public, max-age=300"} if status == 200 else None)


def lineage_view(qid):
    """The lineage tab's data: the API's upstream lineage of ``qid`` as a diagram and steps (see lineage.py)."""
    if not lineage.valid_qid(qid):
        return _json({"error": "not a QID"}, 400)
    params = {"object": qid.upper()}
    commit = versions.valid_commit(toolkit.request.args.get("version"))
    if commit:
        params["version"] = commit
    query = urllib.parse.urlencode(params)
    url = f"{API_INTERNAL_URL.rstrip('/')}/lineage/events?{query}"
    try:
        with urllib.request.urlopen(url, timeout=30) as r:
            result = json.loads(r.read())
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return _json({"error": f"no lineage for {qid.upper()}"}, 404)
        return _json({"error": f"lineage service answered {e.code}"}, 502)
    except Exception:
        return _json({"error": "lineage service unavailable"}, 502)
    return _json(lineage.view(result, DOIP_NAMESPACE, API_PUBLIC_URL))


def pathogen_card_view(qid):
    """The Pathogen card tab's content: the API's card of ``qid``, rendered (see pathogen_card.py).

    The visitor must be allowed to see the catalog entry. ``?version=`` shows the card at that commit.
    """
    if not lineage.valid_qid(qid):
        return Response("Invalid identifier.", status=400, content_type="text/plain")
    try:
        package = toolkit.get_action("package_show")(
            {"user": getattr(toolkit.current_user, "name", None)}, {"id": qid.lower()})
    except (toolkit.ObjectNotFound, toolkit.NotAuthorized):
        return Response("Not found.", status=404, content_type="text/plain")
    if not pathogen_card.qid_for(package):
        return Response("Not a pathogen card.", status=404, content_type="text/plain")
    requested = toolkit.request.args.get("version")
    commit = versions.valid_commit(requested)
    if requested is not None and not commit:
        return Response("Invalid version.", status=400, content_type="text/plain")
    path = f"/pathogen-cards/{qid.upper()}" + (f"?version={commit}" if commit else "")
    try:
        with urllib.request.urlopen(f"{API_INTERNAL_URL.rstrip('/')}{path}", timeout=30) as r:
            answer = json.loads(r.read())
    except urllib.error.HTTPError as exc:
        status = exc.code if exc.code in (403, 404) else 502
        return Response("The pathogen card is not available.", status=status, content_type="text/plain")
    except Exception:
        answer = None
    # the Source column links to a cited publication's catalog page when the visitor may see it
    try:
        pages = pathogen_card.publication_pages(_entries(publication.index_qids(package, publication.CITES)),
                                                lambda name: toolkit.url_for("dataset.read", id=name))
    except Exception:
        pages = {}
    try:
        view = pathogen_card.view(answer, pages)
    except Exception:
        view = None
    if view is None:
        return Response("The pathogen card is not available.", status=502, content_type="text/plain")
    return Response(toolkit.render("package/snippets/pathogen_card_body.html",
                                   extra_vars={"view": view, "api_url": f"{API_PUBLIC_URL.rstrip('/')}{path}",
                                               "changes_url": f"/dataset/{qid.lower()}/changes",
                                               "notes": package.get("notes") or ""}),
                    content_type="text/html; charset=utf-8", headers={"Cache-Control": "no-store"})


def card_changes_page(name):
    """What changed between two published versions of a pathogen card (see card_diff.py).

    The visitor must be allowed to see the catalog entry. ``?from=`` and ``?to=`` are versions such as 1.1;
    without them the API takes the latest version and the one before it.
    """
    if not lineage.valid_qid(name):
        return toolkit.abort(404)
    try:
        package = toolkit.get_action("package_show")(
            {"user": getattr(toolkit.current_user, "name", None)}, {"id": name.lower()})
    except (toolkit.ObjectNotFound, toolkit.NotAuthorized):
        return toolkit.abort(404)
    qid = pathogen_card.qid_for(package)
    if not qid:
        return toolkit.abort(404)
    params = {k: v for k in ("from", "to") if (v := toolkit.request.args.get(k))}
    if not all(card_diff.VERSION.fullmatch(v) for v in params.values()):
        return toolkit.abort(400)
    path = f"/pathogen-cards/{qid}/diff" + (f"?{urllib.parse.urlencode(params)}" if params else "")
    base = API_INTERNAL_URL.rstrip("/")
    view, message, status = None, "", 200
    try:
        with urllib.request.urlopen(f"{base}{path}", timeout=30) as r:
            diff = json.loads(r.read())
        card = _get_json(f"{base}/pathogen-cards/{qid}")
        view = card_diff.view(diff, card.get("releases") if isinstance(card, dict) else [])
    except urllib.error.HTTPError as exc:
        if exc.code == 422:
            message = toolkit._("There is no earlier published version to compare this one with.")
        elif exc.code == 404:
            message, status = toolkit._("This version of the card does not exist."), 404
        else:
            message, status = toolkit._("The changes are not available right now."), 502
    except Exception:
        view = None
    if view is None and not message:
        message, status = toolkit._("The changes are not available right now."), 502
    return toolkit.render("package/card_changes.html", extra_vars={
        "view": view, "message": message, "title": package.get("title") or qid,
        "card_url": toolkit.url_for("dataset.read", id=package["name"]),
        "api_url": f"{API_PUBLIC_URL.rstrip('/')}{path}" if view else "",
    }), status


def _pinned_releases(answer: dict) -> list:
    """The ``releases`` of the pathogen card a scenario pins (they hold the date it was published); ``[]`` when
    the card has no pin or the API cannot say: the date is then left out, the tab still works."""
    qid = scenario_card.pinned_qid(answer)
    if not qid:
        return []
    try:
        with urllib.request.urlopen(f"{API_INTERNAL_URL.rstrip('/')}/pathogen-cards/{qid}", timeout=30) as r:
            releases = json.loads(r.read()).get("releases")
    except Exception:
        return []
    return releases if isinstance(releases, list) else []


def scenario_card_view(qid):
    """The Scenario tab's content: the API's scenario card of ``qid``, rendered (see scenario_card.py).

    The visitor must be allowed to see the catalog entry. ``?version=`` shows the card at that commit.
    """
    if not lineage.valid_qid(qid):
        return Response("Invalid identifier.", status=400, content_type="text/plain")
    try:
        package = toolkit.get_action("package_show")(
            {"user": getattr(toolkit.current_user, "name", None)}, {"id": qid.lower()})
    except (toolkit.ObjectNotFound, toolkit.NotAuthorized):
        return Response("Not found.", status=404, content_type="text/plain")
    if not scenario_card.qid_for(package):
        return Response("Not a scenario card.", status=404, content_type="text/plain")
    requested = toolkit.request.args.get("version")
    commit = versions.valid_commit(requested)
    if requested is not None and not commit:
        return Response("Invalid version.", status=400, content_type="text/plain")
    path = f"/scenario-cards/{qid.upper()}" + (f"?version={commit}" if commit else "")
    try:
        with urllib.request.urlopen(f"{API_INTERNAL_URL.rstrip('/')}{path}", timeout=30) as r:
            answer = json.loads(r.read())
    except urllib.error.HTTPError as exc:
        status = exc.code if exc.code in (403, 404) else 502
        return Response("The scenario card is not available.", status=status, content_type="text/plain")
    except Exception:
        answer = None
    view = scenario_card.view(answer, _pinned_releases(answer)) if isinstance(answer, dict) else None
    if view is None:
        return Response("The scenario card is not available.", status=502, content_type="text/plain")
    return Response(toolkit.render("package/snippets/scenario_card_body.html",
                                   extra_vars={"view": view, "api_url": f"{API_PUBLIC_URL.rstrip('/')}{path}"}),
                    content_type="text/html; charset=utf-8", headers={"Cache-Control": "no-store"})


def model_inputs_view(qid):
    """The Model inputs tab's content: what the API derives from the card ``qid`` for SIR and SEIR models.

    Asks ``GET /pathogen-cards/{qid}/model-parameters``, then ``…/model-parameters/{formalism}`` for each
    formalism it lists, and renders them (see model_inputs.py). Same access rules and ``?version=`` as the
    Pathogen card tab.
    """
    if not lineage.valid_qid(qid):
        return Response("Invalid identifier.", status=400, content_type="text/plain")
    try:
        package = toolkit.get_action("package_show")(
            {"user": getattr(toolkit.current_user, "name", None)}, {"id": qid.lower()})
    except (toolkit.ObjectNotFound, toolkit.NotAuthorized):
        return Response("Not found.", status=404, content_type="text/plain")
    if not pathogen_card.qid_for(package):
        return Response("Not a pathogen card.", status=404, content_type="text/plain")
    requested = toolkit.request.args.get("version")
    commit = versions.valid_commit(requested)
    if requested is not None and not commit:
        return Response("Invalid version.", status=400, content_type="text/plain")
    base = f"/pathogen-cards/{qid.upper()}/model-parameters"
    query = f"?version={commit}" if commit else ""

    def fetch(path):
        with urllib.request.urlopen(f"{API_INTERNAL_URL.rstrip('/')}{path}", timeout=30) as r:
            return json.loads(r.read())

    try:
        overview = fetch(base + query)
        names = [f.get("formalism") for f in overview.get("formalisms") or [] if isinstance(f, dict)]
        details = {n: fetch(f"{base}/{n}{query}") for n in names
                   if isinstance(n, str) and n.isalnum()}
        view = model_inputs.view(overview, details)
    except urllib.error.HTTPError as exc:
        status = exc.code if exc.code in (403, 404) else 502
        return Response("The model inputs are not available.", status=status, content_type="text/plain")
    except Exception:
        view = None
    if view is None:
        return Response("The model inputs are not available.", status=502, content_type="text/plain")
    return Response(toolkit.render("package/snippets/model_inputs_body.html",
                                   extra_vars={"view": view, "api_url": f"{API_PUBLIC_URL.rstrip('/')}{base}{query}"}),
                    content_type="text/html; charset=utf-8", headers={"Cache-Control": "no-store"})


def _model_pages():
    """Model name -> CKAN name of the model's entry (the entry's title is the model's name)."""
    found = toolkit.get_action("package_search")(
        {"user": getattr(toolkit.current_user, "name", None)},
        {"fq": "groups:type-model", "rows": 1000, "fl": "name,title"})
    return {r["title"]: r["name"] for r in found.get("results") or [] if r.get("title") and r.get("name")}


def leaderboard_view(qid):
    """The Leaderboard tab's content: the benchmark's ranking from the API server (see leaderboard.py)."""
    if not lineage.valid_qid(qid):
        return Response("Invalid identifier.", status=400, content_type="text/plain")
    try:
        package = toolkit.get_action("package_show")(
            {"user": getattr(toolkit.current_user, "name", None)}, {"id": qid.lower()})
    except (toolkit.ObjectNotFound, toolkit.NotAuthorized):
        return Response("Not found.", status=404, content_type="text/plain")
    if not leaderboard.qid_for(package):
        return Response("Not a benchmark.", status=404, content_type="text/plain")

    def fetch(path):
        with urllib.request.urlopen(f"{API_INTERNAL_URL.rstrip('/')}{path}", timeout=30) as r:
            return json.loads(r.read())

    path = None
    try:
        bid = leaderboard.benchmark_id(fetch("/benchmarks"), qid)
        if bid is None:
            return Response("No leaderboard for this benchmark.", status=404, content_type="text/plain")
        path = f"/benchmarks/{bid}/leaderboard?rank_by={leaderboard.RANK_BY}"
        best = fetch(path)
        try:
            every = fetch(f"{path}&all_runs=true")
        except Exception:
            every = None
        try:
            pages = _model_pages()
        except Exception:
            pages = {}
        view = leaderboard.view(best, every, pages)
    except urllib.error.HTTPError as exc:
        status = exc.code if exc.code in (403, 404) else 502
        return Response("The leaderboard is not available.", status=status, content_type="text/plain")
    except Exception:
        return Response("The leaderboard is not available.", status=502, content_type="text/plain")
    return Response(toolkit.render("package/snippets/leaderboard_body.html",
                                   extra_vars={"view": view, "api_url": f"{API_PUBLIC_URL.rstrip('/')}{path}"}),
                    content_type="text/html; charset=utf-8", headers={"Cache-Control": "no-store"})


def episerve_simulation(pkg):
    """Template helper: the Simulation tab of a run of a simulation model (see ``simulation.view``).

    The run's ``model_qid`` extra names the model entry, whose extras hold its model card.

    Args:
        pkg: Package dict of a model run.

    Returns:
        Output and config links and the output's columns by role, or None when the run's
        model is not a simulation model or its entry cannot be read.
    """
    extras = {e.get("key"): e.get("value") for e in (pkg or {}).get("extras") or []}
    model_qid = extras.get("model_qid")
    if not model_qid:
        return None
    try:
        model = toolkit.get_action("package_show")(
            {"user": getattr(toolkit.current_user, "name", None)}, {"id": str(model_qid).lower()})
    except Exception:
        return None
    model_extras = {e["key"]: e["value"] for e in model.get("extras", [])}
    return simulation.view(model_extras, pkg.get("resources"), lambda res: episerve_file_url(res, pkg))


def episerve_data_overview(pkg):
    """Template helper: the files the Overview tab of a dataset or benchmark reads (see ``data_overview.view``)."""
    return data_overview.view(pkg, lambda res: episerve_file_url(res, pkg))


def forecast_preview_view(qid):
    """Proxy the input and forecast preview of a public run (see ``_preview_proxy``)."""
    return _preview_proxy(qid, "forecast-preview")


def _preview_proxy(qid, endpoint):
    """Proxy a public run preview after checking the catalog visitor's access.

    Args:
        qid: Model-run identifier supplied by the tab.
        endpoint: API preview endpoint under ``/model-runs/<QID>/``.

    Returns:
        Bounded API JSON with no browser or intermediary caching.
    """
    import re

    headers = {"Cache-Control": "no-store"}
    if not re.fullmatch(r"[Qq][0-9]{1,30}", qid):
        return Response(json.dumps({"detail": "Invalid run identifier."}), status=400,
                        content_type="application/json", headers=headers)
    try:
        package = toolkit.get_action("package_show")(
            {"user": getattr(toolkit.current_user, "name", None)}, {"id": qid.lower()})
    except (toolkit.ObjectNotFound, toolkit.NotAuthorized):
        return Response(json.dumps({"detail": "Run not found or access denied."}), status=404,
                        content_type="application/json", headers=headers)
    extras = {entry["key"]: entry["value"] for entry in package.get("extras", [])}
    if extras.get("dataset_type") != "model-run" and not any(
            group.get("name") == "type-model-run" for group in package.get("groups", [])):
        return Response(json.dumps({"detail": "Model run not found."}), status=404,
                        content_type="application/json", headers=headers)
    requested = toolkit.request.args.get("version")
    commit = versions.valid_commit(requested)
    if requested is not None and not commit:
        return Response(json.dumps({"detail": "Invalid run version."}), status=400,
                        content_type="application/json", headers=headers)
    url = f"{API_INTERNAL_URL.rstrip('/')}/model-runs/{qid.upper()}/{endpoint}"
    if commit:
        url += "?" + urllib.parse.urlencode({"version": commit})
    try:
        with urllib.request.urlopen(url, timeout=120) as result:
            body = result.read(2 * 1024 * 1024 + 1)
            if len(body) > 2 * 1024 * 1024:
                raise ValueError("Preview response exceeds the size limit")
        return Response(body, content_type="application/json", headers=headers)
    except urllib.error.HTTPError as exc:
        message = "The preview is unavailable. Please retry shortly."
        try:
            error = json.loads(exc.read(4096))
            if isinstance(error.get("detail"), str):
                message = error["detail"]
        except (ValueError, AttributeError):
            pass
        return Response(json.dumps({"detail": message}), status=exc.code if exc.code in (400, 403, 404, 422, 503) else 502,
                        content_type="application/json", headers=headers)
    except Exception:
        return Response(json.dumps({"detail": "The preview service is unavailable. Please retry shortly."}), status=502,
                        content_type="application/json", headers=headers)


class EPIServeThemePlugin(plugins.SingletonPlugin):
    plugins.implements(plugins.IConfigurer)
    plugins.implements(plugins.IBlueprint)
    plugins.implements(plugins.ITemplateHelpers)
    plugins.implements(plugins.IPackageController, inherit=True)
    plugins.implements(plugins.IFacets, inherit=True)

    def before_dataset_index(self, pkg_dict):
        """Index each model run's model as one whole value ("Hide runs from model") and the "Created" date
        (``created_date``, to order the search by it)."""
        return dates.index_created(hide_models.index(pkg_dict))

    def before_dataset_search(self, search_params):
        """Leave out the runs of the models hidden with ``ext_hide_model``; order listings by "Created"."""
        if flask.has_request_context():
            dates.default_order(search_params, flask.request.endpoint, flask.request.args)
        return hide_models.exclude(search_params)

    def dataset_facets(self, facets_dict, package_type):
        """Count the runs per model; shown as the last sidebar section "Hide runs from model"."""
        facets_dict[hide_models.FIELD] = toolkit._('Hide runs from model')
        return facets_dict

    def get_helpers(self):
        return {
            "episerve_signed_url": episerve_signed_url,
            "episerve_extra_label": labels.label,
            "episerve_result_noun": entry_head.result_noun,
            "episerve_extra_value": labels.value,
            "episerve_extra_links": extra_links.links,
            "episerve_as_datetime": dates.as_datetime,
            "episerve_request_version": episerve_request_version,
            "episerve_version": episerve_version,
            "episerve_file_url": episerve_file_url,
            "episerve_model_card": model_card.model_card,
            "episerve_is_card_extra": lambda key: key in model_card.CARD_EXTRAS | pathogen_card.HIDDEN_EXTRAS | scenario_card.HIDDEN_EXTRAS | publication.HIDDEN_EXTRAS,
            "episerve_pathogen_card_qid": pathogen_card.qid_for,
            "episerve_scenario_card_qid": scenario_card.qid_for,
            "episerve_publication": publication.view,
            "episerve_entry_head": lambda pkg, title: entry_head.head(pkg, title, DOIP_NAMESPACE),
            "episerve_cited_publications": episerve_cited_publications,
            "episerve_citing_entries": episerve_citing_entries,
            "episerve_pathogen_card_examples": lambda pkg: pathogen_card.api_examples(pkg, API_PUBLIC_URL),
            "episerve_lineage_qid": lineage.qid_for,
            "episerve_leaderboard_qid": leaderboard.qid_for,
            "episerve_hidden_models": episerve_hidden_models,
            "episerve_hide_rows": episerve_hide_rows,
            "episerve_hidden_runs": episerve_hidden_runs,
            "episerve_hide_param": lambda: hide_models.PARAM,
            "episerve_hide_field": lambda: hide_models.FIELD,
            "episerve_with_created": dates.with_created,
            "episerve_run_header": episerve_run_header,
            "episerve_simulation": episerve_simulation,
            "episerve_run_overview": episerve_run_overview,
            "episerve_data_overview": episerve_data_overview,
            "episerve_lineage_api_url": lambda qid, version=None: (
                f"{API_PUBLIC_URL.rstrip('/')}/lineage/events?object={qid}" + (f"&version={version}" if version else "")),
        }

    def update_config(self, config):
        toolkit.add_template_directory(config, "templates")
        toolkit.add_resource("fanstatic", "episerve_theme")
        # the type icons of the entry header (public/episerve_theme/icons/<type>.png, waves.svg)
        toolkit.add_public_directory(config, "public")

    def get_blueprint(self):
        """Register the theme proxy routes for lineage, run previews and pathogen cards.

        Returns:
            Flask blueprint containing the theme endpoints.
        """
        bp = Blueprint("episerve_theme", __name__)
        bp.add_url_rule(
            "/metabase-proxy/<card_id>",
            view_func=metabase_proxy,
        )
        bp.add_url_rule("/.well-known/security.txt", view_func=security_txt)
        bp.add_url_rule("/lineage-view/<qid>", view_func=lineage_view)
        bp.add_url_rule("/forecast-preview/<qid>", view_func=forecast_preview_view)
        bp.add_url_rule("/pathogen-card-view/<qid>", view_func=pathogen_card_view)
        bp.add_url_rule("/dataset/<name>/changes", view_func=card_changes_page)
        bp.add_url_rule("/scenario-card-view/<qid>", view_func=scenario_card_view)
        bp.add_url_rule("/model-inputs-view/<qid>", view_func=model_inputs_view)
        bp.add_url_rule("/leaderboard-view/<qid>", view_func=leaderboard_view)
        return bp
