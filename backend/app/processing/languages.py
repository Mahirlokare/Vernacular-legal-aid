"""Supported language registry and Unicode script language detection."""

from __future__ import annotations

from typing import Dict, List

from app.schemas.chunk import LanguageInfo


class UnsupportedLanguageError(ValueError):
    """Raised when a user requests an unsupported or unverified language."""


SUPPORTED_LANGUAGES: Dict[str, LanguageInfo] = {
    "en": LanguageInfo(code="en", name="English", native_name="English", flores_code="eng_Latn"),
    "hi": LanguageInfo(code="hi", name="Hindi", native_name="हिन्दी", flores_code="hin_Deva"),
    "mr": LanguageInfo(code="mr", name="Marathi", native_name="मराठी", flores_code="mar_Deva"),
    "ta": LanguageInfo(code="ta", name="Tamil", native_name="தமிழ்", flores_code="tam_Taml"),
}

_MARATHI_HINTS = ("आहे", "आहेत", "नाही", "काय", "कधी", "रक्कम", "तुम्ही", "माझ्या", "दिला", "दिले", "मध्ये", "ळ")


def validate_language(code: str) -> LanguageInfo:
    """Validate and return LanguageInfo for a supported language code."""
    normalized = (code or "").strip().lower()
    if normalized not in SUPPORTED_LANGUAGES:
        supported_list = ", ".join(f"{k} ({v.name})" for k, v in SUPPORTED_LANGUAGES.items())
        raise UnsupportedLanguageError(
            f"Unsupported language '{code}'. Currently verified supported languages are: {supported_list}."
        )
    return SUPPORTED_LANGUAGES[normalized]


def list_supported_languages() -> List[LanguageInfo]:
    """Return all configured and tested supported languages."""
    return list(SUPPORTED_LANGUAGES.values())


def detect_language(text: str, hint: str | None = None) -> str:
    """Detect language across supported scripts (Devanagari -> hi/mr, Tamil -> ta, Latin -> en)."""
    if not text or not text.strip():
        return hint if hint in SUPPORTED_LANGUAGES else "en"

    devanagari_count = sum(1 for ch in text if "\u0900" <= ch <= "\u097F")
    tamil_count = sum(1 for ch in text if "\u0B80" <= ch <= "\u0BFF")
    latin_count = sum(1 for ch in text if ("a" <= ch.lower() <= "z"))

    if tamil_count > max(devanagari_count, latin_count) and tamil_count >= 2:
        return "ta"
    if devanagari_count > latin_count and devanagari_count >= 2:
        if hint == "mr" or any(word in text for word in _MARATHI_HINTS):
            return "mr"
        return "hi"
    if hint and hint in SUPPORTED_LANGUAGES and latin_count == 0:
        return hint
    return "en"
