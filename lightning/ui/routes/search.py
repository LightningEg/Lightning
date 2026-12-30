"""The Search page and the Ctrl-K command bar: both ask the one matcher (lightning.ui.search_index)."""
from __future__ import annotations

import json

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from lightning.assets.catalog import ranked, search_score
from lightning.core.matching import rank_choices


from ..i18n import translate
from ..search_index import ACTIONS, GROUPS, PAGES, _fold_search_text, _score, entry, fmt_amount, matches, page_results  # noqa: F401  (tests and callers read them here)
from ..web import container, privacy_on, render

router = APIRouter()


@router.get("/search")
async def search(request: Request):
    c = container(request)
    query = " ".join(str(request.query_params.get("q", "")).split())
    if request.query_params.get("format") == "json":
        results = matches(c, query, privacy=privacy_on(request))
        if c.settings.get("locale") == "ar":
            # Page, action and account-type words are the app's own; a name someone typed has no entry and stays.
            results = [{**row, "label": translate(row["label"], "ar") if row["kind"] in ("Page", "Action", "Search", "Category") else row["label"],
                        "context": translate(row.get("context", ""), "ar")} for row in results]
        return JSONResponse({"query": query, "results": results})
    return render(request, "search.html", **page_results(c, query, privacy_on(request)))


@router.post("/search/picker")
async def scoped_picker(request: Request):
    """Rank the current enabled options of a picker; submitted values remain explicit choices."""
    form = await request.form(max_fields=5)
    raw, query = str(form.get("choices", "")), str(form.get("q", ""))
    if len(raw) > 512_000 or len(query) > 256:
        return JSONResponse({"error": "Too many choices."}, status_code=400)
    try:
        choices = json.loads(raw)
        if (not isinstance(choices, list) or len(choices) > 4000
                or any(not isinstance(row, dict) or not isinstance(row.get("id"), str)
                       or any(not isinstance(row.get(key, ""), str) or len(row.get(key, "")) > 512
                              for key in ("label", "context", "code")) for row in choices)):
            raise ValueError
    except (ValueError, TypeError):
        return JSONResponse({"error": "Invalid choices."}, status_code=400)
    if form.get("kind") == "Investment" and query.strip():  # by ticker, English or Arabic name, its words in any order
        rows = ranked(choices, lambda row, level: search_score(query, row.get("label", ""), row.get("code", ""),
                                                               extra=row.get("context", ""), level=level))
        return JSONResponse({"ids": [row["id"] for row in rows[:80]]})
    return JSONResponse({"ids": rank_choices(query, choices, str(form.get("kind", "Text")))})
