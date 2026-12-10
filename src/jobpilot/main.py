from jobpilot.config.logging import configure_logging
from jobpilot.config.settings import get_settings
from jobpilot.mcp_server.server import mcp


def main() -> None:
    settings = get_settings()
    configure_logging(settings.log_level)
    mcp.run(transport=settings.mcp_transport)


if __name__ == "__main__":
    main()
