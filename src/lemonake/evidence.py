"""Structural facts about the project, accumulated across a session.

Vision lessons are the only ones that talk about the project rather than the
edit, so they cannot fire off a single diff. Each fact here is something that
either happened or did not; a vision concept declares how many distinct facts
it needs before it is allowed to say the project crossed a threshold.

Facts are deliberately coarse. A fact that fires on half of all projects is
worse than no fact, because it makes the vision lesson generic prophecy.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

if TYPE_CHECKING:  # avoid a circular import at runtime
    from .gate import ToolEvent

# Fact vocabulary. A vision concept's `evidence` list may only name these.
FACTS = (
    "persistent_storage_added",
    "work_outside_request_cycle",
    "second_entity_with_ownership",
    "network_call_to_own_service",
    "cache_layer_added",
    "background_worker_added",
)

# One regex per fact, matched against added code or an in-scope shell command.
# Each is written to demand a concrete construct, not a mention of the idea.
DETECTORS: dict[str, re.Pattern[str]] = {
    "persistent_storage_added": re.compile(
        r"\b("
        r"CREATE\s+TABLE|"
        r"sqlite3\.connect|"
        r"psycopg2?\.connect|asyncpg\.(connect|create_pool)|"
        r"create_engine\s*\(|"
        r"declarative_base\s*\(|DeclarativeBase\b|"
        r"models\.Model\b|"
        r"mongoose\.model\s*\(|new\s+MongoClient\b|"
        r"alembic\s+revision|manage\.py\s+makemigrations|prisma\s+migrate"
        r")",
        re.IGNORECASE,
    ),
    "work_outside_request_cycle": re.compile(
        r"\b("
        r"celery(\.|_app)|@shared_task\b|\.delay\s*\(|\.apply_async\s*\(|"
        r"BackgroundTasks\b|add_task\s*\(|"
        r"threading\.Thread\s*\(|multiprocessing\.Process\s*\(|"
        r"asyncio\.create_task\s*\(|"
        r"new\s+Worker\s*\(|setInterval\s*\(|"
        r"cron|schedule\.every\s*\("
        r")",
        re.IGNORECASE,
    ),
    "second_entity_with_ownership": re.compile(
        r"\b("
        r"user_id\b|owner_id\b|tenant_id\b|account_id\b|organization_id\b|"
        r"ForeignKey\s*\(\s*['\"]?users?\b|"
        r"current_user\b|request\.user\b|session\[['\"]user"
        r")",
        re.IGNORECASE,
    ),
    "network_call_to_own_service": re.compile(
        r"\b("
        r"requests\.(get|post|put|patch|delete)\s*\(|"
        r"httpx\.(AsyncClient|Client|get|post)\b|"
        r"aiohttp\.ClientSession\b|"
        r"fetch\s*\(\s*[`'\"]https?://|axios\.(get|post|put|delete)\s*\(|"
        r"grpc\.(insecure_channel|aio)\b|"
        r"http\.Get\s*\(|http\.Post\s*\("
        r")",
        re.IGNORECASE,
    ),
    "cache_layer_added": re.compile(
        r"\b("
        r"redis\.(Redis|from_url|StrictRedis)\b|createClient\s*\(\s*\{?\s*(url|host)|"
        r"memcache|Memcached\b|"
        r"lru_cache\b|cache\.(get|set)\s*\(|"
        r"@cached?\b"
        r")",
        re.IGNORECASE,
    ),
    "background_worker_added": re.compile(
        r"\b("
        r"celery\s+-A|celery\s+worker|"
        r"rq\s+worker|RQ\b|"
        r"sidekiq|"
        r"Procfile|"
        r"worker\s*:\s*python|"
        r"bull(mq)?\b|"
        r"kafka|KafkaConsumer\b|pika\.(BlockingConnection|ConnectionParameters)"
        r")",
        re.IGNORECASE,
    ),
}

MAX_SCAN_CHARS = 64_000


def detect(text: str) -> list[str]:
    """Facts visible in a blob of added code or a command."""
    if not text:
        return []
    text = text[:MAX_SCAN_CHARS]
    return [fact for fact, regex in DETECTORS.items() if regex.search(text)]


def collect_evidence(event: "ToolEvent") -> list[str]:
    """Facts this tool call establishes.

    Reads only the added text and the command. Scanning the whole file would
    credit the project with facts that were already true before the agent
    touched anything, which is exactly the generic prophecy vision must avoid.
    """
    return detect(event.added_text or event.command)
