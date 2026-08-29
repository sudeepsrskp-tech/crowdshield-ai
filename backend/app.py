# app.py - Main Flask application entrypoint.
# This is a JSON REST API only (the React app in /frontend is the UI).

from flask import Flask, jsonify
from flask_cors import CORS

from config import Config
from routes.auth import auth_bp
from routes.campaigns import campaigns_bp
from routes.donations import donations_bp
from routes.admin import admin_bp
from routes.notifications import notifications_bp


def create_app():
    app = Flask(__name__)
    app.config.from_object(Config)
    app.secret_key = Config.SECRET_KEY

    # Session cookie config for cross-origin dev (React on :5173, Flask on :5000)
    app.config.update(
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=False,  # set True in production behind HTTPS
    )

    CORS(app, supports_credentials=True, origins=[Config.FRONTEND_ORIGIN],)

    app.register_blueprint(auth_bp)
    app.register_blueprint(campaigns_bp)
    app.register_blueprint(donations_bp)
    app.register_blueprint(admin_bp)
    app.register_blueprint(notifications_bp)

    @app.route("/api/health")
    def health():
        return jsonify({"status": "ok", "service": "crowdfunding-api"})

    return app


app = create_app()

if __name__ == "__main__":
    app.run(debug=Config.DEBUG, port=5000)
