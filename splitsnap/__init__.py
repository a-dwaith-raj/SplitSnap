import os
from datetime import timedelta
from pathlib import Path
import secrets

from flask import Flask, render_template
from flask_wtf.csrf import CSRFError, CSRFProtect

from . import db

csrf = CSRFProtect()


def create_app(config=None):
    app = Flask(__name__, instance_relative_config=True)
    production = os.environ.get('SPLITSNAP_ENV') == 'production'
    app.config.from_mapping(DATABASE=str(Path(app.instance_path) / 'splitsnap.sqlite'),
                            SECRET_KEY=os.environ.get('SPLITSNAP_SECRET_KEY'),
                            SESSION_COOKIE_HTTPONLY=True,
                            SESSION_COOKIE_SAMESITE='Lax',
                            SESSION_COOKIE_SECURE=production,
                            PERMANENT_SESSION_LIFETIME=timedelta(hours=12),
                            RATELIMIT_STORAGE_URI='memory://',
                            MAX_CONTENT_LENGTH=64 * 1024,  # every form here is small
                            TRUSTED_HOSTS=[h.strip() for h in os.environ.get('SPLITSNAP_TRUSTED_HOSTS', '').split(',')
                                           if h.strip()] or None)
    if config:
        app.config.update(config)
    if production and len(app.config['SECRET_KEY'] or '') < 32:
        raise RuntimeError('Set SPLITSNAP_SECRET_KEY to a random value of at least 32 characters.')
    # Local use only: a temporary key signs everyone out on restart.
    app.config['SECRET_KEY'] = app.config['SECRET_KEY'] or secrets.token_hex(32)
    Path(app.config['DATABASE']).parent.mkdir(parents=True, exist_ok=True)
    db.init_app(app)
    with app.app_context():
        db.init_db()

    from . import access, auth, cli, invites
    from .routes import bp
    csrf.init_app(app)
    auth.limiter.init_app(app)
    app.register_blueprint(auth.bp)
    app.before_request(access.require_membership)  # after the session is loaded
    app.register_blueprint(cli.bp)
    app.register_blueprint(invites.bp)
    app.register_blueprint(bp)

    def error_page(status, title, message):
        return render_template('error.html', title=title, message=message), status

    app.register_error_handler(403, lambda _e: error_page(
        403, 'Not allowed', 'Only a group admin, or the people involved, can do that.'))
    app.register_error_handler(404, lambda _e: error_page(
        404, 'Page not found', 'This page does not exist or you do not have access to it.'))
    app.register_error_handler(CSRFError, lambda _e: error_page(
        400, 'Form expired', 'Go back, reload the page and try again.'))
    app.register_error_handler(413, lambda _e: error_page(
        413, 'Request too large', 'Shorten what you entered and try again.'))
    app.register_error_handler(429, lambda _e: error_page(
        429, 'Too many attempts', 'Wait a few minutes, then try again.'))

    @app.after_request
    def security_headers(response):
        response.headers['X-Content-Type-Options'] = 'nosniff'
        response.headers['X-Frame-Options'] = 'DENY'
        response.headers['Referrer-Policy'] = 'same-origin'
        response.headers['Content-Security-Policy'] = (
            "default-src 'self'; object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'")
        if production:
            response.headers['Strict-Transport-Security'] = 'max-age=31536000'
        if response.mimetype == 'text/html':
            response.headers['Cache-Control'] = 'no-store'
        return response

    return app
