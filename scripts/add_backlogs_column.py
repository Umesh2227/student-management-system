"""
Small helper to add the `backlogs` column to the `student` table if missing.
Run this from the project root with the same Python interpreter used to run the app.

PowerShell example:
    python scripts/add_backlogs_column.py

This script uses the app's SQLAlchemy config, so it will connect to the same DB URI
configured in `main.py`. It will try to run an idempotent ALTER TABLE statement and
print the result.
"""
from sqlalchemy import text
import sys

# Ensure the app package path is on sys.path so we can import `main`
try:
    import os
    proj_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    if proj_root not in sys.path:
        sys.path.insert(0, proj_root)
    # import app and db from main
    from main import app, db
except Exception as e:
    print('Failed to import app from main.py:', e)
    sys.exit(2)

with app.app_context():
    conn = db.engine.connect()
    try:
        print('Checking for existing column `backlogs`...')
        res = conn.execute(text("SHOW COLUMNS FROM student LIKE 'backlogs'"))
        if res.fetchone():
            print('Column `backlogs` already exists. Nothing to do.')
        else:
            print('Adding column `backlogs` to student table...')
            try:
                conn.execute(text("ALTER TABLE student ADD COLUMN backlogs VARCHAR(200) NULL"))
                print('ALTER TABLE executed successfully.')
            except Exception as e:
                print('ALTER TABLE failed. You may not have sufficient DB privileges.')
                print('Run this SQL as a privileged MySQL user:')
                print("ALTER TABLE student ADD COLUMN backlogs VARCHAR(200) NULL;")
                print('Error details:', e)
    finally:
        try:
            conn.close()
        except Exception:
            pass

print('Done.')
