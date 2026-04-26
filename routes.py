from flask import render_template, request, redirect, url_for, flash, jsonify, session
from flask_login import login_user, logout_user, login_required, current_user
from werkzeug.utils import secure_filename
from datetime import datetime, timedelta
import os
import re
import secrets
import hashlib
from threading import Lock
from sqlalchemy.exc import IntegrityError
from app import app, db
from models import User, Order, OrderPhoto, OrderStatusHistory, Notification
from models import GroupOrder, StoragePoint, PickupCode
from utils import RewardCalculator, NotificationService, CreditSystem

ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'gif'}

TIME_SLOTS = [
    {'id': 'morning', 'label': '上午 (08:00-12:00)', 'start': '08:00', 'end': '12:00'},
    {'id': 'noon', 'label': '中午 (12:00-14:00)', 'start': '12:00', 'end': '14:00'},
    {'id': 'afternoon', 'label': '下午 (14:00-18:00)', 'start': '14:00', 'end': '18:00'},
    {'id': 'evening', 'label': '晚上 (18:00-22:00)', 'start': '18:00', 'end': '22:00'},
]

PICKUP_POINTS = [
    '中通快递点', '圆通快递点', '申通快递点', '韵达快递点',
    '顺丰快递点', '京东快递点', '菜鸟驿站', '快递柜'
]

DEFAULT_REGISTRATION_TOKEN_EXPIRE_SECONDS = 300
DEFAULT_MAX_REGISTRATIONS_PER_IP_PER_HOUR = 5

registration_tokens = {}
ip_registration_counts = {}
registration_lock = Lock()

def get_token_expire_seconds():
    with app.app_context():
        return app.config.get('REGISTRATION_TOKEN_EXPIRE_SECONDS', DEFAULT_REGISTRATION_TOKEN_EXPIRE_SECONDS)

def get_max_registrations_per_ip():
    with app.app_context():
        return app.config.get('MAX_REGISTRATIONS_PER_IP_PER_HOUR', DEFAULT_MAX_REGISTRATIONS_PER_IP_PER_HOUR)

def generate_registration_token():
    token = secrets.token_urlsafe(32)
    expire_seconds = get_token_expire_seconds()
    expires_at = datetime.utcnow() + timedelta(seconds=expire_seconds)
    registration_tokens[token] = {
        'expires_at': expires_at,
        'used': False
    }
    return token

def validate_registration_token(token):
    if not token:
        return False, '无效的注册令牌'
    
    token_data = registration_tokens.get(token)
    if not token_data:
        return False, '注册令牌不存在或已过期'
    
    if token_data['used']:
        return False, '注册令牌已被使用'
    
    if datetime.utcnow() > token_data['expires_at']:
        del registration_tokens[token]
        return False, '注册令牌已过期'
    
    return True, ''

def mark_token_as_used(token):
    if token in registration_tokens:
        registration_tokens[token]['used'] = True

def get_client_ip():
    if request.headers.getlist("X-Forwarded-For"):
        ip = request.headers.getlist("X-Forwarded-For")[0].split(',')[0].strip()
    else:
        ip = request.remote_addr or '127.0.0.1'
    return ip

def check_ip_rate_limit():
    ip = get_client_ip()
    now = datetime.utcnow()
    hour_ago = now - timedelta(hours=1)
    max_registrations = get_max_registrations_per_ip()
    
    if ip not in ip_registration_counts:
        ip_registration_counts[ip] = []
    
    ip_registration_counts[ip] = [
        ts for ts in ip_registration_counts[ip] 
        if ts > hour_ago
    ]
    
    if len(ip_registration_counts[ip]) >= max_registrations:
        return False, f'同一IP地址每小时最多只能注册{max_registrations}个账号，请稍后再试'
    
    return True, ''

def record_registration_attempt(ip, username=None):
    now = datetime.utcnow()
    
    if ip in ip_registration_counts:
        ip_registration_counts[ip].append(now)
    else:
        ip_registration_counts[ip] = [now]

def cleanup_expired_tokens():
    now = datetime.utcnow()
    expired_tokens = [
        token for token, data in registration_tokens.items()
        if now > data['expires_at']
    ]
    for token in expired_tokens:
        del registration_tokens[token]

USERNAME_PATTERN = re.compile(r'^[a-zA-Z0-9_]{3,20}$')
STUDENT_ID_PATTERN = re.compile(r'^[0-9]{8,15}$')
PHONE_PATTERN = re.compile(r'^1[3-9]\d{9}$')
REAL_NAME_PATTERN = re.compile(r'^[\u4e00-\u9fa5a-zA-Z\s]{2,20}$')

def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS

def validate_username(username):
    if not username:
        return False, '用户名不能为空'
    if len(username) < 3:
        return False, '用户名至少需要3个字符'
    if len(username) > 20:
        return False, '用户名不能超过20个字符'
    if not USERNAME_PATTERN.match(username):
        return False, '用户名只能包含字母、数字和下划线'
    return True, ''

def validate_password(password, min_length=None):
    if min_length is None:
        min_length = app.config.get('MIN_PASSWORD_LENGTH', 6)
    if not password:
        return False, '密码不能为空'
    if len(password) < min_length:
        return False, f'密码至少需要{min_length}个字符'
    if len(password) > 128:
        return False, '密码不能超过128个字符'
    return True, ''

