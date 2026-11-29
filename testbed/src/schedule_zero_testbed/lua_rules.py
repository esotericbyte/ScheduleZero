"""Lua rules, run inside Python through lupa with nothing to reach but arithmetic.

A soundscape's rules are small Lua functions that take the date and time of a
chime and say which sounds to add or replace (see ``soundscape``).  They come
from a settings file, so they are run as untrusted code:

1. The runtime is PUC Lua 5.4, named explicitly.  lupa's default is the newest
   Lua it bundles, and LuaJIT does not call count hooks from compiled loops.
2. lupa is told to register neither ``python.eval`` nor ``python.builtins``,
   and its attribute filter refuses every attribute of every Python object.
   Rules are handed a Lua table of numbers and strings and never a Python
   object; ``LuaSandbox.call`` refuses to pass anything else.
3. A bootstrap chunk, the only trusted Lua here, keeps private references to
   ``load``, ``pcall``, ``debug.sethook`` and ``os.clock`` and then deletes
   from the globals everything that is not on a short list.  What is left is
   arithmetic, a few string and table helpers, iteration and ``error``.  Gone
   are ``io``, ``os``, ``package``, ``require``, ``debug``, ``load``,
   ``loadfile``, ``dofile``, ``python``, ``coroutine``, ``collectgarbage``,
   ``print``, the metatable and raw-access functions, and ``pcall``.  The
   string library loses ``dump``, ``rep`` and the pattern functions as well,
   because every string reaches that library through its metatable.
4. Rules compile as text only, never bytecode, into an environment table that
   holds copies of what is left, so a rule cannot reach the real globals.
5. Every run is under a count hook that raises once the rule has used its
   instruction budget or its time budget.  A rule has no ``pcall`` and no
   coroutines, so it cannot catch that error and carry on.  The runtime's
   memory is capped too, which bounds the work any single library call can do
   between two hook checks.

``math.random`` is left out for a different reason: a rule is a pure function
of the moment it is given, so a dry run shows exactly what the clock will play.
"""
from __future__ import annotations

import threading
from collections.abc import Mapping
from typing import Any

import lupa.lua54 as lua54

INSTRUCTION_LIMIT = 100_000
TIME_LIMIT_S = 0.5
MEMORY_LIMIT_BYTES = 2 * 1024 * 1024

_BOOTSTRAP = r"""
local G = _G
local sethook, clock = debug.sethook, os.clock
local load, pcall, error, tostring = load, pcall, error, tostring

local keep = {
  assert = true, error = true, ipairs = true, next = true, pairs = true, select = true,
  tonumber = true, tostring = true, type = true, math = true, string = true, table = true,
}
local keep_in = {
  math = {
    abs = true, acos = true, asin = true, atan = true, ceil = true, cos = true, exp = true,
    floor = true, fmod = true, huge = true, log = true, max = true, maxinteger = true,
    min = true, mininteger = true, modf = true, pi = true, sin = true, sqrt = true,
    tan = true, tointeger = true, type = true, ult = true,
  },
  string = {byte = true, char = true, format = true, len = true, lower = true, sub = true, upper = true},
  table = {concat = true, insert = true, remove = true, sort = true, unpack = true},
}

-- The environment rules run in: copies, so a rule cannot alter the libraries
-- that strings and the next runtime call rely on.
local env = {}
for name in pairs(keep) do env[name] = G[name] end
for library, names in pairs(keep_in) do
  local real, copy = G[library], {}
  for name, value in pairs(real) do
    if names[name] then copy[name] = value else real[name] = nil end
  end
  env[library] = copy
end
for name in pairs(G) do
  if not keep[name] then G[name] = nil end
end

local STEP = 1000

local function run(instruction_limit, time_limit, fn, argument)
  local used, deadline = 0, clock() + time_limit
  sethook(function()
    used = used + STEP
    if used > instruction_limit then
      error("instruction limit of " .. instruction_limit .. " exceeded", 0)
    end
    if clock() > deadline then
      error("time limit of " .. time_limit .. " s exceeded", 0)
    end
  end, "", STEP)
  local ok, result = pcall(fn, argument)
  sethook()
  if ok then return true, result end
  return false, tostring(result)
end

local function compile(source, name)
  return load(source, "=" .. name, "t", env)
end

return {compile = compile, run = run}
"""


