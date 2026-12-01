web: sh -c "python sync_excel.py --google-sheets || true; exec gunicorn -w 2 --timeout 120 -b 0.0.0.0:${PORT:-8000} app:app"