def validate_student_id(student_id):
    if not student_id:
        return True, ''
    if not STUDENT_ID_PATTERN.match(student_id):
        return False, '学号格式不正确，应为8-15位数字'
    return True, ''

def validate_phone(phone):
    if not phone:
        return True, ''
    if not PHONE_PATTERN.match(phone):
        return False, '手机号格式不正确，应为11位有效手机号码'
    return True, ''

def validate_real_name(real_name):
    if not real_name:
        return True, ''
    if not REAL_NAME_PATTERN.match(real_name):
        return False, '姓名格式不正确，应为2-20个中文字符或英文字母'
    return True, ''

def validate_registration_form(form_data):
    errors = []
    
    is_valid, msg = validate_username(form_data.get('username', ''))
    if not is_valid:
        errors.append(msg)
    
    is_valid, msg = validate_password(form_data.get('password', ''))
    if not is_valid:
        errors.append(msg)
    
    password = form_data.get('password', '')
    confirm_password = form_data.get('confirm_password', '')
    if password != confirm_password:
        errors.append('两次输入的密码不一致')
    
    is_valid, msg = validate_real_name(form_data.get('real_name', ''))
    if not is_valid:
        errors.append(msg)
    
    is_valid, msg = validate_student_id(form_data.get('student_id', ''))
    if not is_valid:
        errors.append(msg)
    
    is_valid, msg = validate_phone(form_data.get('phone', ''))
    if not is_valid:
        errors.append(msg)
    
    return len(errors) == 0, errors

@app.route('/')
def index():
    if current_user.is_authenticated:
        return redirect(url_for('dashboard'))
    return render_template('index.html')

@app.route('/register', methods=['GET', 'POST'])
def register():
    if current_user.is_authenticated:
        return redirect(url_for('dashboard'))
    
    if request.method == 'POST':
        registration_token = request.form.get('registration_token', '')
        
        is_valid, msg = validate_registration_token(registration_token)
        if not is_valid:
            flash(msg, 'danger')
            return redirect(url_for('register'))
        
        is_valid, msg = check_ip_rate_limit()
        if not is_valid:
            flash(msg, 'danger')
            return redirect(url_for('register'))
        
        form_data = {
            'username': request.form.get('username', '').strip(),
            'password': request.form.get('password', ''),
            'confirm_password': request.form.get('confirm_password', ''),
            'real_name': request.form.get('real_name', '').strip(),
            'student_id': request.form.get('student_id', '').strip(),
            'phone': request.form.get('phone', '').strip(),
        }
        role = request.form.get('role', 'user')
        
        is_valid, errors = validate_registration_form(form_data)
        if not is_valid:
            for error in errors:
                flash(error, 'danger')
            return redirect(url_for('register'))
        
        username = form_data['username']
        password = form_data['password']
        real_name = form_data['real_name'] or None
        student_id = form_data['student_id'] or None
        phone = form_data['phone'] or None
        
        client_ip = get_client_ip()
        
        with registration_lock:
            cleanup_expired_tokens()
            
            existing_user = User.query.filter_by(username=username).first()
            if existing_user:
                flash('用户名已存在', 'danger')
                return redirect(url_for('register'))
            
            if student_id:
                existing_student = User.query.filter_by(student_id=student_id).first()
                if existing_student:
                    flash('该学号已被注册', 'danger')
                    return redirect(url_for('register'))
            
            if phone:
                existing_phone = User.query.filter_by(phone=phone).first()
                if existing_phone:
                    flash('该手机号已被注册', 'danger')
                    return redirect(url_for('register'))
            
            mark_token_as_used(registration_token)
            
            record_registration_attempt(client_ip, username)
            
            try:
                user = User(
                    username=username,
                    real_name=real_name,
                    student_id=student_id,
                    phone=phone,
                    role=role,
                    is_verified=bool(student_id and phone and real_name)
                )
                user.set_password(password)
                
                db.session.add(user)
                db.session.commit()
                
                app.logger.info(f"User registered successfully: {username} from IP: {client_ip}")
                
                flash('注册成功！请登录', 'success')
                return redirect(url_for('login'))
                
            except IntegrityError as e:
                db.session.rollback()
                app.logger.error(f"IntegrityError during registration for {username}: {str(e)}")
                
                error_msg = '注册失败'
                if 'username' in str(e).lower() or 'UNIQUE' in str(e):
                    if 'student_id' in str(e).lower():
                        error_msg = '该学号已被注册'
                    elif 'phone' in str(e).lower():
                        error_msg = '该手机号已被注册'
                    else:
                        error_msg = '用户名已存在'
                
                flash(error_msg, 'danger')
                return redirect(url_for('register'))
            except Exception as e:
                db.session.rollback()
                app.logger.error(f"Error during registration for {username}: {str(e)}")
                flash('注册失败，请稍后重试', 'danger')
                return redirect(url_for('register'))
    
    cleanup_expired_tokens()
    
    registration_token = generate_registration_token()
    min_password_length = app.config.get('MIN_PASSWORD_LENGTH', 6)
    
    return render_template('register.html', 
                         min_password_length=min_password_length,
                         registration_token=registration_token)

