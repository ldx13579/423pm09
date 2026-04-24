from flask import Flask
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager
from flask_wtf.csrf import CSRFProtect
import os
import secrets
import logging
from dotenv import load_dotenv

load_dotenv()

def generate_secret_key():
    return secrets.token_hex(32)

def get_env_bool(key, default=False):
    value = os.environ.get(key)
    if value is None:
        return default
    return value.lower() in ('true', '1', 'yes', 'on')

def get_env_int(key, default):
    value = os.environ.get(key)
    if value is None:
        return default
    try:
        return int(value)
    except (ValueError, TypeError):
        return default

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

app = Flask(__name__)

FLASK_ENV = os.environ.get('FLASK_ENV', 'development')
IS_PRODUCTION = FLASK_ENV == 'production'

SECRET_KEY = os.environ.get('SECRET_KEY')
DEFAULT_SECRET_KEY = 'your-super-secret-key-change-this-in-production-32chars'

if not SECRET_KEY or SECRET_KEY == DEFAULT_SECRET_KEY:
    if IS_PRODUCTION:
        error_msg = """
        ╔══════════════════════════════════════════════════════════════╗
        ║                    🔐 安全配置错误！                           ║
        ╠══════════════════════════════════════════════════════════════╣
        ║  生产环境必须设置有效的 SECRET_KEY！                           ║
        ║                                                               ║
        ║  SECRET_KEY 用于加密：                                        ║
        ║  • 用户会话 (Session)                                          ║
        ║  • CSRF 令牌                                                   ║
        ║  • 其他安全相关数据                                            ║
        ║                                                               ║
        ║  如果泄露此密钥，攻击者可以：                                   ║
        ║  • 伪造任何用户的会话                                           ║
        ║  • 绕过 CSRF 保护                                              ║
        ║  • 完全控制用户账户                                             ║
        ║                                                               ║
        ║  生成安全密钥的方法：                                           ║
        ║  python -c "import secrets; print(secrets.token_hex(32))"  ║
        ║                                                               ║
        ║  配置方式：                                                    ║
        ║  1. 复制 .env.example 为 .env                                 ║
        ║  2. 修改 .env 中的 SECRET_KEY                                  ║
        ║  3. 或者设置环境变量 export SECRET_KEY=你的密钥               ║
        ╚══════════════════════════════════════════════════════════════╝
        """
        logger.critical(error_msg)
        raise ValueError("SECRET_KEY must be set in production environment!")
    else:
        SECRET_KEY = generate_secret_key()
        logger.warning("""
        ╔══════════════════════════════════════════════════════════════╗
        ║                    ⚠️  开发模式警告                            ║
        ╠══════════════════════════════════════════════════════════════╣
        ║  SECRET_KEY 未设置或使用默认值！                               ║
        ║  已为您生成临时密钥用于开发测试。                               ║
        ║                                                               ║
        ║  注意：每次重启服务器密钥都会变化！                            ║
        ║  这会导致：                                                    ║
        ║  • 用户会话失效                                                ║
        ║  • CSRF 令牌失效                                               ║
        ║                                                               ║
        ║  生产环境部署前请：                                            ║
        ║  1. 复制 .env.example 为 .env                                 ║
        ║  2. 生成并设置安全的 SECRET_KEY                                ║
        ╚══════════════════════════════════════════════════════════════╝
        """)

app.config['SECRET_KEY'] = SECRET_KEY

DATABASE_URI = os.environ.get('DATABASE_URI', 'sqlite:///campus_express.db')
app.config['SQLALCHEMY_DATABASE_URI'] = DATABASE_URI
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

pool_size = get_env_int('SQLALCHEMY_POOL_SIZE', 10)
pool_recycle = get_env_int('SQLALCHEMY_POOL_RECYCLE', 3600)

app.config['SQLALCHEMY_ENGINE_OPTIONS'] = {
    'pool_pre_ping': True,
    'pool_recycle': pool_recycle,
    'pool_size': pool_size,
}

app.config['UPLOAD_FOLDER'] = os.environ.get('UPLOAD_FOLDER', 'uploads')
app.config['MAX_CONTENT_LENGTH'] = get_env_int('MAX_CONTENT_LENGTH', 16 * 1024 * 1024)

app.config['MIN_PASSWORD_LENGTH'] = get_env_int('MIN_PASSWORD_LENGTH', 6)

