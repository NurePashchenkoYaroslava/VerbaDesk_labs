import json
import re
import time
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal, Protocol

import httpx
from pydantic import ValidationError

from app.schemas import (
    CardId,
    Finish,
    Suggestion,
    TriageResponse,
    first_action,
)

MAX_RESPONSE_BYTES = 4096
DEFAULT_CARDS_PATH = Path(__file__).resolve().parent.parent / "data" / "category_cards.json"
CATEGORY_TIE_ORDER: dict[str, int] = {
    "account": 0,
    "backend": 1,
    "frontend": 2,
    "other": 3,
}

PRIORITY_RULES_TEXT = (
    "Правила пріоритету:\n"
    "- high: підтверджено втрату даних чи порушення контролю доступу, або основна функція "
    "недоступна всім користувачам без обхідного шляху.\n"
    "- medium: функція працює частково, проблема зачіпає частину користувачів, є обхідний шлях "
    "або бракує відомостей про наслідки.\n"
    "- low: косметичний недолік, дрібна помилка в тексті або побажання нової можливості; "
    "поточні функції працюють."
)


class ProviderUnavailableError(Exception):
    """Помилка недоступності зовнішнього або локального LLM-сервісу."""


class TextProvider(Protocol):
    def generate(self, prompt: str) -> str: ...


class MockLLM:
    def __init__(self, *responses: str | Exception) -> None:
        self.responses = deque(responses)
        self.prompts: list[str] = []

    def generate(self, prompt: str) -> str:
        self.prompts.append(prompt)
        if not self.responses:
            raise AssertionError("Незапланований виклик провайдера")
        response = self.responses.popleft()
        if isinstance(response, Exception):
            raise response
        return response


class OllamaProvider:
    def __init__(
        self,
        model: str = "qwen2.5:3b",
        base_url: str = "http://localhost:11434",
        timeout_sec: float = 8.0,
    ) -> None:
        self.model = model
        self.base_url = base_url.rstrip("/")
        self.timeout_sec = timeout_sec

    def generate(
        self,
        prompt: str,
        response_schema: dict[str, Any] | None = None,
    ) -> str:
        payload: dict[str, Any] = {
            "model": self.model,
            "prompt": prompt,
            "stream": False,
        }
        if response_schema is not None:
            payload["format"] = response_schema
        try:
            resp = httpx.post(
                f"{self.base_url}/api/generate",
                json=payload,
                timeout=self.timeout_sec,
            )
            resp.raise_for_status()
            data = resp.json()
            return str(data.get("response", ""))
        except httpx.TimeoutException as exc:
            raise TimeoutError("LLM request timed out") from exc
        except httpx.HTTPError as exc:
            raise ProviderUnavailableError(str(exc)) from exc


@dataclass(frozen=True)
class CategoryCard:
    id: CardId
    category: Literal["frontend", "backend", "account", "other"]
    title: str
    rule: str
    keywords: tuple[str, ...]


@dataclass
class TriageExecutionResult:
    issue_id: int
    suggestion: Suggestion
    source: Literal["llm", "mock", "rule_based"]
    fallback_used: bool
    error_code: Literal["timeout", "invalid_output", "unavailable", "disabled"] | None
    needs_review: bool
    retrieved_card_ids: list[CardId]
    selected_card_ids: list[CardId]
    provider_calls: int
    valid_responses: int
    latency_ms: int
    actions: list[str] = field(default_factory=list)
    raw_output: str | None = None

    @property
    def raw_valid(self) -> bool | None:
        if self.provider_calls == 0:
            return None
        return self.valid_responses == self.provider_calls

    def to_response(self) -> TriageResponse:
        return TriageResponse(
            issue_id=self.issue_id,
            suggestion=self.suggestion,
            source=self.source,
            fallback_used=self.fallback_used,
            error_code=self.error_code,
            needs_review=self.needs_review,
            retrieved_card_ids=self.retrieved_card_ids,
            latency_ms=self.latency_ms,
        )


