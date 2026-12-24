from typing import Literal

from pydantic import AnyHttpUrl, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    factcheck_mode: Literal["demo", "live"] = "demo"
    tavily_api_key: SecretStr = SecretStr("")
    llm_base_url: AnyHttpUrl = AnyHttpUrl("https://api.openai.com/v1")
    llm_api_key: SecretStr = SecretStr("")
    llm_model: str = "gpt-4o-mini"
