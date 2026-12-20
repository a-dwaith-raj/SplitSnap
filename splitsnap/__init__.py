from pathlib import Path
import secrets

from flask import Flask

from . import db


def create_app(config=None):
    app = Flask(__name__, instance_relative_config=True)
    app.config.from_mapping(DATABASE=str(Path(app.instance_path) / 'splitsnap.sqlite'),
                            SECRET_KEY=secrets.token_hex(32))
    if config:
        app.config.update(config)
    Path(app.config['DATABASE']).parent.mkdir(parents=True, exist_ok=True)
    db.init_app(app)
    with app.app_context():
        db.init_db()
    from .routes import bp
    app.register_blueprint(bp)
    return app
