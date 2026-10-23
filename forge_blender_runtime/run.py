"""Entry point executed by Blender:  blender --background --factory-startup --python run.py -- job.json

Exit codes: 0 ok; 2 bad job (INVALID_INPUT); 3 the job failed inside Blender (ENGINE_ERROR).
"""

import json
import os
import sys
import traceback

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def main() -> int:
    from forge_blender_runtime import jobs

    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    if len(argv) != 1:
        jobs.emit("FORGE_ERROR", {"code": "INVALID_INPUT", "message": "usage: run.py -- job.json"})
        return 2
    try:
        with open(argv[0], encoding="utf-8") as f:
            job = json.load(f)
    except (OSError, ValueError) as exc:
        jobs.emit("FORGE_ERROR", {"code": "INVALID_INPUT", "message": f"cannot read job: {exc}"})
        return 2
    try:
        result = jobs.run(job)
    except Exception as exc:  # noqa: BLE001 - jobs are schema-validated by the server, so this is an engine failure
        traceback.print_exc()
        jobs.emit("FORGE_ERROR", {"code": "ENGINE_ERROR", "message": f"{type(exc).__name__}: {exc}"})
        return 3
    jobs.emit("FORGE_RESULT", result)
    return 0


sys.exit(main())
