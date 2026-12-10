"""Grant platform administrator privileges to an existing account from a trusted shell."""

import argparse

from sqlalchemy import select

from .db import Session
from .models import User


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("email")
    parser.add_argument("--revoke", action="store_true")
    args = parser.parse_args()
    with Session() as db:
        account = db.scalar(
            select(User).where(
                User.email == args.email.strip().lower(), User.demo.is_(False)
            )
        )
        if account is None:
            parser.error("Register a real account first.")
        account.platform_admin = not args.revoke
        db.commit()
        print("Platform access updated.")


if __name__ == "__main__":
    main()
