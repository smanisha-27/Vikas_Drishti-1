"""Server-side Groq and Cloudflare Workers AI."""
import io, base64, re
import requests
from PIL import Image

def post(name, url, key, **params):
    if not key:
        raise RuntimeError(f"Configure {name} using setup_keys.bat and restart.")
    try:
        r = requests.post(url,headers={"Authorization":"Bearer "+key},timeout=(10,180),
                          allow_redirects=False,**params)
    except (requests.RequestException,UnicodeError):
        raise RuntimeError(f"Cannot reach {name}. Check your connection and credentials.") from None
    if r.status_code != 200:
        hints = {400:"Check model access and input size.",401:"Check credentials.",
                 403:"Check account permissions.",404:"Check account ID and model.",
                 429:"Quota or rate limit reached. Check usage and retry later."}
        raise RuntimeError(f"{name} ({r.status_code}). "+hints.get(r.status_code,"Please retry later."))
    return r

def generate(key,model,prompt,*,photo=None,instruction=None):
    messages = []
    body = dict(model=model,messages=messages,max_completion_tokens=2400)
    if instruction:
        messages.append(dict(role="system",content=instruction))
    if photo:
        prompt = [{"type":"text","text":prompt},{"type":"image_url","image_url":{"url":"data:image/jpeg;base64,"+photo}}]
        body["response_format"] = {"type":"json_object"}
    messages.append(dict(role="user",content=prompt))
    resp = post("Groq","https://api.groq.com/openai/v1/chat/completions",key,json=body)
    try:
        text = resp.json()["choices"][0]["message"]["content"].strip()
        if text:
            return text
    except (ValueError,KeyError,IndexError,TypeError,AttributeError):
        pass
    raise RuntimeError("Groq returned no usable recommendation. Please retry.")

def edit_photo(token,account,raw,directions):
    if not re.fullmatch("[a-fA-F0-9]{32}",account):
        raise RuntimeError("Check the Cloudflare Account ID using setup_keys.bat.")
    with Image.open(io.BytesIO(raw)) as im:
        w,h = [str(max(256,round(n*64/max(im.size))*16)) for n in im.size]
        im.thumbnail((510,510), Image.Resampling.LANCZOS)
        buf = io.BytesIO()
        im.convert("RGB").save(buf,"JPEG",quality=95)
    ref = buf.getvalue()
    url = f"https://api.cloudflare.com/client/v4/accounts/{account}/ai/run/@cf/black-forest-labs/flux-2-klein-4b"
    resp = post("Cloudflare Workers AI",url,token,data={"prompt":directions,"width":w,"height":h},
                files={"input_image_0":("reference.jpg",ref,"image/jpeg")})
    try:
        if resp.headers.get("Content-Type","").startswith("image/"):
            data = resp.content
        else:
            body = resp.json()
            data = base64.b64decode(body.get("result",body)["image"].split(",")[-1],validate=True)
        if data in (raw,ref):
            raise ValueError()
        with Image.open(io.BytesIO(data)) as output:
            if max(output.size)>4096:
                raise ValueError()
            png = io.BytesIO()
            output.convert("RGB").save(png,"PNG")
            return png.getvalue()
    except (ValueError,AttributeError,KeyError,TypeError,OSError,Image.DecompressionBombError):
        raise RuntimeError("Cloudflare returned no usable edited image. Check Workers AI access and retry.") from None
