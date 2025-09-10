"""
Unit tests for FinancialVariablesMapper
Step 08: Financial variables mapping
"""

import unittest
import pandas as pd
import numpy as np
from unittest.mock import Mock, patch, MagicMock
import sys
from pathlib import Path

# Add parent directory to path for imports
sys.path.append(str(Path(__file__).parent.parent.parent))

from main import FinancialVariablesMapper


class TestFinancialVariablesMapper(unittest.TestCase):
    """Test cases for FinancialVariablesMapper"""
    
    def setUp(self):
        """Set up test fixtures"""
        self.run_month = "2025-09"
        self.mapper = FinancialVariablesMapper(self.run_month)
        
        # Mock data
        self.mock_company_target = pd.DataFrame({
            'OrganizationId': [1, 2, 3],
            'year_report': [2025, 2025, 2025],
            'month_report': [9, 9, 9],
            'year_financials': [2024, 2024, 2023],
            'NoEmployees': [150, 45, 12],
            'Yrs_since_operation': [8, 5, 3],
            'Flag_Tax_Debt_12M': [0, 1, 0]
        })
        
        self.mock_financial_data = pd.DataFrame({
            'OrganizationId': [1, 2, 3],
            'Year_Report': [2024, 2024, 2023],
            'RT0006': [0.1, 0.05, 0.05],
            'RT0029': [0.05, 0.031, 0.033],
            'RT0068': [0.8, 0.6, 0.4],
            'RT0071': [1.2, 0.9, 0.7],
            'RT0156': [0.3, 0.2, 0.5],
            'RT0205': [0.15, 0.12, 0.18]
        })
    
    def test_init(self):
        """Test initialization"""
        self.assertEqual(self.mapper.run_month, "2025-09")
        self.assertEqual(self.mapper.year_report, 2025)
        self.assertEqual(self.mapper.month_report, 9)
        self.assertIsNotNone(self.mapper.config)
    
    def test_process_financial_ratios_data_cleaning(self):
        """Test data cleaning for financial ratios"""
        # Create test data with extreme values
        test_data = pd.DataFrame({
            'OrganizationId': [1, 2],
            'Year_Report': [2024, 2024],
            'RT0006': [np.inf, -np.inf],
            'RT0029': [1000, -1000],
            'RT0068': [0.5, 0.3]
        })
        
        result = self.mapper.process_financial_ratios(test_data)
        
        # Check that infinite values are replaced with NaN
        self.assertTrue(pd.isna(result.loc[result['OrganizationId'] == 1, 'RT0006'].iloc[0]))
        self.assertTrue(pd.isna(result.loc[result['OrganizationId'] == 2, 'RT0006'].iloc[0]))
        
        # Check that extreme values are capped
        self.assertEqual(result.loc[result['OrganizationId'] == 1, 'RT0029'].iloc[0], 10)
        self.assertEqual(result.loc[result['OrganizationId'] == 2, 'RT0029'].iloc[0], -10)
    
    def test_get_financial_ratios(self):
        """Test fetching financial ratios from database"""
        mock_conn = Mock()
        
        with patch('pandas.read_sql') as mock_read_sql:
            mock_read_sql.return_value = self.mock_financial_data
            
            result = self.mapper.get_financial_ratios(mock_conn)
            
            # Check that read_sql was called
            mock_read_sql.assert_called_once()
            
            # Check that result contains expected data
            self.assertEqual(len(result), 3)
            self.assertIn('RT0006', result.columns)
            self.assertIn('RT0029', result.columns)
    
    def test_map_financial_variables(self, mock_read_sql):
        """Test main mapping function"""
        mock_conn = Mock()
        
        # Mock the database calls
        mock_read_sql.side_effect = [
            self.mock_company_target,  # company target data
            self.mock_financial_data   # financial ratios
        ]
        
        with patch('pandas.read_sql', side_effect=mock_read_sql.side_effect):
            result = self.mapper.map_financial_variables(mock_conn)
            
            # Check that result contains both non-financial and financial variables
            self.assertIn('NoEmployees', result.columns)
            self.assertIn('RT0006', result.columns)
            self.assertIn('RT0029', result.columns)
            
            # Check that merge was done correctly
            self.assertEqual(len(result), 3)
            
            # Check that year_financials column was added
            self.assertIn('year_financials', result.columns)
            self.assertEqual(result['year_financials'].iloc[0], 2025)
    
    def test_save_to_database(self):
        """Test saving results to database"""
        mock_conn = Mock()
        test_data = pd.DataFrame({
            'OrganizationId': [1, 2],
            'RT0006': [0.1, 0.05],
            'RT0029': [0.05, 0.031]
        })
        
        with patch('pandas.DataFrame.to_sql') as mock_to_sql:
            self.mapper.save_to_database(test_data, mock_conn)
            
            # Check that to_sql was called
            mock_to_sql.assert_called_once()
            
            # Check table name format
            call_args = mock_to_sql.call_args
            self.assertIn('hdn_company_target_financial_202509', str(call_args))
    
    def test_financial_ratios_processing(self):
        """Test processing of financial ratios"""
        result = self.mapper.process_financial_ratios(self.mock_financial_data)
        
        # Check that all required ratio columns are present
        required_ratios = ['RT0006', 'RT0029', 'RT0068', 'RT0071', 'RT0156', 'RT0205']
        for ratio in required_ratios:
            self.assertIn(ratio, result.columns)
        
        # Check that ratios are preserved (not recalculated)
        expected_rt0006 = [0.1, 0.05, 0.05]
        np.testing.assert_array_almost_equal(result['RT0006'].values, expected_rt0006, decimal=3)
        
        expected_rt0029 = [0.05, 0.031, 0.033]
        np.testing.assert_array_almost_equal(result['RT0029'].values, expected_rt0029, decimal=3)
    
    def test_merge_logic(self):
        """Test the merge logic between company target and financial data"""
        mock_conn = Mock()
        
        with patch('pandas.read_sql') as mock_read_sql:
            mock_read_sql.side_effect = [
                self.mock_company_target,  # company target data
                self.mock_financial_data   # financial ratios
            ]
            
            with patch('pandas.read_sql', side_effect=mock_read_sql.side_effect):
                result = self.mapper.map_financial_variables(mock_conn)
                
                # Check that merge was done on correct keys
                # OrganizationId=1, year_financials=2024 should match Year_Report=2024
                org1_data = result[result['OrganizationId'] == 1]
                self.assertEqual(len(org1_data), 1)
                self.assertEqual(org1_data['RT0006'].iloc[0], 0.1)
                
                # OrganizationId=2, year_financials=2024 should match Year_Report=2024
                org2_data = result[result['OrganizationId'] == 2]
                self.assertEqual(len(org2_data), 1)
                self.assertEqual(org2_data['RT0006'].iloc[0], 0.05)
    
    def test_missing_values_handling(self):
        """Test handling of missing values in financial ratios"""
        # Create test data with missing values
        test_data = pd.DataFrame({
            'OrganizationId': [1, 2, 3],
            'Year_Report': [2024, 2024, 2023],
            'RT0006': [0.1, np.nan, 0.05],
            'RT0029': [np.nan, 0.031, 0.033]
        })
        
        result = self.mapper.process_financial_ratios(test_data)
        
        # Check that missing values are handled properly
        self.assertIn('RT0006', result.columns)
        self.assertIn('RT0029', result.columns)
        
        # Values should remain as NaN for now (will be filled in mapping step)
        self.assertTrue(pd.isna(result.loc[result['OrganizationId'] == 2, 'RT0006'].iloc[0]))
        self.assertTrue(pd.isna(result.loc[result['OrganizationId'] == 1, 'RT0029'].iloc[0]))


if __name__ == '__main__':
    unittest.main()
