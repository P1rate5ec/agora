"""Staff routes of the "Launch" page (launch.py, launch_view.py). Totals only: no route here takes or returns an id."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Response
from sqlalchemy.orm import Session

from agora.core.auth import Principal
from agora.core.db import get_db
from agora.modules.tripwire.api import exports_open

from . import launch_view, service
from . import today as today_view
from .api import staff_human

router = APIRouter()


@router.get("/today")
def today(p: Principal = Depends(staff_human), db: Session = Depends(get_db)) -> dict:
    """The staff start screen: what waits, since when, what is late, and what needs a second person. No content."""
    return today_view.today(db, p)


@router.get("/launch")
def launch_figures(p: Principal = Depends(staff_human), db: Session = Depends(get_db)) -> dict:
    """The funnel, day by day and by invite week, as ranges of five people. Counted once a day."""
    return launch_view.figures(db)


@router.get("/launch/health")
def launch_health(p: Principal = Depends(staff_human), db: Session = Depends(get_db)) -> dict:
    """What members may be feeling right now: failed set-ups, mail, deliveries, page errors, open reports and tickets."""
    return launch_view.health(db)


@router.post("/launch/export", dependencies=[Depends(exports_open)])
def launch_export(p: Principal = Depends(staff_human), db: Session = Depends(get_db)) -> Response:
    """The figures as CSV. Written to the staff log."""
    service.record(db, p, "staffaudit.launch_export", (), ("launch_figures", None))
    name = launch_view.file_name(launch_view.figures(db)["last_day"])
    return Response(content=launch_view.export_csv(db), media_type="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="{name}"', "Cache-Control": "no-store"})
