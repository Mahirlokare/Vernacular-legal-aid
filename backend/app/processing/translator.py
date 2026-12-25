"""Translation service with LLM-backed translation, cached IndicTrans2 adapter, and legal-entity preservation.

Protects names, dates, currency amounts, statutory sections, and case numbers so
critical legal details are never altered during translation, and surfaces clear
warnings whenever an offline glossary approximation is active.
"""

from __future__ import annotations

import logging
import re
from abc import ABC, abstractmethod
from collections import Counter
from typing import Any, Dict, List, Optional, Tuple

from langchain_core.prompts import ChatPromptTemplate

from app.ai_core.llm_client import LLMClient
from app.config import get_settings
from app.processing.languages import SUPPORTED_LANGUAGES, detect_language, validate_language
from app.schemas.chunk import TranslationResult

_trans_logger = logging.getLogger("vernacular_legal_aid.translator")

_MONTH_NAMES = (
    "January|February|March|April|May|June|July|August|September|October|November|December|"
    "Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec"
)
_PROTECTED_PATTERN = re.compile(
    rf"(?:(?:Section|Sec\.|Article|Art\.|Order|Rule)\s+\d+(?:\([0-9A-Za-z]+\))*|"
    r"[A-Z][A-Za-z0-9,\s&()-]+Act,?\s*\d{4}|"
    r"Rs\.?\s*[\d,]+(?:\.\d+)?(?:/-)?|₹\s*[\d,]+(?:\.\d+)?|"
    rf"\b\d{{1,2}}(?:st|nd|rd|th)?\s+(?:{_MONTH_NAMES})\.?\s+\d{{4}}\b|"
    rf"\b(?:{_MONTH_NAMES})\.?\s+\d{{1,2}}(?:st|nd|rd|th)?,?\s+\d{{4}}\b|"
    r"\b\d{4}-\d{2}-\d{2}\b|\b\d{1,2}[./-]\d{1,2}[./-]\d{2,4}\b|"
    r"\b(?:CC/\d+/\d+|INV-[A-Za-z0-9-]+|W\.?\s*P\.?\s*\(?[A-Za-z]*\)?\s*No\.?\s*[\d/]+(?:\s+of\s+\d{4})?|"
    r"(?:Civil|Criminal)\s+Appeal\s+No\.?\s*[\d/]+(?:\s+of\s+\d{4})?)\b|"
    r"\b\d+(?:\.\d+)?%)",
    re.IGNORECASE,
)

