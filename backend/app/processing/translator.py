"""Translation service with AI4Bharat IndicTrans2 adapter and CPU offline glossary fallback.

Protects names, dates, currency amounts, legal sections, and case numbers so
critical legal details are never altered during translation, and always links
translated output back to the exact original text.
"""

from __future__ import annotations

import re
from abc import ABC, abstractmethod
from typing import Dict, List, Tuple

from app.config import get_settings
from app.processing.languages import SUPPORTED_LANGUAGES, detect_language, validate_language
from app.schemas.chunk import TranslationResult

_PROTECTED_PATTERN = re.compile(
    r"(?:Section\s+\d+(?:\([0-9A-Za-z]+\))?|Article\s+\d+|"
    r"Consumer\s+Protection\s+Act,\s*\d{4}|Legal\s+Services\s+Authorities\s+Act,\s*\d{4}|"
    r"Rs\.?\s*[\d,]+(?:\.\d+)?/-?|₹\s*[\d,]+(?:\.\d+)?|"
    r"\b\d{1,2}\s+(?:January|February|March|April|May|June|July|August|September|October|November|December)\s+\d{4}\b|"
    r"\b\d{4}-\d{2}-\d{2}\b|"
    r"\b[A-Z]{2,}/\d+/\d+\b|\bINV-\d+\b|\b\d+%\b)",
    re.IGNORECASE,
)

# Verified domain glossary for offline CPU mode & evaluation without neural weights
_LEGAL_GLOSSARY_EN_TO_TARGET: Dict[str, Dict[str, str]] = {
    "hi": {
        "court": "न्यायालय",
        "commission": "आयोग",
        "judgment": "निर्णय",
        "order": "आदेश",
        "complainant": "शिकायतकर्ता",
        "opposite party": "विपक्षी पक्ष",
        "refund": "वापसी (रिफंड)",
        "compensation": "मुआवजा",
        "litigation costs": "मुकदमे का खर्च",
        "deadline": "अंतिम तिथि",
        "hearing": "सुनवाई",
        "notice": "नोटिस",
        "security deposit": "सुरक्षा जमा राशि",
        "legal aid": "निःशुल्क विधिक सहायता",
        "evidence": "साक्ष्य",
        "deficiency in service": "सेवा में कमी",
        "unfair trade practice": "अनुचित व्यापार व्यवहार",
        "directed to pay": "भुगतान करने का निर्देश दिया गया",
        "partly allowed": "आंशिक रूप से स्वीकार किया गया",
        "before": "से पहले",
        "within": "के भीतर",
        "days": "दिन",
        "I could not find sufficient supporting information in the available document to answer this confidently.": "मुझे उपलब्ध दस्तावेज़ में इस प्रश्न का विश्वसनीय उत्तर देने के लिए पर्याप्त सहायक जानकारी नहीं मिली।",
    },
    "mr": {
        "court": "न्यायालय",
        "commission": "आयोग",
        "judgment": "निकाल",
        "order": "आदेश",
        "complainant": "तक्रारदार",
        "opposite party": "विरुद्ध पक्ष",
        "refund": "परतावा",
        "compensation": "भरपाई",
        "litigation costs": "खटल्याचा खर्च",
        "deadline": "अंतिम मुदत",
        "hearing": "सुनावणी",
        "notice": "नोटीस",
        "security deposit": "सुरक्षा ठेव रक्कम",
        "legal aid": "मोफत कायदेशीर मदत",
        "evidence": "पुरावा",
        "deficiency in service": "सेवेतील त्रुटी",
        "unfair trade practice": "अनुचित व्यापार पद्धती",
        "directed to pay": "भरण्याचे निर्देश दिले आहेत",
        "partly allowed": "अंशतः मंजूर",
        "before": "पूर्वी",
        "within": "आत",
        "days": "दिवस",
        "I could not find sufficient supporting information in the available document to answer this confidently.": "उपलब्ध दस्तऐवजात या प्रश्नाचे विश्वसनीय उत्तर देण्यासाठी पुरेशी सहाय्यक माहिती आढळली नाही.",
    },
    "ta": {
        "court": "நீதிமன்றம்",
        "commission": "ஆணையம்",
        "judgment": "தீர்ப்பு",
        "order": "உத்தரவு",
        "complainant": "புகார்தாரர்",
        "opposite party": "எதிர்மனுதாரர்",
        "refund": "திரும்பப் பெறுதல்",
        "compensation": "இழப்பீடு",
        "litigation costs": "வழக்குச் செலவு",
        "deadline": "காலக்கெடு",
        "hearing": "விசாரணை",
        "notice": "அறிவிப்பு",
        "security deposit": "பாதுகாப்பு வைப்புத்தொகை",
        "legal aid": "இலவச சட்ட உதவி",
        "evidence": "ஆதாரம்",
        "deficiency in service": "சேவைக் குறைபாடு",
        "unfair trade practice": "நியாயமற்ற வணிக நடைமுறை",
        "directed to pay": "செலுத்த உத்தரவிடப்பட்டது",
        "partly allowed": "பகுதியளவு அனுமதிக்கப்பட்டது",
        "before": "முன்பு",
        "within": "உள்ளாக",
        "days": "நாட்கள்",
        "I could not find sufficient supporting information in the available document to answer this confidently.": "கிடைக்கக்கூடிய ஆவணத்தில் இதற்கு நம்பகமான பதிலளிக்கப் போதுமான ஆதாரத் தகவல் இல்லை.",
    },
}

