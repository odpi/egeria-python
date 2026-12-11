"""
This is an ongoing experiment in parsing and playing with Dr.Egeria docs
"""
import os
import sys
import click
from loguru import logger
from rich.console import Console
from rich.prompt import Prompt

from pyegeria.core._exceptions import PyegeriaException, print_basic_exception
from pyegeria.core.config import settings, resolve_egeria_credentials
from md_processing.dr_egeria import process_md_file_v2
import asyncio

# Configure logging
log_format = "{time} | {level} | {function} | {line} | {message} | {extra}"
logger.remove()
logger.add(sys.stderr, level="WARNING", format=log_format, colorize=True)
logger.add("debug_log.log", rotation="1 day", retention="1 week", compression="zip", level="WARNING", format=log_format,
           colorize=True)

# Load configuration from config/config.json with environment variable overrides
app_config = settings.Environment

# Get configuration values with environment variable fallbacks
EGERIA_VIEW_SERVER = os.environ.get("EGERIA_VIEW_SERVER", app_config.egeria_view_server)
EGERIA_VIEW_SERVER_URL = os.environ.get("EGERIA_VIEW_SERVER_URL", app_config.egeria_view_server_url)
# User credentials: resolved via the standard pyegeria config utility, which already
# honors the full precedence chain (OS env > .env file > default) — a raw
# os.environ.get() here would silently miss credentials that only exist in .env.
# Kept for importers; the CLI itself resolves credentials when it runs (ISSUE-161).
EGERIA_USER, EGERIA_USER_PASSWORD = resolve_egeria_credentials()
EGERIA_WIDTH = int(os.environ.get("EGERIA_WIDTH", settings.Environment.egeria_width or 190))
EGERIA_JUPYTER = os.environ.get("EGERIA_JUPYTER", str(settings.Environment.egeria_jupyter)).lower() in ("true", "1", "yes")

console = Console(width=EGERIA_WIDTH)

@click.command("process_markdown_file", help="Process a markdown file and return the output as a string.")
@click.argument("input_file", default="dr_egeria_intro_part1.md", required=False)
@click.option("--output-folder", help="Output folder.", default="", required=False)
@click.option("--directive", default="validate", help="How to process the file (display/validate/process). "
              "Overridden by --validate or --process flags.",
              type=click.Choice(["display", "validate", "process"], case_sensitive=False), prompt=False)
@click.option("--validate", "do_validate", is_flag=True, default=False,
              help="Shortcut: validate the file against Egeria without making changes (overrides --directive)")
@click.option("--process", "do_process", is_flag=True, default=False,
              help="Shortcut: execute all commands and make permanent changes in Egeria (overrides --directive)")
@click.option("--server", default=EGERIA_VIEW_SERVER, help="Egeria view server to use.")
@click.option("--url", default=EGERIA_VIEW_SERVER_URL, help="URL of Egeria platform to connect to")
@click.option("--userid", default=None,
              help="Egeria user. Defaults to EGERIA_USER (env var), then the User Profile in config.json or .env; resolved when the command runs.")
@click.option("--user_pass", default=None,
              help="Egeria user password. Defaults to EGERIA_USER_PASSWORD (env var), then the User Profile in config.json or .env; resolved when the command runs.")
@click.option("--parse-summary", default="none", help="When to show parse summaries",
              type=click.Choice(["all", "errors", "none"], case_sensitive=False))
@click.option("--attribute-logs", default="info", help="Per-attribute log verbosity",
              type=click.Choice(["debug", "info", "none"], case_sensitive=False))
@click.option("--advanced", is_flag=True, default=False,
              help="Use Advanced usage level — shows additional attributes (default: Basic)")
@click.option("--summary-only", is_flag=True, default=False, help="Only display the summary table and errors/warnings")
@click.option("--debug", is_flag=True, default=False, help="Print each Egeria API request URL and body to the console")
@click.option("--local-only", is_flag=True, default=False,
              help="Dashboard Sheet commands write the local JSON store only, not Egeria "
                   "(sets PYEGERIA_DASHBOARD_SHEETS_LOCAL_ONLY)")
@logger.catch
def process_markdown_file(input_file: str, output_folder: str, directive: str,
                          do_validate: bool, do_process: bool,
                          server: str, url: str, userid: str,
                          user_pass: str, parse_summary: str, attribute_logs: str, advanced: bool,
                          summary_only: bool, debug: bool, local_only: bool = False) -> None:
    """
    Process a markdown file by parsing and executing Dr. Egeria md_commands. Write output to a new file.

    Directive resolution order (highest priority first):
      1. --process flag  → process
      2. --validate flag → validate
      3. --directive     → value provided (default: validate)

    \b
    Exit status:
      0  every command succeeded (an element already up to date counts)
      1  the file ran, and one or more commands failed or never ran
      2  the input file or folder wasn't found or couldn't be read, or a usage error
      3  the file holds no Dr.Egeria command
      4  the run couldn't complete (sign-in or connection failure, or the batch failed)
    For a folder, the highest status of its files. Validate mode uses the same codes.
    """
    # Resolve directive: explicit shortcut flags take priority
    if do_process:
        directive = "process"
    elif do_validate:
        directive = "validate"
    # else: use --directive as-is (default "validate")

    usage_level = "Advanced" if advanced else "Basic"
    if local_only:
        os.environ["PYEGERIA_DASHBOARD_SHEETS_LOCAL_ONLY"] = "1"
    from md_processing.dr_egeria import EXIT_OK, EXIT_RUN_FAILED
    status = EXIT_OK
    try:
        # Instantiate the client
        from pyegeria import EgeriaTech
        userid, user_pass = resolve_egeria_credentials(userid, user_pass)
        client = EgeriaTech(server, url, userid, user_pass)
        client.create_egeria_bearer_token()

        status = asyncio.run(process_md_file_v2(
            input_file=input_file,
            output_folder=output_folder,
            directive=directive,
            client=client,
            parse_summary=parse_summary,
            attribute_logs=attribute_logs,
            usage_level=usage_level,
            summary_only=summary_only,
            debug=debug,
        ))
        logger.info(f"Called process_markdown_file with input file {input_file}")
    except PyegeriaException as e:
        console.print_exception()
        print_basic_exception(e)
        logger.error(f"Error processing markdown file {input_file}: {e}")
        status = EXIT_RUN_FAILED
    except Exception as e:
        console.print_exception()
        logger.error(f"Unexpected error processing markdown file {input_file}: {e}")
        status = EXIT_RUN_FAILED
    # The exit status says whether the commands succeeded (see EXIT_* in md_processing/dr_egeria.py).
    sys.exit(status if isinstance(status, int) else EXIT_OK)


def _running_in_pycharm_debugger() -> bool:
    return sys.gettrace() is not None or os.environ.get("PYCHARM_HOSTED") is not None

if __name__ == "__main__":
    process_markdown_file()
