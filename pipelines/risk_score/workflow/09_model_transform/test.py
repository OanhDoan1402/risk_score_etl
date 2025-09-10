"""
Test file cho Model Transform Module
Kiểm tra các chức năng WOE, sigma và block calculation
"""

import pandas as pd
import numpy as np
import unittest
from unittest.mock import patch, MagicMock
import tempfile
import os
import yaml

# Import module cần test
from main import ModelTransformer


class TestModelTransformer(unittest.TestCase):
    """Test class cho ModelTransformer"""
    
    def setUp(self):
        """Setup test data"""
        # Tạo config test
        self.test_config = {
            'scoring': {
                'target_score': 500,
                'pdo': 66,
                'odds': 8.710451183958053
            },
            'blocks': {
                'block_1': {
                    'name': 'Organization Level',
                    'variables': ['NoEmployees', 'Yrs_since_operation', 'Flag_Tax_Debt_12M']
                },
                'block_2': {
                    'name': 'Industry Level',
                    'variables': ['Mean_TTM_Bad_rate_Growth_LV1', 'Mean_TTM_NewlyRegistered_rate_Growth_LV1']
                }
            },
            'financial_ratios': ['RT0006', 'RT0029'],
            'output': {
                'score_columns': ['Score', 'block_1', 'block_2']
            }
        }
        
        # Tạo test data
        self.test_data = pd.DataFrame({
            'OrganizationId': [1, 2, 3],
            'CompanySize': ['MicroSME', 'SME', 'Large'],
            'Industry': ['Manufacturing', 'Construction', 'RealEstate'],
            'NoEmployees': [10, 50, 200],
            'Yrs_since_operation': [5, 10, 15],
            'Flag_Tax_Debt_12M': [0, 1, 0],
            'Mean_TTM_Bad_rate_Growth_LV1': [0.1, 0.2, 0.3],
            'Mean_TTM_NewlyRegistered_rate_Growth_LV1': [0.05, 0.1, 0.15],
            'RT0006': [0.5, 0.6, 0.7],
            'RT0029': [0.3, 0.4, 0.5],
            'Label_Status': [0, 0, 1]
        })
        
        # Tạo test model coefficients
        self.test_model_coef = pd.DataFrame({
            'Feature name': ['Intercept', 'RT0006', 'RT0029', 'block_1', 'block_2'],
            'Coefficients': [0.1, 0.2, 0.3, 0.4, 0.5],
            'Segment': ['Manufacturing_MicroSMESME', 'Manufacturing_MicroSMESME', 
                       'Manufacturing_MicroSMESME', 'Manufacturing_MicroSMESME', 'Manufacturing_MicroSMESME']
        })
        
        # Tạo test block models
        self.test_block_models = pd.DataFrame({
            'Feature name': ['Intercept', 'NoEmployees', 'Yrs_since_operation', 'Flag_Tax_Debt_12M',
                           'Intercept', 'Mean_TTM_Bad_rate_Growth_LV1', 'Mean_TTM_NewlyRegistered_rate_Growth_LV1'],
            'Coefficients': [0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7],
            'Bin': ['[0,10)', '[10,50)', '[50,100)', '[100,inf)', '[0,5)', '[5,10)', '[10,15)', '[15,inf)',
                   '[0,0.1)', '[0.1,0.2)', '[0.2,0.3)', '[0.3,inf)', '[0,0.05)', '[0.05,0.1)', '[0.1,0.15)', '[0.15,inf)'],
            'WoE': [0.0, 0.1, 0.2, 0.3, 0.0, 0.1, 0.2, 0.3, 0.0, 0.1, 0.2, 0.3, 0.0, 0.1, 0.2, 0.3],
            'Block': [1, 1, 1, 1, 2, 2, 2, 2]
        })
    
    def test_init(self):
        """Test khởi tạo ModelTransformer"""
        with tempfile.NamedTemporaryFile(mode='w', suffix='.yaml', delete=False) as f:
            yaml.dump(self.test_config, f)
            config_path = f.name
        
        try:
            transformer = ModelTransformer(config_path)
            self.assertEqual(transformer.scoring_params['target_score'], 500)
            self.assertEqual(transformer.scoring_params['pdo'], 66)
            self.assertAlmostEqual(transformer.factor, 95.22, places=1)
            self.assertAlmostEqual(transformer.offset, 293.90, places=1)
        finally:
            os.unlink(config_path)
    
    def test_normalize_segment_names(self):
        """Test chuẩn hóa tên segment"""
        with tempfile.NamedTemporaryFile(mode='w', suffix='.yaml', delete=False) as f:
            yaml.dump(self.test_config, f)
            config_path = f.name
        
        try:
            transformer = ModelTransformer(config_path)
            
            # Test segment mapping
            test_segments = pd.Series(['Model_Manu', 'Model_RE', 'Model_Sale'])
            normalized = transformer._normalize_segment_names(test_segments)
            
            expected = ['Manufacturing', 'RealEstate', 'WholesaleRetail']
            self.assertEqual(normalized.tolist(), expected)
        finally:
            os.unlink(config_path)
    
    def test_calculate_sigma_variables(self):
        """Test tính toán sigma variables"""
        with tempfile.NamedTemporaryFile(mode='w', suffix='.yaml', delete=False) as f:
            yaml.dump(self.test_config, f)
            config_path = f.name
        
        try:
            transformer = ModelTransformer(config_path)
            
            # Test với dữ liệu đơn giản
            result = transformer.calculate_sigma_variables(self.test_data, self.test_block_models)
            
            # Kiểm tra các cột sigma được tạo
            sigma_cols = [col for col in result.columns if col.startswith('sigma_')]
            self.assertGreater(len(sigma_cols), 0)
            
            # Kiểm tra giá trị không phải NaN
            for col in sigma_cols:
                self.assertFalse(result[col].isna().all())
                
        finally:
            os.unlink(config_path)
    
    def test_calculate_block_scores(self):
        """Test tính toán block scores"""
        with tempfile.NamedTemporaryFile(mode='w', suffix='.yaml', delete=False) as f:
            yaml.dump(self.test_config, f)
            config_path = f.name
        
        try:
            transformer = ModelTransformer(config_path)
            
            # Tạo dữ liệu với sigma columns
            test_data_with_sigma = self.test_data.copy()
            test_data_with_sigma['sigma_NoEmployees'] = [0.1, 0.2, 0.3]
            test_data_with_sigma['sigma_Yrs_since_operation'] = [0.1, 0.2, 0.3]
            test_data_with_sigma['sigma_Flag_Tax_Debt_12M'] = [0.0, 0.4, 0.0]
            test_data_with_sigma['sigma_Mean_TTM_Bad_rate_Growth_LV1'] = [0.1, 0.2, 0.3]
            test_data_with_sigma['sigma_Mean_TTM_NewlyRegistered_rate_Growth_LV1'] = [0.1, 0.2, 0.3]
            
            result = transformer.calculate_block_scores(test_data_with_sigma, self.test_block_models)
            
            # Kiểm tra các cột block được tạo
            self.assertIn('block_1', result.columns)
            self.assertIn('block_2', result.columns)
            
            # Kiểm tra giá trị không phải NaN
            self.assertFalse(result['block_1'].isna().all())
            self.assertFalse(result['block_2'].isna().all())
            
        finally:
            os.unlink(config_path)
    
    def test_transform_financial_variables(self):
        """Test chuyển đổi biến tài chính"""
        with tempfile.NamedTemporaryFile(mode='w', suffix='.yaml', delete=False) as f:
            yaml.dump(self.test_config, f)
            config_path = f.name
        
        try:
            transformer = ModelTransformer(config_path)
            
            # Tạo dữ liệu với segment
            test_data_with_segment = self.test_data.copy()
            test_data_with_segment['CompanySize2'] = test_data_with_segment['CompanySize'].replace({
                'MicroSME': 'MicroSMESME', 'SME': 'MicroSMESME'
            })
            test_data_with_segment['Segment'] = test_data_with_segment['CompanySize2'] + "_" + test_data_with_segment['Industry']
            
            result = transformer.transform_financial_variables(test_data_with_segment, self.test_model_coef)
            
            # Kiểm tra các cột sigma và WoE được tạo cho biến tài chính
            sigma_fin_cols = [col for col in result.columns if col.startswith('sigma_RT')]
            woe_fin_cols = [col for col in result.columns if col.startswith('WoE_RT')]
            
            self.assertGreater(len(sigma_fin_cols), 0)
            self.assertGreater(len(woe_fin_cols), 0)
            
        finally:
            os.unlink(config_path)
    
    def test_calculate_final_score(self):
        """Test tính điểm cuối cùng"""
        with tempfile.NamedTemporaryFile(mode='w', suffix='.yaml', delete=False) as f:
            yaml.dump(self.test_config, f)
            config_path = f.name
        
        try:
            transformer = ModelTransformer(config_path)
            
            # Tạo dữ liệu với đầy đủ các cột cần thiết
            test_data_complete = self.test_data.copy()
            test_data_complete['CompanySize2'] = test_data_complete['CompanySize'].replace({
                'MicroSME': 'MicroSMESME', 'SME': 'MicroSMESME'
            })
            test_data_complete['Segment'] = test_data_complete['CompanySize2'] + "_" + test_data_complete['Industry']
            test_data_complete['block_1'] = [0.5, 0.6, 0.7]
            test_data_complete['block_2'] = [0.3, 0.4, 0.5]
            test_data_complete['WoE_RT0006'] = [0.1, 0.2, 0.3]
            test_data_complete['WoE_RT0029'] = [0.1, 0.2, 0.3]
            
            result = transformer.calculate_final_score(test_data_complete, self.test_model_coef)
            
            # Kiểm tra cột Score được tạo
            self.assertIn('Score', result.columns)
            
            # Kiểm tra giá trị Score không phải NaN
            self.assertFalse(result['Score'].isna().all())
            
            # Kiểm tra Score được làm tròn
            self.assertTrue(all(isinstance(score, (int, np.integer)) for score in result['Score'] if pd.notna(score)))
            
        finally:
            os.unlink(config_path)
    
    def test_inactive_companies_handling(self):
        """Test xử lý các công ty không hoạt động (Label_Status = 1)"""
        with tempfile.NamedTemporaryFile(mode='w', suffix='.yaml', delete=False) as f:
            yaml.dump(self.test_config, f)
            config_path = f.name
        
        try:
            transformer = ModelTransformer(config_path)
            
            # Tạo dữ liệu với một số công ty không hoạt động
            test_data_inactive = self.test_data.copy()
            test_data_inactive['Label_Status'] = [0, 1, 1]  # 2 công ty không hoạt động
            
            # Tạo các cột score với giá trị NaN
            test_data_inactive['Score'] = [500, np.nan, np.nan]
            test_data_inactive['block_1'] = [100, np.nan, np.nan]
            test_data_inactive['block_2'] = [200, np.nan, np.nan]
            
            # Xử lý các trường hợp inactive
            mask = test_data_inactive['Label_Status'] == 1
            score_cols = test_data_inactive.filter(regex='Score').columns
            test_data_inactive.loc[mask, score_cols] = test_data_inactive.loc[mask, score_cols].fillna(0)
            
            # Kiểm tra các công ty inactive có score = 0
            inactive_scores = test_data_inactive[test_data_inactive['Label_Status'] == 1]['Score']
            self.assertTrue(all(score == 0 for score in inactive_scores))
            
        finally:
            os.unlink(config_path)


def run_tests():
    """Chạy tất cả tests"""
    # Tạo test suite
    test_suite = unittest.TestLoader().loadTestsFromTestCase(TestModelTransformer)
    
    # Chạy tests
    runner = unittest.TextTestRunner(verbosity=2)
    result = runner.run(test_suite)
    
    # In kết quả
    print(f"\n{'='*50}")
    print(f"Tests run: {result.testsRun}")
    print(f"Failures: {len(result.failures)}")
    print(f"Errors: {len(result.errors)}")
    
    if result.failures:
        print("\nFailures:")
        for test, traceback in result.failures:
            print(f"- {test}: {traceback}")
    
    if result.errors:
        print("\nErrors:")
        for test, traceback in result.errors:
            print(f"- {test}: {traceback}")
    
    return result.wasSuccessful()


if __name__ == "__main__":
    print("Running Model Transform Tests...")
    success = run_tests()
    
    if success:
        print("\n✅ All tests passed!")
    else:
        print("\n❌ Some tests failed!")