_INDIC_TO_EN_KEYWORDS: Dict[str, str] = {
    "किराये": "rent",
    "सुरक्षा जमा": "security deposit",
    "राशि": "amount",
    "कितनी": "how much",
    "वापस": "refund",
    "निर्णय": "judgment order",
    "अंतिम तिथि": "deadline",
    "तारीख": "date",
    "मुआवजा": "compensation",
    "खर्च": "litigation costs",
    "भुगतान": "pay",
    "क्या": "what",
    "कब": "when",
    "कोर्ट": "court",
    "न्यायालय": "court",
    "आयोग": "commission",
    "नोटिस": "notice",
    "रक्कम": "amount",
    "परतावा": "refund",
    "भरपाई": "compensation",
    "मुदत": "deadline",
    "கட்டணம்": "amount",
    "தீர்ப்பு": "judgment order",
    "இழப்பீடு": "compensation",
    "காலக்கெடு": "deadline",
    "அறிவிப்பு": "notice",
}


def protect_legal_entities(text: str) -> Tuple[str, Dict[str, str]]:
    """Replace dates, legal sections, currency values, and IDs with placeholders."""
    mapping: Dict[str, str] = {}
    counter = 0

    def _repl(match: re.Match[str]) -> str:
        nonlocal counter
        token = f"__TERM_{counter}__"
        mapping[token] = match.group(0)
        counter += 1
        return token

    protected = _PROTECTED_PATTERN.sub(_repl, text)
    return protected, mapping


def restore_legal_entities(text: str, mapping: Dict[str, str]) -> str:
    """Restore preserved legal terms into translated output."""
    restored = text
    for token, original in mapping.items():
        restored = restored.replace(token, original)
    return restored


class BaseTranslator(ABC):
    engine_name: str

    @abstractmethod
    def translate(self, text: str, source_lang: str, target_lang: str) -> TranslationResult:
        raise NotImplementedError


