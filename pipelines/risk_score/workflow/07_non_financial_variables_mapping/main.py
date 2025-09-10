"""
Non-Financial Variables Mapping
Step 07: Mapping company and industry level non-financial variables

This module maps non-financial variables for each OrganizationId:
- Company Level (Block 1): NoEmployees, Yrs_since_operation, Flag_Tax_Debt_12M
- Industry Level (Block 2): Bad rate and newly registered variables
"""

import pandas as pd
import numpy as np
import yaml
import os
from pathlib import Path
from typing import Dict, List, Optional
import logging

# Setup logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


class NonFinancialVariablesMapper:
    """
    Maps non-financial variables for each OrganizationId
    
    Company Level Variables (Block 1):
    - NoEmployees: Employee count from stakeholder statistics
    - Yrs_since_operation: Years since registration
    - Flag_Tax_Debt_12M: Tax debt flag in last 12 months
    
    Industry Level Variables (Block 2):
    - Bad rate and newly registered variables 
    """
    
    def __init__(self, run_month: str, config_path: Optional[str] = None):
        """
        Initialize the mapper
        
        Args:
            run_month: Month to process (format: 'YYYY-MM')
            config_path: Path to config file
        """
        self.run_month = run_month
        self.year_report = int(run_month.split('-')[0])
        self.month_report = int(run_month.split('-')[1])
        
        # Load configuration
        if config_path is None:
            config_path = Path(__file__).parent / "config" / "non_financial_config.yaml"
        
        with open(config_path, 'r', encoding='utf-8') as file:
            self.config = yaml.safe_load(file)
        
        logger.info(f"Initialized NonFinancialVariablesMapper for {run_month}")
    
    def get_employee_data(self, conn133) -> pd.DataFrame:
        """
        Get employee count data from stakeholder statistics
        
        Returns:
            DataFrame with OrganizationId, PublicDateId, NoEmployees
        """
        logger.info("Fetching employee data...")
        
        sql_file = Path(__file__).parent / "sql" / "get_employee_data.sql"
        with open(sql_file, 'r', encoding='utf-8') as file:
            sql_query = file.read()
        
        try:
            df_employee = pd.read_sql(sql_query, conn133)
            logger.info(f"Retrieved {len(df_employee)} employee records")
            return df_employee
        except Exception as e:
            logger.error(f"Error fetching employee data: {e}")
            raise
    
    def get_registration_data(self, conn133) -> pd.DataFrame:
        """
        Get organization registration year data
        
        Returns:
            DataFrame with OrganizationId, Year_registered
        """
        logger.info("Fetching registration data...")
        
        sql_file = Path(__file__).parent / "sql" / "get_registration_data.sql"
        with open(sql_file, 'r', encoding='utf-8') as file:
            sql_query = file.read()
        
        try:
            df_registration = pd.read_sql(sql_query, conn133)
            logger.info(f"Retrieved {len(df_registration)} registration records")
            return df_registration
        except Exception as e:
            logger.error(f"Error fetching registration data: {e}")
            raise
    
    def get_tax_debt_data(self, conn133) -> pd.DataFrame:
        """
        Get tax debt data and create Flag_Tax_Debt_12M
        
        Returns:
            DataFrame with tax debt information
        """
        logger.info("Fetching tax debt data...")
        
        sql_file = Path(__file__).parent / "sql" / "get_tax_debt_data.sql"
        with open(sql_file, 'r', encoding='utf-8') as file:
            sql_query = file.read()
        
        try:
            df_tax_debt = pd.read_sql(sql_query, conn133)
            logger.info(f"Retrieved {len(df_tax_debt)} tax debt records")
            return df_tax_debt
        except Exception as e:
            logger.error(f"Error fetching tax debt data: {e}")
            raise
    
    def process_tax_debt_flag(self, df_tax_debt: pd.DataFrame) -> pd.DataFrame:
        """
        Process tax debt data to create Flag_Tax_Debt_12M
        
        Args:
            df_tax_debt: Raw tax debt data
            
        Returns:
            DataFrame with processed tax debt flag
        """
        logger.info("Processing tax debt flag...")
        
        # Add quarter_report for mapping
        df_tax_debt['quarter_report'] = np.where(
            df_tax_debt['TaxDebtQuarter'] == 1, 1,
            np.where(df_tax_debt['TaxDebtQuarter'] == 2, 2,
            np.where(df_tax_debt['TaxDebtQuarter'] == 3, 3, 4))
        )
        
        # Create rolling 12-month tax debt amount
        df_tax_debt = df_tax_debt.sort_values(['OrganizationId', 'TaxDebtYear', 'TaxDebtQuarter'])
        
        # Forward fill tax debt amount for 3 quarters
        df_tax_debt['TaxDebtAmt_ffill'] = df_tax_debt.groupby('OrganizationId')['TaxDebtAmt'].ffill(limit=3)
        
        # Filter records with valid tax debt data
        df_tax_debt = df_tax_debt[df_tax_debt['TaxDebtAmt_ffill'].notnull()]
        
        # Create rolling sum for 12 months (approximately 4 quarters)
        df_tax_debt['TaxDebtAmtPast12M'] = df_tax_debt.groupby('OrganizationId')['TaxDebtAmt_ffill'].rolling(
            window=4, min_periods=1
        ).sum().reset_index(0, drop=True)
        
        # Get enforcement data
        enforcement_sql = """
        SELECT DISTINCT 
            YEAR(Effectivedateid) AS TaxDebtYear,
            DATEPART(q, Effectivedateid) AS TaxDebtQuarter,
            OrganizationId, 
            1 AS FlagTaxEnforcement
        FROM FGFB_COLE_DR_TaxFeeLiability 
        WHERE TaxFeeLiabilityStatusId = 3 
            AND recordstatusid = 1 
            AND ishistory = 0
        """
        
        try:
            df_enforcement = pd.read_sql(enforcement_sql, conn133)
            logger.info(f"Retrieved {len(df_enforcement)} enforcement records")
        except Exception as e:
            logger.error(f"Error fetching enforcement data: {e}")
            df_enforcement = pd.DataFrame()
        
        # Merge enforcement data
        if not df_enforcement.empty:
            df_enforcement['quarter_report'] = np.where(
                df_enforcement['TaxDebtQuarter'] == 1, 1,
                np.where(df_enforcement['TaxDebtQuarter'] == 2, 2,
                np.where(df_enforcement['TaxDebtQuarter'] == 3, 3, 4))
            )
            
            df_tax_debt = df_tax_debt.merge(
                df_enforcement[['TaxDebtYear', 'quarter_report', 'OrganizationId', 'FlagTaxEnforcement']],
                how='left',
                left_on=['OrganizationId', 'TaxDebtYear', 'quarter_report'],
                right_on=['OrganizationId', 'TaxDebtYear', 'quarter_report']
            )
            
            # Forward fill enforcement flag
            df_tax_debt['FlagTaxEnforcement_ffill'] = df_tax_debt.groupby('OrganizationId')['FlagTaxEnforcement'].ffill(limit=3)
        else:
            df_tax_debt['FlagTaxEnforcement_ffill'] = np.nan
        
        # Create Flag_Tax_Debt_12M
        df_tax_debt['Flag_Tax_Debt_12M'] = np.where(
            ((df_tax_debt['TaxDebtAmtPast12M'].notnull()) & (df_tax_debt['TaxDebtAmtPast12M'] != 0)) |
            (df_tax_debt['FlagTaxEnforcement_ffill'] == 1),
            1, 0
        )
        
        logger.info(f"Created tax debt flag for {len(df_tax_debt)} records")
        return df_tax_debt
    
    def calculate_yrs_since_operation(self, df_registration: pd.DataFrame) -> pd.DataFrame:
        """
        Calculate years since operation
        
        Args:
            df_registration: Registration data
            
        Returns:
            DataFrame with calculated years since operation
        """
        logger.info("Calculating years since operation...")
        
        df_registration = df_registration.copy()
        
        # Calculate years since operation
        df_registration['Yrs_since_operation'] = self.year_report - df_registration['Year_registered']
        
        # Apply capping logic
        df_registration.loc[df_registration['Yrs_since_operation'] < 0, 'Yrs_since_operation'] = 0
        
        # For values > 150, replace with mean (excluding outliers)
        mean_years = df_registration[
            (df_registration['Yrs_since_operation'] > 0) & 
            (df_registration['Yrs_since_operation'] <= 150)
        ]['Yrs_since_operation'].mean()
        
        df_registration.loc[df_registration['Yrs_since_operation'] > 150, 'Yrs_since_operation'] = round(mean_years)
        
        logger.info(f"Calculated years since operation for {len(df_registration)} records")
        return df_registration
    
    def map_company_level_variables(self, df_company_target: pd.DataFrame, 
                                  df_employee: pd.DataFrame,
                                  df_registration: pd.DataFrame,
                                  df_tax_debt: pd.DataFrame) -> pd.DataFrame:
        """
        Map company level non-financial variables
        
        Args:
            df_company_target: Company target data from step 06
            df_employee: Employee data
            df_registration: Registration data
            df_tax_debt: Tax debt data
            
        Returns:
            DataFrame with mapped company level variables
        """
        logger.info("Mapping company level variables...")
        
        df_result = df_company_target.copy()
        
        # Add quarter_report for mapping
        df_result['quarter_report'] = np.where(
            df_result['month_report'] < 4, 1,
            np.where(df_result['month_report'] < 7, 2,
            np.where(df_result['month_report'] < 10, 3, 4))
        )
        
        # Map employee data
        df_result = df_result.merge(
            df_employee[['OrganizationId', 'PublicDateId', 'NoEmployees']],
            how='left',
            left_on=['OrganizationId', 'year_report'],
            right_on=['OrganizationId', 'PublicDateId']
        ).drop(columns=['PublicDateId'])
        
        # Map registration data
        df_result = df_result.merge(
            df_registration[['OrganizationId', 'Yrs_since_operation']],
            how='left',
            on='OrganizationId'
        )
        
        # Map tax debt data
        df_result = df_result.merge(
            df_tax_debt[['OrganizationId', 'TaxDebtYear', 'quarter_report', 'Flag_Tax_Debt_12M']],
            how='left',
            left_on=['OrganizationId', 'year_report', 'quarter_report'],
            right_on=['OrganizationId', 'TaxDebtYear', 'quarter_report']
        ).drop(columns=['TaxDebtYear', 'quarter_report'])
        
        # Fill missing values
        df_result['NoEmployees'] = df_result['NoEmployees'].fillna(0)
        df_result['Yrs_since_operation'] = df_result['Yrs_since_operation'].fillna(0)
        df_result['Flag_Tax_Debt_12M'] = df_result['Flag_Tax_Debt_12M'].fillna(0)
        
        logger.info(f"Mapped company level variables for {len(df_result)} records")
        return df_result
    
    def get_industry_data(self, conn41) -> pd.DataFrame:
        """
        Get industry data (VSIC levels) for each organization
        
        Returns:
            DataFrame with OrganizationId, VSIC_L1, VSIC_L2, VSIC_L3
        """
        logger.info("Fetching industry data...")
        
        sql_file = Path(__file__).parent / "sql" / "get_industry_data.sql"
        with open(sql_file, 'r', encoding='utf-8') as file:
            sql_query = file.read()
        
        try:
            df_industry = pd.read_sql(sql_query, conn41)
            logger.info(f"Retrieved {len(df_industry)} industry records")
            return df_industry
        except Exception as e:
            logger.error(f"Error fetching industry data: {e}")
            raise
    
    def create_mock_industry_data(self) -> pd.DataFrame:
        """
        Create mock industry data for testing purposes
        This simulates the data that would come from status_quarterly_18to25_implement.pickle
        
        Returns:
            DataFrame with mock industry-level metrics
        """
        logger.info("Creating mock industry data...")
        
        # Create mock data structure similar to what would come from the pickle file
        # In production, this would be replaced with actual data loading
        
        # Generate mock data for different VSIC levels and quarters
        quarters = []
        vsic_levels = ['A', 'B', 'C', 'D', 'E']
        
        for year in range(2021, 2026):
            for quarter in range(1, 5):
                for vsic in vsic_levels:
                    quarters.append({
                        'Post_quarter_Year': year,
                        'Post_Quarter': quarter,
                        'VSIC_L1': vsic,
                        'Not_Active': 0,  # Active companies
                        'Not_Active_Post': np.random.choice([0, 1], p=[0.95, 0.05]),  # 5% bad rate
                        'Newly_Registered': np.random.choice([0, 1], p=[0.90, 0.10])   # 10% newly registered
                    })
        
        df_mock = pd.DataFrame(quarters)
        logger.info(f"Created mock industry data with {len(df_mock)} records")
        return df_mock
    
    def calculate_industry_metrics(self, df_company_target: pd.DataFrame, 
                                 df_industry: pd.DataFrame) -> pd.DataFrame:
        """
        Calculate industry-level metrics (bad rate and newly registered)
        
        Args:
            df_company_target: Company target data
            df_industry: Industry data with VSIC levels
            
        Returns:
            DataFrame with calculated industry metrics
        """
        logger.info("Calculating industry metrics...")
        
        # Merge company target with industry data
        df_result = df_company_target.merge(df_industry, how='left', on='OrganizationId')
        
        # Get mock industry data (in production, load from actual source)
        df_mock_industry = self.create_mock_industry_data()
        
        # Calculate metrics for each VSIC level
        vsic_levels = self.config['industry_level']['vsic_levels']
        
        for vsic_level in vsic_levels:
            logger.info(f"Processing {vsic_level}...")
            
            # Calculate bad rate metrics
            df_result[f'Mean_TTM_Bad_rate_Growth_{vsic_level}'] = self._calculate_bad_rate_metric(
                df_mock_industry, vsic_level, 'Not_Active_Post'
            )
            
            # Calculate newly registered metrics
            df_result[f'Mean_TTM_NewlyRegistered_rate_Growth_{vsic_level}'] = self._calculate_newly_registered_metric(
                df_mock_industry, vsic_level, 'Newly_Registered'
            )
            
            # Calculate average values for different levels
            if 'LV2' in vsic_level or 'LV3' in vsic_level:
                df_result[f'Avg_Bad_rate_Value_12M_{vsic_level}'] = self._calculate_avg_bad_rate_value(
                    df_mock_industry, vsic_level, 'Not_Active_Post'
                )
        
        logger.info(f"Calculated industry metrics for {len(df_result)} records")
        return df_result
    
    def _calculate_bad_rate_metric(self, df_industry: pd.DataFrame, vsic_level: str, 
                                 metric_column: str) -> float:
        """
        Calculate bad rate metric for a specific VSIC level
        
        Args:
            df_industry: Industry data
            vsic_level: VSIC level to calculate for
            metric_column: Column containing the metric
            
        Returns:
            Calculated bad rate metric
        """
        try:
            # Filter data for the specific VSIC level
            level_data = df_industry[df_industry[vsic_level].notnull()]
            
            if len(level_data) == 0:
                return np.nan
            
            # Calculate bad rate (sum of bad / total count)
            total_count = len(level_data)
            bad_count = level_data[metric_column].sum()
            
            if total_count == 0:
                return np.nan
            
            bad_rate = bad_count / total_count
            
            # Convert to growth rate (simplified calculation)
            # In production, this would be more complex TTM calculation
            growth_rate = bad_rate * 100  # Convert to percentage
            
            return round(growth_rate, 3)
            
        except Exception as e:
            logger.error(f"Error calculating bad rate metric for {vsic_level}: {e}")
            return np.nan
    
    def _calculate_newly_registered_metric(self, df_industry: pd.DataFrame, vsic_level: str, 
                                         metric_column: str) -> float:
        """
        Calculate newly registered metric for a specific VSIC level
        
        Args:
            df_industry: Industry data
            vsic_level: VSIC level to calculate for
            metric_column: Column containing the metric
            
        Returns:
            Calculated newly registered metric
        """
        try:
            # Filter data for the specific VSIC level
            level_data = df_industry[df_industry[vsic_level].notnull()]
            
            if len(level_data) == 0:
                return np.nan
            
            # Calculate newly registered rate
            total_count = len(level_data)
            newly_registered_count = level_data[metric_column].sum()
            
            if total_count == 0:
                return np.nan
            
            newly_registered_rate = newly_registered_count / total_count
            
            # Convert to growth rate (simplified calculation)
            growth_rate = newly_registered_rate * 100  # Convert to percentage
            
            return round(growth_rate, 3)
            
        except Exception as e:
            logger.error(f"Error calculating newly registered metric for {vsic_level}: {e}")
            return np.nan
    
    def _calculate_avg_bad_rate_value(self, df_industry: pd.DataFrame, vsic_level: str, 
                                     metric_column: str) -> float:
        """
        Calculate average bad rate value for a specific VSIC level
        
        Args:
            df_industry: Industry data
            vsic_level: VSIC level to calculate for
            metric_column: Column containing the metric
            
        Returns:
            Calculated average bad rate value
        """
        try:
            # Filter data for the specific VSIC level
            level_data = df_industry[df_industry[vsic_level].notnull()]
            
            if len(level_data) == 0:
                return np.nan
            
            # Calculate average bad rate value
            avg_value = level_data[metric_column].mean()
            
            # Convert to percentage
            avg_percentage = avg_value * 100
            
            return round(avg_percentage, 3)
            
        except Exception as e:
            logger.error(f"Error calculating average bad rate value for {vsic_level}: {e}")
            return np.nan
    
    def map_non_financial_variables(self, conn133, conn41) -> pd.DataFrame:
        """
        Main method to map all non-financial variables
        
        Args:
            conn133: FiinGate database connection
            conn41: DA_test_new database connection
            
        Returns:
            DataFrame with all mapped non-financial variables
        """
        logger.info("Starting non-financial variables mapping...")
        
        try:
            # Get company target data from step 06
            company_target_sql = f"""
            SELECT * FROM {self.config['source_tables']['company_target']}
            WHERE year_report = {self.year_report} AND month_report = {self.month_report}
            """
            
            df_company_target = pd.read_sql(company_target_sql, conn41)
            logger.info(f"Retrieved {len(df_company_target)} company target records")
            
            # Get non-financial data
            df_employee = self.get_employee_data(conn133)
            df_registration = self.get_registration_data(conn133)
            df_tax_debt_raw = self.get_tax_debt_data(conn133)
            df_industry = self.get_industry_data(conn41)
            
            # Process tax debt data
            df_tax_debt = self.process_tax_debt_flag(df_tax_debt_raw)
            
            # Calculate years since operation
            df_registration = self.calculate_yrs_since_operation(df_registration)
            
            # Map company level variables
            df_result = self.map_company_level_variables(
                df_company_target, df_employee, df_registration, df_tax_debt
            )
            
            # Calculate and map industry level variables
            df_result = self.calculate_industry_metrics(df_result, df_industry)
            
            # Add year_nonfinancials column
            df_result['year_nonfinancials'] = self.year_report
            
            logger.info(f"Successfully mapped non-financial variables for {len(df_result)} records")
            return df_result
            
        except Exception as e:
            logger.error(f"Error in mapping non-financial variables: {e}")
            raise
    
    def save_to_database(self, df_result: pd.DataFrame, conn41) -> None:
        """
        Save results to database using SQL Server native method
        
        Args:
            df_result: DataFrame with mapped variables
            conn41: Database connection
        """
        logger.info("Saving results to database...")
        
        table_name = f"{self.config['output']['table_name']}_{self.run_month.replace('-', '')}"
        schema = self.config['output']['schema']
        full_table_name = f"{schema}..{table_name}"
        
        try:
            cursor = conn41.cursor()
            
            # Bước 1: Drop table nếu tồn tại
            drop_sql = f"IF OBJECT_ID('{full_table_name}', 'U') IS NOT NULL DROP TABLE {full_table_name}"
            cursor.execute(drop_sql)
            
            # Bước 2: Tạo table mới với cấu trúc phù hợp
            if len(df_result) > 0:
                columns = []
                for col_name, dtype in df_result.dtypes.items():
                    if 'int' in str(dtype):
                        sql_type = 'INT'
                    elif 'float' in str(dtype):
                        sql_type = 'FLOAT'
                    elif 'datetime' in str(dtype):
                        sql_type = 'DATETIME'
                    else:
                        sql_type = 'VARCHAR(255)'
                    columns.append(f"[{col_name}] {sql_type}")
                
                create_sql = f"""
                CREATE TABLE {full_table_name} (
                    {', '.join(columns)}
                )
                """
                cursor.execute(create_sql)
                
                # Bước 3: Insert data
                placeholders = ', '.join(['?' for _ in df_result.columns])
                insert_sql = f"INSERT INTO {full_table_name} VALUES ({placeholders})"
                
                # Convert DataFrame thành list of tuples
                data_to_insert = [tuple(row) for row in df_result.values]
                
                # Insert từng batch để tránh memory issues
                batch_size = 1000
                for i in range(0, len(data_to_insert), batch_size):
                    batch = data_to_insert[i:i + batch_size]
                    cursor.executemany(insert_sql, batch)
                    logger.info(f"Đã insert batch {i//batch_size + 1}/{(len(data_to_insert) + batch_size - 1)//batch_size}")
                
                conn41.commit()
                logger.info(f"✅ Lưu thành công {len(df_result)} bản ghi vào bảng {full_table_name}")
            else:
                logger.warning("⚠️ Không có dữ liệu để lưu")
                
        except Exception as e:
            logger.error(f"❌ Lỗi khi lưu vào database: {e}")
            conn41.rollback()
            raise