def load_category_cards(path: Path | str | None = None) -> list[CategoryCard]:
    target = Path(path) if path is not None else DEFAULT_CARDS_PATH
    raw_cards = json.loads(target.read_text(encoding="utf-8"))
    return [
        CategoryCard(
            id=item["id"],
            category=item["category"],
            title=item["title"],
            rule=item["rule"],
            keywords=tuple(kw.lower() for kw in item["keywords"]),
        )
        for item in raw_cards
    ]


def _tokenize(text: str) -> tuple[str, list[str]]:
    normalized = re.sub(r"\s+", " ", text.lower()).strip()
    words = re.findall(r"[a-zа-яіїєґ0-9]+", normalized)
    return normalized, words


def _count_keyword_hits(
    normalized: str, words: list[str], keywords: tuple[str, ...]
) -> int:
    hits = 0
    for kw in keywords:
        if " " in kw:
            if kw in normalized:
                hits += 1
        elif any(word.startswith(kw) for word in words):
            hits += 1
    return hits


def select_cards(
    title: str,
    description: str,
    cards: list[CategoryCard],
    limit: int = 2,
) -> list[CategoryCard]:
    normalized, words = _tokenize(f"{title} {description}")
    scored: list[tuple[int, int, CategoryCard]] = []
    for card in cards:
        score = _count_keyword_hits(normalized, words, card.keywords)
        if score > 0:
            scored.append((score, CATEGORY_TIE_ORDER[card.category], card))

    if not scored:
        return [c for c in cards if c.id == "C-OTHER"][:1]

    scored.sort(key=lambda item: (-item[0], item[1]))
    return [item[2] for item in scored[:limit]]


class RuleBasedClassifier:
    def __init__(self, cards: list[CategoryCard] | None = None) -> None:
        self.cards = cards if cards is not None else load_category_cards()
        self._cards_by_category = {card.category: card for card in self.cards}

    def _classify_category(
        self, title: str, description: str
    ) -> Literal["frontend", "backend", "account", "other"]:
        normalized, words = _tokenize(f"{title} {description}")

        # Правило D-02 методички: проблеми входу й доступу мають пріоритет account над backend
        account_hits = _count_keyword_hits(
            normalized, words, self._cards_by_category["account"].keywords
        )
        if account_hits > 0 and any(
            marker in normalized
            for marker in (
                "чужі приватні",
                "розмежув",
                "права",
                "правами",
                "правах",
                "прав доступу",
                "прав користувач",
                "дозв",
                "вхід",
                "входу",
                "ввійти",
                "увійти",
                "парол",
                "обліков",
                "сесі",
            )
        ):
            return "account"

        scores = {
            card.category: _count_keyword_hits(normalized, words, card.keywords)
            for card in self.cards
        }
        positive = [
            (score, CATEGORY_TIE_ORDER[cat], cat)
            for cat, score in scores.items()
            if score > 0
        ]
        if not positive:
            return "other"

        positive.sort(key=lambda item: (-item[0], item[1]))
        return positive[0][2]  # type: ignore[return-value]

    def _classify_priority(
        self, description: str
    ) -> Literal["low", "medium", "high"]:
        text = description.lower()

        high_markers = (
            "втрату даних",
            "втрата даних",
            "зникають з бази",
            "порушення розмежування доступу",
            "порушення контролю доступу",
            "чужі приватні",
            "обхідного шляху немає",
            "немає обхідного шляху",
            "альтернативи немає",
            "повну недоступність",
            "зупинила збереження",
            "втратили можливість входу",
        )
        if any(marker in text for marker in high_markers):
            return "high"

        if "неможливо" in text and "усіх користувачів" in text:
            return "high"

        partial_or_medium_markers = (
            "один користувач",
            "одного користувача",
            "один учасник",
            "частинами працює",
            "мишею працює",
            "на комп",
            "падає",
            "неможливо",
            "прострочене",
            "зайві заявки",
            "виходить за межі",
            "не має потрібного дозволу",
            "некоректно",
            "не уточнено",
        )
        if any(marker in text for marker in partial_or_medium_markers):
            return "medium"

        low_markers = (
            "усі дії працюють",
            "всі інші функції працюють",
            "читання й додавання коментарів працюють",
            "робота не порушена",
            "робота не порушені",
            "не порушені",
            "поточних збоїв немає",
            "збоїв або блокування немає",
            "наявних несправностей немає",
            "просимо додати",
            "хотілося б",
            "застосунок працює",
        )
        if any(marker in text for marker in low_markers):
            return "low"

        return "medium"

    @staticmethod
    def _build_summary(description: str) -> str:
        clean = re.sub(r"\s+", " ", description).strip()
        if len(clean) <= 160:
            return clean
        cut = clean[:157].rsplit(" ", 1)[0].rstrip(".,;:")
        return f"{cut}..."

    def classify(self, title: str, description: str) -> Suggestion:
        return Suggestion(
            category=self._classify_category(title, description),
            priority=self._classify_priority(description),
            summary=self._build_summary(description),
        )


