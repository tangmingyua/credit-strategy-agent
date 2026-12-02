"""从环境变量和仓库根目录的 .env 读取配置。

密钥只出现在本地 .env，不要写入代码、日志或前端。
"""

from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

# backend/credit_strategy_agent/config.py → 仓库根目录
_REPO_ROOT = Path(__file__).resolve().parents[2]
_ENV_FILE = _REPO_ROOT / ".env"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=_ENV_FILE if _ENV_FILE.exists() else ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # 策略库 PostgreSQL（与 docker-compose.yml 对应），不是 hscredit 样本库
    database_url: str = "postgresql+psycopg://csa:csa@localhost:5432/credit_strategy_agent"
    # OpenAI 兼容接口，仅后端读取；不要打印这些字段
    model_base_url: str = ""
    model_api_key: str = ""
    model_name: str = ""


settings = Settings()
