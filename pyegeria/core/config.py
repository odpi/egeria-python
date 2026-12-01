"""
SPDX-License-Identifier: Apache-2.0
Copyright Contributors to the ODPi Egeria project.

This module manages configuration information for pyegeria and pyegeria clients.

The load_app_config() function loads configuration information:
1) Default configuration variables are specified in the Pydantic models below.
2) Environment variables are loaded from the .env file using pydantic-settings.
   - PYEGERIA_ROOT_PATH and PYEGERIA_CONFIG_FILE are loaded first to locate the config file
   - Additional environment variables are loaded from the operating system
3) We construct a path to an external configuration JSON file from the Environment Variables
   - PYEGERIA_ROOT_PATH
   - PYEGERIA_CONFIG_FILE
4) If a valid configuration file is found, the configuration will be loaded on top of the default configuration.
5) We then update the in-memory configuration from Environment Variables, if set.

The result is that Environment Variable values take priority over configuration file values which override the defaults.

The get_app_config() function is used by other modules to get configuration information from the configuration structure
and makes it available as a Pydantic model.

"""
import inspect
import os
import json
from typing import List, Optional, Dict, Any

from loguru import logger
from pydantic import BaseModel, Field, ConfigDict
from pydantic_settings import BaseSettings, SettingsConfigDict

logger.disable("pyegeria")
# --- Pydantic Settings for Environment Variables ---

class PyegeriaSettings(BaseSettings):
    """Top-level environment settings for pyegeria.

    This class centralizes discovery of important filesystem paths and default
    configuration values. It can be constructed directly or via `with_env_file`
    to load overrides from a specific .env-like file.
    """
    """
    Settings loaded from environment variables using pydantic-settings.
    This class is used to load environment variables from the .env file.
    
    The .env file path can be specified when creating an instance of this class
    by passing the `_env_file` parameter. If not specified, it defaults to ".env"
    in the current directory.
    """
    # Core settings needed to locate the config file
    pyegeria_root_path: str = ""
    pyegeria_config_directory: str = ""
    pyegeria_config_file: str = "config.json"
    
    # Additional settings that can be loaded from .env
    egeria_width: int = 200
    # Default page size for paged find/relationship queries (pyegeria.core._globals
    # .max_paging_size). Egeria's server enforces its own hard maximum on some
    # operations (e.g. findRelationshipsBetweenMetadataElements rejected 5000 with
    # "greater than the allowable maximum of 1000" -- OMAG-COMMON-400-010, hit live
    # 2026-08-17 after a server upgrade changed that limit) -- keeping this
    # env-configurable means a future limit change is a .env edit, not a grep across
    # every hardcoded page_size literal in every caller.
    egeria_max_page_size: int = 500
    # TLS verification of the Egeria platform's certificate (pyegeria.core._globals
    # .ssl_verify). Off by default because the quickstart platforms use self-signed
    # certificates; turn on for any deployment with a real certificate.
    pyegeria_ssl_verify: bool = False
    # Optional CA bundle (PEM) to verify against instead of certifi's, e.g. the
    # quickstart's own CA. Only used when pyegeria_ssl_verify is on.
    pyegeria_ca_bundle: str = ""
    # Renamed: format_sets -> report_specs
    pyegeria_user_report_specs_dir: str = "~/.pyegeria/report_specs"
    egeria_user_name: str = Field(default="", validation_alias="EGERIA_USER")
    egeria_user_password: str = ""
    egeria_usage_level: str = "Advanced"
    
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False
    )
    
    @classmethod
    def with_env_file(cls, env_file: str):
        """
        Create a PyegeriaSettings instance with a specific .env file.
        
        Args:
            env_file: Path to the .env file to load
            
        Returns:
            PyegeriaSettings: A new PyegeriaSettings instance
        """
        # Create a new class with a custom model_config that specifies the env_file
        class CustomSettings(cls):
            model_config = SettingsConfigDict(
                env_file=env_file,
                env_file_encoding="utf-8",
                extra="ignore",
                case_sensitive=False
            )
        
        # Create and return an instance of the custom class
        return CustomSettings()


# --- Pydantic Models for Configuration ---

