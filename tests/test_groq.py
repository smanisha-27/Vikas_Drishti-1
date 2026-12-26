"""Offline checks for Groq integration, run with python tests/test_gemini.py."""
import sys, json, base64
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import ai_development_recommendations as ai

def reply(text):
    return {"choices":[{"message":{"content":text}}]}

with patch("providers.requests.post") as post, patch.object(ai, "_api_key", return_value="dummy-token"), patch.object(ai, "_setting", side_effect=lambda name, default: default):
    res = post.return_value
    res.status_code = 200
    res.json.return_value = reply("Check the drain.")
    assert ai.generate_project_recommendation({"Area":"Ward 2"}) == "Check the drain."
    assert "Ward 2" in str(post.call_args.kwargs["json"])
    assert "dummy-token" not in post.call_args.args[0]
    assert post.call_args.kwargs["headers"]["Authorization"] == "Bearer dummy-token"
    _, raw = ai._image_bytes(open(Path(ai.__file__).parent/"assets/login_bg.jpeg","rb"))
    res.json.return_value = reply(json.dumps(dict(observations=["Drain"], improvements=["Cover it"],
        interventions=["Covered drainage","unknown"], design_prompt="Cover drain")))
    report = ai._analyze_site("dummy-token",raw,"Test area")
    assert report["interventions"] == ["Covered drainage"]
    payload = post.call_args.kwargs["json"]
    assert base64.b64decode(payload["messages"][0]["content"][1]["image_url"]["url"].split(",")[1]) == raw
    for status in (200,400,403,404,429,503):
        res.status_code = status
        res.json.return_value = {}
        try:
            ai.generate_project_recommendation({})
        except RuntimeError as exc:
            assert "dummy-token" not in str(exc)
        else:
            raise AssertionError("Expected error")
print("Groq offline checks passed")