@app.route('/login', methods=['GET', 'POST'])
def login():
    if current_user.is_authenticated:
        return redirect(url_for('dashboard'))
    
    if request.method == 'POST':
        username = request.form.get('username')
        password = request.form.get('password')
        
        user = User.query.filter_by(username=username).first()
        
        if user and user.check_password(password):
            login_user(user)
            flash('登录成功！', 'success')
            
            next_page = request.args.get('next')
            return redirect(next_page or url_for('dashboard'))
        else:
            flash('用户名或密码错误', 'danger')
    
    return render_template('login.html')

@app.route('/logout')
@login_required
def logout():
    logout_user()
    flash('已退出登录', 'info')
    return redirect(url_for('index'))

@app.route('/dashboard')
@login_required
def dashboard():
    my_posted_orders = Order.query.filter_by(
        poster_id=current_user.id
    ).order_by(Order.created_at.desc()).limit(5).all()
    
    my_accepted_orders = Order.query.filter_by(
        deliverer_id=current_user.id
    ).order_by(Order.created_at.desc()).limit(5).all()
    
    pending_orders = Order.query.filter_by(
        status='pending'
    ).order_by(Order.created_at.desc()).limit(10).all()
    
    unread_count = NotificationService.get_unread_count(current_user.id)
    
    return render_template('dashboard.html',
                         my_posted_orders=my_posted_orders,
                         my_accepted_orders=my_accepted_orders,
                         pending_orders=pending_orders,
                         unread_count=unread_count)

@app.route('/verify', methods=['GET', 'POST'])
@login_required
def verify():
    if current_user.is_verified:
        flash('您已完成实名认证', 'info')
        return redirect(url_for('dashboard'))
    
    if request.method == 'POST':
        real_name = request.form.get('real_name', '').strip()
        student_id = request.form.get('student_id', '').strip()
        phone = request.form.get('phone', '').strip()
        
        form_data = {
            'real_name': real_name,
            'student_id': student_id,
            'phone': phone,
        }
        
        if not all([real_name, student_id, phone]):
            flash('请填写完整的实名认证信息', 'danger')
            return redirect(url_for('verify'))
        
        is_valid, msg = validate_real_name(real_name)
        if not is_valid:
            flash(msg, 'danger')
            return redirect(url_for('verify'))
        
        is_valid, msg = validate_student_id(student_id)
        if not is_valid:
            flash(msg, 'danger')
            return redirect(url_for('verify'))
        
        is_valid, msg = validate_phone(phone)
        if not is_valid:
            flash(msg, 'danger')
            return redirect(url_for('verify'))
        
        existing_student = User.query.filter(
            User.student_id == student_id, 
            User.id != current_user.id
        ).first()
        if existing_student:
            flash('该学号已被其他用户绑定', 'danger')
            return redirect(url_for('verify'))
        
        existing_phone = User.query.filter(
            User.phone == phone, 
            User.id != current_user.id
        ).first()
        if existing_phone:
            flash('该手机号已被其他用户绑定', 'danger')
            return redirect(url_for('verify'))
        
        try:
            current_user.real_name = real_name
            current_user.student_id = student_id
            current_user.phone = phone
            current_user.is_verified = True
            
            db.session.commit()
            
            flash('实名认证成功！', 'success')
            return redirect(url_for('dashboard'))
            
        except IntegrityError as e:
            db.session.rollback()
            app.logger.error(f"IntegrityError during verification: {str(e)}")
            flash('认证失败，可能是学号或手机号已被占用', 'danger')
            return redirect(url_for('verify'))
        except Exception as e:
            db.session.rollback()
            app.logger.error(f"Error during verification: {str(e)}")
            flash('认证失败，请稍后重试', 'danger')
            return redirect(url_for('verify'))
    
    return render_template('verify.html')

@app.route('/calculate_reward', methods=['POST'])
def calculate_reward():
    data = request.get_json()
    
    pickup_lat = data.get('pickup_latitude')
    pickup_lon = data.get('pickup_longitude')
    delivery_lat = data.get('delivery_latitude')
    delivery_lon = data.get('delivery_longitude')
    package_size = data.get('package_size', 'small')
    package_weight = data.get('package_weight', 0.5)
    
    suggested_reward = RewardCalculator.calculate_suggested_reward(
        pickup_lat=pickup_lat,
        pickup_lon=pickup_lon,
        delivery_lat=delivery_lat,
        delivery_lon=delivery_lon,
        package_size=package_size,
        package_weight=float(package_weight)
    )
    
    return jsonify({
        'success': True,
        'suggested_reward': suggested_reward,
        'min_reward': round(suggested_reward * 0.7, 2),
        'max_reward': round(suggested_reward * 1.5, 2)
    })

