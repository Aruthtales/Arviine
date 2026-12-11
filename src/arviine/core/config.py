"""Configuration loader and validator for Arviine."""

import os
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional
from urllib.parse import urlparse
import yaml


@dataclass
class LLMConfig:
    preset: str = "9router"
    presets: Dict[str, Dict[str, str]] = field(
        default_factory=lambda: {
            "9router": {"base_url": "http://127.0.0.1:20128/v1"},
            "9router-go": {"base_url": "http://127.0.0.1:20130/v1"},
            "custom": {"base_url": "http://127.0.0.1:8080/v1"},
            "gemini": {"base_url": "https://generativelanguage.googleapis.com/v1beta/openai"},
        }
    )
    model: str = "gemini/gemini-3.5-flash"
    timeout_s: float = 60.0
    temperature: float = 0.2
    max_output_tokens: int = 1024
    api_key: str = ""

    @property
    def base_url(self) -> str:
        if self.preset in self.presets and "base_url" in self.presets[self.preset]:
            url = self.presets[self.preset]["base_url"]
            if url:
                return url.rstrip("/")
        # Fallback if custom preset or direct
        return "http://127.0.0.1:20128/v1"


@dataclass
class AgentConfig:
    max_steps: int = 6
    history_messages: int = 12
    approval_timeout_s: float = 90.0
    # Auto-compact berjalan bila estimasi token pesan belum-terangkum mencapai ambang ini
    compact_threshold_tokens: int = 16000


@dataclass
class PolicyConfig:
    grace_s: Dict[str, float] = field(default_factory=lambda: {"close_window": 5.0})
    undo_window_s: float = 30.0
    notify_max_per_run: int = 5
    notify_max_per_minute: int = 10
    snapshot_max_age_s: float = 30.0
    auto_close_app_ids: List[str] = field(default_factory=list)
    tier_override: Dict[str, str] = field(default_factory=dict)


@dataclass
class Config:
    llm: LLMConfig = field(default_factory=LLMConfig)
    agent: AgentConfig = field(default_factory=AgentConfig)
    policy: PolicyConfig = field(default_factory=PolicyConfig)
    raw: Dict[str, Any] = field(default_factory=dict)


