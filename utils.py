import math
from datetime import datetime, timedelta
from geopy.distance import geodesic
from flask import current_app
from models import db, Notification, User, Order

class RewardCalculator:
    BASE_REWARD = 2.0
    DISTANCE_RATE = 0.5
    SIZE_MULTIPLIER = {
        'small': 1.0,
        'medium': 1.5,
        'large': 2.5
    }
    WEIGHT_RATE = 0.3
    TIME_MULTIPLIER = {
        'peak': 1.3,
        'normal': 1.0,
        'off_peak': 0.8
    }
    MIN_REWARD = 3.0
    MAX_REWARD = 50.0
    
    @staticmethod
    def calculate_distance(lat1, lon1, lat2, lon2):
        if lat1 is None or lon1 is None or lat2 is None or lon2 is None:
            return 1.0
        try:
            coords_1 = (lat1, lon1)
            coords_2 = (lat2, lon2)
            distance = geodesic(coords_1, coords_2).kilometers
            return max(0.1, distance)
        except:
            return 1.0
    
    @staticmethod
    def get_time_multiplier():
        now = datetime.now()
        hour = now.hour
        
        if (11 <= hour <= 13) or (17 <= hour <= 19):
            return RewardCalculator.TIME_MULTIPLIER['peak']
        elif (7 <= hour < 11) or (13 < hour < 17) or (19 < hour <= 22):
            return RewardCalculator.TIME_MULTIPLIER['normal']
        else:
            return RewardCalculator.TIME_MULTIPLIER['off_peak']
    
    @staticmethod
    def calculate_suggested_reward(
        pickup_lat=None,
        pickup_lon=None,
        delivery_lat=None,
        delivery_lon=None,
        package_size='small',
        package_weight=0.5,
        distance=None
    ):
        if distance is None:
            distance = RewardCalculator.calculate_distance(
                pickup_lat, pickup_lon, delivery_lat, delivery_lon
            )
        
        base = RewardCalculator.BASE_REWARD
        distance_cost = distance * RewardCalculator.DISTANCE_RATE
        
        size_multiplier = RewardCalculator.SIZE_MULTIPLIER.get(
            package_size, RewardCalculator.SIZE_MULTIPLIER['small']
        )
        
        weight_cost = package_weight * RewardCalculator.WEIGHT_RATE
        time_multiplier = RewardCalculator.get_time_multiplier()
        
        suggested_reward = (base + distance_cost + weight_cost) * size_multiplier * time_multiplier
        
        suggested_reward = max(RewardCalculator.MIN_REWARD, min(RewardCalculator.MAX_REWARD, suggested_reward))
        
        return round(suggested_reward, 2)
    
    @staticmethod
    def validate_reward(user_reward, suggested_reward):
        min_allowed = suggested_reward * 0.7
        max_allowed = suggested_reward * 1.5
        
        if user_reward < min_allowed:
            return False, f"酬金过低，建议不低于 ¥{min_allowed:.2f}"
        if user_reward > max_allowed:
            return False, f"酬金过高，建议不高于 ¥{max_allowed:.2f}"
        
        return True, "酬金在合理范围内"

class NotificationService:
    @staticmethod
    def create_notification(user_id, title, message, notification_type='info', order_id=None):
        notification = Notification(
            user_id=user_id,
            title=title,
            message=message,
            notification_type=notification_type,
            order_id=order_id
        )
        db.session.add(notification)
        db.session.commit()
        return notification
    
    @staticmethod
    def notify_order_accepted(order):
        if order.poster:
            NotificationService.create_notification(
                user_id=order.poster_id,
                title='订单已被接受',
                message=f'您的订单「{order.title}」已被代取者接受，订单号：{order.id}',
                notification_type='success',
                order_id=order.id
            )
        
        if order.deliverer:
            NotificationService.create_notification(
                user_id=order.deliverer_id,
                title='成功接单',
                message=f'您已成功接受订单「{order.title}」，订单号：{order.id}，请尽快取件',
                notification_type='success',
                order_id=order.id
            )
    
    @staticmethod
    def notify_order_picked_up(order):
        if order.poster:
            NotificationService.create_notification(
                user_id=order.poster_id,
                title='快递已取件',
                message=f'您的订单「{order.title}」已被代取者取件，正在配送中',
                notification_type='info',
                order_id=order.id
            )
    
    @staticmethod
    def notify_order_delivered(order):
        if order.poster:
            NotificationService.create_notification(
                user_id=order.poster_id,
                title='快递已送达',
                message=f'您的订单「{order.title}」已送达，请确认收货',
                notification_type='success',
                order_id=order.id
            )
        
        if order.deliverer:
            NotificationService.create_notification(
                user_id=order.deliverer_id,
                title='订单已送达',
                message=f'订单「{order.title}」已送达，等待发布者确认',
                notification_type='info',
                order_id=order.id
            )
    
    @staticmethod
    def notify_order_completed(order):
        if order.deliverer:
            NotificationService.create_notification(
                user_id=order.deliverer_id,
                title='订单已完成',
                message=f'订单「{order.title}」已完成，酬金 ¥{order.reward} 已结算',
                notification_type='success',
                order_id=order.id
            )
    
    @staticmethod
    def notify_order_cancelled(order, cancelled_by):
        if cancelled_by == 'poster' and order.deliverer:
            NotificationService.create_notification(
                user_id=order.deliverer_id,
                title='订单已取消',
                message=f'订单「{order.title}」已被发布者取消',
                notification_type='warning',
                order_id=order.id
            )
        elif cancelled_by == 'deliverer' and order.poster:
            NotificationService.create_notification(
                user_id=order.poster_id,
                title='订单已取消',
                message=f'订单「{order.title}」已被代取者取消，请重新发布',
                notification_type='warning',
                order_id=order.id
            )
    
    @staticmethod
    def get_unread_count(user_id):
        return Notification.query.filter_by(
            user_id=user_id,
            is_read=False
        ).count()

class CreditSystem:
    @staticmethod
    def update_deliverer_stats(deliverer, order, is_on_time=True, rating=None):
        deliverer.total_orders += 1
        deliverer.completed_orders += 1
        
        if is_on_time:
            deliverer.on_time_orders += 1
        
        if rating and 1 <= rating <= 5:
            total_ratings = deliverer.total_ratings
            current_rating = deliverer.average_rating
            
            new_total = total_ratings + 1
            new_average = ((current_rating * total_ratings) + rating) / new_total
            
            deliverer.total_ratings = new_total
            deliverer.average_rating = round(new_average, 2)
        
        deliverer.update_credit_score()
        db.session.commit()
    
    @staticmethod
    def calculate_penalty(user, reason):
        if reason == 'cancelled_accepted':
            user.credit_score -= 5
        elif reason == 'late_delivery':
            user.credit_score -= 3
        elif reason == 'poor_rating':
            user.credit_score -= 2
        
        user.credit_score = max(0.0, user.credit_score)
        db.session.commit()
    
    @staticmethod
    def can_accept_order(user):
        if not user.is_verified:
            return False, "请先完成实名认证"
        
        if user.credit_score < 60:
            return False, f"信用分过低（当前：{user.credit_score:.1f}），无法接单"
        
        active_orders = Order.query.filter(
            Order.deliverer_id == user.id,
            Order.status.in_(['accepted', 'picked_up', 'in_transit'])
        ).count()
        
        if active_orders >= 3:
            return False, "当前进行中的订单过多，请先完成现有订单"
        
        return True, "可以接单"
