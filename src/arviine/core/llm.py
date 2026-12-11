"""OpenAI-compatible LLM client with SSE streaming support."""

import json
from typing import Any, AsyncGenerator, Dict, List, Optional
import httpx
from arviine.core.config import LLMConfig


class LLMError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


class LLMClient:
    def __init__(self, config: LLMConfig):
        self.config = config

    def _headers(self) -> Dict[str, str]:
        headers = {
            "Content-Type": "application/json",
            "Accept": "text/event-stream",
        }
        if self.config.api_key:
            headers["Authorization"] = f"Bearer {self.config.api_key}"
        return headers

    async def stream_chat(
        self,
        messages: List[Dict[str, Any]],
        tools: Optional[List[Dict[str, Any]]] = None,
    ) -> AsyncGenerator[Dict[str, Any], None]:
        """Stream chat completions from OpenAI-compatible endpoint.

        Yields dictionaries:
          {"type": "token", "text": "..."}
          {"type": "tool_call", "tool_calls": [...]}
          {"type": "finish", "finish_reason": "..."}
        """
        url = f"{self.config.base_url}/chat/completions"
        payload: Dict[str, Any] = {
            "model": self.config.model,
            "messages": messages,
            "stream": True,
            "temperature": self.config.temperature,
            "max_tokens": self.config.max_output_tokens,
        }
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = "auto"

        headers = self._headers()
        timeout = httpx.Timeout(self.config.timeout_s, connect=10.0)

        accumulated_tool_calls: Dict[int, Dict[str, Any]] = {}

        try:
            async with httpx.AsyncClient(timeout=timeout) as client:
                async with client.stream("POST", url, json=payload, headers=headers) as response:
                    if response.status_code == 429:
                        raise LLMError("rate_limited", "LLM rate limit tercapai. Silakan coba sesaat lagi.")
                    elif response.status_code >= 400:
                        err_text = await response.aread()
                        raise LLMError(
                            "llm_bad_response",
                            f"LLM mengembalikan error HTTP {response.status_code}: {err_text.decode('utf-8', errors='ignore')[:200]}"
                        )

                    async for line in response.aiter_lines():
                        line = line.strip()
                        if not line or line.startswith(":"):
                            continue
                        if line == "data: [DONE]":
                            break
                        if line.startswith("data: "):
                            data_str = line[6:].strip()
                            try:
                                chunk = json.loads(data_str)
                            except json.JSONDecodeError:
                                continue

                            choices = chunk.get("choices", [])
                            if not choices:
                                continue

                            delta = choices[0].get("delta", {})
                            finish_reason = choices[0].get("finish_reason")

                            # Token teks biasa
                            if "content" in delta and delta["content"]:
                                yield {"type": "token", "text": delta["content"]}

                            # Akumulasi delta tool calling
                            if "tool_calls" in delta and delta["tool_calls"]:
                                for tc in delta["tool_calls"]:
                                    idx = tc.get("index", 0)
                                    if idx not in accumulated_tool_calls:
                                        accumulated_tool_calls[idx] = {
                                            "id": tc.get("id", ""),
                                            "type": "function",
                                            "function": {
                                                "name": tc.get("function", {}).get("name", ""),
                                                "arguments": tc.get("function", {}).get("arguments", ""),
                                            },
                                        }
                                    else:
                                        if "id" in tc and tc["id"] and not accumulated_tool_calls[idx]["id"]:
                                            accumulated_tool_calls[idx]["id"] = tc["id"]
                                        func = tc.get("function", {})
                                        if "name" in func and func["name"] and not accumulated_tool_calls[idx]["function"]["name"]:
                                            accumulated_tool_calls[idx]["function"]["name"] = func["name"]
                                        if "arguments" in func and func["arguments"]:
                                            accumulated_tool_calls[idx]["function"]["arguments"] += func["arguments"]

                            if finish_reason:
                                if accumulated_tool_calls:
                                    tool_list = [accumulated_tool_calls[i] for i in sorted(accumulated_tool_calls.keys())]
                                    yield {"type": "tool_call", "tool_calls": tool_list}
                                yield {"type": "finish", "finish_reason": finish_reason}
                                break

        except httpx.ConnectError as e:
            raise LLMError("llm_unreachable", f"Tidak dapat terhubung ke LLM endpoint ({self.config.base_url}): {e}")
        except httpx.ConnectTimeout as e:
            raise LLMError("llm_unreachable", f"Koneksi ke LLM endpoint timeout: {e}")
        except httpx.ReadTimeout as e:
            raise LLMError("llm_bad_response", f"LLM tidak merespons dalam waktu {self.config.timeout_s} detik.")
        except LLMError:
            raise
        except Exception as e:
            raise LLMError("internal", f"Error tidak terduga pada komunikasi LLM: {e}")

    async def list_models(self) -> List[str]:
        """Ambil daftar model yang tersedia dari endpoint /v1/models."""
        url = f"{self.config.base_url}/models"
        headers = self._headers()
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                resp = await client.get(url, headers=headers)
                if resp.status_code == 200:
                    data = resp.json()
                    models = [m["id"] for m in data.get("data", []) if "id" in m]
                    return sorted(models)
        except Exception as e:
            print(f"[LLMClient] Gagal mengambil daftar model dari {url}: {e}")
        return []

    async def test_connection(self) -> Dict[str, Any]:
        """Uji GET /models dan kembalikan status tanpa header atau API key.

        Return: {"ok": True, "models": [...]} atau {"ok": False, "code", "message"}.
        """
        url = f"{self.config.base_url}/models"
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                response = await client.get(url, headers=self._headers())
        except Exception:
            return {
                "ok": False,
                "code": "llm_unreachable",
                "message": f"Tidak dapat terhubung ke {url}.",
            }
        if response.status_code != 200:
            return {
                "ok": False,
                "code": "http_error",
                "message": f"Endpoint mengembalikan HTTP {response.status_code}.",
            }
        try:
            data = response.json()
        except Exception:
            return {"ok": False, "code": "invalid_response", "message": "Respons /models bukan JSON."}
        models = sorted(item["id"] for item in data.get("data", []) if "id" in item)
        return {"ok": True, "models": models}

    async def check_connection(self, test_tools: bool = False) -> Dict[str, Any]:
        """Uji konektivitas LLM untuk opsi CLI --check-llm [--tools]."""
        test_messages = [{"role": "user", "content": "Hai, jawab satu kata: SIAP"}]
        tokens: List[str] = []

        # 1. Tes streaming chat dasar
        try:
            async for chunk in self.stream_chat(test_messages):
                if chunk["type"] == "token":
                    tokens.append(chunk["text"])
        except LLMError as e:
            return {"ok": False, "code": e.code, "message": e.message}
        except Exception as e:
            return {"ok": False, "code": "internal", "message": str(e)}

        result_text = "".join(tokens).strip()

        # 2. Tes tool calling jika diminta
        tools_supported = False
        if test_tools:
            dummy_tools = [
                {
                    "type": "function",
                    "function": {
                        "name": "get_weather",
                        "description": "Dapatkan cuaca terkini",
                        "parameters": {
                            "type": "object",
                            "properties": {"city": {"type": "string"}},
                            "required": ["city"],
                        },
                    },
                }
            ]
            tool_messages = [
                {"role": "user", "content": "Gunakan tool get_weather untuk cek cuaca di Jakarta sekarang."}
            ]
            has_tool_call = False
            try:
                async for chunk in self.stream_chat(tool_messages, tools=dummy_tools):
                    if chunk["type"] == "tool_call":
                        has_tool_call = True
                        break
                if not has_tool_call:
                    return {
                        "ok": False,
                        "code": "llm_no_tool_support",
                        "message": f"Model {self.config.model} tidak mengembalikan panggilan tool saat diinstruksikan.",
                    }
                tools_supported = True
            except LLMError as e:
                return {"ok": False, "code": e.code, "message": f"Error saat tes tool calling: {e.message}"}

        return {
            "ok": True,
            "model": self.config.model,
            "base_url": self.config.base_url,
            "sample_response": result_text,
            "tools_supported": tools_supported if test_tools else None,
        }
