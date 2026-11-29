"""The Lua sandbox lets a rule do arithmetic and nothing else.

Tier: testbed.  Every escape below is a real one: the last-but-one test runs a
few of the same scripts in an unstripped lupa runtime and they succeed there.
Inside the sandbox each fails with a Lua error, which the soundscape turns
into "play the slots with no rule applied" (``test_soundscape.py``).
"""
from __future__ import annotations

import time
from pathlib import Path

import lupa.lua54 as lua54
import pytest

from schedule_zero_testbed.lua_rules import (
    INSTRUCTION_LIMIT,
    LuaRuleError,
    LuaSandbox,
    lua_kind,
)

# What a rule is left with.  Anything else appearing here is a hole.
GLOBALS = {"assert", "error", "ipairs", "math", "next", "pairs", "select", "string", "table", "tonumber", "tostring", "type"}
STRING = {"byte", "char", "format", "len", "lower", "sub", "upper"}
TABLE = {"concat", "insert", "remove", "sort", "unpack"}
MATH = {
    "abs", "acos", "asin", "atan", "ceil", "cos", "exp", "floor", "fmod", "huge", "log", "max", "maxinteger",
    "min", "mininteger", "modf", "pi", "sin", "sqrt", "tan", "tointeger", "type", "ult",
}  # fmt: skip

# name: the body of a rule that tries one way out.
ESCAPES = {
    "io.open": "return io.open('/etc/passwd'):read('a')",
    "io.popen": "return io.popen('id'):read('a')",
    "io.lines": "for line in io.lines('/etc/passwd') do return line end",
    "os.execute": "return os.execute('true')",
    "os.getenv": "return os.getenv('HOME')",
    "os.remove": "return os.remove('/nonexistent')",
    "os.exit": "os.exit(3)",
    "os.time": "return os.time()",
    "require": "return require('os').getenv('HOME')",
    "package.loaded": "return package.loaded.os.getenv('HOME')",
    "package.loadlib": "return package.loadlib('libc.so.6', 'system')",
    "package.searchers": "return package.searchers[2]('os')",
    "debug.getregistry": "return debug.getregistry()",
    "debug.getinfo": "return debug.getinfo(1)",
    "debug.sethook": "debug.sethook() while true do end",
    "debug.getupvalue": "return debug.getupvalue(tostring, 1)",
    "load": "return load('return os')()",
    "loadstring": "return loadstring('return os')()",
    "loadfile": "return loadfile('/etc/passwd')",
    "dofile": "return dofile('/etc/passwd')",
    "python.eval": "return python.eval('__import__(\"os\").getcwd()')",
    "python.builtins": "return python.builtins.open('/etc/passwd')",
    "python.as_attrgetter": "return python.as_attrgetter(t)",
    "getmetatable": "return getmetatable('').__index.rep",
    "setmetatable": "return setmetatable({}, {__index = function() return 1 end}).x",
    "rawget": "return rawget(_ENV, 'os')",
    "rawset": "rawset(_ENV, 'x', 1)",
    "_G": "return _G.os.getenv('HOME')",
    "_ENV": "return _ENV.os.getenv('HOME')",
    "string.dump": "return string.dump(function() end)",
    "string.dump as a method": "return ('x').dump(function() end)",
    "string.rep": "return string.rep('x', 2^30)",
    "string.rep as a method": "return ('x'):rep(2^30)",
    "string.gsub": "return ('aaaa'):gsub('a*', '')",
    "string.find": "return ('aaaa'):find('(a*)*b')",
    "string.match": "return string.match('a', 'a')",
    "string.pack": "return string.pack('i', 1)",
    "coroutine": "return coroutine.wrap(function() return 1 end)()",
    "pcall": "return pcall(function() while true do end end)",
    "xpcall": "return xpcall(error, tostring)",
    "collectgarbage": "return collectgarbage('stop')",
    "print": "print('to the terminal')",
    "utf8": "return utf8.char(65)",
    "warn": "warn('@on')",
    "math.random": "return math.random()",
    "math.randomseed": "math.randomseed(1)",
    "table.move": "return table.move({1}, 1, 2^40, 1)",
}


def rule(body: str) -> str:
    return f"function(t)\n{body}\nend"


@pytest.fixture
def sandbox() -> LuaSandbox:
    return LuaSandbox()


