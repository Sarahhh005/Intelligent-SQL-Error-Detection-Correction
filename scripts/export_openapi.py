"""Write the API's OpenAPI spec to web/openapi.json (the web app's types are generated from it).

    python scripts/export_openapi.py      then   cd web && npm run gen:api
"""
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
os.environ.setdefault("API_AUTO_MIGRATE", "false")
os.environ.setdefault("APP_DB_URL", "sqlite://")  # no file needed just to build the spec

from sql_agent.api.main import create_app  # noqa: E402
from sql_agent.api.db import Database  # noqa: E402

spec = create_app(Database(os.environ["APP_DB_URL"])).openapi()
out = ROOT / "web" / "openapi.json"
out.parent.mkdir(exist_ok=True)
# Always LF, so the file is byte-identical on Windows and on the Linux CI runner.
out.write_text(json.dumps(spec, indent=2) + "\n", encoding="utf-8", newline="\n")
print(f"wrote {out.relative_to(ROOT)} ({len(spec['paths'])} paths)")
