"""Print the path of the Claude Code binary bundled with Help Me AI.

Used by "Sign in to Claude.bat": calling ``python -m helpmeai.claude_path``
needs no quotes, which avoids cmd's quote stripping inside ``for /f``.
Prints nothing if the bundled binary is missing.
"""

from helpmeai.assistant.subscription import bundled_cli_path


def main() -> None:
    print(bundled_cli_path() or "")


if __name__ == "__main__":
    main()
