from __future__ import annotations

import json

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response
from sqlalchemy.orm import Session

from ..db import get_session
from ..utils.report import to_html, to_markdown
from .analysis import load_analysis

router = APIRouter(prefix="/api", tags=["reports"])


@router.get("/reports/{analysis_id}")
def get_report(analysis_id: str, format: str = Query("md", pattern="^(md|html|json)$"), download: bool = True,
               session: Session = Depends(get_session)) -> Response:
    r = load_analysis(session, analysis_id).result
    if format == "md":
        body, media = to_markdown(r), "text/markdown; charset=utf-8"
    elif format == "html":
        body, media = to_html(r), "text/html; charset=utf-8"
    else:
        body, media = json.dumps(r, indent=2), "application/json"
    headers = {"Content-Disposition": f'{"attachment" if download else "inline"}; filename="dependenx-{analysis_id}.{format}"'}
    return Response(content=body, media_type=media, headers=headers)
