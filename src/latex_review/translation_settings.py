"""Local preview preferences. Only the macOS Keychain stores credentials."""
from dataclasses import replace
from hashlib import sha256
import json
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import Request, build_opener
from uuid import uuid4

from .cli import global_config_path
from .translation import TranslationConfig, TranslationError, _NoRedirect

_SERVICE = "LaTeX Review Translation"


def keychain_key(address, new_key=""):
    account = sha256(address.encode()).hexdigest()
    try:
        from keyring.backends.macOS import Keyring
        store = Keyring()
        if new_key:
            store.set_password(_SERVICE, account, new_key)
        key = store.get_password(_SERVICE, account)
    except Exception:
        raise TranslationError("无法访问 macOS 钥匙串，请检查访问权限和 keyring 安装。") from None
    if new_key and key != new_key:
        raise TranslationError("钥匙串未保存新密钥，请重试。")
    if not key:
        raise TranslationError("请为此 Base URL 输入 API Key。")
    return key


def _address(body):
    address = body.get("base_url", "").strip().rstrip("/").removesuffix("/chat/completions")
    TranslationConfig.from_mapping({"base_url": address, "model": "check"})
    parts = urlsplit(address)
    if parts.scheme != "https" and parts.hostname not in ("127.0.0.1", "localhost", "::1"):
        raise TranslationError("请使用 HTTPS 地址。本机接口可使用 HTTP。")
    if any(c.isspace() for c in address) or "\\" in address:
        raise TranslationError("Base URL 格式无效。")
    if address.lower() == "https://api.openai.com":
        return "https://api.openai.com/v1"
    return address


def settings(config):
    return {name: getattr(config, name, "") for name in ("base_url", "model", "reasoning_effort")}


def configured(body, default):
    values = {"model": body.get("model", "").strip(), "reasoning_effort": body.get("reasoning_effort", "")}
    values["base_url"] = _address(body)
    config = TranslationConfig.from_mapping(values)
    # Empty environment names are reserved for runtime-only Keychain credentials.
    return replace(default or config, **settings(config), api_key_env="")


def preferences():
    return global_config_path().with_name("translation-web.json")


def load_preferences(default):
    try:
        return configured(json.loads(preferences().read_text()), default)
    except (OSError, ValueError, TypeError, AttributeError):
        return default


def save_preferences(config, key):
    path = preferences()
    temp = path.with_suffix("." + uuid4().hex)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        temp.write_text(json.dumps(settings(config)))
        keychain_key(config.base_url, key)
        temp.replace(path)
    except OSError:
        raise TranslationError("无法写入用户翻译设置。") from None
    finally:
        temp.unlink(missing_ok=True)


def models(body, key):
    address = _address(body)
    key = key or keychain_key(address)
    request = Request(address + "/models", headers={"Authorization": "Bearer " + key})
    try:
        with build_opener(_NoRedirect()).open(request, timeout=15) as response:
            items = json.loads(response.read(2 * 1024 * 1024))["data"]
        names = sorted({item["id"] for item in items if isinstance(item, dict)
                        and isinstance(item.get("id"), str) and item["id"].strip()})
        if names:
            return names
    except HTTPError as exc:
        hint = {401: "认证失败，请检查该地址对应的 API Key。",
                403: "访问被拒绝，请检查接口权限。",
                404: "找不到模型列表接口，请检查 Base URL 的路径，或手动填写模型。",
                429: "请求受限，请检查配额或稍后重试。"}.get(exc.code, "请检查服务状态。")
        raise TranslationError(f"获取模型失败（HTTP {exc.code}）。{hint}") from None
    except OSError:
        raise TranslationError("无法连接模型服务，请检查网络、代理和接口地址。") from None
    except (ValueError, TypeError, KeyError):
        pass
    raise TranslationError("无法获取模型列表，请检查地址和密钥，或手动填写模型。")
