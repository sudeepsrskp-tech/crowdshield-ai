"""Overlapping document chunking and untrusted-directive detection for RAG indexing."""

from dataclasses import dataclass

from ..llm.prompts import estimate_tokens, sanitize_untrusted_text


@dataclass(frozen=True)
class TextChunk:
    chunk_index: int
    chunk_text: str
    token_count: int
    contains_untrusted_directive: bool


def chunk_text(
    text: str | None,
    *,
    max_tokens: int = 160,
    overlap_tokens: int = 30,
) -> list[TextChunk]:
    """Split text into overlapping chunks guaranteed to stay within `max_tokens`."""
    cleaned = " ".join((text or "").split())
    if not cleaned:
        return []

    bounded_max_tokens = max(32, int(max_tokens))
    bounded_overlap_tokens = max(0, min(int(overlap_tokens), bounded_max_tokens // 2))

    # Escape delimiter breakouts first so chunk lengths and token counts reflect the exact stored string.
    sanitized_all, _ = sanitize_untrusted_text(cleaned)
    words = sanitized_all.split(" ")

    chunks: list[TextChunk] = []
    idx = 0
    start = 0
    max_word_chars = max(16, bounded_max_tokens * 4)

    while start < len(words):
        current: list[str] = []
        end = start
        while end < len(words):
            word = words[end]
            if not current and len(word) > max_word_chars:
                # Truncate a pathological unbroken token (e.g. hex string) to fit max_tokens cleanly.
                current.append(word[:max_word_chars])
                end += 1
                break
            candidate = " ".join([*current, word]) if current else word
            if estimate_tokens(candidate) <= bounded_max_tokens:
                current.append(word)
                end += 1
            else:
                break

        if not current:
            current.append(words[start][:max_word_chars])
            end = start + 1

        segment = " ".join(current)
        _, has_injection = sanitize_untrusted_text(segment)
        chunks.append(
            TextChunk(
                chunk_index=idx,
                chunk_text=segment,
                token_count=estimate_tokens(segment),
                contains_untrusted_directive=has_injection,
            )
        )
        idx += 1
        if end >= len(words):
            break

        if bounded_overlap_tokens == 0:
            start = end
            continue

        # Step backward to build an overlapping prefix within bounded_overlap_tokens.
        overlap_words: list[str] = []
        back = end - 1
        while back > start:
            candidate_overlap = " ".join([words[back], *overlap_words]) if overlap_words else words[back]
            if estimate_tokens(candidate_overlap) <= bounded_overlap_tokens:
                overlap_words.insert(0, words[back])
                back -= 1
            else:
                break

        next_start = end - len(overlap_words)
        start = next_start if next_start > start else start + 1

    return chunks
