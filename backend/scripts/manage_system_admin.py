"""Create/reset the isolated root password interactively; never accept it in argv/env."""

import argparse
import asyncio
import getpass
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi import HTTPException  # noqa: E402
from pydantic import SecretStr, ValidationError  # noqa: E402
from sqlalchemy.exc import SQLAlchemyError  # noqa: E402

from app.database import AsyncSessionLocal  # noqa: E402
from app.schemas.ops_admin import SystemPasswordIn  # noqa: E402
from app.services import ops_admin_service  # noqa: E402


def read_password() -> SystemPasswordIn:
    if not sys.stdin.isatty():
        raise SystemExit("Нужен интерактивный терминал: docker compose exec без -T")
    first = getpass.getpass("Новый пароль root (16–128 символов): ")
    second = getpass.getpass("Повторите пароль: ")
    if first != second:
        raise SystemExit("Пароли не совпадают; изменений нет")
    try:
        return SystemPasswordIn(password=SecretStr(first))
    except ValidationError:
        raise SystemExit("Нужно 16–128 символов, не только пробелы; изменений нет") from None


async def manage(password: SystemPasswordIn | None) -> None:
    async with AsyncSessionLocal() as db:
        if password is None:
            await ops_admin_service.disable_root(db)
        else:
            await ops_admin_service.set_root_password(db, password)


def main() -> None:
    parser = argparse.ArgumentParser(description="Системный root SQLAdmin, не пользователь клуба")
    parser.add_argument("--disable", action="store_true", help="Заблокировать root и отозвать его сессии")
    args = parser.parse_args()
    try:
        password = None if args.disable else read_password()
        asyncio.run(manage(password))
    except (EOFError, KeyboardInterrupt):
        raise SystemExit("Операция отменена") from None
    except (SQLAlchemyError, HTTPException):
        raise SystemExit("Не удалось изменить root. Проверьте БД и применение миграции.") from None
    print(
        "Root заблокирован; сессии отозваны."
        if args.disable
        else "Системный root готов. Пароль сохранён только как Argon2id-хэш; прежние сессии отозваны."
    )


if __name__ == "__main__":
    main()
