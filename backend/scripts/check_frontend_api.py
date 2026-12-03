"""Check that the frontend calls endpoints the backend really has (no browser needed).

Reads every `api(...)` / `fetch(...)` call in ../frontend/src (read only), works out the method
and path, and compares them with the routes of the current backend code (create_app().openapi(),
so it is never stale). Prints:

  1. Calls with no matching backend route (wrong path or wrong method)  -> fix needed
  2. Calls the script could not work out (path built at runtime)       -> check by hand
  3. Backend routes the frontend never calls                            -> built, not wired

Run from the backend folder:  python -m scripts.check_frontend_api
Exit code 1 if section 1 is not empty, so it can run in CI later.
"""

import re
import sys
from pathlib import Path

from app.main import create_app

ROOT = Path(__file__).resolve().parents[2]
FRONTEND = ROOT / "frontend" / "src"
PREFIX = "/api/v1"
METHODS = ("GET", "POST", "PUT", "PATCH", "DELETE")


# --- reading the TypeScript ---------------------------------------------------------------------


def _string_at(src: str, i: int) -> tuple[str, int] | None:
    """The string literal starting at src[i] (quote, apostrophe or backtick) and the index after
    it. Template expressions ${...} are kept as written."""
    q = src[i]
    if q not in "'\"`":
        return None
    out, j = [], i + 1
    while j < len(src):
        c = src[j]
        if c == "\\":
            out.append(src[j : j + 2])
            j += 2
            continue
        if q == "`" and src.startswith("${", j):
            depth, k = 1, j + 2
            while k < len(src) and depth:
                if src[k] == "{":
                    depth += 1
                elif src[k] == "}":
                    depth -= 1
                k += 1
            out.append(src[j:k])
            j = k
            continue
        if c == q:
            return "".join(out), j + 1
        out.append(c)
        j += 1
    return None


def _matching(src: str, i: int, open_c: str, close_c: str) -> int:
    """Index after the bracket that closes src[i]; strings are skipped."""
    depth, j = 0, i
    while j < len(src):
        c = src[j]
        if c in "'\"`":
            s = _string_at(src, j)
            j = s[1] if s else j + 1
            continue
        if c == open_c:
            depth += 1
        elif c == close_c:
            depth -= 1
            if depth == 0:
                return j + 1
        j += 1
    return len(src)


CALL = re.compile(r"(?<![\w.])(api|fetch)\s*(<)?")
HELPER = re.compile(r"const\s+(\w+)\s*=\s*(?:\(([^)]*)\)\s*(?::\s*\w+\s*)?=>\s*)?(`[^`]*`|'[^']*')")


CHOICE = re.compile(r"const\s+(\w+)\s*=\s*[^;?\n]+\?\s*(`[^`]*`|'[^']*')\s*:\s*(`[^`]*`|'[^']*')")


def _helpers(src: str) -> dict[str, list[str]]:
    """Local path helpers: const base = (projectId: string) => `/projects/${projectId}/x`, and
    const path = cond ? `/a/${id}` : '/b'. Maps the name to its possible paths."""
    found: dict[str, list[str]] = {}
    for m in HELPER.finditer(src):
        body = m.group(3)[1:-1]
        if body.startswith(("/", "${")):
            found[m.group(1)] = [body]
    for m in CHOICE.finditer(src):
        bodies = [g[1:-1] for g in m.groups()[1:]]
        if all(b.startswith(("/", "${")) for b in bodies):
            found[m.group(1)] = bodies
    return found


def _expand(path: str, helpers: dict[str, list[str]], depth: int = 0) -> list[str]:
    """Replace helper calls, pick both sides of a `a ? 'x' : 'y'` choice, and turn every other
    ${...} into a {} placeholder. Returns the possible paths."""
    m = re.search(r"\$\{([^{}]*(?:\{[^{}]*\}[^{}]*)*)\}", path)
    if not m or depth > 6:
        return [path]
    expr = m.group(1).strip()
    head, tail = path[: m.start()], path[m.end() :]
    if expr.startswith(("env.apiBaseUrl", "import.meta")):
        return _expand(head + tail, helpers, depth + 1)
    if expr.startswith("qs(") or expr in ("p", "params", "query", "search"):
        return _expand(head + "?" + tail, helpers, depth + 1)
    name = re.match(r"(\w+)\s*(\()?", expr)
    if name and name.group(1) in helpers:
        bodies = helpers[name.group(1)]
        return [p for body in bodies for p in _expand(head + body + tail, helpers, depth + 1)]
    choice = re.fullmatch(r".+\?\s*'([^']*)'\s*:\s*'([^']*)'", expr)
    if choice:
        return [
            p for alt in choice.groups() for p in _expand(head + alt + tail, helpers, depth + 1)
        ]
    return _expand(head + "{}" + tail, helpers, depth + 1)


