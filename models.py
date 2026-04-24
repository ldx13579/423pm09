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
