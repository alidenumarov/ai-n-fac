"""Где лежат прогоны. Сейчас это JSON-файлы в runs/, в проде на этом месте была бы база данных."""

import logging
import os
import tempfile
from pathlib import Path

from pydantic import ValidationError

from app.schemas import Run


class RunStore:
    def __init__(self, folder: Path):
        self.folder = folder
        self.folder.mkdir(parents=True, exist_ok=True)
        self.runs: dict[str, Run] = {}
        for path in sorted(folder.glob("*.json")):   # прогоны с прошлых запусков и записи ментора
            try:
                run = Run.model_validate_json(path.read_text(encoding="utf-8"))
            except (ValidationError, OSError):
                logging.getLogger("model_scout").warning("Пропускаем повреждённый прогон: %s", path)
                continue
            if run.status in ("queued", "running"):  # сервер остановили посреди прогона
                run.status, run.error = "failed", "сервер перезапущен во время прогона"
            self.runs[run.id] = run

    def save(self, run: Run) -> None:
        self.runs[run.id] = run
        path = self.folder / f"{run.id}.json"
        # Атомарная замена: остановка процесса не оставит половину JSON.
        fd, temporary = tempfile.mkstemp(dir=self.folder, suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as file:
                file.write(run.model_dump_json(indent=1))
            os.replace(temporary, path)
        finally:
            Path(temporary).unlink(missing_ok=True)

    def get(self, run_id: str) -> Run | None:
        return self.runs.get(run_id)

    def all(self) -> list[Run]:
        return sorted(self.runs.values(), key=lambda run: run.created_at)
