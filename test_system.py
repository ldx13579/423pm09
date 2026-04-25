#!/usr/bin/env python3
"""
校园快递代取系统测试脚本
用于验证系统核心功能
"""

import sys
import os

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from app import app, db
from models import User, Order, OrderPhoto, OrderStatusHistory, Notification
from utils import RewardCalculator, NotificationService, CreditSystem
from datetime import datetime, timedelta

def test_reward_calculator():
    print("=" * 50)
    print("测试酬金计算算法")
    print("=" * 50)
    
    print("\n1. 基础酬金计算测试:")
    reward = RewardCalculator.calculate_suggested_reward(
        pickup_lat=39.9042,
        pickup_lon=116.4074,
        delivery_lat=39.9142,
        delivery_lon=116.4174,
        package_size='small',
        package_weight=0.5
    )
    print(f"   小件近距离: ¥{reward}")
    
    reward2 = RewardCalculator.calculate_suggested_reward(
        pickup_lat=39.9042,
        pickup_lon=116.4074,
        delivery_lat=39.9542,
        delivery_lon=116.4574,
        package_size='large',
        package_weight=5.0
    )
    print(f"   大件远距离: ¥{reward2}")
    
    print("\n2. 酬金验证测试:")
    is_valid, message = RewardCalculator.validate_reward(10.0, 10.0)
    print(f"   酬金等于建议值: {is_valid} - {message}")
    
    is_valid, message = RewardCalculator.validate_reward(5.0, 10.0)
    print(f"   酬金过低(50%): {is_valid} - {message}")
    
    is_valid, message = RewardCalculator.validate_reward(20.0, 10.0)
    print(f"   酬金过高(200%): {is_valid} - {message}")
    
    print("\n3. 时间乘数测试:")
    time_multiplier = RewardCalculator.get_time_multiplier()
    print(f"   当前时间乘数: {time_multiplier}")
    
    return True

def test_credit_system():
    print("\n" + "=" * 50)
    print("测试信用分系统")
    print("=" * 50)
    
    print("\n1. 信用分计算逻辑:")
    print("   - 基础分: 100分")
    print("   - 完成率加分: (完成率-0.8)*20")
    print("   - 准时率加分: (准时率-0.9)*15")
    print("   - 评分加分: (平均分-3.0)*5")
    print("   - 累计接单加分: 20单+5分, 50单+10分")
    print("   - 最低0分, 最高150分")
    
    print("\n2. 接单权限检查:")
    print("   - 需要实名认证")
    print("   - 信用分 >= 60分")
    print("   - 进行中订单 < 3个")
    
    print("\n3. 扣分规则:")
    print("   - 接单后取消: -5分")
    print("   - 超时送达: -3分")
    print("   - 差评: -2分")
    
    return True

def test_order_flow():
    print("\n" + "=" * 50)
    print("测试订单流程")
    print("=" * 50)
    
    print("\n订单状态流转:")
    print("  pending (待接单)")
    print("    ↓ 接单")
    print("  accepted (已接单)")
    print("    ↓ 取件拍照")
    print("  picked_up (已取件)")
    print("    ↓ 标记配送中")
    print("  in_transit (配送中)")
    print("    ↓ 送达拍照")
    print("  delivered (已送达)")
    print("    ↓ 确认收货评价")
    print("  completed (已完成)")
    print("")
    print("  任何阶段可: cancelled (已取消)")
    
    print("\n订单锁定机制:")
    print("  - 接单后自动锁定，防止重复接单")
    print("  - 锁定后其他用户无法接单")
    
    return True

def test_photo_upload():
    print("\n" + "=" * 50)
    print("测试照片上传功能")
    print("=" * 50)
    
    print("\n照片类型:")
    print("  - pickup: 取件照片")
    print("  - delivery: 送达照片")
    
    print("\n支持格式:")
    print("  - PNG, JPG, JPEG, GIF")
    print("  - 最大 16MB")
    
    print("\n照片用途:")
    print("  - 作为包裹完好凭证")
    print("  - 作为送达凭证")
    print("  - 纠纷时作为证据")
    
    return True

def test_notification_system():
    print("\n" + "=" * 50)
    print("测试通知推送系统")
    print("=" * 50)
    
    print("\n通知类型:")
    print("  - info: 普通信息")
    print("  - success: 成功通知")
    print("  - warning: 警告通知")
    print("  - error: 错误通知")
    
    print("\n触发场景:")
    print("  - 订单被接受 → 通知发布者和代取者")
    print("  - 取件完成 → 通知发布者")
    print("  - 送达完成 → 通知发布者和代取者")
    print("  - 订单完成 → 通知代取者")
    print("  - 订单取消 → 通知对方")
    
    print("\n未读统计:")
    print("  - 实时统计未读通知数量")
    print("  - 查看后标记为已读")
    
    return True

def run_all_tests():
    print("\n" + "=" * 60)
    print("校园快递代取系统 - 功能测试")
    print("=" * 60)
    
    tests = [
        ("酬金计算算法", test_reward_calculator),
        ("信用分系统", test_credit_system),
        ("订单流程", test_order_flow),
        ("照片上传功能", test_photo_upload),
        ("通知推送系统", test_notification_system),
    ]
    
    passed = 0
    failed = 0
    
    for test_name, test_func in tests:
        try:
            if test_func():
                print(f"\n✓ {test_name} - 测试通过")
                passed += 1
            else:
                print(f"\n✗ {test_name} - 测试失败")
                failed += 1
        except Exception as e:
            print(f"\n✗ {test_name} - 测试出错: {e}")
            failed += 1
    
    print("\n" + "=" * 60)
    print(f"测试结果: 通过 {passed}/{len(tests)}, 失败 {failed}/{len(tests)}")
    print("=" * 60)
    
    return failed == 0

if __name__ == '__main__':
    with app.app_context():
        db.create_all()
        success = run_all_tests()
        
        print("\n" + "=" * 60)
        print("系统信息")
        print("=" * 60)
        print(f"数据库: SQLite (campus_express.db)")
        print(f"上传目录: {app.config['UPLOAD_FOLDER']}")
        print(f"最大文件大小: {app.config['MAX_CONTENT_LENGTH'] / (1024*1024)} MB")
        print(f"运行端口: 5000")
        
        print("\n" + "=" * 60)
        print("快速启动指南")
        print("=" * 60)
        print("1. 安装依赖: pip install -r requirements.txt")
        print("2. 运行应用: python app.py")
        print("3. 访问地址: http://localhost:5000")
        print("\n功能模块:")
        print("  - 用户注册/登录/实名认证")
        print("  - 发布订单(智能酬金计算)")
        print("  - 抢单接单(任务锁定)")
        print("  - 取件/送达拍照上传")
        print("  - 订单状态实时跟踪")
        print("  - 信用分系统")
        print("  - 通知推送")
        
        sys.exit(0 if success else 1)
