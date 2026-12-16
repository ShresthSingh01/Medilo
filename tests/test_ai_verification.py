from utils.ai_helper import normalize_summary_payload, verify_metrics_against_source


def test_verify_metrics_against_source_matches_exact_page_and_snippet():
    raw_text = (
        "[Page 1]\n"
        "Patient Name: Ramesh Kumar\n"
        "Hemoglobin | 13.8 g/dL | 13.0 - 17.0\n\n"
        "[Page 2]\n"
        "LDL Cholesterol | 148 mg/dL | < 100\n"
    )
    metrics = [
        {"label": "Hemoglobin", "status": "green", "value_badge": "13.8 g/dL", "description": "Normal"},
        {"label": "LDL Cholesterol", "status": "red", "value_badge": "148 mg/dL", "description": "Elevated"},
        {"label": "Vitamin D", "status": "yellow", "value_badge": "999 ng/mL", "description": "Hallucinated"},
    ]

    verified = verify_metrics_against_source(metrics, raw_text)

    assert verified[0]["verified"] is True
    assert verified[0]["source_page"] == 1
    assert "13.8" in verified[0]["source_snippet"]

    assert verified[1]["verified"] is True
    assert verified[1]["source_page"] == 2
    assert "148" in verified[1]["source_snippet"]

    assert verified[2]["verified"] is False
    assert verified[2]["source_page"] is None
    assert verified[2]["source_snippet"] is None


def test_normalize_summary_payload_handles_hindi_statuses_and_verification():
    raw_text = "[Page 1]\nHbA1c | 7.2 %\n"
    payload = {
        "patient_info": {"name": "Sita Devi"},
        "narrative_summary": "रिपोर्ट तैयार है।",
        "clinical_metrics": [
            {"label": "HbA1c", "status": "लाल", "value_badge": "7.2%", "description": "ध्यान दें।"},
            {"label": "Glucose", "status": "पीला", "value_badge": "115 mg/dL", "description": "सीमा पर।"},
            {"label": "Calcium", "status": "हरा", "value_badge": "9.4 mg/dL", "description": "सामान्य।"},
        ],
    }

    normalized = normalize_summary_payload(payload, report_text=raw_text, language="hi")
    metrics = normalized["clinical_metrics"]

    assert metrics[0]["status"] == "red"
    assert metrics[0]["verified"] is True
    assert metrics[0]["source_page"] == 1
    assert metrics[1]["status"] == "yellow"
    assert metrics[1]["verified"] is False
    assert metrics[2]["status"] == "green"


def test_normalize_summary_payload_overrides_misclassified_signals_and_attaches_evidence():
    raw_text = (
        "[Page 1]\n"
        "HbA1c | 7.2 % | 4.0 - 5.6%\n"
        "Hb | 14.2 g/dL | 13.5 - 17.5\n"
    )
    payload = {
        "patient_info": {"name": "Kiran", "gender": "Male"},
        "narrative_summary": "Summary ready.",
        "clinical_metrics": [
            {"label": "HbA1c", "status": "green", "value_badge": "7.2% (4.0-5.6%)", "description": "Check sugar."},
            {"label": "Hb", "status": "low", "value_badge": "14.2 g/dL", "description": "Blood strength."},
            {"label": "Unknown Marker", "status": "abnormal", "value_badge": "99 U/L", "description": "Elevated."},
        ],
    }

    normalized = normalize_summary_payload(payload, report_text=raw_text, language="en")
    metrics = normalized["clinical_metrics"]

    # HbA1c 7.2% was mislabeled green by LLM -> deterministically corrected to red
    assert metrics[0]["status"] == "red"
    assert metrics[0]["reference_range"] == "4.0-5.6%"
    assert "abnormal range" in (metrics[0]["signal_reason"] or "")

    # Short alias 'Hb' verified via biomarkers.json aliases and corrected to green (14.2 is normal for Male)
    assert metrics[1]["verified"] is True
    assert metrics[1]["status"] == "green"
    assert metrics[1]["senior_tip"]

    # Unknown status 'abnormal' maps cleanly to red instead of falling through to green
    assert metrics[2]["status"] == "red"


def test_hindi_signal_reason_senior_tip_and_proper_label_casing():
    from utils.murf_helper import _get_text_hash

    raw_text = "[Page 1]\nHbA1c | 7.2 % | 4.0 - 5.6%\nLDL | 146 mg/dL\n"
    payload = {
        "patient_info": {"name": "राम"},
        "narrative_summary": "रिपोर्ट तैयार है।",
        "clinical_metrics": [
            {"label": "hba1c", "status": "red", "value_badge": "7.2 %", "description": "शुगर अधिक है।"},
            {"label": "ldl", "status": "yellow", "value_badge": "146 mg/dL", "description": "कोलेस्ट्रॉल ध्यान दें।"},
        ],
    }

    normalized = normalize_summary_payload(payload, report_text=raw_text, language="hi")
    metrics = normalized["clinical_metrics"]

    assert metrics[0]["label"] == "HbA1c"
    assert metrics[1]["label"] == "LDL Cholesterol"
    assert "असामान्य सीमा" in (metrics[0]["signal_reason"] or "")
    assert "दोपहर" in (metrics[0]["senior_tip"] or "")

    # Language-scoped Murf cache hash must differ between English and Hindi
    assert _get_text_hash("7.2 %", "en", "en-IN-rohan") != _get_text_hash("7.2 %", "hi", "hi-IN-rahul")