@app.route('/order/create', methods=['GET', 'POST'])
@login_required
def create_order():
    if not current_user.is_verified:
        flash('请先完成实名认证', 'warning')
        return redirect(url_for('verify'))
    
    active_storage_points = StoragePoint.query.filter_by(is_active=True).all()
    open_group_orders_query = GroupOrder.query.filter_by(status='open').all()
    
    open_group_orders = []
    now = datetime.utcnow()
    for go in open_group_orders_query:
        remaining_minutes = None
        if go.expires_at:
            delta = go.expires_at - now
            if delta.total_seconds() > 0:
                remaining_minutes = int(delta.total_seconds() // 60)
        
        open_group_orders.append({
            'id': go.id,
            'pickup_point': go.pickup_point,
            'order_count': go.order_count,
            'max_members': go.max_members,
            'total_reward': go.total_reward,
            'created_at': go.created_at,
            'expires_at': go.expires_at,
            'remaining_minutes': remaining_minutes
        })
    
    if request.method == 'POST':
        title = request.form.get('title')
        description = request.form.get('description')
        pickup_point = request.form.get('pickup_point')
        pickup_latitude = request.form.get('pickup_latitude', type=float)
        pickup_longitude = request.form.get('pickup_longitude', type=float)
        delivery_address = request.form.get('delivery_address')
        delivery_latitude = request.form.get('delivery_latitude', type=float)
        delivery_longitude = request.form.get('delivery_longitude', type=float)
        tracking_number = request.form.get('tracking_number')
        package_size = request.form.get('package_size', 'small')
        package_weight = request.form.get('package_weight', 0.5, type=float)
        reward = request.form.get('reward', type=float)
        expected_delivery_time = request.form.get('expected_delivery_time')
        
        time_slot = request.form.get('time_slot')
        preferred_date = request.form.get('preferred_date')
        
        enable_group = request.form.get('enable_group') == 'on'
        create_new_group = request.form.get('create_new_group') == 'on'
        join_group_id = request.form.get('join_group_id', type=int)
        
        allow_storage = request.form.get('allow_storage') == 'on'
        
        suggested_reward = RewardCalculator.calculate_suggested_reward(
            pickup_lat=pickup_latitude,
            pickup_lon=pickup_longitude,
            delivery_lat=delivery_latitude,
            delivery_lon=delivery_longitude,
            package_size=package_size,
            package_weight=package_weight
        )
        
        is_valid, message = RewardCalculator.validate_reward(reward, suggested_reward)
        if not is_valid:
            flash(message, 'danger')
            return redirect(url_for('create_order'))
        
        expected_dt = None
        if expected_delivery_time:
            try:
                expected_dt = datetime.fromisoformat(expected_delivery_time)
            except:
                pass
        
        preferred_start = None
        preferred_end = None
        time_slot_display = None
        
        if time_slot and preferred_date:
            slot = next((s for s in TIME_SLOTS if s['id'] == time_slot), None)
            if slot:
                try:
                    date_obj = datetime.strptime(preferred_date, '%Y-%m-%d')
                    start_hour, start_min = map(int, slot['start'].split(':'))
                    end_hour, end_min = map(int, slot['end'].split(':'))
                    
                    preferred_start = date_obj.replace(hour=start_hour, minute=start_min)
                    preferred_end = date_obj.replace(hour=end_hour, minute=end_min)
                    time_slot_display = slot['label']
                except:
                    pass
        
        try:
            order = Order(
                title=title,
                description=description,
                pickup_point=pickup_point,
                pickup_latitude=pickup_latitude,
                pickup_longitude=pickup_longitude,
                delivery_address=delivery_address,
                delivery_latitude=delivery_latitude,
                delivery_longitude=delivery_longitude,
                tracking_number=tracking_number,
                package_size=package_size,
                package_weight=package_weight,
                reward=reward,
                suggested_reward=suggested_reward,
                poster_id=current_user.id,
                expected_delivery_time=expected_dt,
                preferred_delivery_start=preferred_start,
                preferred_delivery_end=preferred_end,
                time_slot_preference=time_slot_display
            )
            
            order.add_status_history('pending', current_user.id, '订单已创建')
            
            db.session.add(order)
            db.session.flush()
            
            if enable_group:
                if create_new_group:
                    group_order = GroupOrder(
                        pickup_point=pickup_point,
                        pickup_latitude=pickup_latitude,
                        pickup_longitude=pickup_longitude,
                        leader_id=current_user.id,
                        total_reward=reward,
                        order_count=1,
                        status='open',
                        max_members=5,
                        expires_at=datetime.utcnow() + timedelta(hours=2)
                    )
                    db.session.add(group_order)
                    db.session.flush()
                    
                    order.group_order_id = group_order.id
                    order.is_group_leader = True
                    
                    order.add_status_history('pending', current_user.id, '已创建拼单，等待其他人加入')
                    
                elif join_group_id:
                    group_order = GroupOrder.query.get(join_group_id)
                    if group_order:
                        can_join, msg = group_order.can_join()
                        if can_join and group_order.pickup_point == pickup_point:
                            group_order.total_reward += reward
                            group_order.order_count += 1
                            
                            order.group_order_id = group_order.id
                            order.is_group_leader = False
                            
                            order.add_status_history('pending', current_user.id, f'已加入拼单 #{group_order.id}')
                        else:
                            flash(msg, 'danger')
                            db.session.rollback()
                            return redirect(url_for('create_order'))
            
            db.session.commit()
            
            if enable_group and create_new_group:
                flash(f'订单发布成功！已创建拼单 #{group_order.id}', 'success')
            elif enable_group and join_group_id:
                flash(f'订单发布成功！已加入拼单 #{join_group_id}', 'success')
            else:
                flash('订单发布成功！', 'success')
            
            return redirect(url_for('order_detail', order_id=order.id))
            
        except IntegrityError as e:
            db.session.rollback()
            app.logger.error(f"IntegrityError during order creation: {str(e)}")
            flash('订单创建失败，请重试', 'danger')
            return redirect(url_for('create_order'))
        except Exception as e:
            db.session.rollback()
            app.logger.error(f"Error during order creation: {str(e)}")
            flash('订单创建失败，请稍后重试', 'danger')
            return redirect(url_for('create_order'))
    
    tomorrow = (datetime.now() + timedelta(days=1)).strftime('%Y-%m-%d')
    day_after = (datetime.now() + timedelta(days=2)).strftime('%Y-%m-%d')
    
    return render_template('create_order.html',
                         time_slots=TIME_SLOTS,
                         pickup_points=PICKUP_POINTS,
                         storage_points=active_storage_points,
                         open_group_orders=open_group_orders,
                         tomorrow=tomorrow,
                         day_after=day_after)

@app.route('/order/<int:order_id>')
def order_detail(order_id):
    order = Order.query.get_or_404(order_id)
    photos = order.photos.all()
    status_history = order.status_history.all()
    
    return render_template('order_detail.html',
                         order=order,
                         photos=photos,
                         status_history=status_history)

@app.route('/orders/pending')
def pending_orders():
    page = request.args.get('page', 1, type=int)
    per_page = 10
    
    orders = Order.query.filter_by(
        status='pending',
        is_locked=False
    ).order_by(Order.created_at.desc()).paginate(page=page, per_page=per_page)
    
    return render_template('pending_orders.html', orders=orders)

@app.route('/order/<int:order_id>/accept', methods=['POST'])
@login_required
def accept_order(order_id):
    order = Order.query.get_or_404(order_id)
    
    if order.status != 'pending' or order.is_locked:
        flash('该订单不可接受', 'danger')
        return redirect(url_for('order_detail', order_id=order_id))
    
    if order.poster_id == current_user.id:
        flash('不能接受自己发布的订单', 'danger')
        return redirect(url_for('order_detail', order_id=order_id))
    
    can_accept, message = CreditSystem.can_accept_order(current_user)
    if not can_accept:
        flash(message, 'danger')
        return redirect(url_for('order_detail', order_id=order_id))
    
    order.status = 'accepted'
    order.is_locked = True
    order.deliverer_id = current_user.id
    order.accepted_at = datetime.utcnow()
    
    order.add_status_history('accepted', current_user.id, '订单已被接受')
    
    db.session.commit()
    
    NotificationService.notify_order_accepted(order)
    
    flash('成功接单！请尽快取件', 'success')
    return redirect(url_for('order_detail', order_id=order_id))

@app.route('/order/<int:order_id>/pickup', methods=['GET', 'POST'])
@login_required
def pickup_order(order_id):
    order = Order.query.get_or_404(order_id)
    
    if order.deliverer_id != current_user.id:
        flash('您不是该订单的代取者', 'danger')
        return redirect(url_for('order_detail', order_id=order_id))
    
    if order.status != 'accepted':
        flash('该订单不在可取件状态', 'danger')
        return redirect(url_for('order_detail', order_id=order_id))
    
    if request.method == 'POST':
        if 'photo' not in request.files:
            flash('请上传取件照片', 'danger')
            return redirect(request.url)
        
        photo = request.files['photo']
        
        if photo.filename == '':
            flash('请选择照片文件', 'danger')
            return redirect(request.url)
        
        if photo and allowed_file(photo.filename):
            filename = secure_filename(f'pickup_{order_id}_{datetime.utcnow().timestamp()}.{photo.filename.rsplit(".", 1)[1].lower()}')
            filepath = os.path.join(app.config['UPLOAD_FOLDER'], filename)
            photo.save(filepath)
            
            order_photo = OrderPhoto(
                order_id=order.id,
                photo_type='pickup',
                file_path=filepath,
                uploaded_by=current_user.id
            )
            db.session.add(order_photo)
            
            order.status = 'picked_up'
            order.picked_up_at = datetime.utcnow()
            
            order.add_status_history('picked_up', current_user.id, '已取件，照片已上传')
            
            db.session.commit()
            
            NotificationService.notify_order_picked_up(order)
            
            flash('取件成功！照片已上传作为凭证', 'success')
            return redirect(url_for('order_detail', order_id=order_id))
    
    return render_template('pickup_order.html', order=order)

@app.route('/order/<int:order_id>/in_transit', methods=['POST'])
@login_required
def in_transit_order(order_id):
    order = Order.query.get_or_404(order_id)
    
    if order.deliverer_id != current_user.id:
        flash('您不是该订单的代取者', 'danger')
        return redirect(url_for('order_detail', order_id=order_id))
    
    if order.status != 'picked_up':
        flash('该订单不在可操作状态', 'danger')
        return redirect(url_for('order_detail', order_id=order_id))
    
    order.status = 'in_transit'
    order.add_status_history('in_transit', current_user.id, '正在配送中')
    
    db.session.commit()
    
    flash('订单状态已更新为配送中', 'success')
    return redirect(url_for('order_detail', order_id=order_id))

@app.route('/order/<int:order_id>/deliver', methods=['GET', 'POST'])
@login_required
def deliver_order(order_id):
    order = Order.query.get_or_404(order_id)
    
    if order.deliverer_id != current_user.id:
        flash('您不是该订单的代取者', 'danger')
        return redirect(url_for('order_detail', order_id=order_id))
    
    if order.status not in ['picked_up', 'in_transit']:
        flash('该订单不在可配送状态', 'danger')
        return redirect(url_for('order_detail', order_id=order_id))
    
    if request.method == 'POST':
        if 'photo' not in request.files:
            flash('请上传送达照片', 'danger')
            return redirect(request.url)
        
        photo = request.files['photo']
        
        if photo.filename == '':
            flash('请选择照片文件', 'danger')
            return redirect(request.url)
        
        if photo and allowed_file(photo.filename):
            filename = secure_filename(f'delivery_{order_id}_{datetime.utcnow().timestamp()}.{photo.filename.rsplit(".", 1)[1].lower()}')
            filepath = os.path.join(app.config['UPLOAD_FOLDER'], filename)
            photo.save(filepath)
            
            order_photo = OrderPhoto(
                order_id=order.id,
                photo_type='delivery',
                file_path=filepath,
                uploaded_by=current_user.id
            )
            db.session.add(order_photo)
            
            order.status = 'delivered'
            order.delivered_at = datetime.utcnow()
            
            order.add_status_history('delivered', current_user.id, '已送达，照片已上传')
            
            db.session.commit()
            
            NotificationService.notify_order_delivered(order)
            
            flash('送达成功！等待发布者确认', 'success')
            return redirect(url_for('order_detail', order_id=order_id))
    
    return render_template('deliver_order.html', order=order)

@app.route('/order/<int:order_id>/complete', methods=['GET', 'POST'])
@login_required
def complete_order(order_id):
    order = Order.query.get_or_404(order_id)
    
    if order.poster_id != current_user.id:
        flash('您不是该订单的发布者', 'danger')
        return redirect(url_for('order_detail', order_id=order_id))
    
    if order.status != 'delivered':
        flash('该订单不在可完成状态', 'danger')
        return redirect(url_for('order_detail', order_id=order_id))
    
    if request.method == 'POST':
        rating = request.form.get('rating', type=int)
        comment = request.form.get('comment')
        
        order.status = 'completed'
        order.completed_at = datetime.utcnow()
        order.rating = rating
        order.comment = comment
        
        order.add_status_history('completed', current_user.id, '订单已完成')
        
        if order.deliverer:
            is_on_time = True
            if order.expected_delivery_time and order.delivered_at:
                is_on_time = order.delivered_at <= order.expected_delivery_time
            
            CreditSystem.update_deliverer_stats(
                deliverer=order.deliverer,
                order=order,
                is_on_time=is_on_time,
                rating=rating
            )
        
        db.session.commit()
        
        NotificationService.notify_order_completed(order)
        
        flash('订单已完成！感谢您的评价', 'success')
        return redirect(url_for('order_detail', order_id=order_id))
    
    return render_template('complete_order.html', order=order)

@app.route('/order/<int:order_id>/cancel', methods=['POST'])
@login_required
def cancel_order(order_id):
    order = Order.query.get_or_404(order_id)
    
    cancelled_by = None
    
    if order.poster_id == current_user.id:
        if order.status not in ['pending', 'accepted']:
            flash('该订单不可取消', 'danger')
            return redirect(url_for('order_detail', order_id=order_id))
        cancelled_by = 'poster'
        
        if order.status == 'accepted' and order.deliverer:
            CreditSystem.calculate_penalty(current_user, 'cancelled_accepted')
    
    elif order.deliverer_id == current_user.id:
        if order.status != 'accepted':
            flash('该订单不可取消', 'danger')
            return redirect(url_for('order_detail', order_id=order_id))
        cancelled_by = 'deliverer'
        
        CreditSystem.calculate_penalty(current_user, 'cancelled_accepted')
    
    else:
        flash('您没有权限取消该订单', 'danger')
        return redirect(url_for('order_detail', order_id=order_id))
    
    order.status = 'cancelled'
    order.is_locked = False
    order.add_status_history('cancelled', current_user.id, f'订单已由{cancelled_by}取消')
    
    db.session.commit()
    
    NotificationService.notify_order_cancelled(order, cancelled_by)
    
    flash('订单已取消', 'success')
    return redirect(url_for('dashboard'))

@app.route('/my_orders')
@login_required
def my_orders():
    status_filter = request.args.get('status', 'all')
    role = request.args.get('role', 'all')
    
    query = Order.query
    
    if role == 'posted':
        query = query.filter(Order.poster_id == current_user.id)
    elif role == 'accepted':
        query = query.filter(Order.deliverer_id == current_user.id)
    else:
        query = query.filter(
            (Order.poster_id == current_user.id) | (Order.deliverer_id == current_user.id)
        )
    
    if status_filter != 'all':
        query = query.filter(Order.status == status_filter)
    
    orders = query.order_by(Order.created_at.desc()).all()
    
    return render_template('my_orders.html', orders=orders, status_filter=status_filter, role=role)

@app.route('/notifications')
@login_required
def notifications():
    notifications = Notification.query.filter_by(
        user_id=current_user.id
    ).order_by(Notification.created_at.desc()).all()
    
    for notification in notifications:
        notification.is_read = True
    db.session.commit()
    
    return render_template('notifications.html', notifications=notifications)

@app.route('/profile')
@login_required
def profile():
    return render_template('profile.html')

@app.route('/api/orders/<int:order_id>/status')
def api_order_status(order_id):
    order = Order.query.get_or_404(order_id)
    
    status_history = [
        {
            'status': h.status,
            'timestamp': h.timestamp.isoformat(),
            'note': h.note
        } for h in order.status_history
    ]
    
    return jsonify({
        'order_id': order.id,
        'current_status': order.status,
        'status_history': status_history,
        'timestamps': {
            'created_at': order.created_at.isoformat() if order.created_at else None,
            'accepted_at': order.accepted_at.isoformat() if order.accepted_at else None,
            'picked_up_at': order.picked_up_at.isoformat() if order.picked_up_at else None,
            'delivered_at': order.delivered_at.isoformat() if order.delivered_at else None,
            'completed_at': order.completed_at.isoformat() if order.completed_at else None
        }
    })

@app.route('/group_orders')
@login_required
def group_orders():
    page = request.args.get('page', 1, type=int)
    per_page = 10
    
    group_orders_paginated = GroupOrder.query.filter_by(
        status='open'
    ).order_by(GroupOrder.created_at.desc()).paginate(page=page, per_page=per_page)
    
    return render_template('group_orders.html', 
                         group_orders=group_orders_paginated,
                         pickup_points=PICKUP_POINTS)

@app.route('/group_order/<int:group_id>')
@login_required
def group_order_detail(group_id):
    group_order = GroupOrder.query.get_or_404(group_id)
    orders = group_order.orders.all()
    
    return render_template('group_order_detail.html',
                         group_order=group_order,
                         orders=orders)

@app.route('/group_order/<int:group_id>/accept', methods=['POST'])
@login_required
def accept_group_order(group_id):
    group_order = GroupOrder.query.get_or_404(group_id)
    
    if group_order.status != 'open':
        flash('该拼单不可接', 'danger')
        return redirect(url_for('group_order_detail', group_id=group_id))
    
    can_accept, message = CreditSystem.can_accept_order(current_user)
    if not can_accept:
        flash(message, 'danger')
        return redirect(url_for('group_order_detail', group_id=group_id))
    
    try:
        group_order.status = 'accepting'
        group_order.deliverer_id = current_user.id
        group_order.accepted_at = datetime.utcnow()
        
        for order in group_order.orders:
            order.status = 'accepted'
            order.deliverer_id = current_user.id
            order.accepted_at = datetime.utcnow()
            order.is_locked = True
            
            order.add_status_history('accepted', current_user.id, '拼单已被接受')
        
        db.session.commit()
        
        for order in group_order.orders:
            NotificationService.notify_order_accepted(order)
        
        flash('成功接拼单！', 'success')
        return redirect(url_for('group_order_detail', group_id=group_id))
        
    except Exception as e:
        db.session.rollback()
        app.logger.error(f"Error accepting group order: {str(e)}")
        flash('接单失败，请稍后重试', 'danger')
        return redirect(url_for('group_order_detail', group_id=group_id))

@app.route('/api/group_orders/<pickup_point>')
def api_group_orders_by_point(pickup_point):
    group_orders = GroupOrder.query.filter_by(
        pickup_point=pickup_point,
        status='open'
    ).order_by(GroupOrder.created_at.desc()).all()
    
    result = []
    for go in group_orders:
        result.append({
            'id': go.id,
            'pickup_point': go.pickup_point,
            'order_count': go.order_count,
            'max_members': go.max_members,
            'total_reward': go.total_reward,
            'created_at': go.created_at.isoformat(),
            'expires_at': go.expires_at.isoformat() if go.expires_at else None
        })
    
    return jsonify({'success': True, 'group_orders': result})

@app.route('/storage_points')
@login_required
def storage_points():
    active_points = StoragePoint.query.filter_by(is_active=True).all()
    return render_template('storage_points.html', storage_points=active_points)

@app.route('/storage_point/<int:point_id>')
@login_required
def storage_point_detail(point_id):
    storage_point = StoragePoint.query.get_or_404(point_id)
    return render_template('storage_point_detail.html', storage_point=storage_point)

@app.route('/order/<int:order_id>/store', methods=['GET', 'POST'])
@login_required
def store_order(order_id):
    order = Order.query.get_or_404(order_id)
    
    if order.deliverer_id != current_user.id:
        flash('您不是该订单的代取者', 'danger')
        return redirect(url_for('order_detail', order_id=order_id))
    
    if order.status not in ['picked_up', 'in_transit']:
        flash('该订单不在可暂存状态', 'danger')
        return redirect(url_for('order_detail', order_id=order_id))
    
    active_points = StoragePoint.query.filter_by(is_active=True).all()
    
    if request.method == 'POST':
        point_id = request.form.get('storage_point_id', type=int)
        storage_point = StoragePoint.query.get(point_id)
        
        if not storage_point or not storage_point.is_active:
            flash('无效的保管点', 'danger')
            return redirect(url_for('store_order', order_id=order_id))
        
        if not storage_point.has_available_space():
            flash('该保管点已满', 'danger')
            return redirect(url_for('store_order', order_id=order_id))
        
        try:
            success, msg = storage_point.store_package(order)
            
            if success:
                pickup_code = PickupCode.create_for_order(order, storage_point)
                
                order.status = 'stored'
                order.add_status_history('stored', current_user.id, f'包裹已暂存至 {storage_point.name}，取件码: {pickup_code.code}')
                
                db.session.commit()
                
                NotificationService.create_notification(
                    user_id=order.poster_id,
                    title='包裹已暂存',
                    message=f'您的订单「{order.title}」已暂存至 {storage_point.name}，取件码: {pickup_code.code}',
                    notification_type='info',
                    order_id=order.id
                )
                
                flash(f'包裹已暂存！取件码: {pickup_code.code}', 'success')
                return redirect(url_for('order_detail', order_id=order_id))
            else:
                flash(msg, 'danger')
                return redirect(url_for('store_order', order_id=order_id))
                
        except Exception as e:
            db.session.rollback()
            app.logger.error(f"Error storing order: {str(e)}")
            flash('暂存失败，请稍后重试', 'danger')
            return redirect(url_for('store_order', order_id=order_id))
    
    return render_template('store_order.html',
                         order=order,
                         storage_points=active_points)

@app.route('/order/<int:order_id>/pickup_code', methods=['GET', 'POST'])
@login_required
def pickup_with_code(order_id):
    order = Order.query.get_or_404(order_id)
    
    if order.poster_id != current_user.id:
        flash('您不是该订单的发布者', 'danger')
        return redirect(url_for('order_detail', order_id=order_id))
    
    if order.status != 'stored':
        flash('该订单不在可取件状态', 'danger')
        return redirect(url_for('order_detail', order_id=order_id))
    
    pickup_code = PickupCode.query.filter_by(
        order_id=order_id,
        is_used=False
    ).first()
    
    if not pickup_code:
        flash('取件码不存在或已使用', 'danger')
        return redirect(url_for('order_detail', order_id=order_id))
    
    if request.method == 'POST':
        input_code = request.form.get('pickup_code', '')
        
        is_valid, message = pickup_code.validate(input_code)
        
        if not is_valid:
            flash(message, 'danger')
            return redirect(url_for('pickup_with_code', order_id=order_id))
        
        try:
            pickup_code.use()
            
            if pickup_code.storage_point:
                pickup_code.storage_point.pickup_package(order)
            
            order.status = 'delivered'
            order.delivered_at = datetime.utcnow()
            order.add_status_history('delivered', current_user.id, f'已凭取件码取件')
            
            db.session.commit()
            
            NotificationService.notify_order_delivered(order)
            
            flash('取件成功！', 'success')
            return redirect(url_for('order_detail', order_id=order_id))
            
        except Exception as e:
            db.session.rollback()
            app.logger.error(f"Error during pickup with code: {str(e)}")
            flash('取件失败，请稍后重试', 'danger')
            return redirect(url_for('pickup_with_code', order_id=order_id))
    
    return render_template('pickup_with_code.html',
                         order=order,
                         pickup_code=pickup_code)

@app.route('/api/pickup_code/validate', methods=['POST'])
@login_required
def api_validate_pickup_code():
    data = request.get_json()
    code = data.get('code', '')
    order_id = data.get('order_id')
    
    pickup_code = PickupCode.query.filter_by(
        order_id=order_id,
        code=code,
        is_used=False
    ).first()
    
    if not pickup_code:
        return jsonify({'success': False, 'message': '取件码无效或已使用'})
    
    is_valid, message = pickup_code.validate(code)
    return jsonify({'success': is_valid, 'message': message})

def init_storage_points():
    with app.app_context():
        existing = StoragePoint.query.first()
        if not existing:
            default_points = [
                StoragePoint(
                    name='宿舍区驿站',
                    location='宿舍1号楼南侧',
                    description='24小时自助驿站',
                    opening_hours='00:00 - 24:00',
                    capacity=100,
                    current_usage=0
                ),
                StoragePoint(
                    name='教学楼驿站',
                    location='教学楼A座大厅',
                    description='工作日开放',
                    opening_hours='08:00 - 22:00',
                    capacity=50,
                    current_usage=0
                ),
                StoragePoint(
                    name='图书馆驿站',
                    location='图书馆负一层',
                    description='靠近自习区',
                    opening_hours='09:00 - 21:00',
                    capacity=80,
                    current_usage=0
                ),
            ]
            
            for point in default_points:
                db.session.add(point)
            db.session.commit()
            
            app.logger.info("Default storage points initialized")

@app.before_first_request
def initialize_data():
    db.create_all()
    init_storage_points()
