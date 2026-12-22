"""Create a source-only submission archive using explicit file patterns."""
import argparse
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile


ROOT = Path(__file__).resolve().parents[1]
INCLUDE = (
    "README.md", "AGENTS.md", "CODEX_HANDOFF.md", "EVALUATION.md", ".gitignore",
    "docs/*.md", "docs/evidence/checks.txt", "docs/evidence/*.png", "docs/evidence/role-ui/*.png", "contracts/*.md",
    "contracts/solve_request.json", "contracts/solve_response.json",
    "backend/.env.example", "backend/manage.py", "backend/requirements*.txt",
    "backend/pytest*.ini", "backend/config/*.py", "backend/planner/**/*.py",
    "backend/lawreview/**/*.py", "backend/engine/**/*.py", "backend/engine/tests/sample*.json",
    "backend/planner/fixtures/community_demo.json", "backend/engine/api/solve_request.json",
    "backend/engine/api/solve_response.json",
    "frontend/.env.example", "frontend/package*.json", "frontend/index.html", "frontend/vite.config.js",
    "frontend/src/**/*.js", "frontend/src/**/*.vue", "frontend/src/**/*.css",
    "tests/*.py",
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    output = parser.parse_args().output
    if output.suffix.lower() != ".zip":
        parser.error("ZIP 확장자를 사용하세요.")
    files = sorted({path for rule in INCLUDE for path in ROOT.glob(rule) if path.is_file()})
    if any(path.resolve() != path or "__pycache__" in path.parts for path in files):
        parser.error("포함 경로에 링크나 캐시가 있습니다.")
    with ZipFile(output, "x", compression=ZIP_DEFLATED) as archive:
        for path in files:
            archive.write(path, Path("13-pjt") / path.relative_to(ROOT))
    print(f"{len(files)}개 파일을 저장했습니다.")


if __name__ == "__main__":
    main()