def test_ldl_and_hdl_do_not_misclassify_as_total_cholesterol():
    raw_text = "[Page 2]\nLDL Cholesterol | 168 mg/dL | < 100\nHDL Cholesterol | 36 mg/dL | > 40\n"
    payload = {
        "patient_info": {"name": "Savitri Devi", "gender": "Female"},
        "narrative_summary": "Summary.",
        "clinical_metrics": [
            {"label": "LDL Cholesterol", "status": "green", "value_badge": "168 mg/dL", "description": "High LDL"},
            {"label": "HDL Cholesterol", "status": "green", "value_badge": "36 mg/dL", "description": "Low HDL"},
        ],
    }

    normalized = normalize_summary_payload(payload, report_text=raw_text, language="en")
    metrics = normalized["clinical_metrics"]

    assert metrics[0]["label"] == "LDL Cholesterol"
    assert metrics[0]["status"] == "red"
    assert metrics[1]["label"] == "HDL Cholesterol"
    assert metrics[1]["status"] == "red"


def test_murf_tts_uses_gen3_and_indian_locales(monkeypatch):
    from types import SimpleNamespace
    from unittest.mock import MagicMock, patch
    import utils.murf_helper as murf_helper

    mock_client = MagicMock()
    mock_client.text_to_speech.generate.return_value = SimpleNamespace(audio_file="https://cdn.murf.ai/test.mp3")

    monkeypatch.setattr(murf_helper.Config, "MURF_API_KEY", "test-key")
    with (
        patch("utils.session_store.get_cached_audio", return_value=None),
        patch("utils.session_store.cache_audio"),
        patch("utils.murf_helper.acquire_api_slot", return_value=(True, 0)),
        patch("utils.murf_helper.Murf", return_value=mock_client),
    ):
        res_en = murf_helper.generate_voice_audio("Your hemoglobin is normal and healthy.", language="en")
        res_hi = murf_helper.generate_voice_audio("आपका हीमोग्लोबिन सामान्य और स्वस्थ है।", language="hi")

    assert res_en["audioUrl"] == "https://cdn.murf.ai/test.mp3"
    assert res_hi["audioUrl"] == "https://cdn.murf.ai/test.mp3"
    calls = mock_client.text_to_speech.generate.call_args_list
    assert calls[0].kwargs["model_version"] == "GEN3"
    assert calls[0].kwargs["voice_id"] == "en-IN-rohan"
    assert calls[0].kwargs["locale"] == "en-IN"
    assert calls[1].kwargs["model_version"] == "GEN3"
    assert calls[1].kwargs["voice_id"] == "hi-IN-rahul"
    assert calls[1].kwargs["locale"] == "hi-IN"


def test_platelets_normal_and_translate_summary_payload_handles_prose_wrapped_json():
    from unittest.mock import patch
    import utils.ai_helper as ai_helper

    raw_text = "[Page 1]\nPlatelet Count | 2.35 lakhs/cumm | 1.5 - 4.5\n"
    payload = {
        "patient_info": {"name": "Arvind Verma", "gender": "Male"},
        "narrative_summary": "Platelet count is normal.",
        "clinical_metrics": [
            {"label": "Platelets", "status": "red", "value_badge": "2.35 lakhs/cumm", "description": "Within normal range."},
        ],
        "urgent_action": {"title": "Follow up", "description": "Review with doctor."},
        "aiInsight": "Report analysis complete.",
        "keyFocus": "Review flagged metrics below.",
    }
    normalized = normalize_summary_payload(payload, report_text=raw_text, language="en")
    assert normalized["clinical_metrics"][0]["status"] == "green"

    wrapped_hi_json = (
        'Here is the Hindi translation:\n```json\n'
        '{"narrative_summary": "प्लेटलेट काउंट सामान्य है।", '
        '"clinical_metrics": [{"label": "Platelets", "description": "सामान्य सीमा के भीतर।"}], '
        '"urgent_action": {"title": "डॉक्टर से मिलें", "description": "रिपोर्ट दिखाएं।"}, '
        '"aiInsight": "रिपोर्ट सामान्य है।", "keyFocus": "नियमित जांच जारी रखें।"}\n```'
    )
    with patch.object(ai_helper, "_generate_with_gemini", return_value=(wrapped_hi_json, None)):
        translated = ai_helper.translate_summary_payload(normalized, "hi")

    assert translated["narrative_summary"] == "प्लेटलेट काउंट सामान्य है।"
    assert translated["urgent_action"]["title"] == "डॉक्टर से मिलें"
    assert translated["aiInsight"] == "रिपोर्ट सामान्य है।"
    assert "सामान्य सीमा" in (translated["clinical_metrics"][0]["signal_reason"] or "")


