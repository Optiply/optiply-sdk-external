"""`optiply` command: sign in, sign out and show who is signed in.

    optiply login            # browser sign-in (opens login.optiply.com)
    optiply login --device   # no browser on this machine: confirm a code elsewhere
    optiply status
    optiply logout
"""

from __future__ import annotations

import argparse
import sys

from .auth import AuthError
from .login import LOGIN_CLIENTS, login_browser, login_device, logout, status


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="optiply", description="Sign in to Optiply for the SDK and its MCP server.")
    parser.add_argument("--environment", choices=sorted(LOGIN_CLIENTS), default="production")
    commands = parser.add_subparsers(dest="command", required=True)
    login_parser = commands.add_parser("login", help="Sign in with your Optiply account")
    login_parser.add_argument("--device", action="store_true",
                              help="Sign in by confirming a code on another device (no browser here)")
    commands.add_parser("logout", help="Sign out and forget the stored sign-in")
    commands.add_parser("status", help="Show who is signed in")
    args = parser.parse_args(argv)

    try:
        if args.command == "login":
            result = (login_device if args.device else login_browser)(args.environment)
            print(f"Signed in to Optiply ({args.environment}) as {result.get('email') or 'your account'}.")
        elif args.command == "logout":
            outcome = logout(args.environment)
            print({"signed_out": "Signed out.",
                   "forgotten": "Sign-in removed from this machine (it could not be revoked; it expires on its own).",
                   "not_signed_in": "Not signed in."}[outcome])
        else:
            current = status(args.environment)
            print(f"Signed in to Optiply ({args.environment}) as {current.get('email') or 'your account'}."
                  if current else f"Not signed in to Optiply ({args.environment}). Run `optiply login`.")
    except AuthError as exc:
        print(f"optiply: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
