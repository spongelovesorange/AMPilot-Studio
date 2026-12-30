#!/usr/bin/env python3
"""Local operator console, never mounted by the public AMPilot server."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import fcntl
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import secrets
import sys
import time
import webbrowser

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from dotenv import load_dotenv
from runtime.model_config import split_model_list
from runtime.project_paths import runtime_root
from runtime.provider_registry import SLOTS, read_registry, registered_sources_only, registry_path, valid_base, valid_model_id, write_registry
from runtime import provider_probe


class InputError(ValueError):
    pass


def initial_setup(root, urls):
    if registry_path(root).exists():
        raise InputError("配置已存在，未覆盖。")
    if len(urls) != len(SLOTS) or len(set(urls)) != len(SLOTS) or not all(map(valid_base, urls)):
        raise InputError("需要两个不同的 API 地址，路径以 /v1 结尾。")
    sources = {name: {"base_url": url, "slots": [], "enabled": []} for name, url in zip(SLOTS, urls)}
    write_registry(root, {"version": 1, "sources": sources})


class Manager:
    def __init__(self, root):
        self.root = root
        if registered_sources_only():
            self.primary_url = self.primary_key = ""
            self.fixed = []
            return
        self.primary_url = (os.getenv("AEGIS_LLM_BASE_URL") or os.getenv("OPENAI_BASE_URL")
                            or "https://api.openai.com/v1").rstrip("/")
        self.primary_key = os.getenv("AEGIS_LLM_API_KEY") or os.getenv("OPENAI_API_KEY") or ""
        self.fixed = split_model_list(os.getenv("AMPILOT_ALLOWED_MODELS"))

    def load(self):
        data = read_registry(self.root)
        sources = data["sources"]
        if not set(SLOTS).issubset(sources) or not all(valid_base(sources[n]["base_url"]) for n in SLOTS):
            raise InputError("本机配置中的来源地址无效。")
        # Never copy the original key into the new registry or follow a browser-supplied URL.
        if self.primary_key and valid_base(self.primary_url):
            if sources.get("original", {}).get("base_url") != self.primary_url:
                sources["original"] = {"base_url": self.primary_url, "enabled": [], "slots": [{}]}
        else:
            sources.pop("original", None)
        return data

    def public(self, data):
        view = {}
        for name, source in data["sources"].items():
            slots = source["slots"]
            models = sorted({m for s in slots for m in s.get("catalog", []) if valid_model_id(m)})
            view[name] = {
                "url": source["base_url"], "limit": SLOTS.get(name, 1),
                "fixed": self.fixed if name == "original" else [],
                "enabled": source["enabled"],
                "slots": [{"status": s.get("status", "待验证"), "count": len(s.get("catalog", []))}
                          for s in slots],
                "models": [{"id": m, "count": sum(m in s.get("catalog", []) for s in slots),
                            "passed": sum(m in s.get("verified", []) for s in slots)} for m in models],
            }
        return view

    def add(self, data, groups):
        if not isinstance(groups, dict) or not groups or not set(groups) <= SLOTS.keys():
            raise InputError("请选择要保存的来源。")
        seen = {self.primary_key}
        for name in SLOTS:
            seen.update(s["key"] for s in data["sources"][name]["slots"])
        count = 0
        for name, lines in groups.items():
            if not isinstance(lines, str):
                raise InputError("请每行粘贴一把密钥。")
            slots = data["sources"][name]["slots"]
            for line in lines.splitlines():
                key = line.strip()
                if not key:
                    continue
                if not re.fullmatch(r"[!-~]{8,512}", key) or "://" in key or key.startswith(("'", '"')):
                    raise InputError("请只粘贴密钥原文，每行一把，不要附带标签、引号、网址或空格。")
                if key in seen:
                    raise InputError("检测到重复或已保存的密钥。两组都未改动，请去掉重复项后再保存。")
                seen.add(key)
                slots.append({"key": key})
                count += 1
            if len(slots) > SLOTS[name]:
                raise InputError(f"来源 {name[-1].upper()} 最多可以保存 {SLOTS[name]} 把密钥。")
        if not count:
            raise InputError("请先粘贴密钥。")
        return f"已在本机新增 {count} 把密钥。尚未联网，请按来源读取模型。"

    def run(self, request):
        data = self.load()
        op = request.get("op")
        if op == "state":
            return {"sources": self.public(data), "revision": data.get("revision", 0)}
        if request.get("revision") != data.get("revision", 0):
            raise InputError("本机设置已在其他页面更新，请刷新后再操作。")
        if op == "save":
            message = self.add(data, request.get("groups"))
        else:
            name = request.get("name")
            if name not in (*SLOTS, "original") or name not in data["sources"]:
                raise InputError("来源不可用。")
            source = data["sources"][name]
            slots = source["slots"]
            model = request.get("model")
            if op == "remove" and name in SLOTS:
                i = request.get("slot")
                if type(i) is not int or not 0 <= i < len(slots):
                    raise InputError("编号无效，请刷新页面。")
                slots.pop(i)
                message = "已移除这把密钥。只靠它提供的模型已停用。"
            elif op == "disable" and model in source["enabled"]:
                source["enabled"].remove(model)
                message = "已从新请求的模型列表中移除。"
            elif op in ("catalog", "enable"):
                url = source["base_url"]
                if url.startswith("http:") and request.get("approve_http") is not True:
                    raise InputError("此地址使用明文 HTTP，请先阅读并勾选传输提示。")
                if not slots:
                    raise InputError("请先保存本组密钥。")
                if op == "enable" and (not valid_model_id(model) or
                                       (name == "original" and model in self.fixed)):
                    raise InputError("请从列表中选择额外的模型。")
                message = self.check(source, name, model if op == "enable" else None)
            else:
                raise InputError("操作无效。")
            source["enabled"] = [m for m in source["enabled"] if any(m in s.get("verified", []) for s in slots)]
        data["revision"] = data.get("revision", 0) + 1
        write_registry(self.root, data)
        return {"message": message, "sources": self.public(data), "revision": data["revision"]}

    def check(self, source, name, model):
        url = source["base_url"]
        eligible = [s for s in source["slots"] if not model or model in s.get("catalog", [])]
        if not eligible:
            raise InputError("没有可验证的密钥。请重新读取模型列表。")

        def probe(slot):
            key = self.primary_key if name == "original" else slot["key"]
            try:
                if model:
                    provider_probe.check_model(url, key, model)
                    slot["verified"] = sorted(set(slot.get("verified", [])) | {model})
                    slot["status"] = "工具调用通过"
                else:
                    slot["catalog"] = provider_probe.catalog(url, key)
                    slot["verified"] = sorted(set(slot.get("verified", [])) & set(slot["catalog"]))
                    slot["status"] = "已读取"
                return True
            except provider_probe.ProbeError as error:
                slot["status"] = str(error)
                if model:
                    slot["verified"] = [m for m in slot.get("verified", []) if m != model]
                else:
                    slot.update(catalog=[], verified=[])
                return False

        with ThreadPoolExecutor(max_workers=3) as pool:
            passed = sum(pool.map(probe, eligible))
        if not model:
            return f"{passed}/{len(eligible)} 把密钥已读取模型。未通过的密钥不参与分配。"
        if not passed:
            return "工具调用测试未通过，该模型未启用。请查看各密钥的状态。"
        if url.startswith("http:"):
            source["approved_url"] = url
        if model not in source["enabled"]:
            source["enabled"].append(model)
        return f"已启用 {model}，{passed}/{len(eligible)} 把密钥验证通过。刷新 AMPilot 后即可选择。"


class Console(ThreadingHTTPServer):
    def __init__(self, manager):
        super().__init__(("127.0.0.1", 0), Handler)
        self.manager = manager
        self.host = f"127.0.0.1:{self.server_port}"
        self.token = secrets.token_urlsafe(32)
        self.last_used = time.monotonic()
        self.timeout = 1

    def handle_error(self, request, client_address):
        # Never log request headers, payloads or upstream exceptions.
        pass


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def setup(self):
        super().setup()
        self.connection.settimeout(10)

    def reply(self, status, data, mime="application/json"):
        body = data if isinstance(data, bytes) else json.dumps(data).encode()
        self.send_response(status)
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'none'; connect-src 'self'; "
                         "script-src 'unsafe-inline'; style-src 'unsafe-inline'; base-uri 'none'; "
                         "form-action 'none'; frame-ancestors 'none'; img-src data:")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path != "/" or self.headers.get("Host") != self.server.host:
            return self.reply(404, {})
        self.reply(200, Path(__file__).with_suffix(".html").read_bytes(), "text/html")

    def do_POST(self):
        if (self.path != "/manage" or self.headers.get("Host") != self.server.host
                or self.headers.get("Origin") != "http://" + self.server.host
                or self.headers.get("Content-Type") != "application/json"
                or not secrets.compare_digest(self.headers.get("X-Console", "").encode(), self.server.token.encode())):
            return self.reply(403, {"error": "请用桌面上的 AMPilot 快捷方式重新打开。"})
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= 16384:
                raise InputError("请检查输入长度。")
            request = json.loads(self.rfile.read(size))
            if not isinstance(request, dict):
                raise InputError("无效的操作。")
            self.server.last_used = time.monotonic()
            path = registry_path(self.server.manager.root).with_suffix(".lock")
            with path.open("a") as lock:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                result = self.server.manager.run(request)
        except BlockingIOError:
            return self.reply(409, {"error": "正在验证，请稍后再试。"})
        except InputError as exc:
            return self.reply(400, {"error": str(exc)})
        except Exception:
            return self.reply(500, {"error": "未能完成操作。请检查本机配置，或重新打开管理页。"})
        self.reply(200, result)


def main():
    os.umask(0o077)
    load_dotenv(ROOT / ".env")
    load_dotenv(ROOT / ".env.local", override=True)
    root = runtime_root()
    if sys.argv[1:2] == ["--init"]:
        initial_setup(root, sys.argv[2:])
        print("已初始化来源，尚未保存新密钥。")
        return
    manager = Manager(root)
    manager.load()
    with Console(manager) as server:
        print("AMPilot 本机 API 管理已打开。45 分钟未操作后自动退出，按 Control-C 可立即关闭。", flush=True)
        webbrowser.open("http://" + server.host + "/#" + server.token, new=2)
        while time.monotonic() - server.last_used < 2700:
            server.handle_request()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
    except (InputError, OSError, ValueError):
        sys.exit("本机模型来源配置不可用，请检查安装和文件权限。")
