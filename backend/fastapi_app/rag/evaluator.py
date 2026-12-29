"""Offline synthetic retrieval evaluation metrics (Hit@K and MRR)."""

from dataclasses import dataclass
from typing import Any

from .embedder import cosine_similarity, local_hash_embedding


@dataclass(frozen=True)
class RetrievalEvalCase:
    case_id: str
    query: str
    relevant_doc_label: str


@dataclass(frozen=True)
class RetrievalCorpusItem:
    doc_label: str
    text: str


DEFAULT_SYNTHETIC_CORPUS: tuple[RetrievalCorpusItem, ...] = (
    RetrievalCorpusItem(
        doc_label="medical_estimate",
        text="Apollo City Hospital itemized estimate for pediatric cardiac surgery INR 2,40,000 dated 2026-11-12.",
    ),
    RetrievalCorpusItem(
        doc_label="solar_vendor_quote",
        text="SunGrid MicroPower invoice for 10kW rural solar microgrid panels, inverter installation INR 1,85,000.",
    ),
    RetrievalCorpusItem(
        doc_label="ngo_registration_cert",
        text="Society Registration Certificate #KA-2024-8891 valid through 2029 for Grama Shiksha Trust library.",
    ),
    RetrievalCorpusItem(
        doc_label="water_plant_bom",
        text="AquaPure RO filtration membrane and stainless storage tank quotation INR 60,000.",
    ),
)

DEFAULT_SYNTHETIC_EVAL_CASES: tuple[RetrievalEvalCase, ...] = (
    RetrievalEvalCase(
        case_id="eval_cardiac_cost",
        query="What is the hospital estimate for pediatric cardiac surgery?",
        relevant_doc_label="medical_estimate",
    ),
    RetrievalEvalCase(
        case_id="eval_solar_inverter",
        query="How much does the solar microgrid panel and inverter quote cost?",
        relevant_doc_label="solar_vendor_quote",
    ),
    RetrievalEvalCase(
        case_id="eval_trust_cert",
        query="What is the registration number of the trust library certificate?",
        relevant_doc_label="ngo_registration_cert",
    ),
    RetrievalEvalCase(
        case_id="eval_water_tank",
        query="Which document mentions RO filtration membrane and storage tank?",
        relevant_doc_label="water_plant_bom",
    ),
)


def evaluate_retrieval_cases(
    *,
    corpus: tuple[RetrievalCorpusItem, ...] = DEFAULT_SYNTHETIC_CORPUS,
    cases: tuple[RetrievalEvalCase, ...] = DEFAULT_SYNTHETIC_EVAL_CASES,
    top_k: int = 2,
) -> dict[str, Any]:
    """Compute Hit@K (Recall@K) and Mean Reciprocal Rank (MRR) over synthetic corpus."""
    k = max(1, int(top_k))
    indexed = [
        (item.doc_label, local_hash_embedding(item.text))
        for item in corpus
    ]

    hits = 0
    rr_sum = 0.0
    case_details: list[dict[str, Any]] = []

    for case in cases:
        q_vec = local_hash_embedding(case.query)
        ranked = sorted(
            (
                (label, cosine_similarity(q_vec, vec))
                for label, vec in indexed
            ),
            key=lambda x: x[1],
            reverse=True,
        )
        ranked_labels = [lbl for lbl, _ in ranked]
        rank_pos = ranked_labels.index(case.relevant_doc_label) + 1 if case.relevant_doc_label in ranked_labels else None
        hit = rank_pos is not None and rank_pos <= k
        if hit:
            hits += 1
        if rank_pos is not None:
            rr_sum += 1.0 / float(rank_pos)
        case_details.append(
            {
                "case_id": case.case_id,
                "expected_doc": case.relevant_doc_label,
                "top_predicted_doc": ranked_labels[0] if ranked_labels else None,
                "top_similarity": round(ranked[0][1], 4) if ranked else 0.0,
                "rank": rank_pos,
                "hit": hit,
            }
        )

    total = len(cases) or 1
    return {
        "total_cases": len(cases),
        "top_k": k,
        "hit_at_k": round(hits / float(total), 4),
        "mrr": round(rr_sum / float(total), 4),
        "embedding_backend": "local-hash-384",
        "cases": case_details,
    }
