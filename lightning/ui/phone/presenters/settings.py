"""The phone's Settings page (templates/phone/settings/index.html, IV-11M8): the profile card's name, the day of the
newest backup, and the figure on each Your setup row (IV-11V), which the shared page does not work out."""
from __future__ import annotations

from datetime import datetime

from lightning.core.dates import fmt_date, today


def present(request, c, context: dict) -> dict:
    session = getattr(request.app.state, "profile_session", None)
    name = (getattr(session, "name", "") or "").strip()
    try:
        newest = max(path.stat().st_mtime for path in c.backup_files())
        last = datetime.fromtimestamp(newest).date().isoformat()
    except (ValueError, OSError):
        last = ""
    base = {"profile_name": name, "last_backup_day": last, "display_name": c.settings.get("display_name") or ""}
    if context.get("section", "general") not in ("", "general"):
        if context.get("section") == "currencies":   # IV-11AN2: a currency's row names the accounts that hold it
            held: dict[str, list[str]] = {}
            for account in c.accounts.list(active_only=True):
                held.setdefault(account.currency, []).append(account.name)
            base |= {"currency_accounts": {code: names for code, names in held.items() if len(names) <= 2},
                     "today_iso": today().isoformat()}
        if context.get("section") == "targets":
            from lightning.ui.phone.screens.targets import editor
            base |= {"editor": editor(c)}
        return base  # a section (Currencies, Budget settings) shows none of the rows below
    checks = c.integrity.checks(fmt_date(today()))
    setup = {"categories": len(c.categories.pickable()), "payees": len(c.counterparties.list_all()),  # not money: counts
             "rules": len(c.rules.list()),  # not money: a count
             "checks": {"total": len(checks), "passed": sum(k.status == "PASS" for k in checks),  # not money: counts
                        "issues": sum(k.status == "ISSUE" for k in checks)}}  # not money: a count
    return base | {"setup": setup}
