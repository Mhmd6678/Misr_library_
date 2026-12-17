"""Entry point for browser-hosted Python platforms."""
import os

from library import create_app


data_dir = os.path.join(os.getcwd(), ".data")
os.makedirs(data_dir, exist_ok=True)
os.environ.setdefault("LIBRARY_INSTANCE_PATH", data_dir)

app = create_app()


if __name__ == "__main__":
    from waitress import serve

    serve(app, host="0.0.0.0", port=int(os.environ.get("PORT", "5000")), threads=4)
