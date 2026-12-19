from pathlib import Path
from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    demo_mode:bool=False
    satellite_enabled:bool=False
    sla_vaa_hours:int=Field(24,gt=0)
    sla_mao_hours:int=Field(24,gt=0)
    sla_dao_hours:int=Field(24,gt=0)
    cluster_radius_km:float=Field(5,gt=0)
    cluster_min_claims:int=Field(5,ge=3)
    jwt_secret: SecretStr = Field(min_length=32)
    refresh_token_secret: SecretStr = Field(min_length=32)
    web_origin: str = Field(pattern=r"^https?://[A-Za-z0-9.-]+(:[0-9]+)?$")
    database_path: Path
    access_token_expiry_minutes: int = Field(default=30, ge=1)
    refresh_token_expiry_days: int = Field(default=7, ge=1)
    idle_timeout_minutes: int = Field(default=60, ge=1)
    max_concurrent_sessions: int = Field(default=5, ge=1)


settings = Settings()
