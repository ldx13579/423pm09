from app import db
from flask_login import UserMixin
from datetime import datetime
from werkzeug.security import generate_password_hash, check_password_hash

class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    password_hash = db.Column(db.String(128), nullable=False)
    real_name = db.Column(db.String(50), nullable=True)
    student_id = db.Column(db.String(20), unique=True, nullable=True)
    phone = db.Column(db.String(11), unique=True, nullable=True)
    is_verified = db.Column(db.Boolean, default=False)
    role = db.Column(db.String(20), default='user')  # user, deliverer, admin
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    
    credit_score = db.Column(db.Float, default=100.0)
    total_orders = db.Column(db.Integer, default=0)
    completed_orders = db.Column(db.Integer, default=0)
    on_time_orders = db.Column(db.Integer, default=0)
    total_ratings = db.Column(db.Integer, default=0)
    average_rating = db.Column(db.Float, default=0.0)
    
    posted_orders = db.relationship('Order', foreign_keys='Order.poster_id', backref='poster', lazy='dynamic')
    accepted_orders = db.relationship('Order', foreign_keys='Order.deliverer_id', backref='deliverer', lazy='dynamic')
    
    def set_password(self, password):
        self.password_hash = generate_password_hash(password)
    
    def check_password(self, password):
        return check_password_hash(self.password_hash, password)
    
    def update_credit_score(self):
        base_score = 100.0
        
        if self.total_orders > 0:
            completion_rate = self.completed_orders / self.total_orders
            base_score += (completion_rate - 0.8) * 20
        
        if self.completed_orders > 0:
            on_time_rate = self.on_time_orders / self.completed_orders
            base_score += (on_time_rate - 0.9) * 15
        
        if self.total_ratings > 0:
            base_score += (self.average_rating - 3.0) * 5
        
        if self.total_orders >= 50:
            base_score += 10
        elif self.total_orders >= 20:
            base_score += 5
        
        self.credit_score = max(0.0, min(150.0, base_score))
    
    def __repr__(self):
        return f'<User {self.username}>'

class Order(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(100), nullable=False)
    description = db.Column(db.Text, nullable=True)
    
    pickup_point = db.Column(db.String(100), nullable=False)
    pickup_latitude = db.Column(db.Float, nullable=True)
    pickup_longitude = db.Column(db.Float, nullable=True)
    
    delivery_address = db.Column(db.String(200), nullable=False)
    delivery_latitude = db.Column(db.Float, nullable=True)
    delivery_longitude = db.Column(db.Float, nullable=True)
    
    tracking_number = db.Column(db.String(50), nullable=False)
    package_size = db.Column(db.String(20), default='small')  # small, medium, large
    package_weight = db.Column(db.Float, default=0.5)  # kg
    
    reward = db.Column(db.Float, nullable=False)
    suggested_reward = db.Column(db.Float, nullable=True)
    
    status = db.Column(db.String(20), default='pending')  # pending, accepted, picked_up, in_transit, delivered, completed, cancelled
    is_locked = db.Column(db.Boolean, default=False)
    
    poster_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    deliverer_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=True)
    
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    accepted_at = db.Column(db.DateTime, nullable=True)
    picked_up_at = db.Column(db.DateTime, nullable=True)
    delivered_at = db.Column(db.DateTime, nullable=True)
    completed_at = db.Column(db.DateTime, nullable=True)
    expected_delivery_time = db.Column(db.DateTime, nullable=True)
    
    preferred_delivery_start = db.Column(db.DateTime, nullable=True)
    preferred_delivery_end = db.Column(db.DateTime, nullable=True)
    time_slot_preference = db.Column(db.String(50), nullable=True)
    
    group_order_id = db.Column(db.Integer, db.ForeignKey('group_order.id'), nullable=True)
    is_group_leader = db.Column(db.Boolean, default=False)
    shared_reward = db.Column(db.Float, nullable=True)
    
    storage_point_id = db.Column(db.Integer, db.ForeignKey('storage_point.id'), nullable=True)
    stored_at = db.Column(db.DateTime, nullable=True)
    
    rating = db.Column(db.Integer, nullable=True)
    comment = db.Column(db.Text, nullable=True)
    
    photos = db.relationship('OrderPhoto', backref='order', lazy='dynamic')
    status_history = db.relationship('OrderStatusHistory', backref='order', lazy='dynamic', order_by='OrderStatusHistory.timestamp')
    
    def add_status_history(self, status, user_id=None, note=None):
        history = OrderStatusHistory(
            order_id=self.id,
            status=status,
            user_id=user_id,
            note=note
        )
        db.session.add(history)
        return history
    
    def get_time_slot_display(self):
        if self.time_slot_preference:
            return self.time_slot_preference
        if self.preferred_delivery_start and self.preferred_delivery_end:
            return f"{self.preferred_delivery_start.strftime('%H:%M')} - {self.preferred_delivery_end.strftime('%H:%M')}"
        return None
    
    def __repr__(self):
        return f'<Order {self.id} - {self.status}>'

