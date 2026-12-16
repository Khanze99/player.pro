"""Calendar rules shared by roster badges and birthday notifications."""

import calendar
from datetime import date


def is_birthday_on(birthdate: date | None, day: date) -> bool:
    if birthdate is None or birthdate > day:
        return False
    month, birth_day = birthdate.month, birthdate.day
    if (month, birth_day) == (2, 29) and not calendar.isleap(day.year):
        birth_day = 28
    return (month, birth_day) == (day.month, day.day)
