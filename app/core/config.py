from pydantic_settings import BaseSettings

class Settings(BaseSettings):
    anthropic_api_key: str
    aws_s3_bucket: str
    aws_region: str = "us-east-1"
    aws_access_key_id: str = ""
    aws_secret_access_key: str = ""
    aws_session_token: str = ""
    app_secret: str
    claude_model: str = "claude-opus-4-7"
    chat_model: str = "claude-sonnet-4-6"
    hitl_cost_threshold_eur: float = 500.0
    claim_hash_db_path: str = "data/claim_hashes"

    class Config:
        env_file = ".env"

settings = Settings()