def build_base_prompt(
    title: str, description: str, cards: list[CategoryCard]
) -> str:
    cards_block = "\n".join(
        f"- {card.id} ({card.category}): {card.rule}" for card in cards
    )
    return (
        "Опрацюй заявку й поверни лише JSON-об'єкт Suggestion із полями "
        "category (frontend|backend|account|other), priority (low|medium|high) "
        "та summary (1..160 символів українською).\n\n"
        f"{PRIORITY_RULES_TEXT}\n\n"
        f"Відібрані картки категорій:\n{cards_block}\n\n"
        f"Заявка:\nНазва: {title}\nОпис: {description}"
    )


def build_agent_first_prompt(title: str, description: str) -> str:
    return (
        "Прочитай заявку. Якщо можеш визначити категорію й пріоритет, поверни "
        "finish із порадою. Якщо для вибору категорії треба звіритися з правилом, "
        "поверни lookup_card та ідентифікатор потрібної картки "
        "(C-ACCOUNT, C-BACKEND, C-FRONTEND, C-OTHER). "
        "Поверни один JSON-об'єкт в одній із наведених форм:\n"
        '1) {"action":"finish","suggestion":{"category":"...","priority":"...","summary":"..."}}\n'
        '2) {"action":"lookup_card","card_id":"C-ACCOUNT"}\n\n'
        f"{PRIORITY_RULES_TEXT}\n\n"
        f"Заявка:\nНазва: {title}\nОпис: {description}"
    )


def _validate_raw_size(raw: str) -> str:
    if not isinstance(raw, str) or len(raw.encode("utf-8")) > MAX_RESPONSE_BYTES:
        raise ValueError("Provider output exceeds 4096 UTF-8 bytes")
    return raw