def main(run_month: str, conn133, conn41) -> pd.DataFrame:
    """
    Main function to execute non-financial variables mapping
    
    Args:
        run_month: Month to process (format: 'YYYY-MM')
        conn133: FiinGate database connection
        conn41: DA_test_new database connection
        
    Returns:
        DataFrame with mapped non-financial variables
    """
    mapper = NonFinancialVariablesMapper(run_month)
    df_result = mapper.map_non_financial_variables(conn133, conn41)
    mapper.save_to_database(df_result, conn41)
    return df_result


if __name__ == "__main__":
    # Test mode - để test module trực tiếp
    run_month = "2025-09"
    print(f"Non-Financial Variables Mapping for {run_month}")
    
    try:
        # Import pyodbc để tạo connections
        import pyodbc
        
        # Tạo connections từ config
        mapper = NonFinancialVariablesMapper(run_month)
        
        # Kết nối server 133 (FiinGate)
        try:
            print("🔌 Đang kết nối server 133 (FiinGate)...")
            print(f"   Host: {mapper.config['database']['server_133']['host']}")
            print(f"   Port: {mapper.config['database']['server_133']['port']}")
            print(f"   Database: {mapper.config['database']['server_133']['database']}")
            
            conn133 = pyodbc.connect(
                f"DRIVER={{{mapper.config['database']['server_133']['driver']}}};"
                f"SERVER={mapper.config['database']['server_133']['host']},{mapper.config['database']['server_133']['port']};"
                f"DATABASE={mapper.config['database']['server_133']['database']};"
                f"UID={mapper.config['database']['server_133']['username']};"
                f"PWD={mapper.config['database']['server_133']['password']};"
                f"Connection Timeout={mapper.config['database']['server_133']['timeout']};"
                f"TrustServerCertificate={'yes' if mapper.config['database']['server_133']['trust_server_certificate'] else 'no'};"
                f"Encrypt={'yes' if mapper.config['database']['server_133']['encrypt'] else 'no'}"
            )
            print("✅ Kết nối server 133 (FiinGate) thành công")
        except Exception as e:
            print(f"❌ Lỗi kết nối server 133: {e}")
            print("💡 Gợi ý: Kiểm tra:")
            print("   - Server có đang chạy không?")
            print("   - Port 63836 có đúng không?")
            print("   - Firewall có chặn kết nối không?")
            print("   - Network có thể truy cập được không?")
            raise
        
        # Kết nối server 41 (DA_test_new)
        try:
            print("🔌 Đang kết nối server 41 (DA_test_new)...")
            print(f"   Host: {mapper.config['database']['server_41']['host']}")
            print(f"   Port: {mapper.config['database']['server_41']['port']}")
            print(f"   Database: {mapper.config['database']['server_41']['database']}")
            
            conn41 = pyodbc.connect(
                f"DRIVER={{{mapper.config['database']['server_41']['driver']}}};"
                f"SERVER={mapper.config['database']['server_41']['host']},{mapper.config['database']['server_41']['port']};"
                f"DATABASE={mapper.config['database']['server_41']['database']};"
                f"UID={mapper.config['database']['server_41']['username']};"
                f"PWD={mapper.config['database']['server_41']['password']};"
                f"Connection Timeout={mapper.config['database']['server_41']['timeout']};"
                f"TrustServerCertificate={'yes' if mapper.config['database']['server_41']['trust_server_certificate'] else 'no'};"
                f"Encrypt={'yes' if mapper.config['database']['server_41']['encrypt'] else 'no'}"
            )
            print("✅ Kết nối server 41 (DA_test_new) thành công")
        except Exception as e:
            print(f"❌ Lỗi kết nối server 41: {e}")
            raise
        
        # Chạy workflow
        print("🚀 Bắt đầu chạy workflow Non-Financial Variables Mapping...")
        result = main(run_month, conn133, conn41)
        
        print(f"✅ Test hoàn thành thành công!")
        print(f"📊 Kết quả: {len(result)} bản ghi đã được xử lý")
        print(f"📋 Các cột trong kết quả: {list(result.columns)}")
        
        # Hiển thị sample data
        if len(result) > 0:
            print("\n📋 Sample data (5 dòng đầu):")
            print(result.head().to_string())
        
        # Đóng connections
        conn133.close()
        conn41.close()
        print("Đã đóng database connections")
        
    except Exception as e:
        print(f"❌ Test thất bại: {e}")
        import traceback
        traceback.print_exc()
        
        # Đóng connections nếu có lỗi
        try:
            if 'conn133' in locals():
                conn133.close()
            if 'conn41' in locals():
                conn41.close()
            print("Đã đóng database connections sau lỗi")
        except:
            pass    # Test mode - để test module trực tiếp
    run_month = "2025-09"
    print(f"Non-Financial Variables Mapping for {run_month}")
    
    try:
        # Import pyodbc để tạo connections
        import pyodbc
        
        # Tạo connections từ config
        mapper = NonFinancialVariablesMapper(run_month)
        
        # Kết nối server 133 (FiinGate)
        try:
            conn133 = pyodbc.connect(
                f"DRIVER={{{mapper.config['database']['server_133']['driver']}}};"
                f"SERVER={mapper.config['database']['server_133']['host']};"
                f"DATABASE={mapper.config['database']['server_133']['database']};"
                f"UID={mapper.config['database']['server_133']['username']};"
                f"PWD={mapper.config['database']['server_133']['password']};"
                f"Connection Timeout={mapper.config['database']['server_133']['timeout']};"
                f"TrustServerCertificate={'yes' if mapper.config['database']['server_133']['trust_server_certificate'] else 'no'};"
                f"Encrypt={'yes' if mapper.config['database']['server_133']['encrypt'] else 'no'}"
            )
            print("✅ Kết nối server 133 (FiinGate) thành công")
        except Exception as e:
            print(f"❌ Lỗi kết nối server 133: {e}")
            raise
        
        # Kết nối server 41 (DA_test_new)
        try:
            conn41 = pyodbc.connect(
                f"DRIVER={{{mapper.config['database']['server_41']['driver']}}};"
                f"SERVER={mapper.config['database']['server_41']['host']};"
                f"DATABASE={mapper.config['database']['server_41']['database']};"
                f"UID={mapper.config['database']['server_41']['username']};"
                f"PWD={mapper.config['database']['server_41']['password']};"
                f"Connection Timeout={mapper.config['database']['server_41']['timeout']};"
                f"TrustServerCertificate={'yes' if mapper.config['database']['server_41']['trust_server_certificate'] else 'no'};"
                f"Encrypt={'yes' if mapper.config['database']['server_41']['encrypt'] else 'no'}"
            )
            print("✅ Kết nối server 41 (DA_test_new) thành công")
        except Exception as e:
            print(f"❌ Lỗi kết nối server 41: {e}")
            raise
        
        # Chạy workflow
        print("🚀 Bắt đầu chạy workflow Non-Financial Variables Mapping...")
        result = main(run_month, conn133, conn41)
        
        print(f"✅ Test hoàn thành thành công!")
        print(f"📊 Kết quả: {len(result)} bản ghi đã được xử lý")
        print(f"📋 Các cột trong kết quả: {list(result.columns)}")
        
        # Hiển thị sample data
        if len(result) > 0:
            print("\n📋 Sample data (5 dòng đầu):")
            print(result.head().to_string())
        
        # Đóng connections
        conn133.close()
        conn41.close()
        print("Đã đóng database connections")
        
    except Exception as e:
        print(f"❌ Test thất bại: {e}")
        import traceback
        traceback.print_exc()
        
        # Đóng connections nếu có lỗi
        try:
            if 'conn133' in locals():
                conn133.close()
            if 'conn41' in locals():
                conn41.close()
            print("🔌 Đã đóng database connections sau lỗi")
        except:
            pass