class EnvironmentConfig(BaseModel):
    """Runtime environment parameters that influence formatting and behavior."""
    """Environment configuration settings"""
    egeria_width: int = Field(default=200, alias="Egeria Width")
    egeria_max_page_size: int = Field(default=500, alias="Egeria Max Page Size")
    pyegeria_ssl_verify: bool = Field(default=False, alias="Pyegeria SSL Verify")
    pyegeria_ca_bundle: str = Field(default="", alias="Pyegeria CA Bundle")
    egeria_outbox: str = Field(default="egeria-outbox", alias="Egeria Outbox")
    egeria_inbox: str = Field(default="egeria-inbox", alias="Egeria Inbox")
    dr_egeria_inbox: str = Field(default="egeria-inbox/dr-egeria-inbox", alias="Dr.Egeria Inbox")
    dr_egeria_outbox: str = Field(default="egeria-outbox/dr-egeria-outbox", alias="Dr.Egeria Outbox")
    egeria_engine_host_url: str = Field(default="", alias="Egeria Engine Host URL")
    egeria_engine_host: str = Field(default="qs-engine-host", alias="Egeria Engine Host")
    egeria_glossary_path: str = Field(default="glossary", alias="Egeria Glossary Path")
    egeria_integration_daemon_url: str = Field(default="https://localhost:9443", alias="Egeria Integration Daemon URL")
    egeria_integration_daemon: str = Field(default="qs-integration-daemon", alias="Egeria Integration Daemon")
    egeria_jupyter: bool = Field(default=True, alias="Egeria Jupyter")
    egeria_kafka_endpoint: str = Field(default="localhost:9192", alias="Egeria Kafka Endpoint")
    egeria_kroki_url: str = Field(default="", alias="Egeria Kroki URL")
    egeria_mermaid_folder: str = Field(default="egeria-outbox/mermaid-graphs", alias="Egeria Mermaid Folder")
    egeria_mermaid_asset_base_url: str = Field(default="", alias="Egeria Mermaid Asset Base URL")
    egeria_normalize_mermaid: bool = Field(default=True, alias="Egeria Normalize Mermaid")
    egeria_metadata_store: str = Field(default="qs-metadata-store", alias="Egeria Metadata Store")
    egeria_platform_url: str = Field(default="https://localhost:9443", alias="Egeria Platform URL")
    egeria_view_server_url: str = Field(default="https://localhost:9443", alias="Egeria View Server URL")
    egeria_view_server: str = Field(default="qs-view-server", alias="Egeria View Server")
    pyegeria_root: str = Field(default="sample-data", alias="Pyegeria Root")
    pyegeria_config_directory: str = Field(default="", alias="Pyegeria Config Directory")
    pyegeria_config_file: str = Field(default="config.json", alias="Egeria Config File")
    organization_name: str = Field(default="Coco Pharmaceuticals", alias="Organization Name")
    pyegeria_publishing_root: str = Field(default="/dr-egeria-outbox", alias="Pyegeria Publishing Root")
    # Renamed: Format Sets -> Report Specs
    pyegeria_user_report_specs_dir: str = Field(default="~/.pyegeria/report_specs", alias="Pyegeria User Report Specs Dir")
    # No longer read (removed in 6.2.19, ISSUE-173). Kept so an older config.json
    # that still lists modules parses, and so refresh_report_specs() can warn
    # that the setting is ignored. Use the `pyegeria.report_specs` entry-point
    # group or register_report_specs() instead.
    pyegeria_report_spec_modules: List[str] = Field(default_factory=list, alias="Pyegeria Report Spec Modules")
    # CollectionFolder qualified names a plain `pyegeria report-specs sync` takes (O-H5;
    # RS-EGERIA-TIER stage 1). PYEGERIA_REPORT_SPEC_FOLDERS (comma-separated) overrides it.
    # Empty by default: a sync never takes "every ReportSpec visible".
    pyegeria_report_spec_folders: List[str] = Field(default_factory=list, alias="Pyegeria Report Spec Folders")
    # Dashboard folders (LD-1): CollectionFolder qualified names whose Dashboard sheets a listing
    # shows, e.g. "DashboardFolder::Consumer::Portal". PYEGERIA_DASHBOARD_FOLDERS (comma-separated)
    # overrides it. Empty means every Dashboard:: sheet, and the listing says so.
    pyegeria_dashboard_folders: List[str] = Field(default_factory=list, alias="Pyegeria Dashboard Folders")

    model_config = ConfigDict(populate_by_name=True, extra='allow')


class DebugConfig(BaseModel):
    """Debug configuration settings"""
    debug_mode: bool = False
    enable_logger_catch: bool = False
    timeout_seconds: int = 30
    
    model_config = ConfigDict(populate_by_name=True, extra='allow')


class LoggingConfig(BaseModel):
    """Logging configuration settings"""
    console_filter_levels: List[str] = ["SUCCESS"]
    console_logging_enabled: List[str] = [ "_exceptions_new", "dr_egeria", "tests"]
    console_logging_level: str = "ERROR"
    enable_logging: bool = False
    file_logging_level: str = "INFO"
    log_directory: str = "logs"
    logging_console_format: str = " <green>{time:YYYY-MM-DD HH:mm:ss}</green> | <level>{level}</level> | <cyan>{name}</cyan>:<cyan>{line}</cyan> - <level>{message}</level> -{extra}"
    logging_file_format: str = " {time:YYYY-MM-DD HH:mm:ss} | {level} | {function}:{line} - {message }-{extra}"
    
    model_config = ConfigDict(populate_by_name=True, extra='allow')


