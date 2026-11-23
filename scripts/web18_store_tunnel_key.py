"""Secure local input -> encrypted GitHub Actions secret for WEB-18 only.

No command-line secret, plaintext file, clipboard read, chat output or logging.
The user enters the transport key themselves. Requires optional PyNaCl.
"""
import argparse
import base64
import json
import subprocess
import urllib.request
import urllib.error

PUBLIC_KEY_URL="https://api.github.com/repos/vl-ktk/ai-agent-engine/actions/secrets/public-key"
SECRET_URL="https://api.github.com/repos/vl-ktk/ai-agent-engine/actions/secrets/AE_WEB18_TUNNEL_RUNTIME_KEY"


def github_auth():
    result=subprocess.run(["git","credential","fill"],
        input="protocol=https\nhost=github.com\n\n",text=True,capture_output=True,timeout=30)
    if result.returncode:
        raise RuntimeError("GitHub authentication unavailable")
    fields=dict(line.split("=",1) for line in result.stdout.splitlines() if "=" in line)
    token=fields.get("password")
    if not token:
        raise RuntimeError("GitHub authentication unavailable")
    return {"Authorization":"Bearer "+token,"Accept":"application/vnd.github+json",
            "User-Agent":"ai-agent-engine-web18"}


def public_key(headers):
    req=urllib.request.Request(PUBLIC_KEY_URL,headers=headers)
    with urllib.request.urlopen(req,timeout=20) as response:
        data=json.load(response)
    if type(data.get("key_id")) is not str or type(data.get("key")) is not str:
        raise RuntimeError("GitHub key unavailable")
    return data


def store_secret(secret):
    if (type(secret) is not str or not secret.startswith("sk-")
            or not 32<=len(secret)<=4096
            or any(ord(c)<33 or ord(c)>126 for c in secret)):
        raise ValueError("Invalid transport key format")
    from nacl.public import PublicKey, SealedBox
    headers=github_auth()
    key=public_key(headers)
    encrypted=SealedBox(PublicKey(base64.b64decode(key["key"],validate=True))).encrypt(secret.encode())
    body=json.dumps({"encrypted_value":base64.b64encode(encrypted).decode(),
                     "key_id":key["key_id"]}).encode()
    del secret
    headers["Content-Type"]="application/json"
    req=urllib.request.Request(SECRET_URL,data=body,headers=headers,method="PUT")
    with urllib.request.urlopen(req,timeout=30) as response:
        if response.status not in (201,204):
            raise RuntimeError("Secret storage unavailable")


def gui():
    import tkinter as tk
    from tkinter import messagebox
    app=tk.Tk()
    app.title("AI Agent Engine — WEB-18 transport")
    app.geometry("650x260")
    tk.Label(app,text="Ключ OpenAI только с Tunnels Read + Use",
             font=("Segoe UI",13)).pack(pady=(18,6))
    tk.Label(app,text="Вставьте созданный ключ. Он будет зашифрован для GitHub Actions\n"
             "vl-ktk/ai-agent-engine → AE_WEB18_TUNNEL_RUNTIME_KEY.\n"
             "Ключ не сохраняется в файл и не выводится в чат.",
             justify="left").pack(pady=6)
    value=tk.Entry(app,show="*",width=72)
    value.pack(pady=8)
    status=tk.Label(app,text="")
    status.pack()
    def submit():
        button.config(state="disabled")
        status.config(text="Шифрование и сохранение…")
        app.update_idletasks()
        secret=value.get().strip()
        try:
            store_secret(secret)
        except Exception:
            status.config(text="Не удалось сохранить. Ключ в чат не отправляйте.")
            button.config(state="normal")
        else:
            value.delete(0,"end")
            status.config(text="Сохранено в GitHub Actions. Можно закрыть окно.")
            (tk.Button(app,text="Закрыть",command=app.destroy)).pack(pady=6)
        finally:
            secret=None
    button=tk.Button(app,text="Зашифровать и сохранить в GitHub Actions",command=submit)
    button.pack(pady=8)
    value.focus_set()
    app.mainloop()


def web():
    # A one-use loopback form avoids native clipboard/focus failures. Never log POSTs.
    import html
    import secrets
    from http.server import BaseHTTPRequestHandler, HTTPServer
    route="/"+secrets.token_urlsafe(32)
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args):
            pass
        def reply(self,code,body):
            data=body.encode()
            self.send_response(code)
            self.send_header("Content-Type","text/html; charset=utf-8")
            self.send_header("Cache-Control","no-store")
            self.send_header("Content-Security-Policy","default-src 'none'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'")
            self.send_header("X-Content-Type-Options","nosniff")
            self.send_header("Content-Length",str(len(data)))
            self.end_headers()
            self.wfile.write(data)
        def do_GET(self):
            if self.path!=route or self.headers.get("Host")!=self.server.authority:
                return self.reply(404,"Not found")
            self.reply(200,'<meta charset="utf-8"><title>WEB-18 protected transport</title>'
                '<h1>WEB-18 protected transport</h1><p>Encrypt for GitHub Actions only. No model API calls.</p>'
                '<form method="post"><label>Transport key <input name="key" type="password" autocomplete="off" required></label>'
                '<button>Encrypt and save</button></form>')
        def do_POST(self):
            if (self.path!=route or self.headers.get("Host")!=self.server.authority
                    or self.headers.get("Origin")!="http://"+self.server.authority):
                return self.reply(403,"Origin rejected")
            try:
                size=int(self.headers.get("Content-Length","0"))
                if not 0<size<=16384:
                    return self.reply(413,"Input rejected")
                from urllib.parse import parse_qs
                form=parse_qs(self.rfile.read(size).decode(),strict_parsing=True)
                if set(form)!={"key"} or len(form["key"])!=1:
                    raise ValueError()
                store_secret(form["key"][0].strip())
            except urllib.error.HTTPError as exc:
                return self.reply(502,"GitHub rejected storage: HTTP "+str(exc.code))
            except Exception as exc:
                # Type only: exception text can contain credentials or proxy details.
                return self.reply(500,"Storage failed: "+html.escape(type(exc).__name__))
            self.reply(200,'<meta charset="utf-8"><title>WEB-18 key saved</title><h1>Encrypted key saved in GitHub Actions</h1><p>You may close this window.</p>')
            self.server.saved=True
    with HTTPServer(("127.0.0.1",0),Handler) as server:
        server.authority="127.0.0.1:"+str(server.server_port)
        server.saved=False
        server.timeout=300
        print("WEB18_PROTECTED_FORM http://"+server.authority+route,flush=True)
        while not server.saved:
            server.handle_request()
        print("WEB18_ENCRYPTED_KEY_SAVED",flush=True)


def main():
    parser=argparse.ArgumentParser(description="WEB-18 protected transport-key input")
    parser.add_argument("--check",action="store_true")
    parser.add_argument("--gui",action="store_true")
    parser.add_argument("--web",action="store_true")
    args=parser.parse_args()
    if args.check:
        public_key(github_auth())
        print("WEB18_GITHUB_SECRET_STORAGE_READY")
    elif args.gui:
        gui()
    elif args.web:
        web()
    else:
        parser.error("choose --check or --gui; never pass a secret in arguments")


if __name__=="__main__":
    main()