class TriageService:
    def __init__(
        self,
        provider_mode: Literal["disabled", "mock", "llm"] = "disabled",
        algorithm_mode: Literal["base", "agent"] = "base",
        provider: TextProvider | None = None,
        cards_path: Path | str | None = None,
    ) -> None:
        self.provider_mode = provider_mode
        self.algorithm_mode = algorithm_mode
        self.provider = provider
        self.cards = load_category_cards(cards_path)
        self.cards_by_id: dict[CardId, CategoryCard] = {
            c.id: c for c in self.cards
        }
        self.card_texts: dict[CardId, str] = {
            c.id: c.rule for c in self.cards
        }
        self.classifier = RuleBasedClassifier(self.cards)
        self.last_result: TriageExecutionResult | None = None

    def _provider_source(self) -> Literal["llm", "mock"]:
        return "llm" if self.provider_mode == "llm" else "mock"

    def triage_issue(
        self, issue_id: int, title: str, description: str
    ) -> TriageExecutionResult:
        start = time.perf_counter()
        selected_cards = select_cards(title, description, self.cards)
        selected_ids: list[CardId] = [card.id for card in selected_cards]

        if self.provider_mode == "disabled" or self.provider is None:
            suggestion = self.classifier.classify(title, description)
            elapsed = max(0, int((time.perf_counter() - start) * 1000))
            result = TriageExecutionResult(
                issue_id=issue_id,
                suggestion=suggestion,
                source="rule_based",
                fallback_used=True,
                error_code="disabled",
                needs_review=True,
                retrieved_card_ids=[],
                selected_card_ids=selected_ids,
                provider_calls=0,
                valid_responses=0,
                latency_ms=elapsed,
            )
            self.last_result = result
            return result

        retrieved_ids: list[CardId] = []
        provider_calls = 0
        valid_responses = 0
        actions: list[str] = []
        last_raw: str | None = None

        def ask(
            prompt: str,
            schema: dict[str, Any],
            card_id: CardId | None = None,
        ) -> str:
            nonlocal provider_calls, last_raw
            provider_calls += 1
            if card_id is not None and card_id not in retrieved_ids:
                retrieved_ids.append(card_id)
            if isinstance(self.provider, OllamaProvider):
                raw = self.provider.generate(prompt, response_schema=schema)
            else:
                raw = self.provider.generate(prompt)
            last_raw = raw
            return _validate_raw_size(raw)

        try:
            if self.algorithm_mode == "base":
                prompt = build_base_prompt(title, description, selected_cards)
                for card in selected_cards:
                    retrieved_ids.append(card.id)
                raw = ask(prompt, Suggestion.model_json_schema())
                suggestion = Suggestion.model_validate_json(raw)
                valid_responses += 1
            else:
                first_prompt = build_agent_first_prompt(title, description)
                raw = ask(first_prompt, first_action.json_schema())
                decision = first_action.validate_json(raw)
                valid_responses += 1
                actions.append(decision.action)

                if isinstance(decision, Finish):
                    suggestion = decision.suggestion
                else:
                    card_id = decision.card_id
                    card_text = self.card_texts[card_id]
                    second_prompt = (
                        f"{first_prompt}\n"
                        f"Обрано {card_id}. Текст картки:\n{card_text}\n"
                        "Картку вже надано. Поверни лише finish із suggestion."
                    )
                    raw_second = ask(
                        second_prompt,
                        Finish.model_json_schema(),
                        card_id=card_id,
                    )
                    final = Finish.model_validate_json(raw_second)
                    valid_responses += 1
                    actions.append(final.action)
                    suggestion = final.suggestion

            elapsed = max(0, int((time.perf_counter() - start) * 1000))
            result = TriageExecutionResult(
                issue_id=issue_id,
                suggestion=suggestion,
                source=self._provider_source(),
                fallback_used=False,
                error_code=None,
                needs_review=True,
                retrieved_card_ids=retrieved_ids,
                selected_card_ids=selected_ids,
                provider_calls=provider_calls,
                valid_responses=valid_responses,
                latency_ms=elapsed,
                actions=actions,
                raw_output=last_raw,
            )
            self.last_result = result
            return result
        except TimeoutError:
            error_code: Literal["timeout", "invalid_output", "unavailable"] = "timeout"
        except (ConnectionError, ProviderUnavailableError):
            error_code = "unavailable"
        except (ValueError, ValidationError, UnicodeError):
            error_code = "invalid_output"

        fallback_suggestion = self.classifier.classify(title, description)
        elapsed = max(0, int((time.perf_counter() - start) * 1000))
        result = TriageExecutionResult(
            issue_id=issue_id,
            suggestion=fallback_suggestion,
            source="rule_based",
            fallback_used=True,
            error_code=error_code,
            needs_review=True,
            retrieved_card_ids=retrieved_ids,
            selected_card_ids=selected_ids,
            provider_calls=provider_calls,
            valid_responses=valid_responses,
            latency_ms=elapsed,
            actions=actions,
            raw_output=last_raw,
        )
        self.last_result = result
        return result