class UserProfileConfig(BaseModel):
    """User profile configuration settings"""
    egeria_home_collection: str = Field(default="MyHome", alias="Egeria Home Collection")
    egeria_home_glossary_name: str = Field(default="Egeria-Markdown", alias="Egeria Home Glossary Name")
    egeria_local_qualifier: str = Field(default="Coco Pharmaceuticals", alias="Egeria Local Qualifier")
    egeria_usage_level: str = Field(default="Advanced", alias="Egeria Usage Level")
    user_name: Optional[str] = "erinoverview"
    user_pwd: Optional[str] = None   # PY-35 W2: no built-in password (load_app_config sets it explicitly)
    
    model_config = ConfigDict(populate_by_name=True, extra='allow')


class AppConfig(BaseModel):
    """Aggregated application configuration used by pyegeria components."""
    """Main application configuration"""
    Environment: EnvironmentConfig
    Debug: DebugConfig
    Logging: LoggingConfig
    User_Profile: UserProfileConfig = Field(alias="User Profile")
    feature_x_enabled: bool = False
    
    def get(self, key, default=None):
        """
        Dictionary-like get method for backward compatibility.
        
        Args:
            key: The key to look up
            default: The default value to return if the key is not found
            
        Returns:
            The value for the key if found, otherwise the default value
        """
        # First check if the key is a direct attribute of this model
        if hasattr(self, key):
            return getattr(self, key)
        
        # Then check if it's in any of the nested models
        for section in [self.Environment, self.Debug, self.Logging, self.User_Profile]:
            if hasattr(section, key):
                return getattr(section, key)
            # Also check using the original field names (with aliases)
            for field_name, field in section.model_fields.items():
                # In Pydantic v2, the alias is stored in json_schema_extra
                alias = None
                if hasattr(field, 'alias'):
                    alias = field.alias
                elif hasattr(field, 'json_schema_extra') and field.json_schema_extra:
                    alias = field.json_schema_extra.get('alias')
                
                if alias == key:
                    return getattr(section, field_name)
        
        # If not found, return the default
        return default
    
    model_config = ConfigDict(populate_by_name=True, extra='allow')


# --- Configuration Loading Logic ---

# Private variable to hold the loaded configuration
_app_config = None

def _resolve_env_settings(env_file: str | None) -> PyegeriaSettings:
    if env_file:
        return PyegeriaSettings.with_env_file(env_file)
    return PyegeriaSettings()


def _find_config_file_path(settings: PyegeriaSettings) -> str | None:
    config_dir = (settings.pyegeria_config_directory or "").strip()
    root_path = (settings.pyegeria_root_path or "").strip()
    config_file = (settings.pyegeria_config_file or "config.json").strip()

    candidates = []
    if config_dir:
        candidates.append(os.path.join(config_dir, config_file))
    if root_path:
        candidates.append(os.path.join(root_path, config_file))
    candidates.append(os.path.abspath(os.path.join(os.getcwd(), "config.json")))

    for path in candidates:
        if path and os.path.exists(path):
            return path
    return None


