from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "sqlite:///./twiggy.db"
    token_ttl_hours: int = 720
    # Folder with the built web app, served at "/". Empty: the API only.
    static_dir: str = ""
    cors_origins: list[str] = ["http://localhost:5173"]
    # Public host names allowed on /mcp, e.g. ["twiggy.example.com"]. Empty: not checked.
    mcp_allowed_hosts: list[str] = []

    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.8-flash"
    gemini_fallback_model: str = "gemini-3.5-flash-lite"
    # Empty: the agent talks to the MCP server in this process.
    mcp_url: str = ""

    delivery_fee: int = 30
    travel_speed_kmph: float = 25.0
    second_confirmation_above: int = 2000
    confirmation_ttl_seconds: int = 600
    max_quantity_per_item: int = 50
    enforce_open_hours: bool = False
    timezone: str = "Asia/Kolkata"
    # Seconds spent in each status before the simulator moves the order on.
    order_step_seconds: int = 30
    simulator_tick_seconds: int = 5


settings = Settings()
