"""JobPilot: MCP-first job discovery and human-approved application tracking."""

from importlib.metadata import PackageNotFoundError, version

try:
    __version__ = version("jobpilot")
except PackageNotFoundError:  # running from a source checkout without install
    __version__ = "0.0.0"
