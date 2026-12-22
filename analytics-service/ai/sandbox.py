"""Sandbox for pandas code written by the LLM (Task B, phase 2).

The model's code is checked before it runs and runs with almost nothing available:

1. Parse and inspect the code (Python's `ast` module). It is rejected when it contains:
   - import statements             → no access to os, sys, subprocess, socket, requests…
   - names starting with "_"        → no __import__, __builtins__, __class__ escapes
   - attributes starting with "_"   → no df.__class__.__subclasses__() tricks
   - blocked functions              → open, eval, exec, compile, getattr, globals, input…
   - blocked methods                → read_* (file and network readers) and to_* writers
                                      (to_csv, to_parquet, to_sql, to_pickle…)
   - function / class definitions, with, while, global, async → keeps the code a short,
     single-purpose analysis instead of a program
2. Run it with a minimal namespace: `pd`, `np`, the data tables and a short list of safe
   built-ins (len, sum, round…). Python's own built-ins are replaced, so even a missed name
   cannot reach import machinery.
3. Tables are passed as shallow copies with pandas copy-on-write on, so the code can create
   columns and filter freely but can never change the loaded data.
4. A time limit (SANDBOX_TIMEOUT_S) stops waiting for slow code.
5. The answer must be put in a variable called `result`; it is converted to JSON-safe rows
   (at most MAX_ROWS) or a single value.
"""
from __future__ import annotations

import ast
import builtins
import concurrent.futures as cf
import math
import time
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

pd.set_option("mode.copy_on_write", True)

MAX_ROWS = 200
MAX_CODE_CHARS = 4000
SANDBOX_TIMEOUT_S = 10.0

BLOCKED_NAMES = {
    "open", "eval", "exec", "compile", "getattr", "setattr", "delattr", "globals", "locals", "vars", "dir",
    "input", "breakpoint", "help", "exit", "quit", "memoryview", "type", "object", "super", "classmethod",
    "staticmethod", "property", "os", "sys", "subprocess", "socket", "shutil", "pathlib", "importlib", "builtins",
    "requests", "urllib", "http", "pickle", "marshal", "ctypes", "threading", "multiprocessing", "signal",
}
# Methods that read or write files, databases or the network.
BLOCKED_ATTR_PREFIXES = ("read_", "_")
BLOCKED_ATTRS = {
    "to_csv", "to_excel", "to_parquet", "to_pickle", "to_sql", "to_json", "to_html", "to_latex", "to_feather",
    "to_hdf", "to_stata", "to_gbq", "to_orc", "to_xml", "to_clipboard", "to_markdown", "from_csv",
    "system", "popen", "spawn", "remove", "unlink", "rmdir", "mkdir", "chdir", "environ", "load", "loads",
    "options", "set_option", "reset_option",
}
BLOCKED_NODES = (
    ast.Import, ast.ImportFrom, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.With, ast.AsyncWith,
    ast.While, ast.Global, ast.Nonlocal, ast.AsyncFor, ast.Await, ast.Yield, ast.YieldFrom,
)
SAFE_BUILTINS = {
    name: getattr(builtins, name)
    for name in ("len", "sum", "min", "max", "round", "abs", "sorted", "reversed", "range", "list", "dict", "set",
                 "tuple", "str", "int", "float", "bool", "enumerate", "zip", "any", "all", "isinstance", "map",
                 "filter", "print", "ValueError", "KeyError", "Exception")
}


class SandboxError(Exception):
    """Code that was rejected or failed. `kind` is: rejected, error, timeout or no_result."""

    def __init__(self, kind: str, message: str):
        super().__init__(message)
        self.kind = kind


@dataclass
class SandboxResult:
    kind: str  # "table" or "value"
    columns: list[str] = field(default_factory=list)
    rows: list[dict] = field(default_factory=list)
    value: object = None
    total_rows: int = 0
    truncated: bool = False
    execution_ms: float = 0.0

    def preview(self, max_rows: int = 30) -> str:
        """Compact text version of the result for the LLM's answer-writing step."""
        if self.kind == "value":
            return f"Single value: {self.value!r}"
        df = pd.DataFrame(self.rows[:max_rows], columns=self.columns)
        more = f"\n… {self.total_rows - max_rows} more rows" if self.total_rows > max_rows else ""
        return f"Table with {self.total_rows} rows and columns {self.columns}:\n{df.to_csv(index=False)}{more}"

    def to_json(self) -> dict:
        return {"kind": self.kind, "columns": self.columns, "rows": self.rows, "value": self.value,
                "totalRows": self.total_rows, "truncated": self.truncated, "executionMs": round(self.execution_ms, 1)}