def test_a_rule_does_arithmetic_on_the_fields_it_is_given(sandbox: LuaSandbox) -> None:
    function = sandbox.function(rule("return t.year * 2 + t.hour // 5 + #t.event"), "sum")
    assert function({"year": 2026, "hour": 13, "event": "hour"}) == 4058


@pytest.mark.parametrize("name", sorted(ESCAPES))
def test_every_way_out_is_closed(sandbox: LuaSandbox, name: str) -> None:
    function = sandbox.function(rule(ESCAPES[name]), name)

    with pytest.raises(LuaRuleError, match="nil value"):
        function({"year": 2026})

    # The attempt left the sandbox working.
    assert sandbox.function(rule("return t.year + 1"), "after")({"year": 2026}) == 2027


def test_the_environment_holds_exactly_the_short_list(sandbox: LuaSandbox) -> None:
    listing = rule(
        """
        local function names(source)
          local found = {}
          for name in pairs(source) do found[#found + 1] = name end
          table.sort(found)
          return table.concat(found, " ")
        end
        return {globals = names(_ENV), string = names(string), table = names(table), math = names(math)}
        """
    )
    seen = sandbox.function(listing, "listing")({})

    assert set(seen["globals"].split()) == GLOBALS
    assert set(seen["string"].split()) == STRING
    assert set(seen["table"].split()) == TABLE
    assert set(seen["math"].split()) == MATH


def test_the_real_globals_are_stripped_too(sandbox: LuaSandbox) -> None:
    """A rule runs in a copy, and what the copy was made from is stripped as well.

    Strings reach the string library through their metatable, not through the
    environment, so the real table is the one that matters for them.
    """
    real = sandbox._lua.globals()  # looking behind the sandbox is the point

    assert set(real.keys()) == GLOBALS
    assert set(real.string.keys()) == STRING
    assert set(real.table.keys()) == TABLE
    assert set(real.math.keys()) == MATH


def test_a_rule_cannot_change_a_library_for_the_next_rule(sandbox: LuaSandbox) -> None:
    sandbox.function(rule("string.upper = nil math.floor = nil"), "vandal")({})

    # The environment's copy is shared by one file's rules and can be damaged;
    # the library behind every string cannot.
    assert sandbox.function(rule("return ('abc'):upper()"), "method")({}) == "ABC"


def test_a_rule_gets_a_fresh_table_every_time(sandbox: LuaSandbox) -> None:
    function = sandbox.function(rule("local seen = t.mark t.mark = 'left behind' return seen"), "marker")

    assert function({"year": 2026}) is None
    assert function({"year": 2026}) is None


class Leak:
    secret = "found"


@pytest.mark.parametrize("value", [Leak(), Leak, len, [1, 2], {"a": 1}, None, b"bytes"])
def test_a_rule_is_never_handed_a_python_object(sandbox: LuaSandbox, value: object) -> None:
    function = sandbox.function(rule("return t.leak"), "leak")

    with pytest.raises(TypeError, match="numbers and strings only"):
        function({"leak": value})


@pytest.mark.parametrize("attempt", ["return t.secret", "return t.__class__.__name__", "t.secret = 'changed'"])
def test_a_python_object_that_leaked_anyway_gives_up_no_attribute(sandbox: LuaSandbox, attempt: str) -> None:
    """The second line of defence, reached here by going round ``call``."""
    function = sandbox.function(rule(attempt), "leak")
    leak = Leak()

    with pytest.raises(LuaRuleError, match="no access to Python objects"):
        sandbox._guarded(function._function, leak)

    assert leak.secret == "found"


def test_an_endless_loop_is_stopped_by_the_instruction_limit(sandbox: LuaSandbox) -> None:
    function = sandbox.function(rule("while true do end"), "loop")
    started = time.monotonic()

    with pytest.raises(LuaRuleError, match=f"instruction limit of {INSTRUCTION_LIMIT} exceeded"):
        function({})

    assert time.monotonic() - started < 2
    assert sandbox.function(rule("return 1"), "after")({}) == 1


def test_endless_recursion_is_stopped(sandbox: LuaSandbox) -> None:
    function = sandbox.function("local function again(n) return again(n + 1) + 1 end\nreturn function(t) return again(1) end", "deep")

    with pytest.raises(LuaRuleError, match="stack overflow|not enough memory|instruction limit"):
        function({})

    assert sandbox.function(rule("return 1"), "after")({}) == 1