# Expanded bilingual legal glossary for offline CPU mode when no LLM / neural weights are active
_LEGAL_GLOSSARY_EN_TO_TARGET: Dict[str, Dict[str, str]] = {
    "hi": {
        "court": "न्यायालय",
        "commission": "आयोग",
        "judgment": "निर्णय",
        "final order": "अंतिम आदेश",
        "order": "आदेश",
        "relief claimed": "मांगी गई राहत",
        "complainant": "शिकायतकर्ता",
        "petitioner": "याचिकाकर्ता",
        "appellant": "अपीलकर्ता",
        "respondent": "प्रतिवादी",
        "opposite party": "विपक्षी पक्ष",
        "landlord": "मकान मालिक",
        "tenant": "किरायेदार",
        "refund": "वापसी (रिफंड)",
        "compensation": "मुआवजा",
        "damages": "हर्जाना",
        "litigation costs": "मुकदमे का खर्च",
        "interest": "ब्याज",
        "warranty": "वारंटी",
        "deficiency in service": "सेवा में कमी",
        "unfair trade practice": "अनुचित व्यापार व्यवहार",
        "security deposit": "सुरक्षा जमा राशि",
        "limitation period": "परिसीमा अवधि",
        "deadline": "अंतिम तिथि",
        "hearing": "सुनवाई",
        "notice": "नोटिस",
        "legal aid": "निःशुल्क विधिक सहायता",
        "evidence": "साक्ष्य",
        "directed to pay": "भुगतान करने का निर्देश दिया गया",
        "partly allowed": "आंशिक रूप से स्वीकार किया गया",
        "dismissed": "खारिज किया गया",
        "before": "से पहले",
        "within": "के भीतर",
        "days": "दिन",
        "I could not find sufficient supporting information in the available document to answer this confidently.": "मुझे उपलब्ध दस्तावेज़ में इस प्रश्न का विश्वसनीय उत्तर देने के लिए पर्याप्त सहायक जानकारी नहीं मिली।",
    },
    "mr": {
        "court": "न्यायालय",
        "commission": "आयोग",
        "judgment": "निकाल",
        "final order": "अंतिम आदेश",
        "order": "आदेश",
        "relief claimed": "मागितलेला दिलासा",
        "complainant": "तक्रारदार",
        "petitioner": "याचिकाकर्ता",
        "appellant": "अपीलकर्ता",
        "respondent": "प्रतिवादी",
        "opposite party": "विरुद्ध पक्ष",
        "landlord": "घरमालक",
        "tenant": "भाडेकरू",
        "refund": "परतावा",
        "compensation": "भरपाई",
        "damages": "नुकसान भरपाई",
        "litigation costs": "खटल्याचा खर्च",
        "interest": "व्याज",
        "warranty": "वॉरंटी",
        "deficiency in service": "सेवेतील त्रुटी",
        "unfair trade practice": "अनुचित व्यापार पद्धती",
        "security deposit": "सुरक्षा ठेव रक्कम",
        "limitation period": "मुदत कालावधी",
        "deadline": "अंतिम मुदत",
        "hearing": "सुनावणी",
        "notice": "नोटीस",
        "legal aid": "मोफत कायदेशीर मदत",
        "evidence": "पुरावा",
        "directed to pay": "भरण्याचे निर्देश दिले आहेत",
        "partly allowed": "अंशतः मंजूर",
        "dismissed": "फेटाळण्यात आले",
        "before": "पूर्वी",
        "within": "आत",
        "days": "दिवस",
        "I could not find sufficient supporting information in the available document to answer this confidently.": "उपलब्ध दस्तऐवजात या प्रश्नाचे विश्वसनीय उत्तर देण्यासाठी पुरेशी सहाय्यक माहिती आढळली नाही.",
    },
    "ta": {
        "court": "நீதிமன்றம்",
        "commission": "ஆணையம்",
        "judgment": "தீர்ப்பு",
        "final order": "இறுதி உத்தரவு",
        "order": "உத்தரவு",
        "relief claimed": "கோரப்பட்ட நிவாரணம்",
        "complainant": "புகார்தாரர்",
        "petitioner": "மனுதாரர்",
        "appellant": "மேல்முறையீட்டாளர்",
        "respondent": "எதிர்மனுதாரர்",
        "opposite party": "எதிர்மனுதாரர்",
        "landlord": "வீட்டு உரிமையாளர்",
        "tenant": "வாடகைதாரர்",
        "refund": "திரும்பப் பெறுதல்",
        "compensation": "இழப்பீடு",
        "damages": "நஷ்டஈடு",
        "litigation costs": "வழக்குச் செலவு",
        "interest": "வட்டி",
        "warranty": "உத்தரவாதம்",
        "deficiency in service": "சேவைக் குறைபாடு",
        "unfair trade practice": "நியாயமற்ற வணிக நடைமுறை",
        "security deposit": "பாதுகாப்பு வைப்புத்தொகை",
        "limitation period": "காலவரம்பு",
        "deadline": "காலக்கெடு",
        "hearing": "விசாரணை",
        "notice": "அறிவிப்பு",
        "legal aid": "இலவச சட்ட உதவி",
        "evidence": "ஆதாரம்",
        "directed to pay": "செலுத்த உத்தரவிடப்பட்டது",
        "partly allowed": "பகுதியளவு அனுமதிக்கப்பட்டது",
        "dismissed": "தள்ளுபடி செய்யப்பட்டது",
        "before": "முன்பு",
        "within": "உள்ளாக",
        "days": "நாட்கள்",
        "I could not find sufficient supporting information in the available document to answer this confidently.": "கிடைக்கக்கூடிய ஆவணத்தில் இதற்கு நம்பகமான பதிலளிக்கப் போதுமான ஆதாரத் தகவல் இல்லை.",
    },
}