def test_reconcile_llm_hallucinated_value_and_omitted_markers():
    raw_text = (
        "[Page 1]\n"
        "Patient: Mr. Arvind Verma | Age/Sex: 64 Yrs / Male | Date: 15 Dec 2026 | ID: MCL-8821\n"
        "Vitamin D (25-OH) | 18 ng/mL | 30 - 100 ng/mL\n"
        "HbA1c (Glycated Hemoglobin) | 7.4 % | 4.0 - 5.6 %\n"
        "Ferritin | 22 ng/mL | 30 - 300 ng/mL\n"
    )
    # LLM misread "25" from "25-OH", missed HbA1c & Ferritin, and omitted patient age/gender
    bad_llm = {
        "patient_info": {"name": "Valued Patient", "age": "N/A", "gender": "N/A"},
        "narrative_summary": "Summary.",
        "clinical_metrics": [
            {"label": "Vitamin D", "status": "green", "value_badge": "25 ng/mL", "description": "Your reading is 25 ng/mL."},
        ],
    }

    norm = normalize_summary_payload(bad_llm, report_text=raw_text, language="en")
    assert norm["patient_info"]["name"] == "Mr. Arvind Verma"
    assert norm["patient_info"]["age"] == "64 Yrs"
    assert norm["patient_info"]["gender"] == "Male"
    assert norm["patient_info"]["report_no"] == "MCL-8821"

    by_label = {m["label"]: m for m in norm["clinical_metrics"]}
    assert by_label["Vitamin D"]["value_badge"] == "18 ng/mL"
    assert by_label["Vitamin D"]["status"] == "red"
    assert "18" in by_label["Vitamin D"]["description"]
    assert by_label["HbA1c"]["value_badge"] == "7.4 %"
    assert by_label["HbA1c"]["status"] == "red"
    assert by_label["Ferritin"]["value_badge"] == "22 ng/mL"
    assert by_label["Ferritin"]["status"] == "red"


def test_alias_collision_and_clinical_range_edge_cases():
    raw_text = (
        "[Page 1]\n"
        "VLDL Cholesterol | 24 mg/dL | 5 - 30 mg/dL\n"
        "Blood Urea | 28 mg/dL | 15 - 40 mg/dL\n"
        "Sodium | 132 mEq/L | 135 - 145 mEq/L\n"
        "TSH | 0.1 mIU/L | 0.4 - 4.0 mIU/L\n"
        "HbA1c | 6.5 % | 4.0 - 5.6 %\n"
        "Fasting Blood Sugar | 60 mg/dL | 70 - 99 mg/dL\n"
        "Potassium | 3.2 mEq/L | 3.5 - 5.2 mEq/L\n"
    )
    norm = normalize_summary_payload({"clinical_metrics": []}, report_text=raw_text, language="en")
    by_label = {m["label"]: m for m in norm["clinical_metrics"]}

    assert "VLDL Cholesterol" in by_label
    assert by_label["VLDL Cholesterol"]["status"] == "green"
    assert "Blood Urea" in by_label
    assert by_label["Blood Urea"]["status"] == "green"
    assert by_label["Sodium"]["status"] == "yellow"
    assert by_label["TSH"]["status"] == "red"
    assert by_label["HbA1c"]["status"] == "red"
    assert by_label["Fasting Blood Sugar"]["status"] == "red"
    assert by_label["Potassium"]["status"] == "yellow"


def test_verify_metrics_rejects_reference_range_and_unrelated_line_numbers():
    raw_text = (
        "[Page 1]\n"
        "HbA1c | 7.4 % | 4.0 - 5.6 %\n"
        "Fasting Blood Sugar | 94 mg/dL | Normal: 70 - 99 mg/dL\n"
    )
    metrics = [
        # Number 7.4 exists on HbA1c line, NOT Hemoglobin
        {"label": "Hemoglobin", "status": "red", "value_badge": "7.4 g/dL", "description": "Wrong marker"},
        # Number 99 is in the reference range of Fasting Blood Sugar, NOT the measured value
        {"label": "Fasting Blood Sugar", "status": "green", "value_badge": "99 mg/dL", "description": "Picked ref bound"},
    ]
    verified = verify_metrics_against_source(metrics, raw_text)
    assert verified[0]["verified"] is False
    assert verified[1]["verified"] is False
