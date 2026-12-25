# app.py - Main Flask application entrypoint.
# This is a JSON REST API only (the React app in /frontend is the UI).

from flask import Flask, jsonify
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


def create_app():
    app = Flask(__name__)
    app.config.from_object(Config)
    app.secret_key = Config.SECRET_KEY

    # Session cookie config for cross-origin dev (React on :5173, Flask on :5000)
    app.config.update(
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=False,  # set True in production behind HTTPS
    )

    CORS(app, supports_credentials=True, origins=[Config.FRONTEND_ORIGIN])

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
