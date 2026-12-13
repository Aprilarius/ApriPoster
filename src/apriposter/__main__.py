from __future__ import annotations

import asyncio

from apriposter.main import run_app


def main() -> None:
    try:
        asyncio.run(run_app())
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
