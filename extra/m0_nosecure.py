"""Review-only: run the original Mem0 driver, but with SQLite secure_delete turned OFF on every connection
(the python:3.12-slim SQLite is compiled with SECURE_DELETE, which zeroes deleted rows; many other builds do not)."""
import runpy, sqlite3, sys
_orig = sqlite3.connect
def connect(*a, **k):
    c = _orig(*a, **k)
    c.execute("PRAGMA secure_delete=OFF")
    return c
sqlite3.connect = connect
sys.argv = ["/work/mem0/driver.py"] + sys.argv[1:]
runpy.run_path("/work/mem0/driver.py", run_name="__main__")
