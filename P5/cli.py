"""Versión por terminal del agente (útil para depurar): python cli.py"""
import asyncio
import json

from app.agent import MusicAgent


async def main() -> None:
    agent = MusicAgent()
    await agent.start()
    print(f"MusicMate CLI - {len(agent.tools)} herramientas MCP. Escribe 'salir' para terminar.\n")
    try:
        while True:
            text = input("Tú: ").strip()
            if text.lower() in {"salir", "exit", "quit"}:
                break
            if not text:
                continue
            try:
                out = await agent.chat("cli", text)
            except Exception as exc:
                print(f"Error: {exc}")
                continue
            for item in out["trace"]:
                if item["type"] == "model_call":
                    print(f"  [modelo] paso {item['step']} -> {item['finish_reason']} ({item['ms']} ms)")
                else:
                    print(f"  [tool] {item['name']}({json.dumps(item['args'], ensure_ascii=False)}) ({item['ms']} ms)")
            print(f"\nMusicMate: {out['reply']}\n")
    finally:
        await agent.stop()


if __name__ == "__main__":
    asyncio.run(main())
