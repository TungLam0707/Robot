import argparse
import json
import sys

from core.process_manager import ProcessManager


SERVICES = ("discovery", "backend", "frontend", "mediamtx")
ACTIONS = ("start", "stop", "restart", "status")


def main():
    parser = argparse.ArgumentParser(
        description="Robot Server Manager CLI"
    )

    parser.add_argument(
        "action",
        choices=ACTIONS,
        help="Action to perform"
    )

    parser.add_argument(
        "target",
        nargs="?",
        default="all",
        help="all, discovery, backend, frontend, or mediamtx"
    )

    args = parser.parse_args()

    if args.target != "all" and args.target not in SERVICES:
        print(f"ERROR: Unknown service: {args.target}")
        print(f"Available targets: all, {', '.join(SERVICES)}")
        return 2

    manager = ProcessManager()

    if args.action == "status":
        if args.target == "all":
            result = manager.get_all_status()
        else:
            result = manager.get_service_status(args.target)

        print(json.dumps(result, indent=4, ensure_ascii=False))
        return 0

    if args.target == "all":
        method_name = f"{args.action}_all"
        method = getattr(manager, method_name)
        result = method()
    else:
        method_name = f"{args.action}_service"
        method = getattr(manager, method_name)
        result = method(args.target)

    print(json.dumps(result, indent=4, ensure_ascii=False))

    return 0 if result.get("success", False) else 1


if __name__ == "__main__":
    sys.exit(main())