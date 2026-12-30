"""The environment is declared in one place, and a wrong value stops the server at startup.

Sixty variables were read with os.getenv across the backend and nothing listed them, so
the only way to learn what was configurable was to grep, and nothing checked a value:
AEGIS_TC_SRF_TIMEOUT_SEC=abc was an int() crash minutes into a generation a researcher was
waiting on, and a variable spelled wrong was silently the default.

The test that matters here is the last one. A hand-written list of variables is correct on
the day it is written and wrong a month later -- writing this one found thirteen variables
the first draft had missed, which is the same failure a month early. So the declaration is
checked against what the code actually reads, by reading it.
"""
import ast
import re
import pathlib

import pytest

from runtime.settings import ConfigurationIsWrong, Settings, check, documented

ROOT = pathlib.Path(__file__).resolve().parents[2]

# Read by something other than our own code, so a scan of our source will not find them.
READ_BY_A_DEPENDENCY = {
    # The OpenTelemetry SDK reads this itself when it builds an exporter; runtime/telemetry.py
    # documents it because it is the switch between "spans are dropped" and "spans are sent".
    "OTEL_EXPORTER_OTLP_ENDPOINT",
}

# Not ours to declare: the operating system's, or a library's, and we only pass them along.
NOT_OUR_CONFIGURATION = {"PATH"}


#: Our own variables are spelled this way and nothing else is. A name ending in an
#: underscore is a PREFIX that code builds a family of variables from -- the endpoint
#: pair `AMPILOT_ENDPOINT_<NAME>_BASE_URL` / `_API_KEY`, where <NAME> is chosen by the
#: deployment -- so there is no single name to declare and the prefix is not one.
OUR_NAME = re.compile(r"^(?:AMPILOT|AEGIS)_[A-Z0-9_]*[A-Z0-9]$")


def variables_the_code_reads() -> dict[str, set[str]]:
    """Every name this code reads from the environment, by either route it uses.

    The literal `os.getenv("X")` is the obvious one. The other is a name handed to a
    helper that does the getenv -- `setting("first_response_timeout",
    "AMPILOT_MODEL_FIRST_RESPONSE_TIMEOUT_SEC", 180, 600)` in `agent._timeouts`. Only
    the first was scanned, so four real deadline variables were read by the engine,
    settable by any deployment, and declared nowhere; this file passed the whole time,
    in BOTH directions, because a name it cannot see is neither read nor stale.

    Our variables all match OUR_NAME, and only arguments to a call are considered, so
    a name mentioned in a docstring or an error message is not mistaken for a read.
    """
    found: dict[str, set[str]] = {}
    # server.py sits at the root and is the entry point, so its three variables escaped a
    # scan that only walked these two trees. It is read as a file rather than a tree.
    sources = [source for directory in ("backend", "packages")
               for source in (ROOT / directory).rglob("*.py")
               if "__pycache__" not in source.parts and "tests" not in source.parts]
    # server.py is the entry point and sits at the root, so it was in neither tree. Its
    # HOST, PORT and PORT_SCAN_LIMIT were therefore read by code and declared nowhere:
    # PORT=abc got past every check and crashed on int() once the process was already up.
    sources.append(ROOT / "server.py")
    for source in sources:
        try:
            tree = ast.parse(source.read_text())
        except (SyntaxError, OSError):                  # not ours to parse; not ours to check
            continue
        for node in ast.walk(tree):
            name = _name_read_by(node)
            if name:
                found.setdefault(name, set()).add(str(source.relative_to(ROOT)))
            for name in _names_handed_to_a_call(node):
                found.setdefault(name, set()).add(str(source.relative_to(ROOT)))
            for name in _names_listed_as_data(node):
                found.setdefault(name, set()).add(str(source.relative_to(ROOT)))
    return found


def _names_handed_to_a_call(node):
    """Variable names passed as an argument, for the helpers that do the getenv."""
    if not isinstance(node, ast.Call):
        return
    for argument in list(node.args) + [keyword.value for keyword in node.keywords]:
        if (isinstance(argument, ast.Constant) and isinstance(argument.value, str)
                and OUR_NAME.match(argument.value)):
            yield argument.value


def _names_listed_as_data(node):
    """Variable names collected in a tuple, list or set, for code that loops over them.

    `REVIEWER_SOURCES = ("AEGIS_REVIEWER_MODEL", ...)` then `os.getenv(key)` reads all
    three, and neither of the two rules above can see it: the getenv takes a variable
    and nothing is passed to a call. Refactoring three literal getenv calls into that
    loop made three declared variables look unread, and the reverse guard said they
    should be deleted -- which would have deleted working configuration.

    Only a collection literal counts, so a name inside a docstring or an error message
    is still not mistaken for a read.
    """
    if not isinstance(node, (ast.Tuple, ast.List, ast.Set)):
        return
    for element in node.elts:
        if (isinstance(element, ast.Constant) and isinstance(element.value, str)
                and OUR_NAME.match(element.value)):
            yield element.value


