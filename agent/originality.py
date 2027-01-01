"""Originality checks: exact hashes, lexical overlap, concept TF-IDF cosine and optional embeddings."""
from __future__ import annotations

import hashlib
import math
import re
from collections import Counter
from dataclasses import dataclass, field
from typing import Any, Callable

from .story_schema import script_text, word_tokens

STOPWORDS = {
    "a", "an", "the", "and", "or", "but", "if", "then", "so", "of", "to", "in", "on", "at", "by", "for", "with", "from",
    "as", "is", "are", "was", "were", "be", "been", "being", "it", "its", "this", "that", "these", "those", "you", "your",
    "yours", "they", "them", "their", "he", "him", "his", "she", "her", "hers", "we", "us", "our", "i", "me", "my", "mine",
    "not", "no", "yes", "do", "does", "did", "have", "has", "had", "will", "would", "can", "could", "should", "just", "very",
    "about", "into", "over", "under", "again", "there", "here", "who", "what", "when", "where", "why", "how", "all", "any",
    "one", "two", "three", "more", "most", "some", "such", "than", "too", "also", "own", "same", "only", "ever", "never",
}
GENERIC_STYLE_WORDS = {"scene", "shot", "camera", "close", "closeup", "wide", "medium", "character", "characters", "story", "video", "animated", "animation", "chibi", "absurd", "pov"}


def _norm(text: str) -> str:
    return " ".join((text or "").lower().split())


def script_fingerprint(story: dict[str, Any]) -> str:
    return hashlib.sha256(_norm(script_text(story)).encode("utf-8")).hexdigest()


def _content_tokens(text: str) -> list[str]:
    return [w.lower() for w in word_tokens(text) if w.lower() not in STOPWORDS and len(w) > 1 and w.lower() not in GENERIC_STYLE_WORDS]


def concept_text(story: dict[str, Any]) -> str:
    """Premise-level text: title, logline, setting, summary, world and cast, not the full script."""
    parts = [
        story.get("title", ""),
        story.get("title", ""),  # titles carry extra weight
        story.get("logline", ""),
        story.get("setting", ""),
        story.get("summary", ""),
        story.get("visual_concept", ""),
    ]
    for s in story.get("scenes", []):
        parts.append(str(s.get("title", "")))
        parts.append(str(s.get("environment", "")))
    parts.extend(sorted({str(s.get("environment", "")) for s in story.get("scenes", [])}))
    for c in story.get("characters", []):
        parts.append(str(c.get("role", "")))
        parts.append(str(c.get("personality", "")))
        parts.append(str(c.get("description", ""))[:120])
    return " ".join(parts)


def concept_terms(story: dict[str, Any], top_n: int = 14) -> list[str]:
    """Salient, sorted premise terms used for the semantic fingerprint."""
    counts = Counter(_content_tokens(concept_text(story)))
    envs = [str(s.get("environment", "")) for s in story.get("scenes", [])]
    env_runs: list[str] = []
    for e in envs:
        if not env_runs or env_runs[-1] != e:
            env_runs.append(e)
    weighted = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))
    terms = [w for w, _ in weighted[:top_n]]
    seq_tag = "envseq:" + ">".join(env_runs)
    return sorted(set(terms + [seq_tag]))


def semantic_fingerprint(story: dict[str, Any]) -> str:
    return hashlib.sha256("|".join(concept_terms(story)).encode("utf-8")).hexdigest()


def _ngrams(tokens: list[str], n: int) -> set[tuple[str, ...]]:
    if len(tokens) < n:
        return {tuple(tokens)} if tokens else set()
    return {tuple(tokens[i : i + n]) for i in range(len(tokens) - n + 1)}


def _char_ngram_counter(text: str, n: int = 4) -> Counter[str]:
    clean = re.sub(r"[^a-z0-9 ]+", "", _norm(text))
    if len(clean) < n:
        return Counter([clean]) if clean else Counter()
    return Counter(clean[i : i + n] for i in range(len(clean) - n + 1))


def _cosine_counters(a: Counter[str], b: Counter[str]) -> float:
    if not a or not b:
        return 0.0
    common = set(a) & set(b)
    dot = sum(a[k] * b[k] for k in common)
    na = math.sqrt(sum(v * v for v in a.values()))
    nb = math.sqrt(sum(v * v for v in b.values()))
    return dot / (na * nb) if na and nb else 0.0


def lexical_similarity(script_a: str, script_b: str) -> float:
    """0..1 overlap of two scripts (word trigram Jaccard + character 4-gram cosine)."""
    a_tokens, b_tokens = _content_tokens(script_a), _content_tokens(script_b)
    ga, gb = _ngrams(a_tokens, 3), _ngrams(b_tokens, 3)
    jaccard = (len(ga & gb) / len(ga | gb)) if (ga | gb) else 0.0
    # also include function words in the char-gram view so phrasing/structure counts
    char_cos = _cosine_counters(_char_ngram_counter(script_a), _char_ngram_counter(script_b))
    word_all = _ngrams([w.lower() for w in word_tokens(script_a)], 2)
    word_all_b = _ngrams([w.lower() for w in word_tokens(script_b)], 2)
    bigram_j = (len(word_all & word_all_b) / len(word_all | word_all_b)) if (word_all | word_all_b) else 0.0
    return round(max(0.0, min(1.0, 0.4 * jaccard + 0.3 * char_cos + 0.3 * bigram_j)), 4)


def _tfidf_vectors(texts_a: list[str], texts_b: list[str]) -> tuple[Counter[str], Counter[str]]:
    docs = [" ".join(texts_a), " ".join(texts_b)]
    df = Counter()
    for d in docs:
        df.update(set(_concept_features(d)))
    n = 2
    vecs = []
    for d in docs:
        tokens = _concept_features(d)
        tf = Counter(tokens)
        vec = Counter()
        for tok, count in tf.items():
            idf = math.log((1 + n) / (1 + df[tok])) + 1.0
            vec[tok] = (1 + math.log(count)) * idf
        vecs.append(vec)
    return vecs[0], vecs[1]


