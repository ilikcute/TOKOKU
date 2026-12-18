__all__ = [
    "get_bot_runtime_status",
    "reload_telegram_bot",
    "start_telegram_bot_if_configured",
    "stop_telegram_bot",
]


def __getattr__(name: str):
    if name in __all__:
        from app.services.telegram import manager
        return getattr(manager, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
