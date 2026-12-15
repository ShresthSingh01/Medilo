import json
from pathlib import Path
from unittest.mock import patch

import utils.ai_helper as ai_helper
from utils.pageindex_store import lookup_kb
from utils.rag_retriever import chunk_report_text, retrieve_relevant_chunks


def _load_kb() -> list:
    kb_path = Path(__file__).resolve().parent.parent / "knowledge_base" / "biomarkers.json"
    with kb_path.open("r", encoding="utf-8") as f:
        return json.load(f)


def test_retrieve_relevant_chunks_finds_late_page_metric_within_local_limit():
    filler = "\n".join(f"Routine Filler Line {i}: Normal observation within limits" for i in range(60))
    raw_text = (
        "[Page 1]\nPatient Name: Asha Verma\nAge: 68 | Gender: Female\n"
        f"{filler}\n\n"
        "[Page 2]\n"
        f"{filler}\n\n"
        "[Page 3]\n"
        "Thyroid Profile\n"
        "TSH | 7.8 mIU/L | 0.4 - 4.0 mIU/L\n"
    )
    kb = _load_kb()

    context = retrieve_relevant_chunks(
        raw_text,
        "What is my TSH thyroid level?",
        kb_data=kb,
        max_chars=2200,
    )

    assert len(context) <= 2200
    assert "Asha Verma" in context
    assert "7.8 mIU/L" in context


def test_chunk_report_text_preserves_page_markers():
    raw_text = "[Page 1]\nLine A\nLine B\n\n[Page 2]\nLine C\nLine D"
    chunks = chunk_report_text(raw_text, chunk_size=200)
    assert len(chunks) >= 2
    assert chunks[0]["page"] == 1
    assert chunks[1]["page"] == 2


def test_lookup_kb_matches_indirect_symptom_query_via_embedding_text():
    kb = _load_kb()
    result = lookup_kb("I have low energy and anemia symptoms", kb, n_results=2)
    assert "[BACKGROUND MEDICAL KNOWLEDGE]" in result
    assert "Hemoglobin" in result


def test_answer_followup_routes_error_raw_text_directly_to_pageindex():
    with (
        patch("utils.session_store.get_cached_response", return_value=None),
        patch("utils.session_store.cache_response") as mock_cache,
        patch.object(ai_helper, "_generate_with_gemini", return_value=("", "skipped")) as mock_gem,
        patch.object(ai_helper, "chat_with_report", return_value="Your HbA1c is 6.8%.") as mock_pi,
    ):
        ans = ai_helper.answer_followup_question(
            report_id="rep-err-1",
            question="What is my HbA1c?",
            language="en",
            pi_doc_id="pi-doc-123",
            kb_data=[],
            raw_text="Error: Scanned or image-only PDF detected, but no OCR provider is available.",
        )

    assert ans == "Your HbA1c is 6.8%."
    mock_pi.assert_called_once()
    mock_gem.assert_not_called()
    mock_cache.assert_called_once()


def test_answer_followup_injects_verified_metrics_and_chunked_context():
    captured_prompts = []

    def fake_gemini(prompt_text, model_name="gemini-2.0-flash", max_tokens=1000):
        captured_prompts.append(prompt_text)
        return "Your Hemoglobin is 13.8 g/dL, which is normal.", None

    summary_data = {
        "clinical_metrics": [
            {"label": "Hemoglobin", "status": "green", "value_badge": "13.8 g/dL", "verified": True, "source_page": 1},
            {"label": "Hallucinated", "status": "red", "value_badge": "999", "verified": False, "source_page": None},
        ]
    }
    raw_text = "[Page 1]\nPatient: Mohan\nHemoglobin | 13.8 g/dL | 13.0 - 17.0\n" + ("Filler line\n" * 20)

    with (
        patch("utils.session_store.get_cached_response", return_value=None),
        patch("utils.session_store.cache_response"),
        patch.object(ai_helper, "_generate_with_gemini", side_effect=fake_gemini),
        patch.object(ai_helper.Config, "RAG_PRIMARY_MODE", "hybrid"),
    ):
        ans = ai_helper.answer_followup_question(
            report_id="rep-ok-1",
            question="How is my hemoglobin?",
            language="en",
            pi_doc_id=None,
            kb_data=_load_kb(),
            raw_text=raw_text,
            summary_data=summary_data,
        )

    assert "13.8 g/dL" in ans
    assert "[VERIFIED REPORT METRICS]" in captured_prompts[0]
    assert "Hemoglobin: 13.8 g/dL [green] (Page 1)" in captured_prompts[0]
    assert "Hallucinated" not in captured_prompts[0]


def test_answer_followup_returns_structured_evidence_with_sources():
    def fake_gemini(prompt_text, model_name="gemini-2.0-flash", max_tokens=1000):
        return "Your TSH is 7.8 mIU/L.", None

    raw_text = (
        "[Page 1]\nPatient: Asha\n\n"
        "[Page 2]\nThyroid Stimulating Hormone (TSH) | 7.8 mIU/L | 0.4 - 4.0\n"
    )

    with (
        patch("utils.session_store.get_cached_response", return_value=None),
        patch("utils.session_store.cache_response"),
        patch.object(ai_helper, "_generate_with_gemini", side_effect=fake_gemini),
        patch.object(ai_helper.Config, "RAG_PRIMARY_MODE", "hybrid"),
    ):
        ans, evidence = ai_helper.answer_followup_question(
            report_id="rep-ev-1",
            question="What is my TSH?",
            language="en",
            pi_doc_id=None,
            kb_data=_load_kb(),
            raw_text=raw_text,
            return_evidence=True,
        )

    assert "7.8 mIU/L" in ans
    assert evidence["source_type"] == "chunked_rag"
    assert len(evidence["sources"]) >= 1
    assert any(src["page"] == 2 for src in evidence["sources"])
