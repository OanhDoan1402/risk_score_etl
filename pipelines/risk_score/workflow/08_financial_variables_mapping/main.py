"""
Financial Variables Mapping
Step 08: Mapping financial variables

This module maps financial variables for each OrganizationId:
- Financial ratios (RT0006, RT0029, RT0045, etc.)
- Merge with non-financial variables from step 07
"""

import pandas as pd
import numpy as np
import yaml
import os
from pathlib import Path
from typing import Dict, List, Optional, Tuple
import logging

# Setup logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


class FinancialVariablesMapper:
    """
    Maps financial variables for each OrganizationId
    
    Financial Variables:
    - Income Statement ratios (RT0006, RT0029, etc.)
    - Balance Sheet ratios (RT0045, RT0067, etc.)
    - Cash Flow ratios (RT0089, RT0123, etc.)
    
    Output:
    - Raw financial variables merged with non-financial variables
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
            config_path = Path(__file__).parent / "config" / "financial_config.yaml"
        
        with open(config_path, 'r', encoding='utf-8') as file:
            self.config = yaml.safe_load(file)
        
        logger.info(f"Initialized FinancialVariablesMapper for {run_month}")
    
    def get_financial_ratios(self, conn41) -> pd.DataFrame:
        """
        Get financial ratios directly from FGFB_CORA_DE_FinancialRatioYear
        
        Returns:
            DataFrame with financial ratios (RT variables)
        """
        logger.info("Fetching financial ratios...")
        
        sql_file = Path(__file__).parent / "sql" / "get_financial_data.sql"
        with open(sql_file, 'r', encoding='utf-8') as file:
            sql_query = file.read()
        
        # Replace placeholder with actual run_month
        sql_query = sql_query.replace('{run_month}', self.run_month.replace('-', ''))
        
        try:
            df_financial = pd.read_sql(sql_query, conn41)
            logger.info(f"Retrieved {len(df_financial)} financial ratio records")
            return df_financial
        except Exception as e:
            logger.error(f"Error fetching financial ratios: {e}")
            raise
    
    def process_financial_ratios(self, df_financial: pd.DataFrame) -> pd.DataFrame:
        """
        Process financial ratios from FGFB_CORA_DE_FinancialRatioYear
        
        Args:
            df_financial: Financial ratios data
            
        Returns:
            DataFrame with processed financial ratios
        """
        logger.info("Processing financial ratios...")
        
        df_ratios = df_financial.copy()
        
        # All 32 RT variables are already calculated, just need to clean them
        rt_columns = [col for col in df_ratios.columns if col.startswith('RT')]
        
        # Handle infinite values and outliers for all RT variables
        for col in rt_columns:
            if col in df_ratios.columns:
                # Replace infinite values with NaN
                df_ratios[col] = df_ratios[col].replace([np.inf, -np.inf], np.nan)
                
                # Cap extreme values (optional)
                df_ratios[col] = df_ratios[col].clip(-10, 10)
        
        logger.info(f"Processed {len(rt_columns)} financial ratios for {len(df_ratios)} records")
        return df_ratios
    
    def map_financial_variables(self, conn41) -> pd.DataFrame:
        """
        Main method to map financial variables
        
        Args:
            conn41: Database connection
            
        Returns:
            DataFrame with mapped financial variables
        """
        logger.info("Starting financial variables mapping...")
        
        try:
            # Get company target data from step 07
            company_target_sql = f"""
            SELECT * FROM {self.config['source_tables']['company_target']}_{self.run_month.replace('-', '')}
            WHERE year_report = {self.year_report} AND month_report = {self.month_report}
            """
            
            df_company_target = pd.read_sql(company_target_sql, conn41)
            logger.info(f"Retrieved {len(df_company_target)} company target records")
            
            # Get financial ratios
            df_financial = self.get_financial_ratios(conn41)
            
            # Process financial ratios
            df_ratios = self.process_financial_ratios(df_financial)
            
            # Merge with company target data
            # Merge theo OrganizationId và Year_Report (từ financial) với year_financials (từ company target)
            df_result = df_company_target.merge(
                df_ratios[['OrganizationId', 'Year_Report'] + 
                         [col for col in df_ratios.columns if col.startswith('RT')]],
                how='left',
                left_on=['OrganizationId', 'year_financials'],
                right_on=['OrganizationId', 'Year_Report']
            )
            
            # Drop duplicate columns
            df_result = df_result.drop(columns=['Year_Report'])
            
            # Fill missing values for financial ratios
            rt_columns = [col for col in df_result.columns if col.startswith('RT')]
            for col in rt_columns:
                df_result[col] = df_result[col].fillna(self.config['processing']['default_values']['missing_ratio'])
            
            # Add year_financials column
            df_result['year_financials'] = self.year_report
            
            logger.info(f"Successfully mapped financial variables for {len(df_result)} records")
            return df_result
            
        except Exception as e:
            logger.error(f"Error in mapping financial variables: {e}")
            raise
    
    def save_to_database(self, df_result: pd.DataFrame, conn41) -> None:
        """
        Save results to database
        
        Args:
            df_result: DataFrame with mapped variables
            conn41: Database connection
        """
        logger.info("Saving results to database...")
        
        table_name = f"{self.config['output']['table_name']}_{self.run_month.replace('-', '')}"
        schema = self.config['output']['schema']
        full_table_name = f"{schema}..{table_name}"
        
        try:
            # Save to database
            df_result.to_sql(
                table_name, 
                con=conn41, 
                schema=schema,
                if_exists='replace', 
                index=False
            )
            
            logger.info(f"Successfully saved {len(df_result)} records to {full_table_name}")
            
        except Exception as e:
            logger.error(f"Error saving to database: {e}")
            raise


def main(run_month: str, conn41) -> pd.DataFrame:
    """
    Main function to execute financial variables mapping
    
    Args:
        run_month: Month to process (format: 'YYYY-MM')
        conn41: Database connection
        
    Returns:
        DataFrame with mapped financial variables
    """
    mapper = FinancialVariablesMapper(run_month)
    df_result = mapper.map_financial_variables(conn41)
    mapper.save_to_database(df_result, conn41)
    return df_result


if __name__ == "__main__":
    # Example usage
    run_month = "2025-09"
    print(f"Financial Variables Mapping for {run_month}")
    print("This module should be called from Airflow DAG")
