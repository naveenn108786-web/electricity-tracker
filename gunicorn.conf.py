"""gunicorn settings (used by the Dockerfile's CMD).

The two hooks keep Prometheus multiprocess metrics correct; see app/metrics.py.
"""
import glob
import os

# Render tells the app which port to listen on through $PORT; locally 5000.
bind = f"0.0.0.0:{os.environ.get('PORT') or '5000'}"
workers = int(os.environ.get("WEB_WORKERS") or "2")
timeout = 60
accesslog = "-"


def on_starting(server):
    """Clear metric files left by a previous run of this container."""
    path = os.environ.get("PROMETHEUS_MULTIPROC_DIR")
    if path:
        os.makedirs(path, exist_ok=True)
        for f in glob.glob(os.path.join(path, "*.db")):
            os.remove(f)


def child_exit(server, worker):
    """Tell prometheus_client a worker is gone so its live gauges are dropped."""
    if os.environ.get("PROMETHEUS_MULTIPROC_DIR"):
        from prometheus_client import multiprocess
        multiprocess.mark_process_dead(worker.pid)
