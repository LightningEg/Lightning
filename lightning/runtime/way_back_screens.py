"""The way back's two screens (3.3): one button to the newest copy that opens, and the days to pick another from. The same
screens serve records that did not open and Settings › Backups › Go back to an earlier day."""
from __future__ import annotations

from starlette.requests import Request
from starlette.responses import RedirectResponse

from . import way_back
from .session import ProfileError, RestoreNeedsRepair

LENT = "Your records are on another device now. Bring them home first, from Your PC, then go back."


def register(app, session, devices, page) -> None:
    def waiting():
        """The records that did not open, while their key still waits; None once it expired."""
        stuck = session.way_back
        if stuck is not None and not stuck.waiting:
            stuck = session.way_back = None
        return stuck

    def paths_now():
        if session.container is not None:
            going = session.journal is None and session.borrowed is None and session.role.writable and session.paths.profile is not None
            return session.paths if going else None
        stuck = waiting()
        return session._select(stuck.db_path) if stuck is not None else None

    def screen(request: Request, mode: str, *, chosen: str = "", error: str = "", status: int = 200):
        paths, stuck = paths_now(), waiting()
        if paths is None:
            return RedirectResponse("/settings" if session.container else "/profiles", 303)
        kept = way_back.copies(paths)
        copy = next((item for item in way_back.copies(paths, every=True) if item.name == chosen), None)
        if copy is None and stuck is not None:
            copy = stuck.copy
        if mode == "back" and copy is None and stuck is None:
            mode = "back-days"   # an open profile picks its day first
        return page(request, mode, error=error, status=status, copy=copy, copies=kept, stuck=stuck,
                    selected=stuck.db_path if stuck is not None else "")

    @app.get("/profiles/back")
    async def back(request: Request):
        return screen(request, "back", chosen=request.query_params.get("copy", ""))

    @app.get("/profiles/back/days")
    async def days(request: Request):
        return screen(request, "back-days")

    @app.post("/profiles/back")
    async def go_back(request: Request):
        form = await request.form()
        paths = paths_now()
        if paths is None:
            return RedirectResponse("/settings" if session.container else "/profiles", 303)
        selected = str(paths.db_path)
        name = next((item.name for item in way_back.copies(paths, every=True) if item.name == form.get("copy")), "")
        if not name:
            return screen(request, "back-days", error="Pick a day.", status=400)
        if devices.blocks_restore(selected):   # an old copy would fork records another device holds
            return screen(request, "back", chosen=name, error=LENT, status=400)
        try:
            session.go_back(name)
            devices.after_unlock(session.paths)
        except RestoreNeedsRepair as exc:
            app.state.container = session.container
            return page(request, "unlock", error=str(exc), status=400, selected=selected, restore_repair=True)
        except ProfileError:
            app.state.container = session.container
            return screen(request, "back-days", error="That copy does not open. Nothing was changed. Pick another day.", status=400)
        app.state.container = session.container
        from lightning.ui.web import redirect
        return redirect("/", "Your records are back")
