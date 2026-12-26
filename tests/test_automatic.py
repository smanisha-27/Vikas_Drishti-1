"""Offline end-to-end Streamlit check with fake Groq and Cloudflare transport."""
import base64, json, sys
from pathlib import Path
from unittest.mock import patch, Mock
from streamlit.testing.v1 import AppTest
root = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
import ai_development_recommendations as ai

def page():
    import ai_development_recommendations as ai
    ai.render_ai_development_recommendations("Administrator")

def response(body,code=200):
    value = Mock(status_code=code)
    value.json.return_value=body
    return value

assessment = {"observations":["Open ditch"],"improvements":["Cover ditch"],
              "interventions":["Covered drainage"],"design_prompt":"Cover ditch"}
report = response({"choices":[{"message":{"content":json.dumps(assessment)}}]})
photo = (root/"assets/login_bg.jpeg").read_bytes()
result = response({"result":{"image":base64.b64encode((root/"assets/vikas_logo.png").read_bytes()).decode()}})
result.headers = {}
settings = {"GROQ_API_KEY":"dummy","CLOUDFLARE_ACCOUNT_ID":"a"*32,"CLOUDFLARE_API_TOKEN":"cf-test"}
with patch.object(ai,"_setting",side_effect=settings.get), patch("providers.requests.post",
        side_effect=[report,response({},429),result]) as send:
    at = AppTest.from_function(page,default_timeout=20).run()
    assert not at.exception and len(at.file_uploader)==1 and len(at.text_input)==1
    at.file_uploader[0].upload("test.jpg",photo,"image/jpeg").run()
    at.text_area[0].set_value("Heavy rain enters houses")
    at.multiselect[0].set_value(["Water shortage"])
    at.multiselect[1].set_value(["Covered drainage"]).run()
    at.number_input[0].set_value(10.0).run()
    at.button(key="ai_analyse_photo_button").click().run()
    assert not at.exception and at.warning and send.call_count==2
    assert at.session_state["vd_concept"]["report"]["observations"]==["Open ditch"]
    at.button(key="vd_retry").click().run()
    assert not at.exception and not at.warning and send.call_count==3
    assert at.session_state["vd_concept"]["image"].startswith(b"\x89PNG")
    for call in send.call_args_list:
        body = str(call.kwargs.get("json",call.kwargs.get("data")))
        if "files" in call.kwargs:
            assert call.kwargs["headers"]["Authorization"]=="Bearer cf-test"
            from PIL import Image
            import io
            assert max(Image.open(io.BytesIO(call.kwargs["files"]["input_image_0"][1])).size)<512
        else:
            assert call.kwargs["headers"]["Authorization"]=="Bearer dummy"
        assert all(term in body for term in ["Heavy rain enters houses","Water shortage","90100","Covered drainage"])
    at.text_area[0].set_value("New issue").run()
    assert "image" not in at.session_state["vd_concept"] and send.call_count==3
print("Automatic workflow passed")
