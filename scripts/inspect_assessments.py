# scripts/inspect_assessments.py
import asyncio, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from config.settings import settings
from storage.database import Database
import aiosqlite

async def main():
    db = Database(settings.db_path)
    await db.connect()
    cur = await db.conn.execute(
        "SELECT reason, model_used, COUNT(*) AS n FROM media_assessments GROUP BY reason, model_used"
    )
    for r in await cur.fetchall():
        print(f"  reason={r['reason']:<28} model={r['model_used']:<32} n={r['n']}")

    cur = await db.conn.execute(
        "SELECT media_id, usable, reason, substr(media_summary,1,80) AS summary, "
        "extracted_text FROM media_assessments"
    )
    print("\nPer-item:")
    for r in await cur.fetchall():
        print(f"  {r['media_id'][:12]}  usable={r['usable']}  reason={r['reason']}")
        print(f"    summary={r['summary']!r}")
        print(f"    ocr={r['extracted_text'][:60]!r}")
    await db.close()

asyncio.run(main())