def load_env_file(path: Path) -> Dict[str, str]:
    env = {}
    if not path.is_file():
        return env
    try:
        with open(path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#"):
                    continue
                if "=" in line:
                    k, v = line.split("=", 1)
                    env[k.strip()] = v.strip().strip("'\"")
    except Exception as e:
        print(f"[Config] Gagal membaca .env dari {path}: {e}")
    return env


def load_config(config_path: Optional[Path] = None, env_path: Optional[Path] = None) -> Config:
    home = Path(os.environ.get("HOME", "/home/aruthtale"))
    if config_path is None:
        config_path = home / ".config" / "arviine" / "config.yaml"
    if env_path is None:
        env_path = home / ".config" / "arviine" / ".env"

    env_vars = load_env_file(env_path)

    # API key search priority:
    # 1. Environment variable ARVIINE_LLM_API_KEY
    # 2. Key from ~/.config/arviine/.env
    # 3. Known fallback env vars for convenience
    api_key = os.environ.get("ARVIINE_LLM_API_KEY") or env_vars.get("ARVIINE_LLM_API_KEY", "")
    if not api_key:
        api_key = (
            os.environ.get("HERMES_CUSTOM_Z_API_KEY")
            or os.environ.get("HERMES_CUSTOM_LOCALHOST_20130_API_KEY")
            or os.environ.get("HERMES_CUSTOM_LOCALHOST_20128_API_KEY")
            or os.environ.get("NINEROUTER_API_KEY")
            or ""
        )

    raw: Dict[str, Any] = {}
    if config_path.is_file():
        try:
            with open(config_path, "r", encoding="utf-8") as f:
                raw = yaml.safe_load(f) or {}
        except Exception as e:
            print(f"[Config] Gagal membaca config.yaml: {e}")

    llm_raw = raw.get("llm", {})
    agent_raw = raw.get("agent", {})
    policy_raw = raw.get("policy", {})

    llm = LLMConfig(
        preset=llm_raw.get("preset", "9router"),
        presets=llm_raw.get("presets", LLMConfig().presets),
        model=llm_raw.get("model", "gemini/gemini-3.5-flash"),
        timeout_s=float(llm_raw.get("timeout_s", 60.0)),
        temperature=float(llm_raw.get("temperature", 0.2)),
        max_output_tokens=int(llm_raw.get("max_output_tokens", 1024)),
        api_key=api_key,
    )

    agent = AgentConfig(
        max_steps=int(agent_raw.get("max_steps", 6)),
        history_messages=int(agent_raw.get("history_messages", 12)),
        approval_timeout_s=float(agent_raw.get("approval_timeout_s", 90.0)),
        compact_threshold_tokens=int(agent_raw.get("compact_threshold_tokens", 16000)),
    )

    policy = PolicyConfig(
        grace_s=policy_raw.get("grace_s", {"close_window": 5.0}),
        undo_window_s=float(policy_raw.get("undo_window_s", 30.0)),
        notify_max_per_run=int(policy_raw.get("notify_max_per_run", 5)),
        notify_max_per_minute=int(policy_raw.get("notify_max_per_minute", 10)),
        snapshot_max_age_s=float(policy_raw.get("snapshot_max_age_s", 30.0)),
        auto_close_app_ids=policy_raw.get("auto_close_app_ids", []),
        tier_override=policy_raw.get("tier_override", {}),
    )

    return Config(llm=llm, agent=agent, policy=policy, raw=raw)


def get_llm_settings(config: Config) -> Dict[str, Any]:
    """Ringkasan setting LLM aman untuk UI; tidak pernah menyertakan API key mentah.

    Return: dict dengan preset/model/base_url, daftar preset, dan status key.
    """
    return {
        "preset": config.llm.preset,
        "model": config.llm.model,
        "base_url": config.llm.base_url,
        "presets": config.llm.presets,
        "api_key_masked": "****" if config.llm.api_key else "",
    }


def prepare_llm_config(config: Config, payload: Dict[str, Any]) -> LLMConfig:
    """Buat salinan LLMConfig dari override UI tanpa mengubah state berjalan.

    Parameter payload boleh berisi preset, model, base_url, dan api_key.
    Return: LLMConfig baru yang sudah tervalidasi.
    Raise ValueError bila preset/model/base_url tidak valid.
    """
    current = config.llm
    preset = str(payload.get("preset", current.preset)).strip()
    if preset not in current.presets:
        raise ValueError(f"Preset tidak dikenal: {preset}")

    model = str(payload.get("model", current.model)).strip()
    if not model or len(model) > 200 or any(ch in model for ch in "\r\n\x00"):
        raise ValueError("Model tidak valid")

    presets = {name: dict(values) for name, values in current.presets.items()}
    if payload.get("base_url"):
        base_url = str(payload["base_url"]).strip().rstrip("/")
        if any(ch in base_url for ch in "\r\n\x00"):
            raise ValueError("base_url mengandung karakter tidak valid")
        parsed = urlparse(base_url)
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            raise ValueError("base_url harus URL http(s)")
        if parsed.username or parsed.password:
            raise ValueError("base_url tidak boleh memuat kredensial")
        presets[preset]["base_url"] = base_url

    api_key = current.api_key
    if "api_key" in payload:
        api_key = str(payload["api_key"]).strip()
        if len(api_key) > 4096:
            raise ValueError("API key terlalu panjang")
        if any(ch in api_key for ch in "\r\n\x00"):
            raise ValueError("API key mengandung karakter tidak valid")

    return LLMConfig(
        preset=preset,
        presets=presets,
        model=model,
        timeout_s=current.timeout_s,
        temperature=current.temperature,
        max_output_tokens=current.max_output_tokens,
        api_key=api_key,
    )


def _atomic_write_text(path: Path, text: str, mode: int) -> None:
    """Tulis file teks lewat file sementara agar tidak ada file setengah jadi."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", dir=str(path.parent))
    try:
        os.fchmod(fd, mode)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(text)
        os.replace(tmp_name, path)
    except Exception:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)
        raise


def apply_llm_config(
    config: Config,
    draft: LLMConfig,
    config_path: Optional[Path] = None,
    env_path: Optional[Path] = None,
) -> None:
    """Terapkan setting ke runtime Core dan simpan ke config.yaml + .env (0600).

    Parameter config_path/env_path dipakai test agar tidak menyentuh file user.
    Return: None.
    Raise OSError bila gagal menulis file konfigurasi.
    """
    home = Path(os.environ.get("HOME", "/home/aruthtale"))
    config_path = config_path or home / ".config" / "arviine" / "config.yaml"
    env_path = env_path or home / ".config" / "arviine" / ".env"

    raw: Dict[str, Any] = {}
    if config_path.is_file():
        try:
            raw = yaml.safe_load(config_path.read_text(encoding="utf-8")) or {}
        except Exception as e:
            # Jangan timpa config yang rusak: itu bisa menghapus section lain.
            raise ValueError("Gagal membaca config.yaml; perbaiki manual sebelum menyimpan") from e
        if not isinstance(raw, dict):
            raise ValueError("config.yaml bukan mapping YAML")
    llm_raw = raw.setdefault("llm", {})
    llm_raw["preset"] = draft.preset
    llm_raw["model"] = draft.model
    presets_raw = llm_raw.setdefault("presets", {})
    for name, values in draft.presets.items():
        base_url = values.get("base_url")
        if base_url:
            presets_raw.setdefault(name, {})["base_url"] = base_url
    _atomic_write_text(
        config_path,
        yaml.safe_dump(raw, sort_keys=False, allow_unicode=True),
        0o644,
    )

    lines = env_path.read_text(encoding="utf-8").splitlines() if env_path.is_file() else []
    key_line = f"ARVIINE_LLM_API_KEY={draft.api_key}"
    updated = False
    for index, line in enumerate(lines):
        if line.strip().startswith("ARVIINE_LLM_API_KEY="):
            lines[index] = key_line
            updated = True
            break
    if not updated:
        lines.append(key_line)
    _atomic_write_text(env_path, "\n".join(lines) + "\n", 0o600)

    config.llm.preset = draft.preset
    config.llm.model = draft.model
    config.llm.presets = draft.presets
    config.llm.api_key = draft.api_key
