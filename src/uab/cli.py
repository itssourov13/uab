"""CLI entrypoint for UniversalAIBridge."""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path
from typing import Optional

import click
import httpx
import uvicorn
import yaml
from rich.console import Console
from rich.table import Table

from uab import __version__
from uab.core.logging import setup_logging, get_logger

console = Console()
logger = get_logger("cli")


def _load_config(config_path: Optional[str] = None) -> dict:
    candidates = []
    if config_path:
        candidates.append(Path(config_path))
    candidates.append(Path("config/default.yaml"))
    candidates.append(Path(__file__).resolve().parents[2] / "config" / "default.yaml")
    # Also check cwd-relative and home
    candidates.append(Path.home() / ".uab" / "config.yaml")

    for p in candidates:
        if p.is_file():
            with open(p) as f:
                return yaml.safe_load(f) or {}
    return {}


def _server_base(cfg: dict) -> str:
    host = cfg.get("server", {}).get("host", "127.0.0.1")
    port = cfg.get("server", {}).get("port", 3927)
    return f"http://{host}:{port}"


@click.group()
@click.version_option(version=__version__, prog_name="uab")
def main() -> None:
    """UniversalAIBridge – thin LLM provider for web AI sessions."""
    pass


# --------------------------------------------------------------------------
# start
# --------------------------------------------------------------------------

@main.command()
@click.option("--host", default=None, help="Bind host (default from config)")
@click.option("--port", default=None, type=int, help="Bind port (default from config)")
@click.option("--config", "config_path", default=None, help="Path to config YAML")
@click.option("--headless/--no-headless", default=None, help="Run browser headless")
def start(
    host: Optional[str],
    port: Optional[int],
    config_path: Optional[str],
    headless: Optional[bool],
) -> None:
    """Start the UniversalAIBridge daemon (HTTP server + managed browser)."""
    cfg = _load_config(config_path)
    server_cfg = cfg.get("server", {})
    browser_cfg = cfg.get("browser", {})
    log_cfg = cfg.get("logging", {})

    bind_host = host or server_cfg.get("host", "127.0.0.1")
    bind_port = port or server_cfg.get("port", 3927)
    user_data_dir = browser_cfg.get("user_data_dir", "~/.uab/browser_data")
    is_headless = headless if headless is not None else browser_cfg.get("headless", False)
    slow_mo = browser_cfg.get("slow_mo", 50)
    log_level = log_cfg.get("level", "INFO")
    log_file = log_cfg.get("file")

    setup_logging(level=log_level, log_file=log_file)

    console.print(f"[bold green]UniversalAIBridge[/bold green] v{__version__}")
    console.print(f"Starting on [cyan]http://{bind_host}:{bind_port}[/cyan]")
    browser_mode = (cfg.get("browser") or {}).get("mode", "managed")
    cdp_url = (cfg.get("browser") or {}).get("cdp_url", "http://127.0.0.1:9222")
    console.print(f"Browser mode: {browser_mode} (headless={is_headless})")
    if browser_mode == "managed":
        console.print(f"User data dir: {user_data_dir}")
    else:
        console.print(f"CDP URL: {cdp_url}")
    console.print("Press Ctrl+C to stop.\n")

    async def _run():
        from uab.browser.managed import ManagedBrowserMode
        from uab.browser.existing import ExistingBrowserMode
        from uab.core.provider import ProviderService
        from uab.core.session import SessionManager
        from uab.server import create_app

        if browser_mode == "existing":
            browser = ExistingBrowserMode(cdp_url=cdp_url)
            await browser.start()
            console.print("[green]✓ Existing browser connected via CDP[/green]")
        else:
            browser = ManagedBrowserMode(
                user_data_dir=user_data_dir,
                headless=is_headless,
                slow_mo=slow_mo,
            )
            await browser.start()
            console.print("[green]✓ Managed browser started[/green]")

        session_mgr = SessionManager(
            browser=browser,
            default_provider=cfg.get("providers", {}).get("default", "chatgpt"),
        )

        from uab.core.security import SecurityConfig, SecurityPolicy, ApprovalMode, cli_approval_callback
        sec_cfg = cfg.get("security", {})
        mode_str = sec_cfg.get("approval_mode", "off")
        try:
            mode = ApprovalMode(mode_str)
        except ValueError:
            mode = ApprovalMode.OFF
        security = SecurityPolicy(
            SecurityConfig(
                approval_mode=mode,
                max_message_length=sec_cfg.get("max_message_length", 100000),
                rate_limit_per_minute=sec_cfg.get("rate_limit_per_minute", 20),
                approval_callback=cli_approval_callback if mode != ApprovalMode.OFF else None,
            )
        )
        feat = cfg.get("features", {})
        tool_tx = bool(feat.get("tool_translation_enabled", True))
        provider = ProviderService(
            session_mgr,
            security=security,
            tool_translation_enabled=tool_tx,
        )
        # recreate app with capability flag
        api_token = (cfg.get("server") or {}).get("api_token") or None
        app = create_app(
            provider_service=provider,
            tool_translation_enabled=tool_tx,
            api_token=api_token,
        )

        config = uvicorn.Config(
            app,
            host=bind_host,
            port=bind_port,
            log_level=log_level.lower(),
        )
        server = uvicorn.Server(config)
        try:
            await server.serve()
        finally:
            console.print("\nShutting down…")
            await session_mgr.close_all()
            await browser.stop()
            console.print("[green]✓ Stopped[/green]")

    try:
        asyncio.run(_run())
    except KeyboardInterrupt:
        console.print("\n[yellow]Interrupted[/yellow]")


