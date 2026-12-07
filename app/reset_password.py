"""Reset a user's password from the command line.

Usage: python -m app.reset_password <email>
"""
import argparse
import getpass
import sys

from sqlalchemy import select

from app.core.security import hash_password
from app.db.session import SessionLocal
from app.models import User


def main() -> None:
    parser = argparse.ArgumentParser(description="Reset a user's password.")
    parser.add_argument("email", help="User email address")
    args = parser.parse_args()

    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.email == args.email.lower()))
        if not user:
            print(f"User not found: {args.email}", file=sys.stderr)
            sys.exit(1)
        pwd = getpass.getpass("New password (8+ chars): ")
        if len(pwd) < 8:
            print("Password must be at least 8 characters.", file=sys.stderr)
            sys.exit(1)
        user.password_hash = hash_password(pwd)
        db.commit()
        print(f"Password updated for {user.email}")


if __name__ == "__main__":
    main()
