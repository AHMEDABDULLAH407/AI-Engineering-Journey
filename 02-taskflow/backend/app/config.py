from dataclasses import dataclass

APP_TITLE = "TaskFlow API"
APP_VERSION = "2.0.0"


@dataclass(frozen=True, slots=True)
class Settings:
    api_host: str = "127.0.0.1:8000"
    ui_origin: str = "http://127.0.0.1:5173"