# Rich Indic -> English query-term normalization so regional queries map onto English legal evidence
_INDIC_TO_EN_KEYWORDS: Dict[str, str] = {
    # Hindi
    "मामले में": "case",
    "मामले": "case",
    "प्रकरण": "case",
    "किराये": "rent",
    "किराया": "rent",
    "सुरक्षा जमा": "security deposit",
    "जमा राशि": "deposit amount",
    "राशि": "amount",
    "कितनी": "how much",
    "कितने": "how much",
    "कितना": "how much",
    "वापस": "refund",
    "वापसी": "refund",
    "रिफंड": "refund",
    "निर्णय": "judgment final order",
    "अंतिम आदेश": "final order",
    "आदेश": "order directed",
    "निर्देश": "directions order",
    "सभी": "all",
    "पांच": "five",
    "पाँच": "five",
    "जिम्मेदार": "responsible",
    "अंतिम तिथि": "deadline",
    "समय सीमा": "deadline",
    "तारीख": "date",
    "तिथि": "date",
    "प्राप्ति": "receipt",
    "मुआवजा": "compensation",
    "हर्जाना": "damages compensation",
    "ब्याज": "interest",
    "खर्च": "litigation costs expenses",
    "भुगतान": "pay refund",
    "देना": "pay",
    "शिकायतकर्ता": "complainant",
    "याचिकाकर्ता": "petitioner",
    "प्रतिवादी": "respondent",
    "विपक्षी पक्षों": "opposite parties",
    "विपक्षी पक्ष": "opposite party",
    "विरोधी पक्षों": "opposite parties",
    "विरोधी पक्ष": "opposite party",
    "पक्षों": "parties",
    "विपक्षी": "opposite",
    "दोनों": "both",
    "नाम": "names",
    "पक्ष": "party",
    "क्या": "what",
    "कब": "when",
    "कौन": "who",
    "क्यों": "why",
    "कोर्ट": "court",
    "न्यायालय": "court",
    "आयोग": "commission",
    "नोटिस": "notice",
    "वारंटी": "warranty",
    "खराबी": "defect fault",
    "दोषपूर्ण": "defective",
    "दोष": "defect",
    "तकनीशियन": "technician",
    "उत्पाद": "product",
    "वस्तु": "product",
    "साक्ष्य": "evidence",
    "सबूत": "evidence",
    "निष्कर्ष": "findings",
    "दस्तावेज़": "document",
    "अपील": "appeal",
    "खारिज": "dismissed",
    "स्वीकार": "allowed",
    "सुनवाई": "hearing",
    "कानून": "law act section",
    "धारा": "section",
    "परिसीमा": "limitation",
    "विधिक सहायता": "legal aid",
    "मकान मालिक": "landlord",
    "किरायेदार": "tenant",
    # Marathi
    "प्रकरणातील": "case",
    "तक्रारदार": "complainant",
    "दोन्ही": "both",
    "विरोधी पक्षांची": "opposite parties",
    "विरुद्ध पक्षांची": "opposite parties",
    "विरोधी पक्ष": "opposite party",
    "विरुद्ध पक्ष": "opposite party",
    "विरोधी": "opposite",
    "विरुद्ध": "opposite",
    "पक्षांची": "parties",
    "पक्षांचे": "parties",
    "पक्ष": "party",
    "नावे": "names",
    "नाव": "name",
    "अंतिम आदेश": "final order",
    "आदेश": "order directed",
    "निर्देश": "directions order",
    "सर्व": "all",
    "पाच": "five",
    "जबाबदार": "responsible",
    "रक्कम": "amount",
    "परतावा": "refund",
    "नुकसान भरपाई": "compensation damages",
    "भरपाई": "compensation",
    "मुदत": "deadline limitation",
    "तारीख": "date",
    "प्राप्ती": "receipt",
    "न्यायालयाने": "court",
    "न्यायालय": "court",
    "आयोग": "commission",
    "सुनावणी": "hearing",
    "कायदा": "law act",
    "कलम": "section",
    "भाडे": "rent",
    "ठेव": "deposit",
    "उत्पादन": "product",
    "वस्तू": "product",
    "वॉरंटी": "warranty",
    "त्रुटी": "defect",
    "पुरावा": "evidence",
    "निष्कर्ष": "findings",
    "खटल्याचा खर्च": "litigation costs",
    "खर्च": "costs expenses",
    "व्याज": "interest",
    "काय": "what",
    "कधी": "when",
    "किती": "how much",
    "कोणत्या": "which",
    "कोण": "who",
    # Tamil
    "கட்டணம்": "amount",
    "தொகை": "amount",
    "திரும்பப் பெறுதல்": "refund",
    "திரும்ப": "refund",
    "தீர்ப்பு": "judgment final order",
    "உத்தரவு": "order directed",
    "இறுதி உத்தரவு": "final order",
    "இழப்பீடு": "compensation",
    "காலக்கெடு": "deadline",
    "தேதி": "date",
    "அறிவிப்பு": "notice",
    "நீதிமன்றம்": "court",
    "ஆணையம்": "commission",
    "புகார்தாரர்": "complainant",
    "எதிர்மனுதாரர்": "opposite party respondent",
    "மனுதாரர்": "petitioner",
    "வழக்குச் செலவு": "litigation costs",
    "வட்டி": "interest",
    "விசாரணை": "hearing",
    "சட்டம்": "law act",
    "பிரிவு": "section",
    "என்ன": "what",
    "எப்போது": "when",
    "எவ்வளவு": "how much",
    "யார்": "who",
    "பாதுகாப்பு வைப்புத்தொகை": "security deposit",
    "வாடகை": "rent",
}