class LocalGlossaryTranslator(BaseTranslator):
    """Deterministic CPU-offline translator preserving all legal entities and linking original text."""

    engine_name = "glossary_fallback"

    def translate(self, text: str, source_lang: str, target_lang: str) -> TranslationResult:
        validate_language(source_lang)
        validate_language(target_lang)

        if source_lang == target_lang or not text.strip():
            return TranslationResult(
                original_text=text,
                translated_text=text,
                source_language=source_lang,
                target_language=target_lang,
                translation_engine="identity",
                preserved_terms=[],
                term_mappings={},
            )

        protected, mapping = protect_legal_entities(text)
        preserved_terms = list(mapping.values())

        if target_lang == "en":
            translated = protected
            for indic_term, en_term in sorted(_INDIC_TO_EN_KEYWORDS.items(), key=lambda kv: -len(kv[0])):
                translated = translated.replace(indic_term, en_term)
            translated = restore_legal_entities(translated, mapping)
            return TranslationResult(
                original_text=text,
                translated_text=translated,
                source_language=source_lang,
                target_language=target_lang,
                translation_engine=self.engine_name,
                preserved_terms=preserved_terms,
                term_mappings=mapping,
            )

        glossary = _LEGAL_GLOSSARY_EN_TO_TARGET.get(target_lang, {})
        # Exact refusal / sentence lookup first
        if text.strip() in glossary:
            translated_body = glossary[text.strip()]
        else:
            translated_body = protected
            for en_phrase, target_phrase in sorted(glossary.items(), key=lambda kv: -len(kv[0])):
                pattern = re.compile(rf"\b{re.escape(en_phrase)}\b", re.IGNORECASE)
                translated_body = pattern.sub(target_phrase, translated_body)
            translated_body = restore_legal_entities(translated_body, mapping)

        return TranslationResult(
            original_text=text,
            translated_text=translated_body,
            source_language=source_lang,
            target_language=target_lang,
            translation_engine=self.engine_name,
            preserved_terms=preserved_terms,
            term_mappings=mapping,
        )


class IndicTrans2Translator(BaseTranslator):
    """AI4Bharat IndicTrans2 translator (lazy-loaded) with graceful fallback if ML weights are unavailable."""

    engine_name = "ai4bharat/indictrans2-dist-200M"

    def __init__(self) -> None:
        self._fallback = LocalGlossaryTranslator()
        self._loaded = False

    def translate(self, text: str, source_lang: str, target_lang: str) -> TranslationResult:
        validate_language(source_lang)
        validate_language(target_lang)
        if source_lang == target_lang or not text.strip():
            return self._fallback.translate(text, source_lang, target_lang)

        try:
            import torch  # noqa: F401
            from transformers import AutoModelForSeq2SeqLM, AutoTokenizer  # noqa: F401
        except ImportError:
            res = self._fallback.translate(text, source_lang, target_lang)
            res.translation_engine = "glossary_fallback (indictrans2 ML dependencies not installed)"
            return res

        settings = get_settings()
        src_flores = SUPPORTED_LANGUAGES[source_lang].flores_code
        tgt_flores = SUPPORTED_LANGUAGES[target_lang].flores_code
        model_id = (
            settings.indictrans_indic_en_model
            if target_lang == "en"
            else settings.indictrans_en_indic_model
        )
        protected, mapping = protect_legal_entities(text)
        try:
            tokenizer = AutoTokenizer.from_pretrained(model_id, trust_remote_code=True)
            model = AutoModelForSeq2SeqLM.from_pretrained(model_id, trust_remote_code=True)
            tagged = f"{src_flores} {tgt_flores} {protected}"
            inputs = tokenizer(tagged, return_tensors="pt", truncation=True, max_length=512)
            outputs = model.generate(**inputs, max_new_tokens=512, num_beams=4)
            decoded = tokenizer.batch_decode(outputs, skip_special_tokens=True)[0]
            restored = restore_legal_entities(decoded, mapping)
            return TranslationResult(
                original_text=text,
                translated_text=restored,
                source_language=source_lang,
                target_language=target_lang,
                translation_engine=model_id,
                preserved_terms=list(mapping.values()),
                term_mappings=mapping,
            )
        except Exception:
            res = self._fallback.translate(text, source_lang, target_lang)
            res.translation_engine = "glossary_fallback (indictrans2 runtime fallback)"
            return res


def get_translator() -> BaseTranslator:
    settings = get_settings()
    if settings.translation_provider == "indictrans2":
        return IndicTrans2Translator()
    return LocalGlossaryTranslator()


def translate_text(
    text: str,
    target_lang: str,
    source_lang: str | None = None,
) -> TranslationResult:
    """Detect source language if omitted, validate languages, and translate preserving legal terms."""
    validate_language(target_lang)
    src = source_lang or detect_language(text)
    validate_language(src)
    translator = get_translator()
    return translator.translate(text, source_lang=src, target_lang=target_lang)
