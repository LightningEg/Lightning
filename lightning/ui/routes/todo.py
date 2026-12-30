"""To do, the one list (IV-11AR): the same rows and the same count on the phone, the PC and Overview. Needs you, its
groups and the Weekly review were three more lists of the same things; their addresses open this one."""
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from lightning.core.dates import today
from lightning.core.errors import LightningError
from lightning.transactions.duplicates import keep_both
from lightning.workflows import reminder_schedule
from lightning.workflows import todo as workflow
from lightning.workflows.reminders import ReminderService
from ..from_todo import TODO, asked_from
from ..i18n import translate
from ..web import container, redirect, render, settled_save

router = APIRouter()


@router.get("/todo")
async def todo(request: Request):
    return render(request, "todo.html", screen=workflow.build(container(request), today()))


@router.get("/needs-you")
@router.get("/needs-you/{key}")
@router.get("/review")
async def one_list(key: str = ""):
    return redirect(TODO)


@router.post("/todo/visibility")
async def visibility(request: Request):
    """Forget a row or a whole group, or bring it back (NF-12BG); nothing is paid or posted, and one Undo takes it back."""
    form = await request.form()
    action = form.get("action")
    msg = ""
    if action in ("dismiss", "restore"):
        n = workflow.set_dismissed(container(request), today(), [str(key) for key in form.getlist("key")], action == "dismiss")
        if n and action == "dismiss":
            msg = "Forgot 1 thing" if n == 1 else f"Forgot {n} things"
        elif n:
            msg = "It is back on the list"
    if form.get("back") in ("/home", "/"):
        return redirect(str(form["back"]), msg)
    return redirect(asked_from(request.headers.get("referer", "")) or TODO, msg)


@router.post("/todo/keep-both")
async def keep_the_pair(request: Request):
    """Keep both on a possible duplicate: the pair is not offered again; nothing is merged (3AY8)."""
    form = await request.form()
    back = asked_from(request.headers.get("referer", "")) or TODO
    try:
        keep_both(container(request), int(str(form.get("keep_id", "0")) or 0), int(str(form.get("drop_id", "0")) or 0), today())
    except (LightningError, ValueError) as exc:
        return redirect(back, getattr(exc, "message", "These two are no longer offered."))
    return redirect(back, "Both kept.")


@router.post("/reminders/settings")
async def reminders_settings(request: Request):
    c = container(request)
    form = await request.form()
    with settled_save(request, c, undo_label='Reminder preference'):
        c.settings.set("reminders_enabled", "1" if form.get("enabled") == "1" else "0")
    reminder_schedule.refresh(c, force=True)  # NF-3AU2: on writes the schedule, off removes it
    reminder_schedule.switched(form.get("enabled") == "1")  # NF-3AU3: the Windows app's daily task follows
    return redirect("/settings", "Reminder preference saved.")


@router.get("/reminders/due.json")
async def due_reminders(request: Request):
    c = getattr(request.app.state, "container", None)
    if c is None or c.db.closed or c.db.read_only:
        return JSONResponse({"enabled": False, "items": []}, headers={"Cache-Control": "no-store"})
    service = ReminderService(c)
    reminder_schedule.refresh(c)  # NF-3AU2: the closed-app schedule, rewritten at most once a day
    locale = c.settings.get("locale") or "en"
    items = [{**item, "label": translate(item["label"], locale), "detail": translate(item["detail"], locale)} for item in service.due()]
    return JSONResponse({"enabled": service.enabled, "items": items}, headers={"Cache-Control": "no-store"})
