"""Does the app-wide search understand Arabic? Asks it for every page, action and category by its own on-screen name."""
import datetime
import pathlib
import tempfile

import _root  # noqa: F401  (finds the checkout before Lightning is imported)

from lightning.bootstrap import build
from lightning.samples import load_mohab_2026
from lightning.ui.i18n import translate
from lightning.ui.search_index import ACTIONS, PAGES, entry, matches
from lightning.workflows.answers import answer

c = build(pathlib.Path(tempfile.mkdtemp()) / "t.db")
load_mohab_2026(c)
c.zakat.set_enabled(True) if hasattr(c.zakat, "set_enabled") else None
places = [p for p in PAGES + ACTIONS if p[1] != "/zakat" or c.zakat.enabled()]
found = lambda q, href: any(m["href"] == href for m in matches(c, q))
print("pages and actions:", len(places), "English", sum(found(p[0], p[1]) for p in places),
      "Arabic", sum(found(translate(p[0], "ar"), p[1]) for p in places))
cats = [x for x in c.categories.tree() if x.active and not x.is_root]
category = lambda q: any(m["kind"] == "Category" for m in matches(c, q))
print("categories:", len(cats), "English", sum(category(x.name) for x in cats),
      "Arabic", sum(category(translate(x.name, "ar")) for x in cats))
today = datetime.date(2026, 10, 2)
for q in ("eating out last month", "المطاعم الشهر اللي فات", "carrefour last month", "carrefour الشهر اللي فات",
          "food & groceries this month", "الأكل والبقالة الشهر ده"):
    a = answer(c, q, today)
    print("answer:", q, "->", f"{a['name']} {a['total']}" if a else "nothing")
for q in ("transportation 120", "المواصلات 120", "مواصلات 120"):
    print("quick add:", q, "->", (entry(c, q) or {}).get("href"))