def load_app_config(env_file: str | None = None):
    """
    Loads application configuration from files and environment variables.
    This function should ideally be called only once at application startup.
    
    The function follows this precedence order for configuration settings:
    1. If env_file is passed in, it uses that file to load environment variables
    2. Otherwise, it first checks if OS environment variables are set for PYEGERIA_ROOT_PATH and PYEGERIA_CONFIG_FILE
    3. If they are not set, it checks for a .env file in the current directory
    4. It then loads the configuration from the config file if available
    5. Finally, it updates the configuration with environment variables from the operating system,
       which take precedence over the config file values
    
    Args:
        env_file: Optional path to a specific .env file to load. If not specified,
                 the function follows the precedence order described above.
    
    Returns:
        AppConfig: The loaded configuration as a Pydantic model
    """
    global _app_config  # Declare intent to modify the global _app_config

    if _app_config is not None:
        # Configuration already loaded, return existing instance
        return _app_config

    # 1) Defaults from models
    config_dict: dict[str, Any] = {
        "Environment": {},
        "Debug": {},
        "Logging": {},
        "User Profile": {},
        "feature_x_enabled": False,
    }

    # 2) Load env settings from OS/.env according to env_file
    env_settings = _resolve_env_settings(env_file)

    # 3) Load config file if found
    file_path = _find_config_file_path(env_settings)
    if file_path:
        logger.info(f"Using config file: {file_path}")
        try:
            with open(file_path, "r") as f:
                file_cfg = json.load(f)
                if isinstance(file_cfg, dict):
                    config_dict.update(file_cfg)
                else:
                    logger.warning("Config file root is not an object; ignoring.")
        except Exception as e:
            logger.warning(f"Could not read/parse config file '{file_path}': {e}. Continuing with defaults+env.")
    else:
        logger.debug("No config.json found; continuing with defaults + env.")

    # 4) Overlay environment variables
    # Debug
    dbg = config_dict.setdefault("Debug", {})
    dbg["debug_mode"] = _parse_bool_env("PYEGERIA_DEBUG_MODE", bool(dbg.get("debug_mode", False)))
    dbg["enable_logger_catch"] = _parse_bool_env("PYEGERIA_ENABLE_LOGGER_CATCH", bool(dbg.get("enable_logger_catch", False)))
    dbg["timeout_seconds"] = int(os.getenv("PYEGERIA_TIMEOUT_SECONDS", dbg.get("timeout_seconds", 30)))

    # Environment
    env = config_dict.setdefault("Environment", {})
    
    # Precedence: 
    # 1. Environment variables (PYEGERIA_ROOT_PATH or EGERIA_ROOT_PATH)
    # 2. env_settings (from .env file)
    # 3. config.json (if already merged into env)
    # 4. default_root ("sample-data" if it exists, otherwise os.getcwd())
    
    current_root = env.get("Pyegeria Root") or env_settings.pyegeria_root_path
    if not current_root:
        if os.path.exists(os.path.join(os.getcwd(), "sample-data")):
            default_root = "sample-data"
        else:
            default_root = os.getcwd()
    else:
        default_root = current_root

    env_root = os.getenv("PYEGERIA_ROOT_PATH") or os.getenv("EGERIA_ROOT_PATH") or default_root
    
    env_config_dir = os.getenv("PYEGERIA_CONFIG_DIRECTORY") or env_settings.pyegeria_config_directory or env.get("Pyegeria Config Directory") or ""
    env_config_file = os.getenv("PYEGERIA_CONFIG_FILE") or env_settings.pyegeria_config_file or env.get("Egeria Config File") or "config.json"
    
    env["Pyegeria Config Directory"] = env_config_dir
    env["pyegeria_config_directory"] = env_config_dir
    env["Pyegeria Root"] = env_root
    env["pyegeria_root"] = env_root
    env["Egeria Config File"] = env_config_file
    env["pyegeria_config_file"] = env_config_file

    env["Egeria Width"] = int(os.getenv("EGERIA_WIDTH", env.get("Egeria Width", env_settings.egeria_width)))
    env["egeria_width"] = env["Egeria Width"]
    env["Egeria Max Page Size"] = int(os.getenv("EGERIA_MAX_PAGE_SIZE", env.get("Egeria Max Page Size", env_settings.egeria_max_page_size)))
    env["egeria_max_page_size"] = env["Egeria Max Page Size"]
    # TLS verification: PYEGERIA_SSL_VERIFY > .env > config.json > False.
    env["Pyegeria SSL Verify"] = _parse_bool_value(
        os.getenv("PYEGERIA_SSL_VERIFY", env.get("Pyegeria SSL Verify", env_settings.pyegeria_ssl_verify))
    )
    env["pyegeria_ssl_verify"] = env["Pyegeria SSL Verify"]
    env["Pyegeria CA Bundle"] = os.getenv("PYEGERIA_CA_BUNDLE", env.get("Pyegeria CA Bundle", env_settings.pyegeria_ca_bundle)) or ""
    env["pyegeria_ca_bundle"] = env["Pyegeria CA Bundle"]
    # Egeria Outbox (new)
    env["Egeria Outbox"] = os.getenv("EGERIA_OUTBOX", env.get("Egeria Outbox", "egeria-outbox"))
    env["Egeria Inbox"] = os.getenv("EGERIA_INBOX", env.get("Egeria Inbox", "egeria-inbox"))
    env["Dr.Egeria Inbox"] = os.getenv("DR_EGERIA_INBOX_PATH") or os.getenv("EGERIA_INBOX_PATH") or env.get("Dr.Egeria Inbox") or "egeria-inbox/dr-egeria-inbox"
    env["Dr.Egeria Outbox"] = os.getenv("DR_EGERIA_OUTBOX_PATH") or os.getenv("EGERIA_OUTBOX_PATH") or env.get("Dr.Egeria Outbox") or "egeria-outbox/dr-egeria-outbox"
    env["Egeria Engine Host"] = os.getenv("EGERIA_ENGINE_HOST", env.get("Egeria Engine Host", "qs-engine-host"))
    env["Egeria Engine Host URL"] = os.getenv("EGERIA_ENGINE_HOST_URL", env.get("Egeria Engine Host URL", "https://localhost:9443"))
    env["Egeria Glossary Path"] = os.getenv("EGERIA_GLOSSARY_PATH", env.get("Egeria Glossary Path", "glossary"))
    env["Egeria Integration Daemon"] = os.getenv("EGERIA_INTEGRATION_DAEMON", env.get("Egeria Integration Daemon", "qs-integration-daemon"))
    env["Egeria Integration Daemon URL"] = os.getenv("EGERIA_INTEGRATION_DAEMON_URL", env.get("Egeria Integration Daemon URL", "https://localhost:9443"))
    env["Egeria Jupyter"] = _parse_bool_env("EGERIA_JUPYTER", bool(env.get("Egeria Jupyter", True)))
    env["Egeria Kafka Endpoint"] = os.getenv("EGERIA_KAFKA", env.get("Egeria Kafka Endpoint", "localhost:9192"))
    # Empty by default: render_mermaid() only attempts a local Kroki instance
    # when this is explicitly set (e.g. by a docker-compose environment that
    # runs its own self-hosted Kroki container). No default guess is made, so
    # pyegeria never silently depends on a specific container being present.
    env["Egeria Kroki URL"] = os.getenv("EGERIA_KROKI_URL", env.get("Egeria Kroki URL", ""))
    # Normalize to hyphenated folder name; retain any explicit env override
    env["Egeria Mermaid Folder"] = os.getenv(
        "EGERIA_MERMAID_FOLDER",
        env.get("Egeria Mermaid Folder", "egeria-outbox/mermaid-graphs"),
    )
    # Where generated Mermaid HTML loads mermaid and svg-pan-zoom from; empty keeps the public CDNs (issue #616).
    env["Egeria Mermaid Asset Base URL"] = os.getenv(
        "EGERIA_MERMAID_ASSET_BASE_URL", env.get("Egeria Mermaid Asset Base URL", "")
    )
    env["Egeria Normalize Mermaid"] = _parse_bool_value(
        os.getenv(
            "PYEGERIA_NORMALIZE_MERMAID",
            os.getenv("EGERIA_NORMALIZE_MERMAID", env.get("Egeria Normalize Mermaid", True)),
        )
    )
    env["egeria_normalize_mermaid"] = env["Egeria Normalize Mermaid"]
    env["Egeria Metadata Store"] = os.getenv("EGERIA_METADATA_STORE", env.get("Egeria Metadata Store", "qs-metadata-store"))
    env["Egeria Platform URL"] = os.getenv("EGERIA_PLATFORM_URL", env.get("Egeria Platform URL", "https://localhost:9443"))
    env["Egeria View Server"] = os.getenv("EGERIA_VIEW_SERVER", env.get("Egeria View Server", "qs-view-server"))
    env["Egeria View Server URL"] = os.getenv("EGERIA_VIEW_SERVER_URL", env.get("Egeria View Server URL", "https://localhost:9443"))
    env["Pyegeria Publishing Root"] = os.getenv("PYEGERIA_PUBLISHING_ROOT", env.get("Pyegeria Publishing Root", "/dr-egeria-outbox"))
    # New primary env var with fallback to old name for backward compatibility
    env["Pyegeria User Report Specs Dir"] = (
        os.getenv("PYEGERIA_USER_REPORT_SPECS_DIR")
        or os.getenv("PYEGERIA_USER_FORMAT_SETS_DIR")
        or env.get("Pyegeria User Report Specs Dir")
        or env.get("Pyegeria User Format Sets Dir")
        or "~/.pyegeria/report_specs"
    )
    env["Organization Name"] = os.getenv("EGERIA_ORGANIZATION_NAME", env.get("Organization Name", "Coco Pharmaceuticals"))

    # Logging
    log = config_dict.setdefault("Logging", {})
    log["console_filter_levels"] = _parse_list_env("PYEGERIA_CONSOLE_FILTER_LEVELS", log.get("console_filter_levels", ["ERROR", "WARNING", "INFO", "SUCCESS"]))
    log["console_logging_enabled"] = _parse_list_env("PYEGERIA_CONSOLE_LOGGING_ENABLED", log.get("console_logging_enabled", ["pyegeria"]))
    log["console_logging_level"] = os.getenv("PYEGERIA_CONSOLE_LOG_LVL", log.get("console_logging_level", "INFO"))
    log["enable_logging"] = _parse_bool_env("PYEGERIA_ENABLE_LOGGING", bool(log.get("enable_logging", False)))
    log["file_logging_level"] = os.getenv("PYEGERIA_FILE_LOG_LVL", log.get("file_logging_level", "INFO"))
    log["log_directory"] = os.getenv("PYEGERIA_LOG_DIRECTORY", log.get("log_directory", "logs"))
    log["logging_console_format"] = os.getenv(
        "PYEGERIA_LOGGING_CONSOLE_FORMAT",
        log.get(
            "logging_console_format",
            " <green>{time:YYYY-MM-DD HH:mm:ss}</green> | <level>{level}</level> | <cyan>{name}</cyan>:<cyan>{line}</cyan> - <level>{message}</level> -{extra}",
        ),
    )
    log["logging_file_format"] = os.getenv(
        "PYEGERIA_LOGGING_FILE_FORMAT",
        log.get("logging_file_format", " {time:YYYY-MM-DD HH:mm:ss} | {level} | {function}:{line} - {message}-{extra}"),
    )

    # User Profile
    user = config_dict.setdefault("User Profile", {})
    user["Egeria Home Collection"] = os.getenv("EGERIA_HOME_COLLECTION", user.get("Egeria Home Collection", "MyHome"))
    user["Egeria Home Glossary Name"] = os.getenv("EGERIA_HOME_GLOSSARY_NAME", user.get("Egeria Home Glossary Name", "Egeria-Markdown"))
    user["Egeria Local Qualifier"] = os.getenv("EGERIA_LOCAL_QUALIFIER", user.get("Egeria Local Qualifier") or env["Organization Name"])
    user["Egeria Usage Level"] = os.getenv("EGERIA_USAGE_LEVEL", user.get("Egeria Usage Level", env_settings.egeria_usage_level or "Advanced"))

    user_name = os.getenv("EGERIA_USER", user.get("user_name") or env_settings.egeria_user_name or None)
    user_pwd = os.getenv("EGERIA_USER_PASSWORD", user.get("user_pwd") or env_settings.egeria_user_password or None)
    user["user_name"] = user_name
    user["user_pwd"] = user_pwd

    # Feature flags
    feature_x = _parse_bool_value(os.getenv("FEATURE_X_ENABLED", config_dict.get("feature_x_enabled", False)))
    config_dict["feature_x_enabled"] = feature_x

    # Debug print of env before model creation
    try:
        logger.info(f"DEBUG ENV SECTION: {config_dict.get('Environment')}")
        _app_config = AppConfig(**config_dict)
    except Exception as e:
        from pyegeria.core._exceptions import PyegeriaInvalidParameterException
        context = {"caller method": inspect.currentframe().f_back.f_code.co_name}
        additional_info = {"reason": str(e)}
        raise PyegeriaInvalidParameterException(None, context, additional_info)

    return _app_config


