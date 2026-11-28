"""Give an existing account the admin role (needed to edit the tariff).

    docker compose run --rm web python -m scripts.make_admin you@example.com
"""
import sys


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) != 1:
        raise SystemExit("Usage: python -m scripts.make_admin <email>")
    email = argv[0].strip().lower()

    from app import create_app
    from app.db import execute, query

    app = create_app()
    with app.app_context():
        user = query("SELECT id, name FROM users WHERE email = %s", (email,), one=True)
        if not user:
            raise SystemExit(f"No account with email {email}. Register it in the app first.")
        execute("UPDATE users SET role = 'admin' WHERE id = %s", (user["id"],))
        print(f"{user['name']} ({email}) is now an admin.")


if __name__ == "__main__":
    main()
