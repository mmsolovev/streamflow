"""Service modules must be reusable by workers without HTTP routes or CLIs."""
import ast
from pathlib import Path


def test_services_do_not_import_web_or_cli_modules():
    root = Path(__file__).resolve().parents[1]
    violations = []
    for file in (root / "services").rglob("*.py"):
        tree = ast.parse(file.read_text(encoding="utf-8-sig"))
        for node in ast.walk(tree):
            if not isinstance(node, (ast.Import, ast.ImportFrom)):
                continue
            prefix = f"{node.module}." if isinstance(node, ast.ImportFrom) else ""
            for alias in node.names:
                name = prefix + alias.name + "."
                if name.startswith(("backend.", "fastapi.", "pipeline.orchestrator.", "database.sync_clips.")):
                    violations.append(f"{file.relative_to(root)}:{node.lineno} {name[:-1]}")
    assert not violations, violations


def test_legacy_clip_import_delegates_to_service():
    from database import sync_clips
    from services import clip_sync

    for name in clip_sync.__all__:
        assert getattr(sync_clips, name) is getattr(clip_sync, name)