_INDIC_STOP_FILLERS = re.compile(
    r"(?<!\S)(?:इस|या|में|के|की|का|को|से|ने|और|आणि|हैं|है|आहेत|आहे|होंगे|किया|गया|दिया)(?!\S)",
    re.UNICODE,
)

_TRANSLATION_PROMPT = ChatPromptTemplate.from_messages(
    [
        (
            "system",
            "You are a precise Indian legal translator. Translate the text from {source_language} to {target_language}. "
            "RULES: (1) Keep every placeholder token like __TERM_0__, __TERM_1__ completely unchanged in its exact spelling. "
            "(2) Preserve all party names, statutory meanings, obligations, and negation faithfully without adding or omitting facts. "
            "(3) Output ONLY the translated text with no commentary.",
        ),
        ("human", "{text}"),
    ]
)

_INDICTRANS_CACHE: Dict[str, Tuple[Any, Any, Any]] = {}
_NLLB_CACHE: Dict[str, Tuple[Any, Any]] = {}


def protect_legal_entities(text: str) -> Tuple[str, Dict[str, str]]:
    """Replace dates, statutory sections, currency values, and case/invoice IDs with placeholders."""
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


def _chunk_text_for_translation(text: str, max_chars: int = 800) -> List[str]:
    if len(text) <= max_chars:
        return [text]
    sentences = re.split(r"(?<=[.!?।])\s+", text.strip())
    batches: List[str] = []
    cur: List[str] = []
    cur_len = 0
    for s in sentences:
        if cur and cur_len + len(s) + 1 > max_chars:
            batches.append(" ".join(cur))
            cur = [s]
            cur_len = len(s)
        else:
            cur.append(s)
            cur_len += len(s) + 1
    if cur:
        batches.append(" ".join(cur))
    return batches or [text]


_DEVANAGARI_DIGITS = str.maketrans("०१२३४५६७८९௦௧௨௩௪௫௬௭௮௯", "01234567890123456789")


def _lost_values(source: str, translated: str) -> List[str]:
    """Numbers (amounts, dates, sections, day counts) absent from a translation."""
    def count(value: str) -> Counter:
        plain = value.translate(_DEVANAGARI_DIGITS).replace(",", "")
        return Counter(re.findall(r"\d+(?:\.\d+)?", plain))

    lost = list((count(source) - count(translated)).elements())
    if "__TERM_" in translated:
        lost.append("unrestored placeholder")
    return lost


def _rejected_translation(text: str, source_lang: str, target_lang: str, lost: List[str]) -> TranslationResult:
    res = LocalGlossaryTranslator().translate(text, source_lang, target_lang)
    res.is_fallback = True
    res.translation_engine = "translation_rejected_values_lost"
    res.warning = (
        f"The translation was rejected because it lost or changed values ({', '.join(lost[:5])}). "
        "The original text is shown instead."
    )
    return res