class OrderPhoto(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    order_id = db.Column(db.Integer, db.ForeignKey('order.id'), nullable=False)
    photo_type = db.Column(db.String(20), nullable=False)  # pickup, delivery
    file_path = db.Column(db.String(255), nullable=False)
    uploaded_at = db.Column(db.DateTime, default=datetime.utcnow)
    uploaded_by = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    
    def __repr__(self):
        return f'<OrderPhoto {self.id} - {self.photo_type}>'

class OrderStatusHistory(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    order_id = db.Column(db.Integer, db.ForeignKey('order.id'), nullable=False)
    status = db.Column(db.String(20), nullable=False)
    timestamp = db.Column(db.DateTime, default=datetime.utcnow)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=True)
    note = db.Column(db.Text, nullable=True)
    
    def __repr__(self):
        return f'<OrderStatusHistory {self.order_id}: {self.status} at {self.timestamp}>'

class Notification(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    title = db.Column(db.String(100), nullable=False)
    message = db.Column(db.Text, nullable=False)
    notification_type = db.Column(db.String(20), default='info')  # info, success, warning, error
    order_id = db.Column(db.Integer, db.ForeignKey('order.id'), nullable=True)
    is_read = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    
    def __repr__(self):
        return f'<Notification {self.id} - {self.title}>'

class GroupOrder(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    
    pickup_point = db.Column(db.String(100), nullable=False)
    pickup_latitude = db.Column(db.Float, nullable=True)
    pickup_longitude = db.Column(db.Float, nullable=True)
    
    leader_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    deliverer_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=True)
    
    total_reward = db.Column(db.Float, default=0.0)
    order_count = db.Column(db.Integer, default=1)
    
    status = db.Column(db.String(20), default='open')  # open, accepting, picked_up, in_transit, delivered, completed, cancelled
    is_locked = db.Column(db.Boolean, default=False)
    
    max_members = db.Column(db.Integer, default=5)
    expires_at = db.Column(db.DateTime, nullable=True)
    
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    accepted_at = db.Column(db.DateTime, nullable=True)
    
    orders = db.relationship('Order', backref='group_order', lazy='dynamic')
    
    def add_order(self, order):
        if self.order_count >= self.max_members:
            return False, '拼单已满员'
        
        if order.pickup_point != self.pickup_point:
            return False, '取件点不一致，无法加入拼单'
        
        order.group_order_id = self.id
        order.is_group_leader = (self.order_count == 0)
        
        self.total_reward += order.reward
        self.order_count += 1
        
        self._calculate_shared_rewards()
        
        return True, '成功加入拼单'
    
    def _calculate_shared_rewards(self):
        orders = self.orders.all()
        if not orders:
            return
        
        base_reward = self.total_reward * 0.6
        size_bonus = self.total_reward * 0.4
        
        total_weight = sum(o.package_weight for o in orders)
        
        for order in orders:
            if total_weight > 0:
                weight_ratio = order.package_weight / total_weight
            else:
                weight_ratio = 1 / len(orders)
            
            base_share = base_reward / len(orders)
            size_share = size_bonus * weight_ratio
            
            order.shared_reward = round(base_share + size_share, 2)
    
    def can_join(self):
        if self.status != 'open':
            return False, '拼单已关闭'
        
        if self.order_count >= self.max_members:
            return False, '拼单已满员'
        
        if self.expires_at and datetime.utcnow() > self.expires_at:
            return False, '拼单已过期'
        
        return True, '可以加入'
    
    def __repr__(self):
        return f'<GroupOrder {self.id} - {self.status}>'

class StoragePoint(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    
    name = db.Column(db.String(100), nullable=False)
    location = db.Column(db.String(200), nullable=False)
    latitude = db.Column(db.Float, nullable=True)
    longitude = db.Column(db.Float, nullable=True)
    
    description = db.Column(db.Text, nullable=True)
    opening_hours = db.Column(db.String(100), nullable=True)
    
    contact_phone = db.Column(db.String(20), nullable=True)
    
    capacity = db.Column(db.Integer, default=100)
    current_usage = db.Column(db.Integer, default=0)
    
    is_active = db.Column(db.Boolean, default=True)
    
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    
    orders = db.relationship('Order', backref='storage_point', lazy='dynamic')
    pickup_codes = db.relationship('PickupCode', backref='storage_point', lazy='dynamic')
    
    def has_available_space(self):
        return self.current_usage < self.capacity
    
    def store_package(self, order):
        if not self.has_available_space():
            return False, '保管点已满'
        
        order.storage_point_id = self.id
        order.stored_at = datetime.utcnow()
        self.current_usage += 1
        
        return True, '包裹已存入保管点'
    
    def pickup_package(self, order):
        if order.storage_point_id != self.id:
            return False, '包裹不在此保管点'
        
        self.current_usage = max(0, self.current_usage - 1)
        
        return True, '包裹已取出'
    
    def __repr__(self):
        return f'<StoragePoint {self.id} - {self.name}>'

class PickupCode(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    
    code = db.Column(db.String(10), unique=True, nullable=False)
    
    order_id = db.Column(db.Integer, db.ForeignKey('order.id'), nullable=False)
    storage_point_id = db.Column(db.Integer, db.ForeignKey('storage_point.id'), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    
    is_used = db.Column(db.Boolean, default=False)
    used_at = db.Column(db.DateTime, nullable=True)
    
    expires_at = db.Column(db.DateTime, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    
    @staticmethod
    def generate_code(length=6):
        import random
        import string
        
        while True:
            code = ''.join(random.choices(string.digits, k=length))
            existing = PickupCode.query.filter_by(code=code, is_used=False).first()
            if not existing:
                return code
    
    @staticmethod
    def create_for_order(order, storage_point, expire_hours=24):
        code = PickupCode.generate_code()
        
        pickup_code = PickupCode(
            code=code,
            order_id=order.id,
            storage_point_id=storage_point.id,
            user_id=order.poster_id,
            expires_at=datetime.utcnow() + timedelta(hours=expire_hours)
        )
        
        db.session.add(pickup_code)
        db.session.commit()
        
        return pickup_code
    
    def validate(self, input_code):
        if self.is_used:
            return False, '取件码已使用'
        
        if datetime.utcnow() > self.expires_at:
            return False, '取件码已过期'
        
        if self.code != input_code:
            return False, '取件码不正确'
        
        return True, '取件码有效'
    
    def use(self):
        if self.is_used:
            return False, '取件码已使用'
        
        self.is_used = True
        self.used_at = datetime.utcnow()
        db.session.commit()
        
        return True, '取件码已使用'
    
    def __repr__(self):
        return f'<PickupCode {self.id} - {self.code}>'
