"""Local setup for Windows. No network requests."""
import getpass
import json
from pathlib import Path
import re
import tomllib

def main():
    path = Path(__file__).resolve().parent / ".streamlit" / "secrets.toml"
    text = path.read_text(encoding="utf-8-sig") if path.exists() else ""
    settings = tomllib.loads(text)
    entries = [("GROQ_API_KEY","Groq API key"),("CLOUDFLARE_ACCOUNT_ID","Cloudflare Account ID"),
               ("CLOUDFLARE_API_TOKEN","Cloudflare Workers AI token")]
    print("Paste each value when asked, then press Enter. Input is hidden. Enter alone keeps an existing value.")
    new = {}
    for name,label in entries:
        value = getpass.getpass(label + ": ").strip() or settings.get(name,"")
        if not isinstance(value,str) or not value or not value.isascii() or not value.isprintable() or " " in value:
            print("Missing or invalid "+label+". No changes saved.")
            return 1
        if name=="CLOUDFLARE_ACCOUNT_ID" and not re.fullmatch("[a-fA-F0-9]{32}",value):
            print("Account ID must be 32 hexadecimal characters. No changes saved.")
            return 1
        new[name]=value
        text = re.sub(r'(?m)^[ \t]*'+name+r'[ \t]*=.*$', '',text)
    updated = ''.join(k+' = '+json.dumps(v)+'\n' for k,v in new.items())+text
    if tomllib.loads(updated) != {**settings,**new}:
        print("Please edit .streamlit/secrets.toml manually. Nothing saved.")
        return 1
    tmp=path.with_suffix(".toml.tmp")
    tmp.write_text(updated,encoding="utf-8")
    tmp.replace(path)
    print("Settings saved locally. Credentials have not been tested online. Restart the app.")

if __name__=="__main__":
    try:
        raise SystemExit(main())
    except (Exception,KeyboardInterrupt):
        print("Setup did not finish. Check .streamlit/secrets.toml and folder permissions.")
        raise SystemExit(1)
