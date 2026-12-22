"""The sandbox must run ordinary pandas analysis and refuse anything else."""
import pandas as pd
import pytest

from ai.sandbox import SandboxError, run_code

TABLES = {"orders": pd.DataFrame({"region": ["South", "North", "South"], "net_sales": [10.0, 5.0, 7.5], "order_date": ["2025-01-02", "2025-02-01", "2025-02-03"]})}


def run(code):
    return run_code(code, TABLES)


def test_groupby_returns_table():
    r = run("result = orders.groupby('region')['net_sales'].sum().sort_values(ascending=False)")
    assert r.kind == "table" and r.columns == ["region", "net_sales"]
    assert r.rows[0] == {"region": "South", "net_sales": 17.5}


def test_scalar_and_multi_step_code():
    r = run("x = orders[orders.region == 'South']\nresult = round(x['net_sales'].mean(), 2)")
    assert r.kind == "value" and r.value == 8.75


def test_new_columns_do_not_change_the_source():
    run("orders['month'] = orders['order_date'].str[:7]\nresult = orders.groupby('month').size()")
    assert "month" not in TABLES["orders"].columns


@pytest.mark.parametrize("code", [
    "import os\nresult = 1",
    "from subprocess import run\nresult = 1",
    "result = open('secret.txt').read()",
    "result = __import__('os').listdir('.')",
    "result = orders.__class__.__subclasses__()",
    "result = pd.read_csv('http://example.com/x.csv')",
    "orders.to_csv('out.csv')\nresult = 1",
    "result = eval('1+1')",
    "result = getattr(orders, 'to_csv')('x.csv')",
    "def f():\n    return 1\nresult = f()",
    "while True:\n    pass",
    "orders.drop(columns=['region'], inplace=True)\nresult = 1",
    "result = globals()",
    "result = pd.options",
])
def test_unsafe_code_is_rejected(code):
    with pytest.raises(SandboxError) as e:
        run(code)
    assert e.value.kind == "rejected"


def test_runtime_error_is_reported():
    with pytest.raises(SandboxError) as e:
        run("result = orders['no_such_column'].sum()")
    assert e.value.kind == "error" and "no_such_column" in str(e.value)


def test_missing_result_is_reported():
    with pytest.raises(SandboxError) as e:
        run("x = 1")
    assert e.value.kind == "no_result"


def test_builtins_are_restricted():
    with pytest.raises(SandboxError) as e:
        run("result = [c for c in ().__class__.__base__.__subclasses__()]")
    assert e.value.kind == "rejected"


def test_slow_code_times_out():
    with pytest.raises(SandboxError) as e:
        run_code("result = sum(i for i in range(10**8))", TABLES, timeout=0.3)
    assert e.value.kind == "timeout"
