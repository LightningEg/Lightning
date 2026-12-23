"""Owner, 2026-12-23: a row or a heading says its name; what it is or does waits behind "?" or inside it. These places had a line
of explanation under almost every name."""
import re
from pathlib import Path

import pytest

TEMPLATES = Path(__file__).parents[1] / "lightning/ui/templates"
LITERAL = re.compile(r"""</(?:span|label|b|h1|h2|h3)>\s*<(?:small|p class="(?:muted small|phone-note)")>\{\{\s*['"]([^'"]{12,})['"]\|tr\(locale\)\s*\}\}</""")
IN_NAME = re.compile(r"""\|tr\(locale\) \}\}<small>\{\{\s*['"]([^'"]{12,})['"]\|tr\(locale\)\s*\}\}</small>""")


@pytest.mark.parametrize("page", ["settings/index.html", "phone/settings/index.html", "import.html", "phone/import.html",
                                  "onboarding/setup.html", "phone/start/account.html"])
def test_no_row_explains_itself_on_the_outside(page):
    text = (TEMPLATES / page).read_text(encoding="utf-8")
    said = [line for line in LITERAL.findall(text) + IN_NAME.findall(text) if "MB" not in line]  # a file limit is a fact you act on
    assert said == []