def get_app_config(env_file: str = None)-> AppConfig:
    """
    Provides access to the loaded application configuration.
    Ensures config is loaded if not already (useful for testing or simple scripts).
    For structured apps, load_app_config() should be called explicitly once at startup.
    
    Args:
        env_file: Optional path to a specific .env file to load. If not specified,
                 the default .env file in the current directory is used.
    
    Returns:
        AppConfig: The loaded configuration as a Pydantic model
    """
    if _app_config is None:
        # If get_app_config is called before load_app_config, load it now.
        # This can be convenient but explicit loading is generally better.
        logger.info(f"The env_file {env_file} is being passed in")
        return load_app_config(env_file)
    return _app_config




def _parse_bool_env(env_var: str, default: bool) -> bool:
    """
    Parse a boolean environment variable.
    
    Args:
        env_var: The name of the environment variable
        default: The default value if the environment variable is not set
        
    Returns:
        bool: The parsed boolean value
    """
    if env_var in os.environ:
        value = os.getenv(env_var).lower()
        return value in ('true', '1', 't', 'y', 'yes', 'on')
    return default

def _parse_bool_value(value: Any) -> bool:
    """
    Parse a boolean value from any type.
    
    Args:
        value: The value to parse
        
    Returns:
        bool: The parsed boolean value
    """
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.lower() in ('true', '1', 't', 'y', 'yes', 'on')
    if isinstance(value, (int, float)):
        return bool(value)
    return False


