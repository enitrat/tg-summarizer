import asyncio
from pathlib import Path
from typing import Annotated

import typer

from .config import SummarizerProvider

app = typer.Typer(add_completion=False, help="Telegram chat summarizer.")


def resolve_summarizer(
    provider: SummarizerProvider | None,
    model: str | None,
):
    from .summarizer import resolve_summarizer_options, validate_provider_config

    summarizer = resolve_summarizer_options(provider, model)
    validate_provider_config(summarizer.provider)
    return summarizer


def validate_config() -> None:
    try:
        from .config import settings
    except Exception as exc:
        typer.echo(f"Configuration error: {exc}", err=True)
        typer.echo("Expected TELEGRAM_API_ID and TELEGRAM_API_HASH.", err=True)
        raise typer.Exit(1) from exc

    _ = settings


@app.command()
def run(
    dry_run: Annotated[bool, typer.Option("--dry-run", "-d")] = False,
    provider: Annotated[SummarizerProvider | None, typer.Option("--provider")] = None,
    model: Annotated[str | None, typer.Option("--model")] = None,
    debug: Annotated[bool, typer.Option("--debug")] = False,
) -> None:
    from .client import run_client
    from .logging import setup_logging

    setup_logging(debug=debug)
    validate_config()
    try:
        summarizer = resolve_summarizer(provider, model)
    except ValueError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(1) from exc

    try:
        asyncio.run(run_client(dry_run=dry_run, summarizer=summarizer))
    except KeyboardInterrupt:
        typer.echo("Stopped.")


@app.command()
def summarize(
    output_dir: Annotated[str | None, typer.Option("--output", "-o")] = None,
    prompt: Annotated[str | None, typer.Option("--prompt", "-p")] = None,
    provider: Annotated[SummarizerProvider | None, typer.Option("--provider")] = None,
    model: Annotated[str | None, typer.Option("--model")] = None,
    debug: Annotated[bool, typer.Option("--debug")] = False,
) -> None:
    from .cli_summarize import run_cli_summarize
    from .logging import setup_logging

    setup_logging(debug=debug)
    validate_config()
    try:
        summarizer = resolve_summarizer(provider, model)
    except ValueError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(1) from exc

    try:
        asyncio.run(
            run_cli_summarize(
                output_dir=Path(output_dir) if output_dir else None,
                custom_prompt=prompt,
                summarizer=summarizer,
            )
        )
    except KeyboardInterrupt:
        typer.echo("Cancelled.")


@app.command("generate-session")
def generate_session() -> None:
    from .generate_session import main as generate_session_main

    asyncio.run(generate_session_main())


def main() -> None:
    app()
