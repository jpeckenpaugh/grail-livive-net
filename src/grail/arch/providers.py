"""Deterministic provider registry.

This is data, not a classifier: a package name or literal host becomes a named
provider only when it appears here.  Unknown packages and hosts still become
nodes (``provider:<package>`` / ``provider:host:<host>``); they are never
silently dropped.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlparse

PROVIDERS: dict[str, dict[str, Any]] = {
    # Python runtime / build
    "fastapi": {"label": "FastAPI", "packages": ["fastapi"]},
    "uvicorn": {"label": "Uvicorn", "packages": ["uvicorn"]},
    "python-multipart": {"label": "python-multipart", "packages": ["python-multipart"]},
    "fpdf2": {"label": "fpdf2", "packages": ["fpdf2", "fpdf"]},
    "sqlalchemy": {"label": "SQLAlchemy", "packages": ["sqlalchemy"]},
    "alembic": {"label": "Alembic", "packages": ["alembic"]},
    "aiosqlite": {"label": "aiosqlite", "packages": ["aiosqlite"]},
    "fastapi-users": {"label": "fastapi-users", "packages": ["fastapi-users", "fastapi_users"]},
    "fastapi-users-db-sqlalchemy": {
        "label": "fastapi-users-db-sqlalchemy",
        "packages": ["fastapi-users-db-sqlalchemy", "fastapi_users_db_sqlalchemy"],
    },
    "httpx-oauth": {"label": "httpx-oauth", "packages": ["httpx-oauth", "httpx_oauth"]},
    "httpx": {"label": "httpx", "packages": ["httpx"]},
    "pwdlib": {"label": "pwdlib", "packages": ["pwdlib"]},
    "email-validator": {"label": "email-validator", "packages": ["email-validator", "email_validator"]},
    "makefun": {"label": "makefun", "packages": ["makefun"]},
    "pyjwt": {"label": "PyJWT", "packages": ["pyjwt", "jwt"]},
    "pydantic": {"label": "Pydantic", "packages": ["pydantic"]},
    # Python test-only
    "pytest": {"label": "pytest", "packages": ["pytest"]},
    # Browser runtime / vendored
    "bootstrap": {"label": "Bootstrap", "packages": ["bootstrap"]},
    "bootstrap-icons": {"label": "Bootstrap Icons", "packages": ["bootstrap-icons"]},
    "sql.js": {"label": "sql.js", "packages": ["sql.js", "sql-wasm", "sql_js"]},
    "transformers-js": {
        "label": "Transformers.js",
        "packages": ["@huggingface/transformers"],
        "hosts": ["cdn.jsdelivr.net"],
    },
    "gemma-4-e2b": {
        "label": "Gemma 4 E2B",
        "packages": [],
        "model_ids": ["onnx-community/gemma-4-E2B-it-ONNX"],
    },
    "huggingface-hub": {"label": "Hugging Face Hub", "hosts": ["huggingface.co"]},
    "jsdelivr": {"label": "jsDelivr", "hosts": ["cdn.jsdelivr.net"]},
    "gdelt": {"label": "GDELT", "hosts": ["api.gdeltproject.org"]},
    "currents": {"label": "Currents", "hosts": ["api.currentsapi.services"]},
    "wikipedia": {"label": "Wikipedia API", "hosts": ["en.wikipedia.org"]},
    # Browser test / dev harness (only visible with --include-dev)
    "playwright": {"label": "Playwright", "packages": ["playwright", "@playwright/test"]},
}

_PACKAGE_TO_SLUG = {
    package.lower(): slug
    for slug, meta in PROVIDERS.items()
    for package in meta.get("packages", [])
}
_HOST_TO_SLUG = {
    host.lower(): slug
    for slug, meta in PROVIDERS.items()
    for host in meta.get("hosts", [])
}
_MODEL_TO_SLUG = {
    model.lower(): slug
    for slug, meta in PROVIDERS.items()
    for model in meta.get("model_ids", [])
}


@dataclass(frozen=True)
class ProviderRef:
    slug: str
    label: str
    attributes: dict[str, Any] = field(default_factory=dict)


def _label(slug: str, fallback: str) -> str:
    meta = PROVIDERS.get(slug)
    if meta and meta.get("label"):
        return str(meta["label"])
    return fallback


def _clean_package(name: str) -> str:
    value = name.strip().strip("\"'")
    value = re.split(r"[=<>!~\s\[]", value, maxsplit=1)[0]
    return value.strip()


def provider_for_package(name: str) -> ProviderRef:
    package = _clean_package(name)
    lowered = package.lower()
    candidates = [lowered, lowered.replace("_", "-")]
    for candidate in candidates:
        slug = _PACKAGE_TO_SLUG.get(candidate)
        if slug:
            return ProviderRef(slug, _label(slug, package), {"package": package})
    # Unknown packages keep their name (scope preserved) under provider/.
    slug = lowered.replace("_", "-")
    slug = re.sub(r"[^a-z0-9@./_-]+", "-", slug).strip("-") or "unknown"
    return ProviderRef(slug, package, {"package": package})


def provider_for_host(host: str) -> ProviderRef:
    value = host.strip().lower()
    if value.startswith("www."):
        value = value[4:]
    for known_host, slug in _HOST_TO_SLUG.items():
        if value == known_host or value.endswith("." + known_host):
            return ProviderRef(slug, _label(slug, value), {"host": value})
    return ProviderRef(f"host:{value}", value, {"host": value})


def provider_for_model(model_id: str) -> ProviderRef | None:
    key = model_id.strip().lower()
    slug = _MODEL_TO_SLUG.get(key)
    if slug:
        return ProviderRef(slug, _label(slug, model_id), {"model_id": model_id})
    if key.endswith((".onnx", ".gguf")) or "-onnx" in key:
        slug = re.sub(r"[^a-z0-9._-]+", "-", key).strip("-")
        return ProviderRef(slug, model_id, {"model_id": model_id})
    return None


def provider_for_host_or_package(value: str) -> ProviderRef:
    if "://" in value:
        return provider_for_host(urlparse(value).hostname or value)
    if "/" in value and not value.startswith((".", "/")):
        return provider_for_package(value)
    return provider_for_package(value)


def _package_from_url(url: str) -> tuple[str, str | None] | None:
    """Return ``(package, version)`` for a jsDelivr/unpkg style URL."""
    try:
        parsed = urlparse(url)
    except ValueError:
        return None
    path = parsed.path
    match = re.search(r"/npm/(@[^/]+/[^/@]+|[^/@]+)(?:@([^/]+))?", path)
    if match:
        return match.group(1), match.group(2)
    match = re.search(r"/(@[^/]+/[^/@]+|[^/@]+)@([^/]+)/", path)
    if match:
        return match.group(1), match.group(2)
    return None


def url_providers(url: str) -> list[ProviderRef]:
    """Providers implied by a literal URL.

    A CDN URL can name both the package provider (Transformers.js) and the CDN
    host provider (jsDelivr).  The caller decides which edge types to emit.
    """
    try:
        parsed = urlparse(url)
    except ValueError:
        return []
    host = (parsed.hostname or "").lower()
    refs: list[ProviderRef] = []
    package = _package_from_url(url)
    if package:
        name, version = package
        pref = provider_for_package(name)
        attrs = dict(pref.attributes)
        if version:
            attrs["version"] = version
        if host:
            attrs["host"] = host
        refs.append(ProviderRef(pref.slug, pref.label, attrs))
    if host:
        href = provider_for_host(host)
        if not refs or refs[0].slug != href.slug:
            attrs = dict(href.attributes)
            if package and package[1]:
                attrs["delivery"] = "esm-cdn"
            refs.append(ProviderRef(href.slug, href.label, attrs))
    return refs
