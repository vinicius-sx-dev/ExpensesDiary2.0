"""One short lesson per day, the same for everybody. Adding a lesson is adding an item to lessons.json.

Prepared to grow: each lesson has a stable id, a topic and a level, so a future "Aprender" screen can
list them without changing what already exists.
"""

import json
from datetime import date
from pathlib import Path

from fastapi import APIRouter, Depends

from app.schemas import today
from app.security import current_user

LESSONS = json.loads(Path(__file__).with_name("lessons.json").read_text(encoding="utf-8"))["lessons"]
START = date(2026, 12, 25)

router = APIRouter(prefix="/lessons", tags=["Educação financeira"])


def lesson_for(day):
    return LESSONS[(day - START).days % len(LESSONS)]


@router.get("/today")
def lesson(user=Depends(current_user)):
    return lesson_for(today())
