import asyncio
import json
import os
from pathlib import Path

RUNTIME_DIR = os.environ.get("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")
SOCKET_PATH = Path(RUNTIME_DIR) / "arviine" / "spike2.sock"

async def test_echo():
    print(f"[TestClient] Menghubungi socket di {SOCKET_PATH}...")
    reader, writer = await asyncio.open_unix_connection(path=str(SOCKET_PATH))
    
    msg = {
        "type": "ping",
        "client": "python-spike2",
        "timestamp": 123456789
    }
    raw_msg = json.dumps(msg) + "\n"
    print(f"[TestClient] Mengirim: {msg}")
    writer.write(raw_msg.encode("utf-8"))
    await writer.drain()

    response_line = await reader.readline()
    raw_response = response_line.decode("utf-8").strip()
    print(f"[TestClient] Menerima balasan: {raw_response}")
    parsed = json.loads(raw_response)
    assert parsed["type"] == "echo_response"
    assert parsed["status"] == "ok"
    assert parsed["original"]["client"] == "python-spike2"
    print("[TestClient] Uji coba transport Unix socket + NDJSON BERHASIL (100% cocok)!")

    writer.close()
    await writer.wait_closed()

if __name__ == "__main__":
    asyncio.run(test_echo())
