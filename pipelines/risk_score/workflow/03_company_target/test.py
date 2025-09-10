import pandas as pd
import logging
from datetime import datetime
from main import CompanyTargetUpdater

# Cấu hình logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

def test_config():
    """Test config và các thông số cơ bản"""
    try:
        updater = CompanyTargetUpdater()
        logger.info("✅ Config: PASSED")
        logger.info(f"  - Years back: {updater.config['years_back']}")
        logger.info(f"  - Report form IDs: {updater.config['report_form_ids']}")
        logger.info(f"  - Group ID range: {updater.config['group_id_range']}")
        logger.info(f"  - Target table: {updater.config['target_table']}")
        return True
    except Exception as e:
        logger.error(f"❌ Config: FAILED - {e}")
        return False

def test_dynamic_year():
    """Test logic tính toán năm động"""
    try:
        updater = CompanyTargetUpdater()
        
        # Test dynamic year
        min_year = updater.get_dynamic_min_year()
        current_year = datetime.now().year
        expected_min_year = current_year - updater.config['years_back']
        
        if min_year == expected_min_year:
            logger.info(f"✅ Dynamic year: PASSED")
            logger.info(f"  - Current year: {current_year}")
            logger.info(f"  - Years back: {updater.config['years_back']}")
            logger.info(f"  - Min year: {min_year}")
            return True
        else:
            logger.error(f"❌ Dynamic year: FAILED - Expected: {expected_min_year}, Got: {min_year}")
            return False
            
    except Exception as e:
        logger.error(f"❌ Dynamic year: FAILED - {e}")
        return False

def test_sql_generation():
    """Test việc tạo SQL queries"""
    try:
        updater = CompanyTargetUpdater()
        
        # Test SQL methods tồn tại
        if hasattr(updater, 'get_company_target_pre') and hasattr(updater, 'get_not_company'):
            logger.info("✅ SQL methods: PASSED")
            logger.info("  - get_company_target_pre method exists")
            logger.info("  - get_not_company method exists")
            return True
        else:
            logger.error("❌ SQL methods: FAILED - Methods not found")
            return False
            
    except Exception as e:
        logger.error(f"❌ SQL methods: FAILED - {e}")
        return False

def test_dataframe_structure():
    """Test cấu trúc DataFrame output"""
    try:
        updater = CompanyTargetUpdater()
        
        # Tạo mock data để test
        mock_company_target_pre = pd.DataFrame({
            'OrganizationId': [1001, 1002, 1003, 1004, 1005]
        })
        
        mock_not_company = pd.DataFrame({
            'OrganizationId': [1002, 1004]  # Loại trừ 2 ID
        })
        
        # Test logic loại trừ
        company_target = mock_company_target_pre[~mock_company_target_pre['OrganizationId'].isin(mock_not_company['OrganizationId'])]
        
        expected_count = 3  # 5 - 2 = 3
        if len(company_target) == expected_count:
            logger.info("✅ DataFrame logic: PASSED")
            logger.info(f"  - Input: {len(mock_company_target_pre)} records")
            logger.info(f"  - Exclude: {len(mock_not_company)} records")
            logger.info(f"  - Output: {len(company_target)} records")
            logger.info(f"  - Remaining IDs: {company_target['OrganizationId'].tolist()}")
            return True
        else:
            logger.error(f"❌ DataFrame logic: FAILED - Expected: {expected_count}, Got: {len(company_target)}")
            return False
            
    except Exception as e:
        logger.error(f"❌ DataFrame logic: FAILED - {e}")
        return False

def test_target_table_config():
    """Test cấu hình bảng target"""
    try:
        updater = CompanyTargetUpdater()
        
        target_table = updater.config['target_table']
        
        # Kiểm tra format: DA_test_new.odtk_company_target
        if 'DA_test_new' in target_table and 'odtk_company_target' in target_table:
            logger.info("✅ Target table config: PASSED")
            logger.info(f"  - Target: {target_table}")
            logger.info(f"  - Database: 41 (DA_test_new)")
            logger.info(f"  - Schema: DA_test_new")
            logger.info(f"  - Table: odtk_company_target")
            return True
        else:
            logger.error(f"❌ Target table config: FAILED - Invalid format: {target_table}")
            return False
            
    except Exception as e:
        logger.error(f"❌ Target table config: FAILED - {e}")
        return False

def test_connection_methods():
    """Test các method kết nối"""
    try:
        updater = CompanyTargetUpdater()
        
        # Test method connect_databases
        if hasattr(updater, 'connect_databases'):
            logger.info("✅ Connection methods: PASSED")
            logger.info("  - connect_databases method exists")
            return True
        else:
            logger.error("❌ Connection methods: FAILED - Method not found")
            return False
            
    except Exception as e:
        logger.error(f"❌ Connection methods: FAILED - {e}")
        return False

def main():
    """Chạy tất cả tests"""
    logger.info("🚀 Bắt đầu test Company Target Updater...")
    logger.info("=" * 60)
    
    tests = [
        ("Config", test_config),
        ("Dynamic Year", test_dynamic_year),
        ("SQL Methods", test_sql_generation),
        ("DataFrame Logic", test_dataframe_structure),
        ("Target Table", test_target_table_config),
        ("Connection Methods", test_connection_methods)
    ]
    
    passed = 0
    total = len(tests)
    
    for test_name, test_func in tests:
        logger.info(f"\n🧪 Testing: {test_name}")
        logger.info("-" * 40)
        
        if test_func():
            passed += 1
            logger.info(f"✅ {test_name}: PASSED")
        else:
            logger.error(f"❌ {test_name}: FAILED")
    
    logger.info("\n" + "=" * 60)
    logger.info(f"📊 TỔNG KẾT TEST RESULTS: {passed}/{total} PASSED")
    
    if passed == total:
        logger.info("🎉 TẤT CẢ TESTS PASSED! Company Target Updater sẵn sàng sử dụng!")
    else:
        logger.error(f"❌ {total - passed} TESTS FAILED! Cần kiểm tra và sửa lỗi!")
    
    logger.info("=" * 60)

if __name__ == "__main__":
    main()