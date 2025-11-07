"""
Small helper to check/add `usn` and `prev_sem_result` columns on the `student` table.
Run this from the project root with the same Python environment used to run the app:

    python scripts/ensure_student_columns.py

If the script cannot add columns (for example, due to DB permissions), it will print the SQL you should
run manually in your MySQL client (Workbench, phpMyAdmin, mysql CLI, etc.).
"""

from main import app, db, ensure_student_columns
from sqlalchemy import text

with app.app_context():
    # Print current columns
    try:
        conn = db.engine.connect()
        cols = conn.execute(text("SHOW COLUMNS FROM student")).fetchall()
        print("Current columns in `student` table:")
        for c in cols:
            # Row tuples differ by driver; attempt to print first element
            try:
                print(" -", c[0])
            except Exception:
                print(" -", c)
    except Exception as e:
        print("Could not inspect `student` table:", e)
    finally:
        try:
            conn.close()
        except Exception:
            pass

    ok = ensure_student_columns()
    if ok:
        print("OK: `usn` and `prev_sem_result` exist or were added successfully.")
    else:
        print("FAILED: Could not add the columns automatically. Please run the following SQL as a user with ALTER privileges:")
        print("ALTER TABLE student ADD COLUMN usn VARCHAR(50) NULL;")
        print("ALTER TABLE student ADD COLUMN prev_sem_result VARCHAR(10) NULL;")

    print("Done.")