def _parse_list_env(env_var: str, default: List[str]) -> List[str]:
    """
    Parse a list environment variable (comma-separated).
    
    Args:
        env_var: The name of the environment variable
        default: The default value if the environment variable is not set
        
    Returns:
        List[str]: The parsed list value
    """
    if env_var in os.environ:
        value = os.getenv(env_var)
        if value:
            return [item.strip() for item in value.split(',')]
    return default


# Export a lazily-evaluated settings accessor to avoid import-time side effects
class _LazySettings:
    def __getattr__(self, name):
        cfg = get_app_config()
        return getattr(cfg, name)

settings = _LazySettings()


def configured_user_id() -> str:
    """The configured Egeria user, resolved now: EGERIA_USER as it is now, then the User Profile from pyegeria's
    settings (config.json / .env), then the quickstart default. The one resolution of "the configured user":
    `resolve_egeria_credentials` (which builds a CLI's client) and the report-spec cache's client-less identity
    (`egeria_spec_cache.current_spec_identity`) both use it, so a CLI with no configuration binds its private
    spec cache to, and loads it as, the same user. (pyegeria 6.4 or the next release drops the quickstart default; both sides then
    become None together.)"""
    return os.environ.get("EGERIA_USER") or settings.User_Profile.user_name or "erinoverview"


