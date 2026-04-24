from flask import Flask
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager
from flask_wtf.csrf import CSRFProtect
import os
import secrets
from dotenv import load_dotenv

load_dotenv()

def generate_secret_key():
    return secrets.token_hex(32)

app = Flask(__name__)

SECRET_KEY = os.environ.get('SECRET_KEY')
if not SECRET_KEY or SECRET_KEY == 'your-super-secret-key-change-this-in-production-32chars':
    if os.environ.get('FLASK_ENV') == 'production':
        raise ValueError(
            "SECRET_KEY must be set in production environment! "
            "Please set it in your .env file or environment variables."
        )
    else:
        SECRET_KEY = generate_secret_key()
        app.logger.warning(
            "WARNING: SECRET_KEY not set or using default value. "
            "A temporary key has been generated for development. "
            "Please set SECRET_KEY in your .env file for production."
        )

app.config['SECRET_KEY'] = SECRET_KEY

DATABASE_URI = os.environ.get('DATABASE_URI', 'sqlite:///campus_express.db')
app.config['SQLALCHEMY_DATABASE_URI'] = DATABASE_URI
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
app.config['SQLALCHEMY_ENGINE_OPTIONS'] = {
    'pool_pre_ping': True,
    'pool_recycle': 3600,
}

app.config['UPLOAD_FOLDER'] = os.environ.get('UPLOAD_FOLDER', 'uploads')
app.config['MAX_CONTENT_LENGTH'] = int(os.environ.get('MAX_CONTENT_LENGTH', 16 * 1024 * 1024))

app.config['MIN_PASSWORD_LENGTH'] = int(os.environ.get('MIN_PASSWORD_LENGTH', 6))

app.config['MAIL_SERVER'] = os.environ.get('MAIL_SERVER')
app.config['MAIL_PORT'] = int(os.environ.get('MAIL_PORT', 587))
app.config['MAIL_USE_TLS'] = os.environ.get('MAIL_USE_TLS', 'True').lower() == 'true'
app.config['MAIL_USERNAME'] = os.environ.get('MAIL_USERNAME')
app.config['MAIL_PASSWORD'] = os.environ.get('MAIL_PASSWORD')
app.config['MAIL_DEFAULT_SENDER'] = os.environ.get('MAIL_DEFAULT_SENDER')

csrf = CSRFProtect(app)

if not os.path.exists(app.config['UPLOAD_FOLDER']):
    os.makedirs(app.config['UPLOAD_FOLDER'])

db = SQLAlchemy(app)
login_manager = LoginManager(app)
login_manager.login_view = 'login'
login_manager.login_message_category = 'warning'

from models import User
from routes import *

@login_manager.user_loader
def load_user(user_id):
    return User.query.get(int(user_id))

@app.before_first_request
def initialize_database():
    db.create_all()

if __name__ == '__main__':
    with app.app_context():
        db.create_all()
    
    port = int(os.environ.get('PORT', 5000))
    debug = os.environ.get('FLASK_DEBUG', 'False').lower() == 'true'
    
    app.logger.info(f"Starting server on port {port}...")
    app.logger.info(f"Debug mode: {debug}")
    
    app.run(debug=debug, port=port, host='0.0.0.0')
