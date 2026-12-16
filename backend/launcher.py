"""Interactive first run. Only the local console may select a repository."""

from pathlib import Path

from .domain import Stop
from .remote import register
from .service import Kolbar


def first_run(home, menu=False):
    saved = (home / "state.db").exists() and Kolbar(home).call("status")
    if saved and not menu:
        return []
    print("\nKolbar | Direct Git transfer")
    print("  Enter / 1   Try demo: Publisher (Laptop 09) -> Receiver (Company 04)")
    print("  5           Receiver (Company): select an existing Git folder first")
    print("  4           Publisher (Laptop): select your project and paste the company code")
    print("  6           Legacy task demo")
    if saved:
        print("  0           Open saved project")
    else:
        print("  2 / 3       Legacy task setup: Receiver (internal) / Publisher (laptop)")
    print("Data folder:", home)
    while True:
        choice = input("Choose [1]: ").strip() or "1"
        if choice == "6":
            return ["--legacy-demo"]
        if saved and choice == "0":
            return []
        if saved and choice in ("2", "3"):
            continue
        if choice in ("4", "5"):
            path = Path(input("Existing Git folder (absolute path): ").strip().strip('"'))
            pairing = input("Company pairing code: ").strip() if choice == "4" else ""
            try:
                dest = home
                if saved:
                    dest = home.with_name(home.name + ("-company" if choice == "5" else "-laptop"))
                connect(dest, path, choice == "5", pairing)
                if saved:
                    print(f'Next time use --home "{dest}"')
                    return ["--home", str(dest)]
                return []
            except (Stop, OSError) as exc:
                print("Cannot connect:", exc)
                continue
        if choice == "1":
            return ["--demo"]
        if choice == "3":
            return []
        if choice == "2":
            source = input("Bare Git folder or HTTPS .git URL: ").strip().strip('"')
            try:
                value = register(source)
            except (Stop, OSError, ValueError):
                print("Invalid repository. Use an absolute bare path or HTTPS URL without credentials.")
                continue
            return ["--gitea" if value.startswith("https://") else "--remote", value]


def connect(home, path, company, pairing):
    if not path.is_absolute():
        raise Stop("UNSAFE_PATH", "Use an absolute repository path")
    app = Kolbar(home)
    state = app.call("status")
    role = "internal" if company else "laptop"
    source = str(path.resolve(strict=True))
    if state:
        if state.get("source") != source or state["role"] != role:
            raise Stop("ALREADY_CONFIGURED", "Choose a separate --home")
    else:
        state = app.call("connect", role=role, source=source, pairing=pairing)
    if company:
        print("Laptop pairing code:", state["pairing"])
