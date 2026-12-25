"""Replace YOUR_GITHUB_NAME with your GitHub user name in all project files.

Usage:  python tools/set_repo.py alice
Заменяет YOUR_GITHUB_NAME на ваше имя на GitHub во всех файлах проекта.
"""
import pathlib
import sys

if len(sys.argv) != 2:
    sys.exit("Usage: python tools/set_repo.py <github-user-name>")
name = sys.argv[1]
root = pathlib.Path(__file__).resolve().parent.parent
changed = 0
for path in root.rglob("*"):
    if (not path.is_file() or path == pathlib.Path(__file__).resolve() or ".git" in path.parts
            or path.suffix in {".exe", ".png", ".zip"}):
        continue
    try:
        text = path.read_text(encoding="utf-8")
    except Exception:
        continue
    if "YOUR_GITHUB_NAME" in text:
        path.write_text(text.replace("YOUR_GITHUB_NAME", name), encoding="utf-8")
        changed += 1
        print("updated", path.relative_to(root))
print(f"Done, files changed: {changed}")
