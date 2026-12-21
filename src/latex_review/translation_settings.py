"""Local preview preferences. Only the macOS Keychain stores credentials."""
from dataclasses import replace
from hashlib import sha256
import json
import sys
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import Request, build_opener
from uuid import uuid4

from .cli import global_config_path
from .translation import TranslationConfig, TranslationError, _NoRedirect

_SERVICE = "LaTeX Review Translation"


def supported():
    return sys.platform == "darwin"


def keychain_key(identity, new_key=""):
    account = sha256(identity.encode()).hexdigest()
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


def profile_key(profile_id, address, new_key=""):
    # Keep legacy Keychain accounts readable. A new profile never inherits
    # another profile's credential, even when their endpoints are identical.
    account = address if profile_id == "legacy" else profile_id + "\0" + address
    return keychain_key(account, new_key)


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
    return replace(default or config, **settings(config), api_key_env="", profile_id=body.get("profile_id", "legacy"))


def preferences():
    return global_config_path().with_name("translation-web.json")


def _profile(config, name):
    return {"profile_id": config.profile_id, "profile_name": name.strip() or urlsplit(config.base_url).netloc,
            **settings(config)}


def _read_profiles():
    """Return only validated, public fields, including for a pre-profile installation."""
    from .local_state import read_json

    try:
        data = read_json(preferences())
        if data is None:
            return "", {}
        if "profiles" not in data:
            config = configured({**data, "profile_id": "legacy"}, None)
            return "legacy", {"legacy": _profile(config, "")}
        profiles = {}
        for item in data["profiles"]:
            profile_id = item["profile_id"]
            if not isinstance(profile_id, str) or not profile_id or profile_id in profiles:
                raise ValueError()
            profiles[profile_id] = _profile(configured(item, None), item.get("profile_name", ""))
        active = data["active_profile"]
        if active not in profiles:
            raise ValueError()
        return active, profiles
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        raise TranslationError("无法读取用户翻译设置，请检查 translation-web.json。") from None


def load_preferences(default):
    try:
        active, profiles = _read_profiles()
        return configured(profiles[active], default) if active else default
    except TranslationError:
        return default


def dialog_settings(current):
    _, profiles = _read_profiles()
    return {"profiles": list(profiles.values()), "active_profile": current.profile_id if current else "",
            "settings": settings(current)}


def select_profile(body, key, current):
    # Older reports submit a flat form without an ID. New forms use an explicit
    # empty ID for a new profile, even if another one uses the same URL.
    profile_id = body.get("profile_id", current.profile_id if current else "")
    if profile_id:
        _, profiles = _read_profiles()
        if profile_id not in profiles:
            raise TranslationError("服务配置已变更，请重新打开翻译设置。")
        saved = profiles[profile_id]
        body = {**saved, **body}
        if not key and _address(body) != saved["base_url"]:
            raise TranslationError("请为此 Base URL 输入 API Key。")
    elif not key:
        raise TranslationError("请为此 Base URL 输入 API Key。")
    return {**body, "profile_id": profile_id or uuid4().hex}


def save_preferences(config, key, name=""):
    from .local_state import file_lock, write_json

    path = preferences()
    try:
        # Multiple preview workers share the file. Merge only the edited profile.
        with file_lock(path.with_suffix(".lock")):
            _, profiles = _read_profiles()
            profile = _profile(config, name)
            if not name.strip():
                names = {p["profile_name"] for pid, p in profiles.items() if pid != config.profile_id}
                host = profile["profile_name"]
                index = 2
                while profile["profile_name"] in names:
                    profile["profile_name"] = f"{host} ({index})"
                    index += 1
            profiles[config.profile_id] = profile
            profile_key(config.profile_id, config.base_url, key)
            write_json(path, {"active_profile": config.profile_id, "profiles": list(profiles.values())})
    except OSError:
        raise TranslationError("无法写入用户翻译设置。") from None


def models(body, key):
    address = _address(body)
    key = key or profile_key(body.get("profile_id", "legacy"), address)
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
