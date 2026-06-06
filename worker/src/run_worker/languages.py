"""How each language is executed inside its runtime container.

`cmd` runs against a source file written to /work (main<ext>). Compiled
languages build and run in one shot; build output goes to the writable /tmp.
"""

LANGUAGES = {
    "python": {
        "image": "run/runtime-python:latest",
        "filename": "main.py",
        "cmd": ["python", "/work/main.py"],
    },
    "node": {
        "image": "run/runtime-node:latest",
        "filename": "main.js",
        "cmd": ["node", "/work/main.js"],
    },
    "go": {
        "image": "run/runtime-go:latest",
        "filename": "main.go",
        # GOCACHE/GOTMPDIR are baked into the image (warm cache, exec-able rootfs).
        "cmd": ["sh", "-c", "cd /work && go run main.go"],
    },
    "c": {
        "image": "run/runtime-c:latest",
        "filename": "main.c",
        # compile + run from /work; /tmp is mounted noexec
        "cmd": ["sh", "-c", "cd /work && gcc -O2 main.c -o /work/a.out && /work/a.out"],
    },
}