# --------------------------------------------------------------------------
# status
# --------------------------------------------------------------------------

@main.command()
@click.option("--config", "config_path", default=None, help="Path to config YAML")
def status(config_path: Optional[str]) -> None:
    """Check whether the Bridge server is running and list models."""
    cfg = _load_config(config_path)
    base = _server_base(cfg)

    console.print(f"[bold]UniversalAIBridge[/bold] v{__version__}")
    console.print(f"Endpoint: {base}")

    try:
        with httpx.Client(timeout=3.0) as client:
            r = client.get(f"{base}/health")
            if r.status_code == 200:
                console.print("[green]✓ Server is up[/green]")
            else:
                console.print(f"[red]Server returned {r.status_code}[/red]")
                sys.exit(1)

            r = client.get(f"{base}/v1/models")
            if r.status_code == 200:
                models = r.json().get("data", [])
                table = Table(title="Available models")
                table.add_column("ID", style="cyan")
                table.add_column("Owned by")
                for m in models:
                    table.add_row(m.get("id", ""), m.get("owned_by", ""))
                console.print(table)
            else:
                console.print("[yellow]Could not fetch models[/yellow]")
    except httpx.ConnectError:
        console.print("[red]✗ Server is not running[/red]")
        console.print("Start it with: [bold]uab start[/bold]")
        sys.exit(1)
    except Exception as exc:
        console.print(f"[red]Error: {exc}[/red]")
        sys.exit(1)


# --------------------------------------------------------------------------
# models (shortcut)
# --------------------------------------------------------------------------

@main.command("models")
@click.option("--config", "config_path", default=None)
def models_cmd(config_path: Optional[str]) -> None:
    """List models advertised by a running Bridge."""
    cfg = _load_config(config_path)
    base = _server_base(cfg)
    try:
        with httpx.Client(timeout=3.0) as client:
            r = client.get(f"{base}/v1/models")
            r.raise_for_status()
            for m in r.json().get("data", []):
                console.print(m.get("id", ""))
    except httpx.ConnectError:
        console.print("[red]Server is not running. Start with: uab start[/red]")
        sys.exit(1)


# --------------------------------------------------------------------------
# session group (informational – real session state lives inside the daemon)
# --------------------------------------------------------------------------

@main.group()
def session() -> None:
    """Session management helpers (informational)."""
    pass


@session.command("list")
@click.option("--config", "config_path", default=None)
def session_list(config_path: Optional[str]) -> None:
    """List sessions.

    Note: In the current MVP, session state lives inside the running daemon.
    This command shows a reminder and the configured default provider.
    Full remote session listing can be added via a /v1/sessions endpoint later.
    """
    cfg = _load_config(config_path)
    default = cfg.get("providers", {}).get("default", "chatgpt")
    console.print(f"Default provider: [cyan]{default}[/cyan]")
    console.print(
        "Session state is owned by the running daemon.\n"
        "Use the OpenAI-compatible API; the Bridge reuses healthy sessions "
        "per provider automatically."
    )
    console.print("\nTo force a fresh conversation, pass [bold]force_new_session: true[/bold] in the request body.")


@session.command("new")
@click.option("--provider", default=None, help="Provider name (chatgpt|gemini|grok)")
@click.option("--config", "config_path", default=None)
def session_new(provider: Optional[str], config_path: Optional[str]) -> None:
    """Hint how to start a new conversation via the API."""
    cfg = _load_config(config_path)
    base = _server_base(cfg)
    prov = provider or cfg.get("providers", {}).get("default", "chatgpt")
    console.print(f"To start a new {prov} conversation, POST to {base}/v1/chat/completions with:")
    console.print(
        json.dumps(
            {
                "model": prov,
                "messages": [{"role": "user", "content": "Hello"}],
                "force_new_session": True,
            },
            indent=2,
        )
    )


# --------------------------------------------------------------------------
# config
# --------------------------------------------------------------------------

@main.command("config")
@click.option("--config", "config_path", default=None)
def config_show(config_path: Optional[str]) -> None:
    """Show the effective configuration."""
    cfg = _load_config(config_path)
    console.print_json(data=cfg)


# --------------------------------------------------------------------------
# version (also available via --version)
# --------------------------------------------------------------------------

@main.command()
def version() -> None:
    """Print version."""
    console.print(__version__)


if __name__ == "__main__":
    main()
