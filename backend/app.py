# app.py - Main Flask application entrypoint.
# This is a JSON REST API only (the React app in /frontend is the UI).

from datetime import timedelta
import logging

from flask import Flask, jsonify, request
from flask_cors import CORS

from config import Config
from ml_model import detector
from blockchain import blockchain
from routes.auth import auth_bp
from routes.campaigns import campaigns_bp
from routes.donations import donations_bp
from routes.admin import admin_bp
from routes.notifications import notifications_bp
from routes.payments import payments_bp
import payment_gateway as pg

_logger = logging.getLogger("crowdshield.flask")
_INSECURE_SECRET_MARKERS = ("DEV-ONLY-INSECURE", "CHANGE-THIS", "REPLACE-WITH", "YOUR_")


def _allowed_origins() -> list[str]:
    return [o.strip().rstrip("/") for o in str(Config.FRONTEND_ORIGIN or "").split(",") if o.strip()]


def create_app():
    app = Flask(__name__)
    app.config.from_object(Config)
    app.secret_key = Config.SECRET_KEY

    if not Config.DEBUG and any(m in str(Config.SECRET_KEY).upper() for m in _INSECURE_SECRET_MARKERS):
        _logger.warning("SECRET_KEY is using a placeholder value in non-debug mode; set a strong random SECRET_KEY.")

    # Hardened session cookie flags (Secure active when FLASK_DEBUG=False behind HTTPS)
    app.config.update(
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=not Config.DEBUG,
        PERMANENT_SESSION_LIFETIME=timedelta(minutes=max(int(Config.JWT_EXPIRE_MINUTES), 1)),
    )

    allowed = _allowed_origins() or ["http://localhost:5173"]
    CORS(app, supports_credentials=True, origins=allowed)

    @app.before_request
    def _verify_origin_on_mutations():
        if request.method in ("POST", "PUT", "PATCH", "DELETE") and request.path != "/api/payments/webhook":
            origin = (request.headers.get("Origin") or "").strip().rstrip("/")
            if origin and origin not in allowed:
                return jsonify({"error": "Cross-origin request rejected by CSRF policy."}), 403
        return None

    app.register_blueprint(auth_bp)
    app.register_blueprint(campaigns_bp)
    app.register_blueprint(donations_bp)
    app.register_blueprint(admin_bp)
    app.register_blueprint(notifications_bp)
    app.register_blueprint(payments_bp)

    @app.route("/api/health")
    def health():
        gw = pg.get_gateway_status()
        return jsonify({
            "status": "ok",
            "service": "crowdfunding-api",
            "currency": Config.DEFAULT_CURRENCY,
            "payment_currency": Config.PAYMENT_CURRENCY,
            "usd_to_inr_rate": Config.USD_TO_INR_RATE,
            "payment_gateway": {
                "provider": gw["provider"],
                "sandbox": gw["sandbox"],
                "configured": gw["configured"],
                "webhook_configured": gw["webhook_configured"],
            },
            "pow_difficulty": Config.POW_DIFFICULTY,
            "ml": detector.get_status(),
            "blockchain_enabled": Config.BLOCKCHAIN_ENABLED,
            "blockchain_connected": blockchain.connected,
        })

    @app.errorhandler(404)
    def not_found(_err):
        return jsonify({"error": "Endpoint not found."}), 404

    @app.errorhandler(500)
    def server_error(_err):
        return jsonify({"error": "Internal server error."}), 500

    return app


app = create_app()

if __name__ == "__main__":
    app.run(debug=Config.DEBUG, port=5000)
