"""Bridge to the upstream Codex app-server JSON-RPC protocol (0.153.4).

Uses an isolated Codex home and dynamic AMP tools, with shell, browser, apps,
plugins and MCP discovery disabled. Credentials stay in the child environment.
No desktop source or proprietary Claude Code source is vendored.
"""
from __future__ import annotations

import json
import os
import queue
import shutil
import subprocess
import tempfile
import threading
import time
from pathlib import Path

from runtime.project_paths import runtime_root
from studio.agent import Cancelled


def codex_binary():
    configured=os.getenv("AMPILOT_CODEX_BIN","")
    candidates=[configured,shutil.which("codex"),"/Applications/ChatGPT.app/Contents/Resources/codex"]
    return next((str(p) for p in candidates if p and Path(p).is_file()),"")


class CodexEngine:
    def __init__(self):
        self.process=None; self.thread_id=None; self.turn_id=None
        self._write_lock=threading.Lock(); self._cancelled=False

    def send(self,data):
        with self._write_lock:
            if self.process and self.process.poll() is None:
                self.process.stdin.write(json.dumps(data,ensure_ascii=False)+"\n")
                self.process.stdin.flush()

    def cancel(self):
        self._cancelled=True
        if self.thread_id and self.turn_id:
            self.send({"id":99999,"method":"turn/interrupt","params":{"threadId":self.thread_id,"turnId":self.turn_id}})

    def run(self,messages,specs,invoke,answer,progress,active,config):
        binary=codex_binary()
        if not binary:
            raise RuntimeError("The Codex execution runtime is unavailable. Install the open-source CLI or select the compatible model connection in Settings.")
        root=runtime_root()/"codex-bridge"; root.mkdir(parents=True,exist_ok=True)
        # Each process has no access to desktop login, configured apps or user skills.
        with tempfile.TemporaryDirectory(prefix="turn-",dir=root) as work:
            home=Path(work)/"config"; home.mkdir()
            cwd=Path(work)/"workspace"; cwd.mkdir()
            env={k:v for k,v in os.environ.items() if k in {"PATH","HOME","TMPDIR","LANG","SYSTEMROOT","SSL_CERT_FILE","SSL_CERT_DIR"}}
            env.update({"CODEX_HOME":str(home),"AMPILOT_MODEL_KEY":config["api_key"]})
            commands=[binary,"app-server","--listen","stdio://"]
            self.process=subprocess.Popen(commands,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True,bufsize=1,env=env,cwd=cwd)
            inbox=queue.Queue()
            def read():
                for line in self.process.stdout:
                    try:
                        inbox.put(json.loads(line))
                    except ValueError:
                        continue
                inbox.put({"_closed":True})
            threading.Thread(target=read,daemon=True).start()
            disabled=["shell_tool","unified_exec","shell_snapshot","apps","plugins","browser_use","browser_use_external","computer_use","in_app_browser","multi_agent","multi_agent_v2","memories","skill_search","skill_mcp_dependency_install","code_mode","code_mode_host","image_generation","workspace_dependencies","sleep_tool","goals"]
            settings={"model_provider":"ampilot","model_providers.ampilot":{"name":"AMPilot model connection","base_url":config["base_url"],"env_key":"AMPILOT_MODEL_KEY","wire_api":"responses","requires_openai_auth":False},
                "web_search":"disabled","features.skip_host_skill_discovery":True,
                **{"features."+name:False for name in disabled}}
            self.send({"id":1,"method":"initialize","params":{"clientInfo":{"name":"ampilot","version":"0.2.0"},"capabilities":{"experimentalApi":True}}})
            output={}; order=[]; phases={}; last_update=0; deadline=time.monotonic()+240
            def response_text():
                final=[i for i in order if phases.get(i)=="final_answer"]
                return "\n\n".join(output[i] for i in (final or [i for i in order if phases.get(i)!="commentary"]))
            try:
                while time.monotonic()<deadline:
                    if not active() or self._cancelled:
                        self.cancel(); raise Cancelled()
                    try:
                        msg=inbox.get(timeout=.2)
                    except queue.Empty:
                        continue
                    if msg.get("_closed"):
                        raise RuntimeError("The execution connection closed. Check Responses API support for the configured model.")
                    method=msg.get("method",""); params=msg.get("params") or {}
                    if "error" in msg and not method:
                        raise RuntimeError("The execution runtime could not start. Check the model connection and runtime version.")
                    if msg.get("id")==1 and "result" in msg:
                        self.send({"method":"initialized","params":{}})
                        self.send({"id":2,"method":"thread/start","params":{"model":config["model"],"modelProvider":"ampilot","config":settings,"cwd":str(cwd),"sandbox":"read-only","approvalPolicy":"never","ephemeral":True,"baseInstructions":messages[0]["content"],"dynamicTools":[{"type":"function","name":s["name"],"description":s["description"],"inputSchema":s["parameters"]} for s in specs]}})
                    elif msg.get("id")==2 and "result" in msg:
                        self.thread_id=msg["result"]["thread"]["id"]
                        history="\n\n".join(m["role"].upper()+":\n"+m["content"] for m in messages[1:])
                        self.send({"id":3,"method":"turn/start","params":{"threadId":self.thread_id,"input":[{"type":"text","text":history}],"model":config["model"]}})
                    elif msg.get("id")==3 and "result" in msg:
                        self.turn_id=msg["result"]["turn"]["id"]
                    elif method=="item/tool/call" and "id" in msg:
                        result=invoke(params["tool"],params.get("arguments") or {})
                        deadline=time.monotonic()+240
                        self.send({"id":msg["id"],"result":{"contentItems":[{"type":"inputText","text":json.dumps(result,ensure_ascii=False,default=str)}],"success":"error" not in result}})
                    elif "id" in msg and method:
                        # Do not let an unexpected approval request execute a general tool.
                        self.send({"id":msg["id"],"error":{"code":-32601,"message":"AMPilot supports only the supplied research tools."}})
                    elif method in {"item/started","item/completed"}:
                        item=params.get("item",{})
                        if item.get("type")=="agentMessage":
                            ident=item["id"]; phases[ident]=item.get("phase")
                            if method=="item/completed":
                                if ident not in output:
                                    order.append(ident)
                                output[ident]=item.get("text") or output.get(ident,"")
                                if phases[ident]=="commentary":
                                    progress("agent.commentary",{"text":output[ident]})
                    elif method=="item/agentMessage/delta":
                        ident=params["itemId"]
                        if ident not in output:
                            output[ident]=""; order.append(ident)
                        output[ident]+=params.get("delta","")
                        if phases.get(ident)!="commentary" and time.monotonic()-last_update>.15:
                            answer(response_text());last_update=time.monotonic()
                    elif method=="turn/completed":
                        turn=params.get("turn",{})
                        if turn.get("status") in {"failed","interrupted"}:
                            raise RuntimeError("The execution runtime did not finish. Check Responses API support or retry using the compatible connection.")
                        text=response_text()
                        if not text.strip():
                            raise RuntimeError("The execution runtime returned an empty response. Please retry.")
                        answer(text,True); return
                raise RuntimeError("The execution connection timed out. Your materials are saved; you can retry.")
            finally:
                if self.process.poll() is None:
                    self.process.terminate()
                    try:
                        self.process.wait(timeout=3)
                    except subprocess.TimeoutExpired:
                        self.process.kill(); self.process.wait(timeout=3)
