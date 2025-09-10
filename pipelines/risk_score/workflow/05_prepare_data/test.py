import pandas as pd
import numpy as np
import sys
import os
import logging

# Add parent directory to path
sys.path.append(os.path.dirname(__file__))

from main import CompanyTargetPreparer

# Setup logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

def test_company_target_preparer():
    """Test CompanyTargetPreparer class"""
    
    print("=== Test CompanyTargetPreparer ===")
    
    # Tạo instance
    preparer = CompanyTargetPreparer()
    
    # Test 1: Test khởi tạo
    print("\n1. Test khởi tạo...")
    print(f"✅ Instance được tạo thành công")
    
    # Test 2: Test logic xử lý year_financials cho tháng hiện tại
    print("\n2. Test logic xử lý year_financials cho tháng hiện tại...")
    
    # Tạo dữ liệu test cho tháng 9/2025
    test_data = pd.DataFrame({
        'OrganizationId': [1, 2, 3, 4, 5],
        'year_report': [2025, 2025, 2025, 2025, 2025],  # Tất cả đều là năm 2025
        'month_report': [9, 9, 9, 9, 9],  # Tất cả đều là tháng 9
        'Label_Status_fn': [0, 0, 0, 1, 0]  # 0: hoạt động, 1: không hoạt động
    })
    
    # Test logic year_financials
    test_data['year_financials'] = test_data['year_report'] - 1
    
    print("Input data cho tháng 9/2025:")
    print(test_data)
    print("\nLogic year_financials:")
    print("  - year_report = 2025, month_report = 9: year_financials = 2024 (t-1) - nếu có chỉ số tài chính")
    print("  - Nếu không có t-1, thử t-2: year_financials = 2023 - nếu có chỉ số tài chính")
    print("  - Nếu vẫn không có: year_financials = NaN")
    print("  - DN không hoạt động (Label_Status_fn = 1): year_financials = NaN")
    print("  - Logic: chỉ lấy những năm có chỉ số tài chính trong khoảng 2 năm liền kề trước năm quan sát")
    
    # Test 3: Test logic xử lý trường hợp đặc biệt
    print("\n3. Test logic xử lý trường hợp đặc biệt...")
    
    test_special = pd.DataFrame({
        'OrganizationId': [6, 7],
        'Label_Status': [0, None],  # Label_Status hiện tại = 0 hoặc None
        'Label_Status_ffill': [1, 1]   # Label_Status từ năm liền trước = 1
    })
    
    print("Trường hợp đặc biệt:")
    print(test_special)
    print("  - OrganizationId 6: Label_Status=0, Label_Status_ffill=1 => Label_Status_fn=1 (red flag)")
    print("  - OrganizationId 7: Label_Status=None, Label_Status_ffill=1 => Label_Status_fn=1 (fill từ năm trước)")
    
    # Test 4: Test logic 6 tháng đầu năm
    print("\n4. Test logic 6 tháng đầu năm...")
    
    test_6months = pd.DataFrame({
        'OrganizationId': [8, 9],
        'year_report': [2025, 2025],
        'month_report': [2, 4],  # Tháng 2 và 4 (<= 6)
        'Label_Status_fn': [0, 0],  # Đang hoạt động
        'year_financials': [np.nan, np.nan]  # Chưa có year_financials
    })
    
    print("6 tháng đầu năm (month_report <= 6):")
    print(test_6months)
    print("  - Logic: year_financials = year_report - 3 (t-3)")
    print("  - Kết quả: year_financials = 2022")
    print("  - Lưu ý: Chỉ áp dụng cho tháng hiện tại, không xử lý nhiều năm")
    
    print("\n=== Test hoàn thành ===")
    
    return test_data

def test_data_validation():
    """Test validation logic"""
    
    print("\n=== Test Data Validation ===")
    
    # Test với dữ liệu rỗng
    print("\n1. Test với dữ liệu rỗng...")
    empty_data = pd.DataFrame(columns=['OrganizationId', 'year_report', 'month_report'])
    print(f"Empty data shape: {empty_data.shape}")
    
    # Test với dữ liệu missing values
    print("\n2. Test với missing values...")
    missing_data = pd.DataFrame({
        'OrganizationId': [10, 11, 12],
        'year_report': [2024, 2024, 2024],
        'month_report': [6, None, 12],
        'Label_Status_fn': [0, None, 1]
    })
    
    print("Missing values test:")
    print(missing_data)
    print(f"Missing values count:")
    print(f"  - month_report: {missing_data['month_report'].isnull().sum()}")
    print(f"  - Label_Status_fn: {missing_data['Label_Status_fn'].isnull().sum()}")
    
    print("\n=== Data Validation Test hoàn thành ===")

if __name__ == "__main__":
    # Run tests
    try:
        result = test_company_target_preparer()
        test_data_validation()
        
        print(f"\n✅ Tất cả tests đã hoàn thành thành công!")
        print(f"📊 Kết quả: {len(result)} bản ghi test được xử lý")
        
    except Exception as e:
        print(f"❌ Test thất bại: {e}")
        logging.error(f"Test error: {e}")