def check_code(code: str) -> ast.Module:
    """Parse and inspect the code; raise SandboxError('rejected', reason) if it breaks a rule."""
    if len(code) > MAX_CODE_CHARS:
        raise SandboxError("rejected", f"The code is longer than {MAX_CODE_CHARS} characters.")
    try:
        tree = ast.parse(code, mode="exec")
    except SyntaxError as e:
        raise SandboxError("error", f"Syntax error on line {e.lineno}: {e.msg}") from e
    for node in ast.walk(tree):
        if isinstance(node, BLOCKED_NODES):
            raise SandboxError("rejected", f"{type(node).__name__} statements are not allowed.")
        if isinstance(node, ast.Name) and (node.id.startswith("_") or node.id in BLOCKED_NAMES):
            raise SandboxError("rejected", f"The name '{node.id}' is not allowed.")
        if isinstance(node, ast.Attribute) and (node.attr.startswith(BLOCKED_ATTR_PREFIXES) or node.attr in BLOCKED_ATTRS):
            raise SandboxError("rejected", f"'.{node.attr}' is not allowed (no file, network or internal access).")
        if isinstance(node, ast.keyword) and node.arg == "inplace":
            raise SandboxError("rejected", "inplace=True is not allowed; assign the result to a new variable.")
    return tree


def _jsonable(v):
    if v is None or (isinstance(v, float) and math.isnan(v)):
        return None
    if isinstance(v, (np.integer,)):
        return int(v)
    if isinstance(v, (np.floating,)):
        f = float(v)
        return None if math.isnan(f) else round(f, 6)
    if isinstance(v, float):
        return round(v, 6)
    if isinstance(v, (np.bool_,)):
        return bool(v)
    if isinstance(v, (pd.Timestamp, pd.Period)):
        return str(v)
    if v is pd.NA or v is pd.NaT:
        return None
    if isinstance(v, (str, int, bool)):
        return v
    return str(v)


def normalise(result) -> SandboxResult:
    """Turn whatever the code produced into rows or a single value."""
    if isinstance(result, pd.Series):
        name = str(result.name) if result.name is not None else "value"
        result = result.rename(name).to_frame()
        if isinstance(result.index, pd.MultiIndex) or any(n is not None for n in result.index.names) \
                or not pd.api.types.is_integer_dtype(result.index):
            result = result.reset_index()
    if isinstance(result, pd.DataFrame):
        df = result
        if isinstance(df.columns, pd.MultiIndex):
            df.columns = ["_".join(str(p) for p in c if str(p)) for c in df.columns]
        meaningful_index = isinstance(df.index, pd.MultiIndex) or any(n is not None for n in df.index.names) \
            or not pd.api.types.is_integer_dtype(df.index)
        df = df.reset_index() if meaningful_index else df.reset_index(drop=True)  # drop a leftover row-number index
        df.columns = [str(c) for c in df.columns]
        total = len(df)
        head = df.head(MAX_ROWS)
        rows = [{c: _jsonable(v) for c, v in zip(head.columns, r)} for r in head.itertuples(index=False, name=None)]
        return SandboxResult("table", list(head.columns), rows, None, total, total > MAX_ROWS)
    if isinstance(result, (list, tuple)) and result and all(isinstance(x, dict) for x in result):
        return normalise(pd.DataFrame(result))
    if isinstance(result, dict):
        return normalise(pd.DataFrame([{"key": str(k), "value": _jsonable(v)} for k, v in result.items()]))
    if isinstance(result, (list, tuple, np.ndarray, pd.Index)):
        return normalise(pd.DataFrame({"value": list(result)}))
    return SandboxResult("value", value=_jsonable(result), total_rows=1)


def run_code(code: str, tables: dict[str, pd.DataFrame], timeout: float = SANDBOX_TIMEOUT_S) -> SandboxResult:
    """Check and run `code`; return the normalised `result`. Raises SandboxError."""
    tree = check_code(code)
    namespace: dict = {"__builtins__": SAFE_BUILTINS, "pd": pd, "np": np}
    namespace.update({name: df.copy(deep=False) for name, df in tables.items()})  # copy-on-write views
    compiled = compile(tree, "<llm-code>", "exec")

    def _run():
        exec(compiled, namespace)  # noqa: S102 - inspected above, restricted builtins and namespace
        return namespace.get("result", _MISSING)

    t0 = time.perf_counter()
    pool = cf.ThreadPoolExecutor(max_workers=1)
    future = pool.submit(_run)
    try:
        out = future.result(timeout=timeout)
    except cf.TimeoutError as e:
        raise SandboxError("timeout", f"The code ran for more than {timeout:.0f} seconds and was stopped.") from e
    except SandboxError:
        raise
    except Exception as e:  # noqa: BLE001 - any error in model code is reported back to the model
        raise SandboxError("error", f"{type(e).__name__}: {e}") from e
    finally:
        pool.shutdown(wait=False, cancel_futures=True)
    if out is _MISSING:
        raise SandboxError("no_result", "The code did not assign a variable named `result`.")
    res = normalise(out)
    res.execution_ms = (time.perf_counter() - t0) * 1000
    return res


_MISSING = object()
