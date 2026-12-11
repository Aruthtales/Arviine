"""Entry point for Arviine Core daemon and CLI utilities."""

import argparse
import asyncio
from pathlib import Path
import signal
import sys
from arviine.core.config import load_config
from arviine.core.llm import LLMClient
from arviine.core.server import CoreServer


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="arviine-core",
        description="Arviine Agent Core Daemon and Tools",
    )
    parser.add_argument(
        "--config",
        type=Path,
        default=None,
        help="Path ke file konfigurasi YAML (default: ~/.config/arviine/config.yaml)",
    )
    parser.add_argument(
        "--env",
        type=Path,
        default=None,
        help="Path ke file environment .env (default: ~/.config/arviine/.env)",
    )
    parser.add_argument(
        "--check-llm",
        action="store_true",
        help="Uji koneksi ke endpoint LLM dan keluar.",
    )
    parser.add_argument(
        "--tools",
        action="store_true",
        help="Bersama --check-llm, uji apakah LLM mendukung OpenAI function calling.",
    )
    return parser.parse_args()


async def run_check_llm(args: argparse.Namespace) -> int:
    cfg = load_config(args.config, args.env)
    print("=== Arviine LLM Health Check ===")
    print(f"Preset      : {cfg.llm.preset}")
    print(f"Base URL    : {cfg.llm.base_url}")
    print(f"Model       : {cfg.llm.model}")
    print(f"API Key     : {'[Tersedia]' if cfg.llm.api_key else '[Kosong]'}")
    print(f"Uji Tools   : {'Ya' if args.tools else 'Tidak'}")
    print("---------------------------------")
    print("Menghubungi endpoint...")

    client = LLMClient(cfg.llm)
    result = await client.check_connection(test_tools=args.tools)

    if result.get("ok"):
        print("✅ Status      : BERHASIL")
        print(f"Respons Model : \"{result.get('sample_response')}\"")
        if args.tools:
            if result.get("tools_supported"):
                print("✅ Function Calling: DIDUKUNG & LOLOS")
            else:
                print("❌ Function Calling: TIDAK DIDUKUNG OLEH MODEL INI")
                return 1
        return 0
    else:
        print(f"❌ Status      : GAGAL [{result.get('code')}]")
        print(f"Pesan Error   : {result.get('message')}")
        return 1


async def run_daemon(args: argparse.Namespace) -> None:
    cfg = load_config(args.config, args.env)
    server = CoreServer(cfg)

    loop = asyncio.get_running_loop()

    def handle_signal():
        print("\n[Arviine Core] Menerima sinyal terminasi, mematikan server...")
        asyncio.create_task(server.stop())

    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, handle_signal)
        except NotImplementedError:
            pass

    try:
        await server.start()
    except asyncio.CancelledError:
        pass
    except RuntimeError as e:
        print(f"[Arviine Core] {e}")


def main() -> None:
    args = parse_args()

    if args.check_llm:
        code = asyncio.run(run_check_llm(args))
        sys.exit(code)

    try:
        asyncio.run(run_daemon(args))
    except (KeyboardInterrupt, SystemExit):
        pass


if __name__ == "__main__":
    main()
