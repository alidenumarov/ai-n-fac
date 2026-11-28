"""Паспорт открытой модели с Hugging Face Hub. Публичным репозиториям токен не нужен."""

import httpx2
from huggingface_hub import HfApi
from huggingface_hub.errors import RepositoryNotFoundError

FIELDS = ["cardData", "safetensors", "downloads", "likes", "lastModified"]


class HubUnavailable(Exception):
    """Hub не ответил: нет сети, таймаут или ошибка на их стороне."""


class RepoNotFound(Exception):
    """Такого репозитория на Hub нет (или он закрыт)."""


class HubClient:
    def __init__(self, token: str = ""):
        self.api = HfApi()
        self.token = token or False   # False: не брать токен из кэша на диске

    def model_card(self, repo: str) -> dict:
        try:
            info = self.api.model_info(repo, expand=FIELDS, token=self.token, timeout=15)
        except RepositoryNotFoundError as error:
            raise RepoNotFound(repo) from error
        except (httpx2.HTTPError, OSError) as error:   # сюда же попадают ошибки HTTP от Hub
            raise HubUnavailable(str(error)) from error
        card = info.card_data or {}
        return {
            "hf_repo": repo,
            "license": card.get("license"),
            "parameters": info.safetensors.total if info.safetensors else None,
            "downloads": info.downloads,
            "likes": info.likes,
            "last_modified": info.last_modified,
            "url": f"https://huggingface.co/{repo}",
        }
