"""Supported loopback launcher with safe Uvicorn logging."""

import logging
from copy import deepcopy

import uvicorn
from starlette.types import ASGIApp, Message, Receive, Scope, Send
from uvicorn.config import LOGGING_CONFIG

from app.main import create_app


class SafeServerFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        if record.exc_info or record.exc_text or record.stack_info:
            record.msg = "Server operation failed code=server_operation_failed"
            record.args = ()
            record.exc_info = None
            record.exc_text = None
            record.stack_info = None
        return True


def server_config(app: ASGIApp, port: int = 8000) -> uvicorn.Config:
    async def serve(scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "lifespan":
            await app(scope, receive, send)
            return

        async def send_lifespan(message: Message) -> None:
            # Lifespan failures can carry a preformatted traceback as text.
            if message["type"] in {"lifespan.startup.failed", "lifespan.shutdown.failed"}:
                phase = message["type"].split(".")[1]
                message = {
                    "type": message["type"],
                    "message": f"Server operation failed code=server_operation_failed phase={phase}",
                }
            await send(message)

        await app(scope, receive, send_lifespan)

    config = deepcopy(LOGGING_CONFIG)
    config["filters"] = {"safe_server": {"()": SafeServerFilter}}
    config["handlers"]["default"]["filters"] = ["safe_server"]
    config["loggers"]["taskflow.http"] = {
        "handlers": ["default"],
        "level": "INFO",
        "propagate": False,
    }
    return uvicorn.Config(
        serve,
        host="127.0.0.1",
        port=port,
        http="h11",
        proxy_headers=False,
        access_log=False,
        log_config=config,
    )


def main() -> None:
    uvicorn.Server(server_config(create_app())).run()


if __name__ == "__main__":
    main()