class BaseTranslator(ABC):
    engine_name: str

    @abstractmethod
    def translate(self, text: str, source_lang: str, target_lang: str) -> TranslationResult:
        raise NotImplementedError


class LocalGlossaryTranslator(BaseTranslator):
    """Offline translator: translates Indic queries for retrieval and preserves clean English on fallback (never hybrid word-swaps)."""

    engine_name = "translation_unavailable_english_preserved"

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
                is_fallback=False,
                warning=None,
                preserved_terms=[],
                term_mappings={},
            )

        protected, mapping = protect_legal_entities(text)
        preserved_terms = list(mapping.values())

        if target_lang == "en":
            translated = protected
            for indic_term, en_term in sorted(_INDIC_TO_EN_KEYWORDS.items(), key=lambda kv: -len(kv[0])):
                translated = translated.replace(indic_term, f" {en_term} ")
            translated = _INDIC_STOP_FILLERS.sub(" ", translated)
            translated = re.sub(r"\s+", " ", translated).strip()
            translated = restore_legal_entities(translated, mapping)
            return TranslationResult(
                original_text=text,
                translated_text=translated,
                source_language=source_lang,
                target_language=target_lang,
                translation_engine="indic_query_normalized",
                is_fallback=True,
                warning=(
                    "Offline query normalization was used because no neural translator or LLM API key is configured; "
                    "retrieving evidence against the original English document."
                ),
                preserved_terms=preserved_terms,
                term_mappings=mapping,
            )

        glossary = _LEGAL_GLOSSARY_EN_TO_TARGET.get(target_lang, {})
        if text.strip() in glossary:
            translated_body = glossary[text.strip()]
            return TranslationResult(
                original_text=text,
                translated_text=translated_body,
                source_language=source_lang,
                target_language=target_lang,
                translation_engine="verified_template_localization",
                is_fallback=False,
                warning=None,
                preserved_terms=preserved_terms,
                term_mappings=mapping,
            )

        # Strict rule: never inject scattered Indic words into English prose; preserve clean English + honest notice
        lang_label = SUPPORTED_LANGUAGES[target_lang].name
        unavailable_notice = (
            f"Complete {lang_label} translation is unavailable in offline CPU mode (configure an LLM API key or IndicTrans2). "
            "Preserving the verified English response below to avoid inaccurate mixed-language wording."
        )
        return TranslationResult(
            original_text=text,
            translated_text=text,
            source_language=source_lang,
            target_language=target_lang,
            translation_engine=self.engine_name,
            is_fallback=True,
            warning=unavailable_notice,
            preserved_terms=preserved_terms,
            term_mappings=mapping,
        )


class LLMTranslator(BaseTranslator):
    """LangChain LLM-backed bidirectional legal translator with strict placeholder preservation."""

    engine_name = "llm_translator"

    def __init__(self, llm_client: Optional[LLMClient] = None) -> None:
        self.llm = llm_client or LLMClient()
        self._fallback = LocalGlossaryTranslator()

    def translate(self, text: str, source_lang: str, target_lang: str) -> TranslationResult:
        validate_language(source_lang)
        validate_language(target_lang)
        if source_lang == target_lang or not text.strip():
            return self._fallback.translate(text, source_lang, target_lang)

        protected, mapping = protect_legal_entities(text)
        src_name = SUPPORTED_LANGUAGES[source_lang].name
        tgt_name = SUPPORTED_LANGUAGES[target_lang].name

        out, engine, err = self.llm.invoke_prompt_safe(
            _TRANSLATION_PROMPT,
            {"source_language": src_name, "target_language": tgt_name, "text": protected},
            allow_groq_fallback=False,
        )
        if not out or err:
            res = self._fallback.translate(text, source_lang, target_lang)
            res.is_fallback = True
            res.translation_engine = f"translation_unavailable_english_preserved (degraded: {err or 'empty_llm_output'})"
            res.warning = err or res.warning
            return res

        restored = restore_legal_entities(out, mapping)
        # A translation that drops an amount, date or section is never shown as translated.
        missing = [orig for orig in mapping.values() if orig not in restored]
        lost = missing or _lost_values(text, restored)
        if lost:
            return _rejected_translation(text, source_lang, target_lang, lost)
        warning = None
        return TranslationResult(
            original_text=text,
            translated_text=restored,
            source_language=source_lang,
            target_language=target_lang,
            translation_engine=f"llm:{engine}",
            is_fallback=False,
            warning=warning,
            preserved_terms=list(mapping.values()),
            term_mappings=mapping,
        )


