from pathlib import Path


def _find_flask_entrypoint(project_path):
    """Return the first matching Flask entrypoint filename."""
    for candidate in ("app.py", "main.py", "server.py", "run.py"):
        if (project_path / candidate).is_file():
            return candidate
    return "app.py"


def generate_dockerfile(project_path, stack):
    """Generate a minimal Dockerfile for Node.js or Flask applications."""
    project_path = Path(project_path)

    if stack == "Node.js":
        content = """FROM node:22-alpine
WORKDIR /app
COPY package*.json ./
RUN npm install --omit=dev
COPY . .
EXPOSE 3000
CMD ["npm", "start"]
"""

    elif stack == "Flask":
        entrypoint = _find_flask_entrypoint(project_path)
        has_requirements = (project_path / "requirements.txt").is_file()
        install_block = (
            "COPY requirements.txt ./\nRUN pip install --no-cache-dir -r requirements.txt"
            if has_requirements
            else "RUN pip install --no-cache-dir flask"
        )
        content = f"""FROM python:3.12-slim
WORKDIR /app
{install_block}
COPY . .
EXPOSE 5000
CMD ["python", "{entrypoint}"]
"""

    else:
        raise ValueError(f"Unsupported stack: {stack}")

    dockerfile_path = project_path / "Dockerfile"
    dockerfile_path.write_text(content, encoding="utf-8")

    print(f"[KubePulse] Dockerfile generated: {dockerfile_path}")
    return dockerfile_path