def _normalise(path: str) -> str | None:
    path = path.split("?", 1)[0].split("#", 1)[0]
    if path.startswith(PREFIX):
        path = path[len(PREFIX) :]
    if not path.startswith("/"):
        return None
    path = re.sub(r"\{\}[^/]+", "{}", path)  # `${id}.pdf`-style pieces
    path = re.sub(r"[^/]+\{\}", "{}", path)
    return path.rstrip("/") or "/"


def frontend_calls() -> tuple[list[tuple[str, str, str]], list[tuple[str, str]]]:
    calls, unknown = [], []
    for file in sorted(FRONTEND.rglob("*.ts*")):
        if file.suffix not in (".ts", ".tsx") or ".test." in file.name:
            continue
        src = file.read_text(encoding="utf-8")
        helpers = _helpers(src)
        for m in CALL.finditer(src):
            i = m.end()
            if m.group(2):  # generic type argument api<T>(...)
                i = _matching(src, i - 1, "<", ">")
            while i < len(src) and src[i].isspace():
                i += 1
            if i >= len(src) or src[i] != "(":
                continue
            end = _matching(src, i, "(", ")")
            args = src[i + 1 : end - 1]
            line = src.count("\n", 0, m.start()) + 1
            where = f"{file.relative_to(ROOT).as_posix()}:{line}"
            first = args.lstrip()
            lit = _string_at(first, 0) if first else None
            if lit is None:
                ident = re.match(r"(\w+)\s*(\(|,|\)|$)", first)
                if ident and ident.group(1) in helpers:
                    lit = ("${" + first.split(",")[0].strip() + "}", 0)
                else:
                    unknown.append((where, first.split(",")[0].strip()[:60]))
                    continue
            rest = first[lit[1] :] if lit[1] else first
            meth = re.search(r"method:\s*['\"](\w+)['\"]", rest)
            method = meth.group(1).upper() if meth else "GET"
            for raw in _expand(lit[0], helpers):
                path = _normalise(raw)
                if path is None or "{}" in path.split("/")[1:2]:
                    unknown.append((where, raw[:60]))
                else:
                    calls.append((method, path, where))
    return calls, unknown


# --- comparing ---------------------------------------------------------------------------------


def backend_routes() -> set[tuple[str, str]]:
    spec = create_app().openapi()
    routes = set()
    for path, ops in spec["paths"].items():
        norm = re.sub(r"\{[^}]+\}", "{}", path[len(PREFIX) :] if path.startswith(PREFIX) else path)
        for method in ops:
            if method.upper() in METHODS:
                routes.add((method.upper(), norm.rstrip("/") or "/"))
    return routes


def main() -> int:
    routes = backend_routes()
    calls, unknown = frontend_calls()
    paths = {p for _, p in routes}

    missing = [(m, p, w) for m, p, w in calls if (m, p) not in routes]
    used = {(m, p) for m, p, _ in calls}

    print(f"Frontend API calls found: {len(calls)}   Backend routes: {len(routes)}\n")
    print(f"1. Calls with NO matching backend route ({len(missing)}):")
    for m, p, w in sorted(missing, key=lambda x: (x[1], x[0])):
        hint = "wrong method" if p in paths else "no such path"
        print(f"   {m:6} {p:60} {hint:13} {w}")
    print(f"\n2. Calls built at runtime, check by hand ({len(unknown)}):")
    for w, raw in unknown:
        print(f"   {raw:60} {w}")
    unused = sorted(routes - used, key=lambda x: (x[1], x[0]))
    print(f"\n3. Backend routes the frontend never calls ({len(unused)}):")
    for m, p in unused:
        print(f"   {m:6} {p}")
    return 1 if missing else 0


if __name__ == "__main__":
    sys.exit(main())