class IndicTrans2Translator(BaseTranslator):
    """Cached AI4Bharat IndicTrans2 translator with chunking, IndicProcessor support, and honest fallback."""

    engine_name = "ai4bharat/indictrans2-dist-200M"

    def __init__(self) -> None:
        self._fallback = LocalGlossaryTranslator()

    @staticmethod
    def _load_cached(model_id: str) -> Tuple[Any, Any, Any]:
        if model_id in _INDICTRANS_CACHE:
            return _INDICTRANS_CACHE[model_id]
        from transformers import AutoModelForSeq2SeqLM, AutoTokenizer

        tokenizer = AutoTokenizer.from_pretrained(model_id, trust_remote_code=True)
        model = AutoModelForSeq2SeqLM.from_pretrained(model_id, trust_remote_code=True)
        ip = None
        try:
            from IndicTransToolkit.processor import IndicProcessor

            ip = IndicProcessor(inference=True)
        except Exception:
            ip = None
        _INDICTRANS_CACHE[model_id] = (tokenizer, model, ip)
        return tokenizer, model, ip

    def translate(self, text: str, source_lang: str, target_lang: str) -> TranslationResult:
        validate_language(source_lang)
        validate_language(target_lang)
        if source_lang == target_lang or not text.strip():
            return self._fallback.translate(text, source_lang, target_lang)

        settings = get_settings()
        try:
            import torch  # noqa: F401
            import transformers  # noqa: F401
        except ImportError as exc:
            if settings.strict_provider_errors:
                raise RuntimeError("TRANSLATION_PROVIDER=indictrans2 but torch/transformers not installed.") from exc
            res = self._fallback.translate(text, source_lang, target_lang)
            res.is_fallback = True
            res.translation_engine = "translation_unavailable_english_preserved (indictrans2 ML dependencies not installed)"
            return res

        src_flores = SUPPORTED_LANGUAGES[source_lang].flores_code
        tgt_flores = SUPPORTED_LANGUAGES[target_lang].flores_code
        model_id = (
            settings.indictrans_indic_en_model
            if target_lang == "en"
            else settings.indictrans_en_indic_model
        )
        protected, mapping = protect_legal_entities(text)
        try:
            tokenizer, model, ip = self._load_cached(model_id)
            chunks = _chunk_text_for_translation(protected, max_chars=700)
            decoded_parts: List[str] = []
            for chunk in chunks:
                batch = ip.preprocess_batch([chunk], src_lang=src_flores, tgt_lang=tgt_flores) if ip else [f"{src_flores} {tgt_flores} {chunk}"]
                inputs = tokenizer(batch, return_tensors="pt", padding=True, truncation=True, max_length=512)
                outputs = model.generate(**inputs, max_new_tokens=512, num_beams=4)
                raw_out = tokenizer.batch_decode(outputs, skip_special_tokens=True)
                if ip:
                    raw_out = ip.postprocess_batch(raw_out, lang=tgt_flores)
                decoded_parts.append(raw_out[0])
            restored = restore_legal_entities(" ".join(decoded_parts).strip(), mapping)
            lost = [o for o in mapping.values() if o not in restored] or _lost_values(text, restored)
            if lost:
                return _rejected_translation(text, source_lang, target_lang, lost)
            return TranslationResult(
                original_text=text,
                translated_text=restored,
                source_language=source_lang,
                target_language=target_lang,
                translation_engine=model_id,
                is_fallback=False,
                warning=None,
                preserved_terms=list(mapping.values()),
                term_mappings=mapping,
            )
        except Exception as exc:
            _trans_logger.warning("indictrans2_failed error_type=%s", type(exc).__name__)
            if settings.strict_provider_errors:
                raise RuntimeError(f"IndicTrans2 translation failed: {type(exc).__name__}") from exc
            res = self._fallback.translate(text, source_lang, target_lang)
            res.is_fallback = True
            res.translation_engine = f"translation_unavailable_english_preserved (degraded: {type(exc).__name__})"
            return res


