from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "企业资料 RAG 问答系统"
    data_dir: Path = Path("data")
    source_dir: Path = Path("data/documents")
    upload_dir: Path = Path("data/uploads")
    index_dir: Path = Path("data/index")
    database_path: Path = Path("data/rag.sqlite3")

    llm_api_key: str = ""
    llm_base_url: str = "https://api.deepseek.com"
    llm_model: str = "deepseek-chat"
    llm_temperature: float = 0.2

    embedding_model: str = "BAAI/bge-m3"
    embedding_device: str = "cuda"

    chunk_size: int = 500
    chunk_overlap: int = 120

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8")

    def ensure_dirs(self) -> None:
        for path in [self.data_dir, self.source_dir, self.upload_dir, self.index_dir]:
            path.mkdir(parents=True, exist_ok=True)


@lru_cache
def get_settings() -> Settings:
    settings = Settings()
    settings.ensure_dirs()
    return settings