app.config['MAIL_SERVER'] = os.environ.get('MAIL_SERVER')
app.config['MAIL_PORT'] = get_env_int('MAIL_PORT', 587)
app.config['MAIL_USE_TLS'] = get_env_bool('MAIL_USE_TLS', True)
app.config['MAIL_USE_SSL'] = get_env_bool('MAIL_USE_SSL', False)
app.config['MAIL_USERNAME'] = os.environ.get('MAIL_USERNAME')
app.config['MAIL_PASSWORD'] = os.environ.get('MAIL_PASSWORD')
app.config['MAIL_DEFAULT_SENDER'] = os.environ.get('MAIL_DEFAULT_SENDER')

if IS_PRODUCTION:
    app.config['SESSION_COOKIE_SECURE'] = get_env_bool('SESSION_COOKIE_SECURE', True)
    app.config['SESSION_COOKIE_HTTPONLY'] = get_env_bool('SESSION_COOKIE_HTTPONLY', True)
    
    samesite = os.environ.get('SESSION_COOKIE_SAMESITE', 'Lax')
    app.config['SESSION_COOKIE_SAMESITE'] = samesite if samesite in ['Strict', 'Lax', 'None'] else 'Lax'
    
    app.config['PERMANENT_SESSION_LIFETIME'] = 86400
else:
    app.config['SESSION_COOKIE_SECURE'] = False
    app.config['SESSION_COOKIE_HTTPONLY'] = True
    app.config['SESSION_COOKIE_SAMESITE'] = 'Lax'

app.config['MAX_REGISTRATIONS_PER_IP_PER_HOUR'] = get_env_int(
    'MAX_REGISTRATIONS_PER_IP_PER_HOUR', 5
)
app.config['REGISTRATION_TOKEN_EXPIRE_SECONDS'] = get_env_int(
    'REGISTRATION_TOKEN_EXPIRE_SECONDS', 300
)

csrf = CSRFProtect(app)

if IS_PRODUCTION:
    app.config['WTF_CSRF_TIME_LIMIT'] = 3600
    app.config['WTF_CSRF_SSL_STRICT'] = True

if not os.path.exists(app.config['UPLOAD_FOLDER']):
    os.makedirs(app.config['UPLOAD_FOLDER'], mode=0o750)
    logger.info(f"Created upload directory: {app.config['UPLOAD_FOLDER']}")

db = SQLAlchemy(app)
login_manager = LoginManager(app)
login_manager.login_view = 'login'
login_manager.login_message_category = 'warning'
login_manager.session_protection = 'strong' if IS_PRODUCTION else 'basic'

from models import User
from routes import *

@login_manager.user_loader
def load_user(user_id):
    return User.query.get(int(user_id))

@app.before_first_request
def initialize_database():
    db.create_all()
    logger.info("Database initialized")

def print_startup_info():
    logger.info("=" * 60)
    logger.info("🚀 校园快递代取系统启动中...")
    logger.info("=" * 60)
    logger.info(f"环境: {FLASK_ENV}")
    logger.info(f"调试模式: {get_env_bool('FLASK_DEBUG', False)}")
    logger.info(f"监听端口: {get_env_int('PORT', 5000)}")
    logger.info(f"数据库: {DATABASE_URI.split('://')[0]}")
    
    if SECRET_KEY == DEFAULT_SECRET_KEY or not SECRET_KEY:
        logger.warning("⚠️  SECRET_KEY 使用默认值或未设置！")
    else:
        logger.info("✅ SECRET_KEY 已配置")
    
    if IS_PRODUCTION:
        logger.info("✅ 生产环境安全配置已启用")
        logger.info(f"   - SESSION_COOKIE_SECURE: {app.config.get('SESSION_COOKIE_SECURE')}")
        logger.info(f"   - SESSION_COOKIE_HTTPONLY: {app.config.get('SESSION_COOKIE_HTTPONLY')}")
        logger.info(f"   - SESSION_COOKIE_SAMESITE: {app.config.get('SESSION_COOKIE_SAMESITE')}")
    else:
        logger.warning("⚠️  开发模式 - 部分安全功能已禁用")
    
    logger.info("=" * 60)

if __name__ == '__main__':
    with app.app_context():
        db.create_all()
    
    print_startup_info()
    
    port = get_env_int('PORT', 5000)
    debug = get_env_bool('FLASK_DEBUG', False)
    host = os.environ.get('HOST', '0.0.0.0')
    
    if IS_PRODUCTION and debug:
        logger.warning("⚠️  生产环境不建议开启调试模式！")
    
    app.run(debug=debug, port=port, host=host)
