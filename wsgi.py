from app import create_app

app = create_app()

if __name__ == "__main__":
    # Local development only (production runs gunicorn; see gunicorn.conf.py).
    import os
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", "5000")),
            debug=os.environ.get("FLASK_DEBUG") == "1")
