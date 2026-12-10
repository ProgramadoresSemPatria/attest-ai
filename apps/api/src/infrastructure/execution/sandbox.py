import re
from typing import Any

import duckdb


class SandboxService:
    @staticmethod
    def execute_sql_challenge(dataset_payload: str, solution_code: str) -> dict[str, Any]:
        forbidden_keywords = [
            "drop",
            "delete",
            "update",
            "insert",
            "alter",
            "exec",
            "execute",
            "truncate",
            "copy",
            "attach",
            "detach",
        ]
        code_lower = solution_code.lower()

        for keyword in forbidden_keywords:
            if re.search(r"\b" + keyword + r"\b", code_lower):
                return {
                    "success": False,
                    "error": (
                        f"Forbidden operation or keyword detected: '{keyword}'. "
                        "Only read-only analytical queries are allowed."
                    ),
                    "result": None,
                    "technical_score": 0.0,
                }

        conn = duckdb.connect(database=":memory:", read_only=False)
        try:
            if dataset_payload.strip().startswith("{") or dataset_payload.strip().startswith("["):
                import json

                try:
                    data = json.loads(dataset_payload)
                    if isinstance(data, dict):
                        data = [data]
                    conn.execute(
                        "CREATE TABLE source_data AS SELECT * FROM read_json_auto(?)",
                        [dataset_payload],
                    )
                except Exception:
                    conn.execute("CREATE TABLE source_data (raw TEXT)")
                    conn.execute("INSERT INTO source_data VALUES (?)", [dataset_payload])
            else:
                import csv
                import io

                f = io.StringIO(dataset_payload.strip())
                reader = csv.reader(f)
                rows = list(reader)
                if len(rows) > 1:
                    conn.execute(
                        "CREATE TABLE source_data AS SELECT * FROM read_csv_auto(?, header=True)",
                        [dataset_payload.strip()],
                    )
                else:
                    conn.execute("CREATE TABLE source_data (raw TEXT)")
                    conn.execute("INSERT INTO source_data VALUES (?)", [dataset_payload.strip()])

            cursor = conn.execute(solution_code)
            result_df = cursor.fetchdf()
            records = result_df.to_dict(orient="records")

            return {
                "success": True,
                "error": None,
                "result": records,
                "technical_score": 100.0 if len(records) > 0 else 50.0,
            }
        except Exception as e:
            return {"success": False, "error": str(e), "result": None, "technical_score": 0.0}
        finally:
            conn.close()