class LuaRuleError(Exception):
    """A rule failed to compile, failed while running, or ran past a limit."""


def _refuse_python(_obj: object, name: object, _is_setting: bool) -> str:
    raise AttributeError(f"rules have no access to Python objects ({name!r})")


def _is_function_expression(source: str) -> bool:
    """Whether the Lua text, past its leading comments, opens with ``function``."""
    rest = source.lstrip()
    while rest.startswith("--"):
        if rest.startswith("--[["):
            _, _, rest = rest.partition("]]")
        else:
            _, _, rest = rest.partition("\n")
        rest = rest.lstrip()
    return rest.startswith("function")


class LuaSandbox:
    """One stripped Lua runtime, shared by the rules of one soundscape."""

    def __init__(
        self,
        *,
        instruction_limit: int = INSTRUCTION_LIMIT,
        time_limit_s: float = TIME_LIMIT_S,
        memory_limit_bytes: int = MEMORY_LIMIT_BYTES,
    ) -> None:
        self.instruction_limit = instruction_limit
        self.time_limit_s = time_limit_s
        self._lua = lua54.LuaRuntime(
            register_eval=False,
            register_builtins=False,
            unpack_returned_tuples=True,
            attribute_filter=_refuse_python,
            max_memory=memory_limit_bytes,
        )
        bootstrap = self._lua.execute(_BOOTSTRAP)
        self._compile = bootstrap.compile
        self._run = bootstrap.run
        self._lock = threading.Lock()

    def function(self, source: str, name: str) -> LuaFunction:
        """Compile ``source`` and return the Lua function it evaluates to.

        ``source`` is either a function expression, ``function(t) ... end``, or
        a chunk that returns one, which leaves room for local helpers above it.
        Raises ``LuaRuleError`` for a syntax error, for bytecode, and for text
        that does not evaluate to a function.
        """
        chunk_source = f"return {source}" if _is_function_expression(source) else source
        with self._lock:
            compiled = self._compile(chunk_source, name)
            if isinstance(compiled, tuple):
                raise LuaRuleError(f"Lua syntax error: {compiled[1]}")
            function = self._guarded(compiled, None)
        if lua54.lua_type(function) != "function":
            found = lua54.lua_type(function) or type(function).__name__
            raise LuaRuleError(f"the Lua text must evaluate to a function, got {found}")
        return LuaFunction(self, function, name)

    def call(self, function: Any, fields: Mapping[str, Any]) -> Any:
        """Call a compiled function with a fresh Lua table holding ``fields``.

        The fields must be numbers, strings and booleans.  Anything else would
        reach Lua as a Python object, and is refused here.
        """
        for key, value in fields.items():
            if not isinstance(key, str) or not isinstance(value, (bool, int, float, str)):
                raise TypeError(f"a rule is given numbers and strings only, not {key!r}: {type(value).__name__}")
        with self._lock:
            return self._guarded(function, self._lua.table_from(dict(fields)))

    def _guarded(self, function: Any, argument: Any) -> Any:
        try:
            ok, result = self._run(self.instruction_limit, self.time_limit_s, function, argument)
        except Exception as error:  # lupa raises for failures outside the protected call
            raise LuaRuleError(f"{type(error).__name__}: {error}") from error
        if not ok:
            raise LuaRuleError(str(result))
        return result


class LuaFunction:
    """A compiled rule function, callable only through its sandbox."""

    def __init__(self, sandbox: LuaSandbox, function: Any, name: str) -> None:
        self._sandbox = sandbox
        self._function = function
        self.name = name

    def __call__(self, fields: Mapping[str, Any]) -> Any:
        return self._sandbox.call(self._function, fields)


def lua_kind(value: Any) -> str:
    """The Lua type of a value a rule returned, or the Python type's name."""
    return lua54.lua_type(value) or type(value).__name__
