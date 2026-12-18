from pathlib import Path
from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    jwt_secret: SecretStr = Field(min_length=32)
    web_origin: str = Field(pattern=r"^https?://[A-Za-z0-9.-]+(:[0-9]+)?$")
    database_path: Path


settings = Settings()
