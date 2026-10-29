@echo off
set PY=C:\Users\Jack.Lightner\AppData\Local\Programs\Python\Python313\python.exe
cd /d "%~dp0"
"%PY%" app\test_db.py && "%PY%" app\test_migration.py && "%PY%" app\test_feeds.py && "%PY%" app\test_klaviyo.py &&"%PY%" app\test_campaigns.py && "%PY%" app\test_snapshot.py && "%PY%" app\test_snapshot_page.py && "%PY%" app\test_snapshot_links.py && "%PY%" app\test_notebook.py && "%PY%" app\test_changelog.py &&"%PY%" app\test_wrapup.py && "%PY%" app\test_weekly_schedule.py && "%PY%" app\test_growth.py &&"%PY%" app\test_backup.py &&"%PY%" app\test_api.py && "%PY%" app\test_mcp.py && "%PY%" app\test_web.py
