import pandas as pd
import numpy as np
import logging
from datetime import datetime
import os
import sys

# Setup logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

class CompanyTargetPreparer:
    """
    Class để chuẩn bị dữ liệu company_target process cho tháng hiện tại
    Bao gồm:
    1. Lấy company target từ da_test_new..odtk_company_target (1 bản ghi/OrganizationId)
    2. Thêm year_report và month_report cho tháng hiện tại
    3. Merge với label status từ model_Label_Status_odtk theo rule: label_status của bản ghi có max year_report
    4. Xử lý active status từ FiinGate OrganizationInformation
    5. Tạo Label_Status_fn bằng cách fill từ năm liền trước nếu không có data hiện tại
    6. Xác định year_financials (YearCal) - chỉ lấy những năm có chỉ số tài chính trong khoảng 2 năm liền kề trước năm quan sát (t-1 hoặc t-2)
    Output: Bảng odtk_company_target_process trong database DA_test_new trên server 41
    """
    
    def __init__(self, config_path: str = "config/prepare_data_config.yaml"):
        self.config = self._load_config(config_path)
        self.conn41 = None
        self.conn133 = None
        self.conn26 = None
        
    def _load_config(self, config_path: str):
        """Load config từ YAML file"""
        try:
            import yaml
            with open(config_path, 'r', encoding='utf-8') as file:
                return yaml.safe_load(file)
        except Exception as e:
            logger.error(f"Không thể load config: {e}")
            raise
    
    def connect_databases(self, conn41, conn133, conn26):
        """Kết nối đến databases"""
        self.conn41 = conn41
        self.conn133 = conn133
        self.conn26 = conn26
        logger.info("Đã kết nối databases thành công")
        
    def get_company_target_base(self, run_month):
        """
        Lấy dữ liệu company target cơ bản từ da_test_new..odtk_company_target
        Chỉ lấy 1 bản ghi cho mỗi OrganizationId với year_report và month_report của tháng hiện tại
        """
        try:
            # Parse run_month để lấy year và month
            year_current = int(run_month.split('-')[0])
            month_current = int(run_month.split('-')[1])
            
            # Lấy company target và thêm year_report, month_report
            query = "SELECT OrganizationId FROM da_test_new..odtk_company_target"
            company_target = pd.read_sql(query, self.conn41)
            
            # Thêm cột year_report và month_report cho tháng hiện tại
            company_target['year_report'] = year_current
            company_target['month_report'] = month_current
            
            # Đảm bảo chỉ có 1 bản ghi cho mỗi OrganizationId
            company_target = company_target.drop_duplicates(subset=['OrganizationId'])
            
            logger.info(f"Đã lấy {len(company_target)} bản ghi company target cho {run_month}")
            logger.info(f"Year: {year_current}, Month: {month_current}")
            return company_target
            
        except Exception as e:
            logger.error(f"Lỗi khi lấy company target base: {e}")
            raise
            
    def get_label_status_yearly(self, year_current):
        """
        Lấy dữ liệu label status từ model_Label_Status_odtk
        Theo rule: lấy label_status của bản ghi có max year_report cho mỗi OrganizationId
        """
        try:
            query = """
            WITH RankedStatus AS (
                SELECT OrganizationId, year_report, Label_Status,
                       ROW_NUMBER() OVER (PARTITION BY OrganizationId ORDER BY year_report DESC) as rn
                FROM da_test_new..model_Label_Status_odtk
                WHERE year_report <= {}
            )
            SELECT OrganizationId, year_report, Label_Status
            FROM RankedStatus
            WHERE rn = 1
            """.format(year_current)
            
            df_status_yearly = pd.read_sql(query, self.conn41)
            logger.info(f"Đã lấy {len(df_status_yearly)} bản ghi label status (max year_report) cho năm {year_current}")
            return df_status_yearly
            
        except Exception as e:
            logger.error(f"Lỗi khi lấy label status yearly: {e}")
            raise
            
    def get_active_status_organinfo(self):
        """
        Lấy dữ liệu active status từ FiinGate OrganizationInformation
        """
        try:
            # Kiểm tra xem có kết nối được server 133 không
            if self.conn133 is None:
                logger.warning("⚠️ Không có kết nối server 133, tạo dữ liệu mặc định")
                # Tạo DataFrame rỗng với cấu trúc đúng
                return pd.DataFrame(columns=['OrganizationId', 'Label_Status_FGate', 'Year_UpdateDate'])
            
            query = """
            SELECT DISTINCT OrganizationId,
                CASE WHEN activestatusid IN (2,3,10,11) THEN 1 ELSE 0 END AS Label_Status_FGate, 
                YEAR(UpdateDate) AS Year_UpdateDate
            FROM FGFB_COIN_DR_OrganizationInformation a 
            LEFT JOIN (
                SELECT ModificationId, UpdateDate 
                FROM FGFB_COIN_DR_Modification
            ) b ON a.ModificationId = b.ModificationId
            WHERE a.RecordStatusId = 1 AND IsHistory = 0
            """
            active_stat_organinfo = pd.read_sql(query, self.conn133)
            logger.info(f"Đã lấy {len(active_stat_organinfo)} bản ghi active status organinfo")
            return active_stat_organinfo
            
        except Exception as e:
            logger.error(f"Lỗi khi lấy active status organinfo: {e}")
            logger.warning("⚠️ Tạo dữ liệu mặc định cho active status")
            # Tạo DataFrame rỗng với cấu trúc đúng
            return pd.DataFrame(columns=['OrganizationId', 'Label_Status_FGate', 'Year_UpdateDate'])
            
    def get_financial_ratio_years(self, organization_ids):
        """
        Lấy dữ liệu năm có chỉ số tài chính từ FGFB_CORA_DE_FinancialRatioYear
        Chỉ lấy cho các OrganizationId trong company target hiện tại
        """
        try:
            # Tạo list OrganizationId để query
            org_ids_str = ','.join(map(str, organization_ids))
            
            # Tính min_year động: năm hiện tại - 9
            from datetime import datetime
            current_year = datetime.now().year
            min_year = current_year - self.config['financial_year']['min_year_offset']
            
            query = f"""
            SELECT DISTINCT OrganizationId, ReportYear 
            FROM DA_test_new..FGFB_CORA_DE_FinancialRatioYear
            WHERE OrganizationId IN ({org_ids_str})
            AND ReportYear > {min_year}
            AND RecordStatusId = 1 AND IsHistory = 0
            """
            fratio = pd.read_sql(query, self.conn41)
            fratio['ReportYear'] = fratio['ReportYear'].astype('Int64')
            logger.info(f"Đã lấy {len(fratio)} bản ghi financial ratio years cho {len(organization_ids)} OrganizationId")
            return fratio
            
        except Exception as e:
            logger.error(f"Lỗi khi lấy financial ratio years: {e}")
            raise
            
    def prepare_company_target_final(self, run_month):
        """
        Chuẩn bị company target final với đầy đủ thông tin
        Args:
            run_month: Tháng chạy (format: 'YYYY-MM')
        Returns:
            DataFrame company_target đã được chuẩn bị hoàn chỉnh
        """
        try:
            logger.info(f"Bắt đầu chuẩn bị company target final cho {run_month}")
            
            # Bước 1: Lấy company target cơ bản
            company_target = self.get_company_target_base(run_month)
            
            # Bước 2: Lấy label status theo rule max year_report
            year_current = int(run_month.split('-')[0])
            df_status_yearly = self.get_label_status_yearly(year_current)
            
            # Bước 3: Merge label status vào company target (theo OrganizationId)
            company_target = company_target.merge(
                df_status_yearly, 
                how='left', 
                on=['OrganizationId'],
                suffixes=('', '_status')  # Giữ nguyên tên cột gốc, thêm suffix cho cột từ status
            )
            
            # Bước 4: Lấy active status từ FiinGate
            active_stat_organinfo = self.get_active_status_organinfo()
            
            # Bước 5: Merge active status vào company target
            company_target = company_target.merge(
                active_stat_organinfo, 
                how='left', 
                on=['OrganizationId']
            )
            
            # Bước 5.1: Fill giá trị mặc định cho các cột từ FiinGate nếu không có data
            if 'Label_Status_FGate' not in company_target.columns:
                company_target['Label_Status_FGate'] = 0  # Mặc định active
            if 'Year_UpdateDate' not in company_target.columns:
                company_target['Year_UpdateDate'] = company_target['year_report']
            
            # Bước 6: Xử lý forward fill cho Label_Status từ năm liền trước
            # Sắp xếp theo year_report để đảm bảo thứ tự đúng
            company_target = company_target.sort_values('year_report')
            
            # Forward fill Label_Status theo OrganizationId (từ năm liền trước)
            company_target['Label_Status_ffill'] = company_target.groupby('OrganizationId')['Label_Status'].ffill()
            
            # Bước 7: Tạo Label_Status_fn (final) - ưu tiên Label_Status hiện tại, nếu không có thì dùng năm liền trước
            company_target['Label_Status_fn'] = np.where(
                company_target['Label_Status'].notnull(),
                company_target['Label_Status'],  # Giữ nguyên Label_Status nếu có
                company_target['Label_Status_ffill']  # Dùng năm liền trước nếu không có
            )
            
            # Bước 8: Xử lý trường hợp đặc biệt (FG=0, ABR=1 => final=1)
            # Nếu Label_Status_fn = 0 (từ FiinGate) nhưng Label_Status_ffill = 1 (từ ABR năm trước) => final = 1
            special_cases = company_target.loc[
                (company_target['Label_Status_fn'] == 0) & 
                (company_target['Label_Status_ffill'] == 1)
            ].shape[0]
            logger.info(f"Phát hiện {special_cases} trường hợp đặc biệt (FG=0, ABR=1)")
            
            company_target.loc[
                (company_target['Label_Status_fn'] == 0) & 
                (company_target['Label_Status_ffill'] == 1), 
                'Label_Status_fn'
            ] = 1
            
            # Bước 9: Lấy dữ liệu năm tài chính
            organization_ids = company_target['OrganizationId'].unique().tolist()
            fratio = self.get_financial_ratio_years(organization_ids)
            
            # Bước 10: Xác định year_financials (YearCal) - chỉ lấy những năm có chỉ số tài chính
            # Logic: chỉ lấy những năm có chỉ số tài chính trong khoảng 2 năm liền kề trước năm quan sát (t-1 hoặc t-2)
            
            # Bước 10.1: Set year_financials = year_report - 1 (t-1)
            company_target['year_financials'] = company_target['year_report'] - 1
            
            # Bước 10.2: Merge với BCTC năm t-1 để kiểm tra có chỉ số tài chính không
            company_target = company_target.merge(
                fratio, 
                how='left',
                left_on=['OrganizationId', 'year_financials'], 
                right_on=['OrganizationId', 'ReportYear']
            )
            
            # Bước 10.3: Nếu không có BCTC năm t-1, thử năm t-2
            company_target.loc[company_target['ReportYear'].isnull(), 'year_financials'] = company_target['year_report'] - 2
            
            # Bước 10.4: Merge lại với BCTC năm t-2
            company_target = company_target.drop(columns='ReportYear').merge(
                fratio, 
                how='left',
                left_on=['OrganizationId', 'year_financials'], 
                right_on=['OrganizationId', 'ReportYear']
            )
            
            # Bước 10.5: Nếu vẫn không có chỉ số tài chính, set year_financials = NaN
            company_target.loc[
                (company_target['ReportYear'].isnull()) & 
                (company_target['year_financials'] == company_target['year_report'] - 2), 
                'year_financials'
            ] = np.nan
            
            # Bước 10.6: Xóa cột ReportYear tạm thời
            company_target = company_target.drop(columns='ReportYear')
            
            # Bước 11: Set year_financials = NaN cho các DN không hoạt động
            company_target.loc[company_target['Label_Status_fn'] == 1, 'year_financials'] = np.nan
            
            # Bước 12: Xử lý đặc biệt cho 6 tháng đầu năm (nếu không có t-1, t-2 thì thử t-3)
            company_target.loc[
                (company_target['month_report'] <= 6) & 
                (company_target['year_financials'].isnull()) & 
                (company_target['Label_Status_fn'] == 0), 
                'year_financials'
            ] = company_target['year_report'] - 3
            
            # Bước 12.1: Merge lại với BCTC năm t-3 để kiểm tra
            company_target = company_target.merge(
                fratio, 
                how='left',
                left_on=['OrganizationId', 'year_financials'], 
                right_on=['OrganizationId', 'ReportYear']
            )
            
            # Bước 12.2: Nếu vẫn không có chỉ số tài chính, set year_financials = NaN
            company_target.loc[company_target['ReportYear'].isnull(), 'year_financials'] = np.nan
            company_target = company_target.drop(columns='ReportYear')
            
            logger.info(f"Hoàn thành chuẩn bị company target final cho {run_month}")
            logger.info(f"Kết quả: {len(company_target)} bản ghi")
            logger.info(f"Số DN có year_financials: {company_target['year_financials'].notnull().sum()}")
            logger.info(f"Số DN không hoạt động: {company_target['Label_Status_fn'].sum()}")
            
            return company_target
            
        except Exception as e:
            logger.error(f"Lỗi trong workflow prepare company target: {e}")
            raise
            
    def save_company_target_final(self, company_target, run_month):
        """
        Lưu company target process vào database
        Args:
            company_target: DataFrame company target đã chuẩn bị
            run_month: Tháng chạy
        """
        try:
            # Sử dụng tên bảng cố định từ config
            table_name = self.config['database']['target_table_name']
            
            # Lưu vào database sử dụng SQL Server native method
            self._save_to_sql_server(company_target, table_name)
            
            logger.info(f"Đã lưu {len(company_target)} bản ghi company target process vào bảng {table_name}")
            
            return table_name
            
        except Exception as e:
            logger.error(f"Lỗi khi lưu company target final vào database: {e}")
            raise
    
    def _debug_dataframe_before_save(self, df):
        """
        Debug DataFrame trước khi lưu để tìm vấn đề
        """
        try:
            logger.info("�� Debug DataFrame trước khi lưu:")
            logger.info(f"  - Shape: {df.shape}")
            logger.info(f"  - Columns: {list(df.columns)}")
            logger.info(f"  - Data types: {dict(df.dtypes)}")
            
            # Kiểm tra từng cột
            for i, col in enumerate(df.columns):
                col_info = {
                    'index': i,
                    'name': col,
                    'dtype': str(df[col].dtype),
                    'nan_count': df[col].isna().sum(),
                    'unique_count': df[col].nunique(),
                    'sample_values': df[col].dropna().head(3).tolist()
                }
                logger.info(f"  - Cột {i}: {col_info}")
                
                # Kiểm tra giá trị đặc biệt
                if df[col].dtype in ['float64', 'float32']:
                    inf_count = np.isinf(df[col]).sum()
                    if inf_count > 0:
                        logger.warning(f"    ⚠️ Cột {col} có {inf_count} giá trị inf")
                    
                    # Kiểm tra giá trị không phải float
                    non_float_count = 0
                    for val in df[col].dropna():
                        if not isinstance(val, (float, int)) and val is not None:
                            non_float_count += 1
                            logger.warning(f"    ⚠️ Cột {col} có giá trị không phải float: {val} (type: {type(val)})")
                    
                    if non_float_count > 0:
                        logger.warning(f"    ⚠️ Cột {col} có {non_float_count} giá trị không phải float")
            
        except Exception as e:
            logger.error(f"❌ Lỗi khi debug DataFrame: {e}")      
    
    def _save_to_sql_server(self, df, table_name):
        """
        Lưu DataFrame vào SQL Server sử dụng native method
        """
        try:
            cursor = self.conn41.cursor()
            
            # Bước 1: Debug DataFrame trước khi xử lý
            self._debug_dataframe_before_save(df)
            
            # Bước 2: Xử lý NaN values trước khi lưu
            df_clean = self._clean_dataframe_for_sql(df)
            logger.info(f"Đã làm sạch data: {len(df_clean)} bản ghi")
            
            # Bước 3: Drop table nếu tồn tại
            drop_sql = f"IF OBJECT_ID('{table_name}', 'U') IS NOT NULL DROP TABLE {table_name}"
            cursor.execute(drop_sql)
            
            # Bước 4: Tạo table mới với cấu trúc phù hợp
            columns = []
            for col_name, dtype in df_clean.dtypes.items():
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
            CREATE TABLE {table_name} (
                {', '.join(columns)}
            )
            """
            cursor.execute(create_sql)
            logger.info(f"✅ Đã tạo table {table_name} với {len(columns)} cột")
            
            # Bước 5: Insert data từng record để debug
            if len(df_clean) > 0:
                placeholders = ', '.join(['?' for _ in df_clean.columns])
                insert_sql = f"INSERT INTO {table_name} VALUES ({placeholders})"
                
                # Insert từng record để debug
                for idx, row in df_clean.iterrows():
                    try:
                        # Convert row thành tuple và xử lý None values
                        row_values = []
                        for val in row.values:
                            if pd.isna(val):
                                row_values.append(None)
                            else:
                                row_values.append(val)
                        
                        cursor.execute(insert_sql, tuple(row_values))
                        
                        if (idx + 1) % 10 == 0:  # Log mỗi 10 records
                            logger.info(f"✅ Đã insert record {idx + 1}/{len(df_clean)}")
                            
                    except Exception as e:
                        logger.error(f"❌ Lỗi khi insert record {idx + 1}: {e}")
                        logger.error(f"  Record data: {row.to_dict()}")
                        raise
            
            self.conn41.commit()
            logger.info(f"✅ Lưu thành công {len(df_clean)} bản ghi vào bảng {table_name}")
            
        except Exception as e:
            logger.error(f"❌ Lỗi khi lưu vào SQL Server: {e}")
            self.conn41.rollback()
            raise
    
    def _clean_dataframe_for_sql(self, df):
        """
        Làm sạch DataFrame để có thể lưu vào SQL Server
        - Giữ nguyên giá trị 0 (thực sự là 0)
        - Thay thế NaN và empty string bằng NULL (None) để SQL Server xử lý
        """
        try:
            df_clean = df.copy()
            
            # Bước 1: Log thông tin về data types và NaN values trước khi xử lý
            logger.info("📊 Data types và NaN values trước khi xử lý:")
            for col in df_clean.columns:
                nan_count = df_clean[col].isna().sum()
                empty_string_count = (df_clean[col] == '').sum() if df_clean[col].dtype == 'object' else 0
                sample_values = df_clean[col].dropna().head(3).tolist()
                logger.info(f"  - {col}: {df_clean[col].dtype} | NaN: {nan_count} | Empty: {empty_string_count} | Sample: {sample_values}")
            
            # Bước 2: Xử lý NaN values và empty strings - phân biệt với giá trị 0
            for col in df_clean.columns:
                if df_clean[col].dtype in ['float64', 'float32']:
                    # Với cột float: giữ nguyên 0.0, thay NaN và empty string bằng None (NULL)
                    df_clean[col] = df_clean[col].replace([np.inf, -np.inf], None)  # inf -> NULL
                    df_clean[col] = df_clean[col].where(df_clean[col].notna(), None)  # NaN -> NULL
                    # Xử lý empty string trong cột float (nếu có)
                    df_clean[col] = df_clean[col].replace('', None)
                elif df_clean[col].dtype in ['int64', 'int32']:
                    # Với cột int: giữ nguyên 0, thay NaN và empty string bằng None (NULL)
                    df_clean[col] = df_clean[col].where(df_clean[col].notna(), None)  # NaN -> NULL
                    # Xử lý empty string trong cột int (nếu có)
                    df_clean[col] = df_clean[col].replace('', None)
                elif df_clean[col].dtype == 'object':
                    # Với cột object (string): giữ nguyên giá trị hợp lệ, thay NaN và empty string bằng None (NULL)
                    df_clean[col] = df_clean[col].where(df_clean[col].notna(), None)  # NaN -> NULL
                    # Xử lý empty string
                    df_clean[col] = df_clean[col].replace('', None)
                elif 'datetime' in str(df_clean[col].dtype):
                    # Với cột datetime: thay NaN và empty string bằng None (NULL)
                    df_clean[col] = df_clean[col].where(df_clean[col].notna(), None)  # NaN -> NULL
                    # Xử lý empty string trong cột datetime (nếu có)
                    df_clean[col] = df_clean[col].replace('', None)
            
            # Bước 3: Log thông tin sau khi xử lý
            logger.info("📊 Data types và NaN values sau khi xử lý:")
            for col in df_clean.columns:
                final_nan_count = df_clean[col].isna().sum() if hasattr(df_clean[col], 'isna') else 0
                final_empty_count = (df_clean[col] == '').sum() if hasattr(df_clean[col], '__eq__') else 0
                logger.info(f"  - {col}: {df_clean[col].dtype} | NaN: {final_nan_count} | Empty: {final_empty_count}")
            
            # Bước 4: Kiểm tra cột nào có vấn đề
            problematic_cols = []
            for col in df_clean.columns:
                if df_clean[col].dtype in ['float64', 'float32']:
                    # Kiểm tra xem có giá trị nào không phải float hoặc None không
                    for val in df_clean[col].dropna():
                        if not isinstance(val, (float, int)) and val is not None:
                            problematic_cols.append((col, val, type(val)))
                
                # Kiểm tra empty string
                if (df_clean[col] == '').any():
                    problematic_cols.append((col, '', 'empty_string'))
            
            if problematic_cols:
                logger.warning("⚠️ Phát hiện cột có giá trị không phù hợp:")
                for col, val, val_type in problematic_cols:
                    logger.warning(f"  - {col}: {val} (type: {val_type})")
            
            return df_clean
            
        except Exception as e:
            logger.error(f"❌ Lỗi khi làm sạch DataFrame: {e}")
            raise
            
    def run_prepare_data(self, run_month):
        """
        Chạy toàn bộ workflow prepare data
        Args:
            run_month: Tháng chạy (format: 'YYYY-MM')
        Returns:
            DataFrame company_target đã được chuẩn bị hoàn chỉnh
        """
        try:
            logger.info(f"Bắt đầu workflow prepare data cho {run_month}")
            
            # Chuẩn bị company target final
            company_target = self.prepare_company_target_final(run_month)
            
            # Lưu vào database
            table_name = self.save_company_target_final(company_target, run_month)
            
            logger.info(f"Hoàn thành workflow prepare data cho {run_month}")
            logger.info(f"Bảng lưu: {table_name} trong database DA_test_new trên server 41")
            
            return company_target
            
        except Exception as e:
            logger.error(f"Lỗi trong workflow prepare data: {e}")
            raise

def main():
    """Main function để chạy prepare data workflow"""
    try:
        # Khởi tạo processor
        processor = CompanyTargetPreparer()
        
        # Kết nối databases từ config
        import pyodbc
        
        # Kết nối server 41 (DA_test_new)
        try:
            conn41 = pyodbc.connect(
                f"DRIVER={{{processor.config['database']['server_41']['driver']}}};"
                f"SERVER={processor.config['database']['server_41']['host']};"
                f"DATABASE={processor.config['database']['server_41']['database']};"
                f"UID={processor.config['database']['server_41']['username']};"
                f"PWD={processor.config['database']['server_41']['password']};"
                f"Connection Timeout={processor.config['database']['server_41']['timeout']};"
                f"TrustServerCertificate={'yes' if processor.config['database']['server_41']['trust_server_certificate'] else 'no'};"
                f"Encrypt={'yes' if processor.config['database']['server_41']['encrypt'] else 'no'}"
            )
            logger.info("✅ Kết nối server 41 thành công")
        except Exception as e:
            logger.error(f"❌ Không thể kết nối server 41: {e}")
            conn41 = None
            logger.warning("⚠️ Sử dụng mock connection cho server 41")
        
        # Kết nối server 133 (FiinGate) - Sử dụng SERVER=host,port format
        try:
            conn133 = pyodbc.connect(
                f"DRIVER={{{processor.config['database']['server_133']['driver']}}};"
                f"SERVER={processor.config['database']['server_133']['host']},{processor.config['database']['server_133']['port']};"
                f"DATABASE={processor.config['database']['server_133']['database']};"
                f"UID={processor.config['database']['server_133']['username']};"
                f"PWD={processor.config['database']['server_133']['password']};"
                f"Connection Timeout={processor.config['database']['server_133']['timeout']};"
                f"TrustServerCertificate={'yes' if processor.config['database']['server_133']['trust_server_certificate'] else 'no'};"
                f"Encrypt={'yes' if processor.config['database']['server_133']['encrypt'] else 'no'}"
            )
            logger.info("✅ Kết nối server 133 thành công")
        except Exception as e:
            logger.error(f"❌ Không thể kết nối server 133: {e}")
            conn133 = None
            logger.warning("⚠️ Sử dụng mock connection cho server 133")
        
        # Kết nối server 26 (nếu cần)
        conn26 = None
        
        # Kết nối databases
        processor.connect_databases(conn41, conn133, conn26)
        
        # Chạy workflow với tháng hiện tại
        from datetime import datetime
        current_date = datetime.now()
        run_month = f"{current_date.year}-{current_date.month:02d}"
        
        logger.info(f"🚀 Bắt đầu chạy prepare data cho tháng: {run_month}")
        
        # Chạy workflow
        result = processor.run_prepare_data(run_month)
        
        logger.info("✅ Hoàn thành prepare data workflow!")
        logger.info(f"📊 Kết quả: {len(result)} bản ghi")
        
        return result
        
    except Exception as e:
        logger.error(f"❌ Lỗi trong main: {e}")
        raise

if __name__ == "__main__":
    main()