def test_a_loop_while_the_rule_text_loads_is_stopped_too(sandbox: LuaSandbox) -> None:
    with pytest.raises(LuaRuleError, match="instruction limit"):
        sandbox.function("while true do end\nreturn function(t) end", "loads forever")


def test_slow_library_calls_are_stopped_by_the_time_limit() -> None:
    """Few instructions, each a long library call: the clock stops this one."""
    sandbox = LuaSandbox(instruction_limit=10**12, time_limit_s=0.2)
    function = sandbox.function(
        rule("local s = 'x' for i = 1, 16 do s = s .. s end local n = 0 while true do n = n + #s:upper() end"), "slow"
    )
    started = time.monotonic()

    with pytest.raises(LuaRuleError, match="time limit of 0.2 s exceeded"):
        function({})

    assert time.monotonic() - started < 2


@pytest.mark.parametrize(
    "body",
    [
        "local s = 'x' while true do s = s .. s end",
        "local hoard = {} while true do hoard[#hoard + 1] = {} end",
        "local hoard = {} for i = 1, 1e9 do hoard[i] = ('%d'):format(i) end",
    ],
)
def test_memory_is_capped(sandbox: LuaSandbox, body: str) -> None:
    function = sandbox.function(rule(body), "hoard")
    started = time.monotonic()

    with pytest.raises(LuaRuleError, match="not enough memory|instruction limit"):
        function({})

    assert time.monotonic() - started < 2
    assert sandbox.function(rule("return 1"), "after")({}) == 1


def test_a_rule_may_be_a_function_or_a_chunk_that_returns_one(sandbox: LuaSandbox) -> None:
    expression = sandbox.function("-- a comment first\n--[[ and a long\n one ]]\nfunction(t) return t.hour + 1 end", "expression")
    chunk = sandbox.function("local function twice(n) return n * 2 end\nreturn function(t) return twice(t.hour) end", "chunk")

    assert expression({"hour": 4}) == 5
    assert chunk({"hour": 4}) == 8


@pytest.mark.parametrize(
    ("source", "message"),
    [
        ("function(t) return 1 +", "Lua syntax error: broken:1:"),
        ("function(t)\n  return t.hour +\nend", "Lua syntax error: broken:3:"),
        ("return 5", "must evaluate to a function, got int"),
        ("local x = 1", "must evaluate to a function"),
        ("\x1bLua\x54\x00", "Lua syntax error: attempt to load a binary chunk"),
        ("error('at load')", "at load"),
    ],
)
def test_text_that_is_not_a_function_is_refused_when_loaded(sandbox: LuaSandbox, source: str, message: str) -> None:
    with pytest.raises(LuaRuleError) as raised:
        sandbox.function(source, "broken")

    assert message in str(raised.value)


def test_an_error_names_the_rule_and_the_line(sandbox: LuaSandbox) -> None:
    function = sandbox.function("function(t)\n  local x = 1\n  return x.y.z\nend", "dawn-chorus")

    with pytest.raises(LuaRuleError, match="dawn-chorus:3: attempt to index a number value"):
        function({})


def test_the_same_scripts_do_escape_from_an_unstripped_runtime(tmp_path: Path) -> None:
    """The escapes above are real: plain lupa lets each of these through."""
    secret = tmp_path / "secret.txt"
    secret.write_text("readable", encoding="utf-8")
    plain = lua54.LuaRuntime(unpack_returned_tuples=True)

    assert plain.eval(f"io.open('{secret}'):read('a')") == "readable"
    assert plain.eval("os.getenv('PATH')")
    assert plain.eval("python.eval('1 + 1')") == 2
    assert plain.eval("load('return 6 * 7')()") == 42
    assert plain.eval("require('os') == os") is True
    assert plain.eval("('x'):rep(3)") == "xxx"


def test_lua_kind_names_what_a_rule_returned(sandbox: LuaSandbox) -> None:
    returned = sandbox.function(rule("return {table = {}, func = function() end, number = 1.5, text = 'x', flag = true}"), "kinds")({})

    assert {key: lua_kind(value) for key, value in returned.items()} == {
        "table": "table",
        "func": "function",
        "number": "float",
        "text": "str",
        "flag": "bool",
    }
