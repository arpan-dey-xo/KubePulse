import re
import subprocess
from pathlib import Path
from urllib.parse import urlparse


def clone_repository(repo_url):
    """Clone a public GitHub repo into samples/, or pull latest if already cloned."""
    parsed = urlparse(repo_url)

    if parsed.hostname != "github.com":
        raise ValueError("Only public GitHub repositories are supported.")

    parts = parsed.path.strip("/").split("/")

    if len(parts) != 2:
        raise ValueError("Invalid GitHub repository URL.")

    owner, repo = parts
    repo = repo.removesuffix(".git")

    if not re.fullmatch(r"[A-Za-z0-9_.-]+", owner):
        raise ValueError("Invalid GitHub owner.")

    if not re.fullmatch(r"[A-Za-z0-9_.-]+", repo):
        raise ValueError("Invalid repository name.")

    project_root = Path(__file__).resolve().parent.parent
    destination = project_root / "samples" / f"{owner}-{repo}"

    if destination.exists():
        if (destination / ".git").is_dir():
            print(f"[KubePulse] Updating existing repository: {destination.name}...")
            subprocess.run(
                ["git", "-C", str(destination), "pull", "--ff-only"],
                check=True,
            )
            return destination
        raise FileExistsError(f"Directory already exists and is not a git repo: {destination}")

    print(f"[KubePulse] Cloning {owner}/{repo}...")

    subprocess.run(
        ["git", "clone", "--depth", "1", f"https://github.com/{owner}/{repo}.git", str(destination)],
        check=True
    )

    return destination


def detect_stack(project_path):
    """Detect whether project_path is a Node.js or Python Flask application."""
    project_path = Path(project_path)

    package_file = project_path / "package.json"
    requirements_file = project_path / "requirements.txt"
    ignored_dirs = {".git", ".venv", "venv", "node_modules", "__pycache__"}
    python_files = [
        p for p in project_path.rglob("*.py")
        if not any(part in ignored_dirs for part in p.parts)
    ]

    is_node = package_file.exists()

    is_flask = False

    if requirements_file.exists():
        requirements = requirements_file.read_text(
            encoding="utf-8", errors="ignore"
        ).lower()

        is_flask = bool(re.search(r"^flask([<=>!~].*)?$", requirements, re.M))

    if not is_flask:
        for file in python_files:
            content = file.read_text(encoding="utf-8", errors="ignore")

            if re.search(r"from\s+flask\s+import|import\s+flask", content):
                is_flask = True
                break

    if is_node and is_flask:
        return "Ambiguous: both Node.js and Flask detected"

    if is_node:
        return "Node.js"

    if is_flask:
        return "Flask"

    return "Unsupported application"


if __name__ == "__main__":
    import sys

    if len(sys.argv) != 2:
        print("Usage: python src/repository.py <github-repository-url>")
        sys.exit(1)

    try:
        path = clone_repository(sys.argv[1])
        stack = detect_stack(path)

        print(f"[KubePulse] Repository: {path.name}")
        print(f"[KubePulse] Detected stack: {stack}")

    except (ValueError, FileExistsError, subprocess.CalledProcessError) as error:
        print(f"[KubePulse] Error: {error}")
        sys.exit(1)