def _name_read_by(node) -> str | None:
    if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
            and node.func.attr in ("getenv", "get") and node.args
            and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str)
            and ast.unparse(node.func.value) in ("os", "os.environ", "environ")):
        return node.args[0].value
    if (isinstance(node, ast.Subscript) and isinstance(node.value, ast.Attribute)
            and node.value.attr == "environ"
            and isinstance(node.slice, ast.Constant) and isinstance(node.slice.value, str)):
        return node.slice.value
    return None


def test_a_number_that_is_not_a_number_is_refused():
    with pytest.raises(ConfigurationIsWrong):
        check({"AEGIS_TC_SRF_TIMEOUT_SEC": "abc"})


def test_every_bad_value_is_reported_at_once():
    """Not the first one. Fixing a .env one line per restart is how a startup check becomes
    something people work around, and pydantic collects the whole set for free."""
    with pytest.raises(ConfigurationIsWrong) as refused:
        check({"AEGIS_TC_SRF_TIMEOUT_SEC": "abc",
               "AMPILOT_DAILY_TURNS": "-5",
               "AEGIS_LOG_LEVEL": "LOUD"})
    message = str(refused.value)
    assert "AEGIS_TC_SRF_TIMEOUT_SEC" in message
    assert "AMPILOT_DAILY_TURNS" in message
    assert "AEGIS_LOG_LEVEL" in message


def test_a_budget_cannot_be_negative():
    """0 means no cap, which is why this is ge=0 and not gt=0. A negative one would read as
    a cap already exceeded, and every turn would be refused."""
    assert check({"AMPILOT_DAILY_TURNS": "0"}).AMPILOT_DAILY_TURNS == 0
    with pytest.raises(ConfigurationIsWrong):
        check({"AMPILOT_DAILY_MODEL_REQUESTS": "-1"})


def test_a_timeout_cannot_be_zero():
    with pytest.raises(ConfigurationIsWrong):
        check({"AEGIS_LITERATURE_TIMEOUT": "0"})


def test_a_log_level_is_one_of_the_levels_and_case_does_not_matter():
    assert check({"AEGIS_LOG_LEVEL": "debug"}).AEGIS_LOG_LEVEL == "DEBUG"
    with pytest.raises(ConfigurationIsWrong):
        check({"AEGIS_LOG_LEVEL": "LOUD"})


def test_an_empty_environment_is_valid():
    """Every default is what the code assumed when the variable was absent, so a machine
    that sets nothing must pass -- otherwise this check breaks a working install."""
    check({})


def test_a_variable_the_check_does_not_know_is_ignored_rather_than_refused():
    """os.environ carries hundreds of names that are not ours. Refusing an unknown one
    would make the server refuse to start because of the shell."""
    assert check({"SOME_OTHER_PROGRAMS_VARIABLE": "1"}).AMPILOT_DAILY_TURNS == 0


def test_the_startup_check_reads_the_environment_it_is_given_and_nothing_else(monkeypatch):
    """Given a mapping it consults only that mapping. Otherwise a test asserting what an
    environment does would be answering about the machine it ran on."""
    monkeypatch.setenv("AMPILOT_DAILY_TURNS", "99")
    assert check({}).AMPILOT_DAILY_TURNS == 0
    assert check().AMPILOT_DAILY_TURNS == 99


def test_the_server_checks_the_configuration_at_startup():
    """A declaration nobody calls is a document. The point of the file is the refusal, and
    the refusal only happens if startup asks for it -- after the environment is whole, since
    server.py assembles it from .env, then .env.local, then anything explicit.

    Parsed, not grepped: the first version of this test searched the text for the call and
    passed just as well when the call was commented out.
    """
    startup = ast.parse((ROOT / "backend" / "server.py").read_text())
    called_at = [node.lineno for node in ast.walk(startup)
                 if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                 and node.func.id == "check_the_configuration"]
    assert called_at, "backend/server.py never calls the configuration check"

    env_local_at = [node.lineno for node in ast.walk(startup)
                    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                    and node.func.id == "load_dotenv"
                    and ".env.local" in ast.unparse(node)]
    assert env_local_at and min(called_at) > max(env_local_at), \
        "the check runs before the environment is whole"


def test_every_variable_says_what_it_is_for():
    undescribed = [name for name, _, description in documented() if not description.strip()]
    assert undescribed == []


def test_every_variable_the_code_reads_is_declared():
    """The one that keeps this file from rotting. Add an os.getenv and this fails until the
    variable is declared, which is the only way the list stays true."""
    undeclared = sorted(set(variables_the_code_reads())
                        - set(Settings.model_fields) - NOT_OUR_CONFIGURATION)
    sites = variables_the_code_reads()
    assert undeclared == [], "read but not declared in runtime/settings.py: " + ", ".join(
        f"{name} ({sorted(sites[name])[0]})" for name in undeclared)


def test_nothing_is_declared_that_the_code_no_longer_reads():
    """The other direction. A variable left in the declaration after its call site went away
    is documentation of something that does nothing."""
    stale = sorted(set(Settings.model_fields)
                   - set(variables_the_code_reads()) - READ_BY_A_DEPENDENCY)
    assert stale == [], "declared but nothing reads it: " + ", ".join(stale)
