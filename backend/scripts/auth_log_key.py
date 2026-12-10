"""Print the private auth-log search key without putting the contact into shell history."""

import sys
from getpass import getpass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi import HTTPException  # noqa: E402

from app.core.auth_events import identifier_log_key  # noqa: E402
from app.services.auth_service import normalize_identifier  # noqa: E402


def main() -> None:
    try:
        _, identifier = normalize_identifier(getpass("Email или телефон (ввод скрыт): "))
    except HTTPException:
        raise SystemExit("Укажите корректный email или телефон") from None
    except (EOFError, KeyboardInterrupt):
        raise SystemExit("Ввод отменён") from None
    print(f"identifier_key={identifier_log_key(identifier)}")


if __name__ == "__main__":
    main()