def _concept_features(text: str) -> list[str]:
    content = _content_tokens(text)
    feats = list(content)
    feats.extend(f"{content[i]}_{content[i + 1]}" for i in range(len(content) - 1))  # bigrams catch repeated premises
    return feats


def concept_similarity(concept_a: str, concept_b: str) -> float:
    a, b = _tfidf_vectors([concept_a], [concept_b])
    return round(_cosine_counters(a, b), 4)


def cosine(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    return dot / (na * nb) if na and nb else 0.0


@dataclass
class OriginalityResult:
    ok: bool
    reasons: list[str] = field(default_factory=list)
    script_similarity: float = 0.0
    concept_similarity: float = 0.0
    embedding_similarity: float = 0.0
    nearest_title: str | None = None
    nearest_video_id: str | None = None
    script_fingerprint: str = ""
    semantic_fingerprint: str = ""
    concept_terms: list[str] = field(default_factory=list)
    embedding: list[float] | None = None
    embedding_checked: bool = False


def embed_text_for(story: dict[str, Any]) -> str:
    return f"{story.get('title', '')}. {story.get('logline', '')}. {story.get('setting', '')}. {story.get('summary', '')}"


class OriginalityChecker:
    """Compares a candidate against the complete permanent history.

    Rejects exact repeats, close paraphrases, re-skinned premises and (when embeddings are
    available) semantically near-identical stories.
    """

    def __init__(self, thresholds: dict[str, Any], embed_fn: Callable[[str], list[float] | None] | None = None):
        self.script_threshold = float(thresholds.get("script_similarity_threshold", 0.62))
        self.concept_threshold = float(thresholds.get("concept_similarity_threshold", 0.55))
        self.embedding_threshold = float(thresholds.get("embedding_similarity_threshold", 0.86))
        self.compare_last_n = int(thresholds.get("compare_last_n", 0) or 0)
        self.embed_fn = embed_fn

    def check(self, story: dict[str, Any], videos: list[dict[str, Any]]) -> OriginalityResult:
        history = videos[-self.compare_last_n :] if self.compare_last_n > 0 else list(videos)
        sfp = script_fingerprint(story)
        semfp = semantic_fingerprint(story)
        candidate_script = script_text(story)
        candidate_concept = concept_text(story)

        result = OriginalityResult(
            ok=True,
            script_fingerprint=sfp,
            semantic_fingerprint=semfp,
            concept_terms=concept_terms(story),
        )

        embedding: list[float] | None = None
        if self.embed_fn:
            try:
                embedding = self.embed_fn(embed_text_for(story))
            except Exception:
                embedding = None
        result.embedding = embedding

        best_script = (0.0, None, None)
        best_concept = (0.0, None, None)
        best_embed = (0.0, None, None)

        for rec in history:
            prev = rec.get("script") if isinstance(rec.get("script"), dict) else {}
            prev_script_fp = rec.get("script_fingerprint") or (script_fingerprint(prev) if prev else "")
            prev_sem_fp = rec.get("semantic_fingerprint") or (semantic_fingerprint(prev) if prev else "")

            if prev_script_fp == sfp:
                result.reasons.append(f"exact script fingerprint matches {rec.get('video_id')} ({rec.get('title')})")
            if prev_sem_fp == semfp:
                result.reasons.append(f"semantic story fingerprint matches {rec.get('video_id')} ({rec.get('title')})")

            if prev:
                s_sim = lexical_similarity(candidate_script, script_text(prev))
                c_sim = concept_similarity(candidate_concept, concept_text(prev))
            else:
                s_sim = lexical_similarity(candidate_script, str(rec.get("script_text", "")))
                c_sim = concept_similarity(candidate_concept, f"{rec.get('title', '')} {rec.get('logline', '')} {rec.get('story_summary', '')}")

            if s_sim > best_script[0]:
                best_script = (s_sim, rec.get("title"), rec.get("video_id"))
            if c_sim > best_concept[0]:
                best_concept = (c_sim, rec.get("title"), rec.get("video_id"))

            prev_embed = rec.get("embedding")
            if embedding and isinstance(prev_embed, list) and prev_embed:
                e_sim = cosine(embedding, prev_embed)
                if e_sim > best_embed[0]:
                    best_embed = (e_sim, rec.get("title"), rec.get("video_id"))

        result.script_similarity = round(best_script[0], 4)
        result.concept_similarity = round(best_concept[0], 4)
        result.embedding_similarity = round(best_embed[0], 4)
        result.embedding_checked = bool(embedding) and any(isinstance(r.get("embedding"), list) and r.get("embedding") for r in history)

        nearest = best_concept if best_concept[0] >= best_script[0] else best_script
        result.nearest_title = nearest[1]
        result.nearest_video_id = nearest[2]

        if result.script_similarity >= self.script_threshold:
            result.reasons.append(
                f"script similarity {result.script_similarity:.2f} >= {self.script_threshold:.2f} with '{best_script[1]}'"
            )
        if result.concept_similarity >= self.concept_threshold:
            result.reasons.append(
                f"concept similarity {result.concept_similarity:.2f} >= {self.concept_threshold:.2f} with '{best_concept[1]}'"
            )
        if result.embedding_checked and result.embedding_similarity >= self.embedding_threshold:
            result.reasons.append(
                f"embedding similarity {result.embedding_similarity:.2f} >= {self.embedding_threshold:.2f} with '{best_embed[1]}'"
            )

        result.ok = not result.reasons
        return result
