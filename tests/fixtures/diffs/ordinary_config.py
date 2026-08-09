LOG_LEVEL = os.environ.get("LOG_LEVEL", "INFO")
TEMPLATE_DIR = BASE_DIR / "templates"
STATIC_URL = "/static/"
LANGUAGE_CODE = "en-us"
USE_TZ = True

LOGGING = {
    "version": 1,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "root": {"handlers": ["console"], "level": LOG_LEVEL},
}
