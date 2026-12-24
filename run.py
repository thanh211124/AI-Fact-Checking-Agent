import socket
from pathlib import Path

import httpx
import uvicorn


def main():
    address = "http://127.0.0.1:8000"
    try:
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 8000))
    except OSError:
        pass
    else:
        if not Path("frontend/dist/index.html").is_file():
            raise SystemExit("Build the UI first: cd frontend && npm.cmd run build")
        uvicorn.run("app.main:app", host="127.0.0.1", port=8000)
        return
    try:
        response = httpx.get(f"{address}/openapi.json", timeout=5, trust_env=False)
    except httpx.HTTPError as exc:
        raise SystemExit(f"Cannot check port 8000: {exc}") from None

    if response.is_success and "application/json" in response.headers.get("content-type", ""):
        schema = response.json()
        if schema.get("info", {}).get("title") == "AI Fact-Checking Agent":
            print(f"AI Fact-Checking Agent is already running. Open {address}/")
            return
    raise SystemExit("Port 8000 is occupied by another service.")


if __name__ == "__main__":
    main()