class NLLBLocalTranslator(BaseTranslator):
    """Cached local CPU neural translator using Meta's NLLB-200 distilled 600M across EN/HI/MR/TA."""

    engine_name = "facebook/nllb-200-distilled-600M"

    def __init__(self, model_id: Optional[str] = None) -> None:
        self.model_id = model_id or get_settings().nllb_model
        self._fallback = LocalGlossaryTranslator()

    @staticmethod
    def _load_cached(model_id: str) -> Tuple[Any, Any]:
        if model_id in _NLLB_CACHE:
            return _NLLB_CACHE[model_id]
        from transformers import AutoModelForSeq2SeqLM, AutoTokenizer

        tokenizer = AutoTokenizer.from_pretrained(model_id)
        model = AutoModelForSeq2SeqLM.from_pretrained(model_id)
        model.eval()
        _NLLB_CACHE[model_id] = (tokenizer, model)
        return tokenizer, model

    def translate(self, text: str, source_lang: str, target_lang: str) -> TranslationResult:
        validate_language(source_lang)
        validate_language(target_lang)
        if source_lang == target_lang or not text.strip():
            return self._fallback.translate(text, source_lang, target_lang)

        settings = get_settings()
        try:
            import torch  # noqa: F401
            import transformers  # noqa: F401
        except ImportError as exc:
            if settings.strict_provider_errors:
                raise RuntimeError("TRANSLATION_PROVIDER=nllb_local requires torch and transformers.") from exc
            res = self._fallback.translate(text, source_lang, target_lang)
            res.is_fallback = True
            res.translation_engine = "translation_unavailable_english_preserved (nllb dependencies missing)"
            return res

        src_flores = SUPPORTED_LANGUAGES[source_lang].flores_code
        tgt_flores = SUPPORTED_LANGUAGES[target_lang].flores_code
        protected, mapping = protect_legal_entities(text)
        try:
            import torch

            tokenizer, model = self._load_cached(self.model_id)
            tokenizer.src_lang = src_flores
            forced_bos_token_id = tokenizer.convert_tokens_to_ids(tgt_flores)
            chunks = _chunk_text_for_translation(protected, max_chars=480)
            decoded_parts: List[str] = []
            with torch.no_grad():
                for chunk in chunks:
                    inputs = tokenizer(chunk, return_tensors="pt", truncation=True, max_length=512)
                    outputs = model.generate(
                        **inputs,
                        forced_bos_token_id=forced_bos_token_id,
                        max_new_tokens=384,
                        num_beams=2,
                    )
                    decoded_parts.append(tokenizer.batch_decode(outputs, skip_special_tokens=True)[0])
            restored = restore_legal_entities(" ".join(decoded_parts).strip(), mapping)
            lost = [o for o in mapping.values() if o not in restored] or _lost_values(text, restored)
            if lost:
                return _rejected_translation(text, source_lang, target_lang, lost)
            warn = None
            return TranslationResult(
                original_text=text,
                translated_text=restored,
                source_language=source_lang,
                target_language=target_lang,
                translation_engine=self.model_id,
                is_fallback=False,
                warning=warn,
                preserved_terms=list(mapping.values()),
                term_mappings=mapping,
            )
        except Exception as exc:
            _trans_logger.warning("nllb_local_failed error_type=%s", type(exc).__name__)
            if settings.strict_provider_errors:
                raise RuntimeError(f"NLLB local translation failed: {type(exc).__name__}") from exc
            res = self._fallback.translate(text, source_lang, target_lang)
            res.is_fallback = True
            res.translation_engine = f"translation_unavailable_english_preserved (degraded: {type(exc).__name__})"
            return res


def get_translator() -> BaseTranslator:
    settings = get_settings()
    prov = settings.translation_provider.strip().lower()
    if prov == "nllb_local":
        return NLLBLocalTranslator()
    if prov == "indictrans2":
        return IndicTrans2Translator()
    if prov == "llm":
        return LLMTranslator()
    if prov == "auto" and LLMClient().is_llm_configured():
        return LLMTranslator()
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
