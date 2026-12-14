import os

import pytest

from etl.generator import generate
from workflow.runner import run_workflow


@pytest.mark.skipif(os.getenv("AGENTIC_ETL_LIVE_TEST") != "1",
                    reason="Live OpenAI integration is explicitly opt-in")
def test_openai_workflow(tmp_path):
    assert os.getenv("OPENAI_API_KEY") and os.getenv("OPENAI_MODEL")
    generate(tmp_path / "data", 20, defect_rate=0)
    result = run_workflow(tmp_path, f"sqlite:///{tmp_path / 'live.db'}")
    assert result["status"] == "completed", result
    assert result["target_counts"]["dim_employee"] == 20

