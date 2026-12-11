import asyncio
import json
import os
import socket
import struct
import sys
from pathlib import Path

# Lokasi socket uji coba
RUNTIME_DIR = os.environ.get("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")
SOCKET_DIR = Path(RUNTIME_DIR) / "arviine"
SOCKET_PATH = SOCKET_DIR / "spike2.sock"

def check_peer_uid(sock: socket.socket) -> bool:
    """Verifikasi peer UID sama dengan proses daemon (SO_PEERCRED di Linux)."""
    try:
        # SO_PEERCRED mengembalikan struct: pid (int32), uid (uint32), gid (uint32)
        so_peercred = 17  # socket.SO_PEERCRED
        creds = sock.getsockopt(socket.SOL_SOCKET, so_peercred, struct.calcsize("3i"))
        pid, uid, gid = struct.unpack("3i", creds)
        current_uid = os.getuid()
        is_valid = (uid == current_uid)
        print(f"[EchoServer] Peer connected: pid={pid}, uid={uid}, gid={gid} (current_uid={current_uid}) -> {'ALLOWED' if is_valid else 'DENIED'}")
        return is_valid
    except Exception as e:
        print(f"[EchoServer] Gagal memeriksa SO_PEERCRED: {e}")
        return False

async def handle_client(reader: asyncio.StreamReader, writer: asyncio.StreamWriter):
    # Dapatkan raw socket untuk cek kredensial peer
    raw_sock = writer.get_extra_info("socket")
    if raw_sock and not check_peer_uid(raw_sock):
        print("[EchoServer] Menutup koneksi dari peer tidak sah!")
        writer.close()
        await writer.wait_closed()
        return

    print("[EchoServer] Klien terhubung via NDJSON.")
    try:
        while True:
            line = await reader.readline()
            if not line:
                print("[EchoServer] Klien terputus.")
                break
            
            raw_text = line.decode("utf-8").strip()
            if not raw_text:
                continue
            
            print(f"[EchoServer] Menerima: {raw_text}")
            try:
                data = json.loads(raw_text)
                response = {
                    "type": "echo_response",
                    "original": data,
                    "status": "ok"
                }
            except json.JSONDecodeError as err:
                response = {
                    "type": "error",
                    "error": f"Invalid JSON: {err}"
                }
            
            out_bytes = (json.dumps(response) + "\n").encode("utf-8")
            writer.write(out_bytes)
            await writer.drain()
            print(f"[EchoServer] Mengirim balasan: {response}")
    except asyncio.CancelledError:
        pass
    except Exception as e:
        print(f"[EchoServer] Error komunikasi: {e}")
    finally:
        writer.close()
        try:
            await writer.wait_closed()
        except Exception:
            pass

async def main():
    SOCKET_DIR.mkdir(parents=True, exist_ok=True)
    # Hapus socket lama jika tersisa
    if SOCKET_PATH.exists():
        SOCKET_PATH.unlink()

    server = await asyncio.start_unix_server(handle_client, path=str(SOCKET_PATH))
    # Atur permission socket 0600 (hanya pemilik)
    os.chmod(str(SOCKET_PATH), 0o600)
    print(f"[EchoServer] Berjalan di {SOCKET_PATH} (mode 0600)")

    try:
        async with server:
            await server.serve_forever()
    except asyncio.CancelledError:
        pass
    finally:
        if SOCKET_PATH.exists():
            SOCKET_PATH.unlink()
        print("[EchoServer] Server berhenti dan socket dibersihkan.")

if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\n[EchoServer] Diberhentikan.")
