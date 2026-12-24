"""Zero-config initialization from environment variables. Zope-only."""

from App.config import getConfiguration
from collective.sentry.capture import FALSE
from collective.sentry.capture import report_all_bad_requests
from collective.sentry.capture import TRUE
from collective.sentry.integration import ZopeIntegration
from collective.sentry.scrubbing import scrub_event
from collective.sentry.scrubbing import scrub_log
from sentry_sdk.consts import ClientConstructor
from sentry_sdk.integrations.logging import LoggingIntegration

import importlib
import inspect
import logging
import os
import sentry_sdk
import warnings

logger = logging.getLogger(__name__)


def _is_sdk_2():
    # sentry_sdk 2.x has no breadcrumb_level: level sets the breadcrumb level.
    return "breadcrumb_level" not in inspect.signature(LoggingIntegration).parameters


def _logging_integration(logs_level=None):
    """Logged errors as events; records from logs_level up as Sentry logs."""
    if _is_sdk_2():
        kwargs = {}
        if logs_level is not None:
            kwargs["sentry_logs_level"] = logs_level
        return LoggingIntegration(
            level=logging.INFO, event_level=logging.ERROR, **kwargs
        )
    return LoggingIntegration(
        breadcrumb_level=logging.INFO, level=logs_level, event_level=logging.ERROR
    )


def _logs_options():
    """The sentry_sdk.init() options that turn Sentry logs on."""
    if not _is_sdk_2():
        # The LoggingIntegration level is all sentry_sdk 3.x needs.
        return {"before_send_log": scrub_log}
    # sentry_sdk 2.48 made these top-level options.
    options = {"enable_logs": True, "before_send_log": scrub_log}
    init_parameters = inspect.signature(ClientConstructor.__init__).parameters
    if "enable_logs" in init_parameters:
        return options
    return {"_experiments": options}


def _logs_level(environ):
    """The level from which log records go to Sentry as logs; None for off."""
    raw_enable = environ.get("SENTRY_ENABLE_LOGS", "").strip().lower()
    if raw_enable not in TRUE + FALSE:
        raise RuntimeError(
            "Environment variable SENTRY_ENABLE_LOGS is malformed "
            f"(expected true or false): {raw_enable}"
        )
    if raw_enable in FALSE:
        return None
    raw_level = environ.get("SENTRY_LOGS_LEVEL", "INFO").strip()
    if raw_level.isdigit():
        return int(raw_level)
    level = logging.getLevelName(raw_level.upper())
    if not isinstance(level, int):
        raise RuntimeError(
            "Environment variable SENTRY_LOGS_LEVEL is malformed "
            f"(expected a level name such as WARNING, or a number): {raw_level}"
        )
    return level


def _sample_rate(environ, name):
    """A share from 0 to 1 from the environment; None when not set."""
    if name not in environ:
        return None
    raw = environ[name]
    try:
        rate = float(raw)
    except ValueError:
        rate = -1.0
    if not 0.0 <= rate <= 1.0:
        raise RuntimeError(
            f"Environment variable {name} is malformed "
            f"(expected a number from 0 to 1): {raw}"
        )
    return rate


def _tracing_options(environ):
    """The sentry_sdk.init() options for performance monitoring."""
    options = {}
    traces_rate = _sample_rate(environ, "SENTRY_TRACES_SAMPLE_RATE")
    if traces_rate is not None:
        options["traces_sample_rate"] = traces_rate
    profiles_rate = _sample_rate(environ, "SENTRY_PROFILE_SESSION_SAMPLE_RATE")
    if profiles_rate is not None:
        if traces_rate is None:
            logger.warning(
                "SENTRY_PROFILE_SESSION_SAMPLE_RATE has no effect without "
                "SENTRY_TRACES_SAMPLE_RATE: the profiler only runs during "
                "timed requests"
            )
        options["profile_session_sample_rate"] = profiles_rate
        # Profile only while a sampled transaction runs, not all the time.
        options["profile_lifecycle"] = "trace"
    return options


def _load_integration(dotted):
    module_path, _, name = dotted.rpartition(".")
    try:
        module = importlib.import_module(module_path)
        return getattr(module, name)
    except (ImportError, AttributeError, ValueError) as exc:
        raise RuntimeError(
            f"SENTRY_INTEGRATIONS entry {dotted!r} cannot be loaded: {exc}"
        ) from exc


def initialize_from_environ(environ=None):
    """Init the SDK from env vars. Returns False when skipped."""
    environ = os.environ if environ is None else environ

    if "SENTRY_OPTIONAL" in environ:
        warnings.warn(
            "SENTRY_OPTIONAL is deprecated and ignored: a missing "
            "SENTRY_DSN never raises anymore.",
            DeprecationWarning,
            stacklevel=2,
        )

    if environ.get("SENTRY_DISABLE"):
        logger.info("Sentry disabled via SENTRY_DISABLE")
        return False
    if sentry_sdk.get_client().is_active():
        logger.info("Sentry already initialized, bootstrap skipped")
        return False
    dsn = environ.get("SENTRY_DSN")
    if not dsn:
        logger.info("SENTRY_DSN not set, Sentry reporting disabled")
        return False

    logs_level = _logs_level(environ)
    # Read again for each BadRequest; checked here to stop at a typo.
    report_all_bad_requests(environ)
    # Sentry 3 does not enable logging automatically.
    integrations = [ZopeIntegration(), _logging_integration(logs_level)]
    raw = environ.get("SENTRY_INTEGRATIONS", "")
    for dotted in filter(None, (part.strip() for part in raw.split(","))):
        integrations.append(_load_integration(dotted)())

    extra_options = {}
    if "SENTRY_MAX_LENGTH" in environ:
        raw_max_length = environ["SENTRY_MAX_LENGTH"]
        try:
            extra_options["max_value_length"] = int(raw_max_length)
        except ValueError as exc:
            raise RuntimeError(
                "Environment variable SENTRY_MAX_LENGTH is malformed "
                f"(expected an integer): {raw_max_length}"
            ) from exc
    if logs_level is not None:
        extra_options.update(_logs_options())
    extra_options.update(_tracing_options(environ))

    sentry_sdk.init(
        dsn=dsn,
        environment=environ.get("SENTRY_ENVIRONMENT"),
        integrations=integrations,
        attach_stacktrace=True,
        max_breadcrumbs=50,
        before_send=scrub_event,
        **extra_options,
    )

    scope = sentry_sdk.get_global_scope()
    instancehome = getattr(getConfiguration(), "instancehome", "") or ""
    if instancehome:
        scope.set_tag("instance_name", instancehome.rsplit(os.path.sep, 1)[-1])
    if environ.get("SENTRY_PROJECT"):
        scope.set_tag("project", environ["SENTRY_PROJECT"])

    logger.info("Sentry integration enabled")
    return True
