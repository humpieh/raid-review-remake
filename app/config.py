from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    database_url: str
    wcl_client_id: str
    wcl_client_secret: str
    secret_key: str
    app_password: str

    model_config = {"env_file": ".env"}


settings = Settings()
