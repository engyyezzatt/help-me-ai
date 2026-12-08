"""Start the app: ``python -m helpmeai`` (or ``helpmeai`` once installed).

Use ``--browser`` to open it in your web browser instead of its own window,
which is handy for debugging.
"""

from __future__ import annotations

import argparse


def main() -> None:
    parser = argparse.ArgumentParser(prog="helpmeai", description="Help Me AI desktop app")
    parser.add_argument("--browser", action="store_true",
                        help="open in the web browser instead of a desktop window")
    args = parser.parse_args()

    from .ui.app import run_app
    run_app(native=not args.browser)


if __name__ in {"__main__", "__mp_main__"}:
    main()
