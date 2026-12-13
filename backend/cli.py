"""CLI entrypoint for Nova Sync server & diagnostics."""

import argparse
import uvicorn


def main() -> None:
    parser = argparse.ArgumentParser(description="NOVA SYNC Cross-Application Automation CLI")
    sub = parser.add_subparsers(dest="cmd", required=True)
    serve = sub.add_parser("serve", help="Run Nova Sync FastAPI + Sandbox Apps server")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8005)
    args = parser.parse_args()
    if args.cmd == "serve":
        uvicorn.run("backend.api.app:app", host=args.host, port=args.port, reload=False)


if __name__ == "__main__":
    main()
