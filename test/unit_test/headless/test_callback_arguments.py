"""How ``callback_function`` hands its parameters to the function it calls.

The documentation always described a dict with ``callback_param_method="args"``,
and the function then received the names of the parameters instead of the values.
"""
import pytest

from je_auto_control.utils.callback.callback_function_executor import CallbackFunctionExecutor


@pytest.fixture
def executor():
    built = CallbackFunctionExecutor()
    built.event_dict["AC_test_trigger"] = lambda: "result"
    return built


@pytest.mark.parametrize("method, param, expected", [
    ("kwargs", {"first": 1, "second": 2}, ((), {"first": 1, "second": 2})),
    ("args", {"first": 1, "second": 2}, ((1, 2), {})),
    ("args", [1, 2], ((1, 2), {})),
    ("args", {"test"}, (("test",), {})),
    ("kwargs", None, ((), {})),
])
def test_the_function_receives_the_values(executor, method, param, expected):
    calls = []
    result = executor.callback_function(
        "AC_test_trigger", lambda *args, **kwargs: calls.append((args, kwargs)), param,
        callback_param_method=method)
    assert result == "result"
    assert calls == [expected]