def resolve_egeria_credentials(user_id: Optional[str] = None, user_pwd: Optional[str] = None) -> tuple[str, str]:
    """Resolve the Egeria user and password at call time (ISSUE-161).

    Precedence: an explicit value, then the EGERIA_USER / EGERIA_USER_PASSWORD environment
    variables as they are now, then the User Profile from pyegeria's settings (config.json /
    .env), then the quickstart default user. There is NO default password (PY-33): with none configured the
    password is None, and signing in then fails in words (`create_egeria_bearer_token`) instead of trying a
    built-in one. Call it when a command runs, not at import, so a
    variable set after import is still honoured.
    """
    user = user_id or configured_user_id()
    pwd = user_pwd or os.environ.get("EGERIA_USER_PASSWORD") or settings.User_Profile.user_pwd or None
    return user, pwd


def pretty_print_config(env_file: str | None = None, safe: bool = True, to_console: bool = True) -> Dict[str, Dict[str, Any]]:
    """
    Pretty print the current configuration and indicate the source of each value
    (Environment, .env file, config file, or default). Uses Rich if available.

    Args:
        env_file: Optional .env path to force loading before printing (if config not yet loaded).
        safe: Mask sensitive values such as passwords/tokens.
        to_console: If True, prints to console; function always returns a structured dict.

    Returns:
        dict mapping section -> { key -> {"value": ..., "source": ...} }
    """
    # Ensure config is loaded
    cfg = get_app_config(env_file)

    # Try import rich lazily
    try:
        from rich.console import Console
        from rich.table import Table
        from rich import box
        console = Console(width=getattr(cfg.Environment, 'egeria_width', 200))
        use_rich = True
    except Exception:
        console = None
        use_rich = False

    # Helper to mask sensitive keys
    def _mask(key: str, val: Any) -> Any:
        if not safe:
            return val
        key_l = (key or "").lower()
        if any(s in key_l for s in ["password", "pwd", "secret", "token", "apikey", "api_key"]):
            if val is None:
                return None
            s = str(val)
            if len(s) <= 4:
                return "****"
            return s[:2] + "****" + s[-2:]
        return val

    # Determine sources. Because we merge defaults, config.json, and env, we infer source:
    # - If an OS env var exists for a specific setting name we used, it's "env".
    # - Else if a config file was found (by our path resolver) and provided an override, mark "config".
    # - Else if value equals model default and neither env nor config provided, "default".

    # We need to reconstruct which keys are influenced by ENV VAR names.
    env_var_map = {
        # Debug
        ("Debug", "debug_mode"): "PYEGERIA_DEBUG_MODE",
        ("Debug", "enable_logger_catch"): "PYEGERIA_ENABLE_LOGGER_CATCH",
        ("Debug", "timeout_seconds"): "PYEGERIA_TIMEOUT_SECONDS",
        # Environment
        ("Environment", "Egeria Width"): "EGERIA_WIDTH",
        ("Environment", "Egeria Outbox"): "EGERIA_OUTBOX",
        ("Environment", "Egeria Inbox"): "EGERIA_INBOX",
        ("Environment", "Dr.Egeria Inbox"): "DR_EGERIA_INBOX_PATH",
        ("Environment", "Dr.Egeria Outbox"): "DR_EGERIA_OUTBOX_PATH",
        ("Environment", "Egeria Engine Host"): "EGERIA_ENGINE_HOST",
        ("Environment", "Egeria Engine Host URL"): "EGERIA_ENGINE_HOST_URL",
        ("Environment", "Egeria Glossary Path"): "EGERIA_GLOSSARY_PATH",
        ("Environment", "Egeria Integration Daemon"): "EGERIA_INTEGRATION_DAEMON",
        ("Environment", "Egeria Integration Daemon URL"): "EGERIA_INTEGRATION_DAEMON_URL",
        ("Environment", "Egeria Jupyter"): "EGERIA_JUPYTER",
        ("Environment", "Egeria Kafka Endpoint"): "EGERIA_KAFKA",
        ("Environment", "Egeria Mermaid Folder"): "EGERIA_MERMAID_FOLDER",
        ("Environment", "Egeria Mermaid Asset Base URL"): "EGERIA_MERMAID_ASSET_BASE_URL",
        ("Environment", "Egeria Normalize Mermaid"): "PYEGERIA_NORMALIZE_MERMAID",
        ("Environment", "Egeria Metadata Store"): "EGERIA_METADATA_STORE",
        ("Environment", "Egeria Platform URL"): "EGERIA_PLATFORM_URL",
        ("Environment", "Egeria View Server"): "EGERIA_VIEW_SERVER",
        ("Environment", "Egeria View Server URL"): "EGERIA_VIEW_SERVER_URL",
        ("Environment", "Organization Name"): "EGERIA_ORGANIZATION_NAME",
        ("Environment", "Pyegeria Publishing Root"): "PYEGERIA_PUBLISHING_ROOT",
        # Updated variable name
        ("Environment", "Pyegeria User Report Specs Dir"): "PYEGERIA_USER_REPORT_SPECS_DIR",
        ("Environment", "Pyegeria Root"): "PYEGERIA_ROOT_PATH",
        ("Environment", "Pyegeria Config Directory"): "PYEGERIA_CONFIG_DIRECTORY",
        ("Environment", "Egeria Config File"): "PYEGERIA_CONFIG_FILE",
        # Logging
        ("Logging", "console_filter_levels"): "PYEGERIA_CONSOLE_FILTER_LEVELS",
        ("Logging", "console_logging_enabled"): "PYEGERIA_CONSOLE_LOGGING_ENABLED",
        ("Logging", "console_logging_level"): "PYEGERIA_CONSOLE_LOG_LVL",
        ("Logging", "enable_logging"): "PYEGERIA_ENABLE_LOGGING",
        ("Logging", "file_logging_level"): "PYEGERIA_FILE_LOG_LVL",
        ("Logging", "log_directory"): "PYEGERIA_LOG_DIRECTORY",
        ("Logging", "logging_console_format"): "PYEGERIA_LOGGING_CONSOLE_FORMAT",
        ("Logging", "logging_file_format"): "PYEGERIA_LOGGING_FILE_FORMAT",
        # User profile
        ("User Profile", "Egeria Home Collection"): "EGERIA_HOME_COLLECTION",
        ("User Profile", "Egeria Home Glossary Name"): "EGERIA_HOME_GLOSSARY_NAME",
        ("User Profile", "Egeria Local Qualifier"): "EGERIA_LOCAL_QUALIFIER",
        ("User Profile", "Egeria Usage Level"): "EGERIA_USAGE_LEVEL",
        ("User Profile", "user_name"): "EGERIA_USER",
        ("User Profile", "user_pwd"): "EGERIA_USER_PASSWORD",
        # Feature flag example
        (None, "feature_x_enabled"): "FEATURE_X_ENABLED",
    }

    # Attempt to detect if a config.json was used
    env_settings = _resolve_env_settings(env_file)
    config_file_path = _find_config_file_path(env_settings)

    # Build a snapshot of defaults by instantiating empty models
    defaults = {
        "Environment": EnvironmentConfig().model_dump(by_alias=True),
        "Debug": DebugConfig().model_dump(by_alias=True),
        "Logging": LoggingConfig().model_dump(by_alias=False),
        "User Profile": UserProfileConfig().model_dump(by_alias=True),
        "feature_x_enabled": False,
    }

    # Current values from cfg
    sections = [
        ("Environment", cfg.Environment.model_dump(by_alias=True)),
        ("Debug", cfg.Debug.model_dump(by_alias=False)),
        ("Logging", cfg.Logging.model_dump(by_alias=False)),
        ("User Profile", cfg.User_Profile.model_dump(by_alias=True)),
    ]

    result: Dict[str, Dict[str, Any]] = {}

    for section_name, values in sections:
        section_out: Dict[str, Any] = {}
        for key, val in values.items():
            # Prefer alias keys in display; ensure key exists in defaults appropriately
            default_section = defaults.get(section_name, {})
            default_val = default_section.get(key, None)

            # Identify env var used for this key if any
            env_var = env_var_map.get((section_name, key))
            source = "default"
            if env_var and env_var in os.environ:
                source = "env"
            elif config_file_path and (key in (defaults.get(section_name, {}) or {}) or True):
                # If a config file exists and value differs from default and no env var set
                if val != default_val:
                    source = "config"
                else:
                    source = "default"
            else:
                source = "default"

            section_out[key] = {
                "value": _mask(key, val),
                "source": source,
            }
        result[section_name] = section_out

    # Add top-level feature flags
    feat_val = getattr(cfg, "feature_x_enabled", False)
    source = "env" if ("FEATURE_X_ENABLED" in os.environ) else ("config" if config_file_path and feat_val != defaults["feature_x_enabled"] else "default")
    result["feature_x_enabled"] = {"value": _mask("feature_x_enabled", feat_val), "source": source}

    if to_console:
        if use_rich and console:
            for section_name in ["Environment", "Debug", "Logging", "User Profile"]:
                table = Table(title=f"{section_name} Settings", box=box.SIMPLE_HEAVY)
                table.add_column("Key")
                table.add_column("Value")
                table.add_column("Source")
                for k, info in result[section_name].items():
                    table.add_row(str(k), str(info["value"]), info["source"])
                console.print(table)
            # Feature flags
            table = Table(title="Feature Flags", box=box.SIMPLE_HEAVY)
            table.add_column("Key")
            table.add_column("Value")
            table.add_column("Source")
            ff = result["feature_x_enabled"]
            table.add_row("feature_x_enabled", str(ff["value"]), ff["source"])
            console.print(table)
        else:
            # Plain text fallback
            print("Configuration:")
            for section_name in ["Environment", "Debug", "Logging", "User Profile"]:
                print(f"[{section_name}]")
                for k, info in result[section_name].items():
                    print(f"- {k}: {info['value']} (source: {info['source']})")
            ff = result["feature_x_enabled"]
            print(f"feature_x_enabled: {ff['value']} (source: {ff['source']})")

    return result

