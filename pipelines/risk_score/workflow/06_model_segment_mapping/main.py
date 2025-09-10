import pandas as pd
import numpy as np
import logging
from datetime import datetime
import os
import sys

# Setup logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

class ModelSegmentMapper:
    """
    Class để mapping model segment cho từng OrganizationId
    Bao gồm:
    1. Lấy dữ liệu từ bảng odtk_company_target_process05 (input từ step 05)
    2. Refresh bảng company_industry và company_size bằng SQL scripts
    3. Mapping Industry và Company Size vào company target
    4. Output: Bảng odtk_company_target_process06
    """
    
    def __init__(self, config_path: str = "config/segment_mapping.yaml"):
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
        
    def get_input_data(self):
        """
        Lấy dữ liệu input từ bảng odtk_company_target_process05
        """
        try:
            input_table = self.config['database']['input_table']
            query = f"SELECT * FROM {input_table}"
            df_input = pd.read_sql(query, self.conn41)
            logger.info(f"Đã lấy {len(df_input)} bản ghi từ {input_table}")
            return df_input
            
        except Exception as e:
            logger.error(f"Lỗi khi lấy input data: {e}")
            raise
            
    def refresh_company_industry(self):
        """
        Refresh bảng company_industry bằng SQL script
        """
        try:
            # Đọc SQL script từ file
            sql_file = "sql/refresh_company_industry.sql"
            with open(sql_file, 'r', encoding='utf-8') as file:
                sql_content = file.read()
            
            # Thực thi SQL để refresh data
            cursor = self.conn41.cursor()
            cursor.execute(sql_content)
            self.conn41.commit()
            
            logger.info("✅ Đã refresh bảng company_industry thành công")
            
        except Exception as e:
            logger.error(f"Lỗi khi refresh company_industry: {e}")
            raise
            
    def refresh_company_size(self):
        """
        Refresh bảng company_size bằng SQL script
        """
        try:
            # Đọc SQL script từ file
            sql_file = "sql/refresh_company_size.sql"
            with open(sql_file, 'r', encoding='utf-8') as file:
                sql_content = file.read()
            
            # Thực thi SQL để refresh data
            cursor = self.conn41.cursor()
            cursor.execute(sql_content)
            self.conn41.commit()
            
            logger.info("✅ Đã refresh bảng company_size thành công")
            
        except Exception as e:
            logger.error(f"Lỗi khi refresh company_size: {e}")
            raise
        
    def get_company_industry_data(self):
        """
        Lấy dữ liệu Industry từ bảng đã refresh
        """
        try:
            source_table = self.config['database']['source_tables']['company_industry']
            query = f"""
            SELECT OrganizationId, VSIC_L1, VSIC_L2, VSIC_L3, Industry
            FROM {source_table}
            """
            
            df_industry = pd.read_sql(query, self.conn41)
            logger.info(f"Đã lấy {len(df_industry)} bản ghi company industry")
            return df_industry
            
        except Exception as e:
            logger.error(f"Lỗi khi lấy company industry: {e}")
            raise
            
    def get_company_size_data(self):
        """
        Lấy dữ liệu Company Size từ bảng đã refresh
        """
        try:
            source_table = self.config['database']['source_tables']['company_size']
            sort_by = self.config['database']['sort_by']
            keep_strategy = self.config['database']['keep_strategy']
            
            query = f"""
            SELECT OrganizationId, reportyear, CompanySize
            FROM (
                SELECT OrganizationId, reportyear, CompanySize,
                       ROW_NUMBER() OVER (PARTITION BY OrganizationId ORDER BY {sort_by} DESC) as rn
                FROM {source_table}
            ) ranked
            WHERE rn = 1
            """
            
            df_size = pd.read_sql(query, self.conn41)
            logger.info(f"Đã lấy {len(df_size)} bản ghi company size (mới nhất)")
            return df_size
            
        except Exception as e:
            logger.error(f"Lỗi khi lấy company size: {e}")
            raise
            
    def apply_company_size_mapping(self, df_size):
        """
        Áp dụng mapping rules cho Company Size theo config
        """
        try:
            df_mapped = df_size.copy()
            mapping_rules = self.config['company_size_mapping']
            
            # Áp dụng mapping rules
            df_mapped['CompanySize'] = df_mapped['CompanySize'].map(mapping_rules).fillna(df_mapped['CompanySize'])
            
            logger.info("✅ Đã áp dụng company size mapping rules")
            return df_mapped
            
        except Exception as e:
            logger.error(f"Lỗi khi áp dụng company size mapping: {e}")
            return df_size
            
    def apply_industry_mapping(self, df_industry):
        """
        Áp dụng mapping rules cho Industry theo config
        """
        try:
            df_mapped = df_industry.copy()
            mapping_rules = self.config['industry_mapping']
            
            # Áp dụng mapping rules
            df_mapped['Industry'] = df_mapped['Industry'].map(mapping_rules).fillna(df_mapped['Industry'])
            
            logger.info("✅ Đã áp dụng industry mapping rules")
            return df_mapped
            
        except Exception as e:
            logger.error(f"Lỗi khi áp dụng industry mapping: {e}")
            return df_industry
            
    def map_model_segments(self, company_target_input):
        """
        Mapping model segments vào company target input
        Args:
            company_target_input: DataFrame từ bảng odtk_company_target_process05
        Returns:
            DataFrame company_target với đầy đủ thông tin model segments
        """
        try:
            logger.info("Bắt đầu mapping model segments")
            
            # Bước 1: Refresh các bảng source
            self.refresh_company_industry()
            self.refresh_company_size()
            
            # Bước 2: Lấy dữ liệu Industry
            df_industry = self.get_company_industry_data()
            df_industry = self.apply_industry_mapping(df_industry)
            
            # Bước 3: Lấy dữ liệu Company Size
            df_size = self.get_company_size_data()
            df_size = self.apply_company_size_mapping(df_size)
            
            # Bước 4: Mapping Industry vào company target
            company_target_with_segments = company_target_input.merge(
                df_industry, 
                how='left', 
                on='OrganizationId'
            )
            
            # Bước 5: Mapping Company Size vào company target
            company_target_with_segments = company_target_with_segments.merge(
                df_size[['OrganizationId', 'CompanySize']], 
                how='left', 
                on='OrganizationId'
            )
            
            # Bước 6: Đổi tên cột CompanySize thành CompanySize_fn
            company_target_with_segments = company_target_with_segments.rename(
                columns={'CompanySize': 'CompanySize_fn'}
            )
            
            # Bước 7: Sắp xếp lại cột theo thứ tự mong muốn
            final_columns = self.config['output']['final_columns']
            available_columns = [col for col in final_columns if col in company_target_with_segments.columns]
            company_target_with_segments = company_target_with_segments[available_columns]
            
            # Bước 8: Validation theo config
            self._validate_output(company_target_with_segments)
            
            logger.info(f"Hoàn thành mapping model segments")
            logger.info(f"Kết quả: {len(company_target_with_segments)} bản ghi")
            logger.info(f"Số DN có Industry: {company_target_with_segments['Industry'].notnull().sum()}")
            logger.info(f"Số DN có CompanySize: {company_target_with_segments['CompanySize_fn'].notnull().sum()}")
            
            return company_target_with_segments
            
        except Exception as e:
            logger.error(f"Lỗi trong workflow mapping model segments: {e}")
            raise
            
    def _validate_output(self, df):
        """
        Validation output theo rules trong config
        """
        try:
            validation_config = self.config['validation']
            
            # Kiểm tra missing values
            if validation_config.get('check_missing_values', False):
                missing_percentage = (df.isnull().sum().sum() / (df.shape[0] * df.shape[1])) * 100
                max_missing = validation_config.get('max_missing_percentage', 5.0)
                
                if missing_percentage > max_missing:
                    logger.warning(f"⚠️ Missing values percentage ({missing_percentage:.2f}%) vượt quá giới hạn ({max_missing}%)")
                else:
                    logger.info(f"✅ Missing values percentage: {missing_percentage:.2f}% (OK)")
            
            # Kiểm tra invalid segments
            if validation_config.get('check_invalid_segments', False):
                invalid_segments = df[
                    (df['CompanySize_fn'].isnull()) | 
                    (df['Industry'].isnull())
                ].shape[0]
                
                if invalid_segments > 0:
                    logger.warning(f"⚠️ Phát hiện {invalid_segments} bản ghi có segments không hợp lệ")
                else:
                    logger.info("✅ Tất cả bản ghi đều có segments hợp lệ")
            
            logger.info("✅ Validation hoàn thành")
            
        except Exception as e:
            logger.warning(f"⚠️ Lỗi trong validation: {e}")
            
    def save_company_target_with_segments(self, company_target_with_segments):
        """
        Lưu company target với segments vào bảng odtk_company_target_process06
        Args:
            company_target_with_segments: DataFrame company target đã có segments
        """
        try:
            target_table = self.config['database']['target_table']
            
            # Lưu vào database sử dụng SQL Server native method
            self._save_to_sql_server(company_target_with_segments, target_table)
            
            logger.info(f"Đã lưu {len(company_target_with_segments)} bản ghi vào bảng {target_table}")
            
            return target_table
            
        except Exception as e:
            logger.error(f"Lỗi khi lưu company target với segments vào database: {e}")
            raise
    
    def _save_to_sql_server(self, df, table_name):
        """
        Lưu DataFrame vào SQL Server sử dụng native method
        """
        try:
            cursor = self.conn41.cursor()
            
            # Bước 1: Xử lý NaN values trước khi lưu
            df_clean = self._clean_dataframe_for_sql(df)
            logger.info(f"Đã làm sạch data: {len(df_clean)} bản ghi")
            
            # Bước 2: Drop table nếu tồn tại
            drop_sql = f"IF OBJECT_ID('{table_name}', 'U') IS NOT NULL DROP TABLE {table_name}"
            cursor.execute(drop_sql)
            
            # Bước 3: Tạo table mới với cấu trúc phù hợp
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
            
            # Bước 4: Insert data
            if len(df_clean) > 0:
                placeholders = ', '.join(['?' for _ in df_clean.columns])
                insert_sql = f"INSERT INTO {table_name} VALUES ({placeholders})"
                
                # Convert DataFrame thành list of tuples
                data_to_insert = [tuple(row) for row in df_clean.values]
                
                # Insert từng batch để tránh memory issues
                batch_size = 1000
                for i in range(0, len(data_to_insert), batch_size):
                    batch = data_to_insert[i:i + batch_size]
                    cursor.executemany(insert_sql, batch)
                    logger.info(f"Đã insert batch {i//batch_size + 1}/{(len(data_to_insert) + batch_size - 1)//batch_size}")
            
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
                    # Xử lý thêm: chuyển đổi tất cả giá trị không phải float/None thành None
                    df_clean[col] = df_clean[col].apply(lambda x: float(x) if pd.notna(x) and x != '' and str(x).strip() != '' else None)
                elif df_clean[col].dtype in ['int64', 'int32']:
                    # Với cột int: giữ nguyên 0, thay NaN và empty string bằng None (NULL)
                    df_clean[col] = df_clean[col].where(df_clean[col].notna(), None)  # NaN -> NULL
                    # Xử lý empty string trong cột int (nếu có)
                    df_clean[col] = df_clean[col].replace('', None)
                    # Xử lý thêm: chuyển đổi tất cả giá trị không phải int/None thành None
                    df_clean[col] = df_clean[col].apply(lambda x: int(x) if pd.notna(x) and x != '' and str(x).strip() != '' else None)
                elif df_clean[col].dtype == 'object':
                    # Với cột object (string): giữ nguyên giá trị hợp lệ, thay NaN và empty string bằng None (NULL)
                    df_clean[col] = df_clean[col].where(df_clean[col].notna(), None)  # NaN -> NULL
                    # Xử lý empty string
                    df_clean[col] = df_clean[col].replace('', None)
                    # Xử lý thêm: chuyển đổi empty string và whitespace thành None
                    df_clean[col] = df_clean[col].apply(lambda x: x if pd.notna(x) and str(x).strip() != '' else None)
                elif 'datetime' in str(df_clean[col].dtype):
                    # Với cột datetime: thay NaN và empty string bằng None (NULL)
                    df_clean[col] = df_clean[col].where(df_clean[col].notna(), None)  # NaN -> NULL
                    # Xử lý empty string trong cột datetime (nếu có)
                    df_clean[col] = df_clean[col].replace('', None)
            
            # Bước 3: Kiểm tra và xử lý triệt để empty strings còn sót
            for col in df_clean.columns:
                # Kiểm tra xem có empty string nào còn sót không
                if (df_clean[col] == '').any():
                    logger.warning(f"⚠️ Phát hiện empty string còn sót trong cột {col}, chuyển thành None")
                    df_clean[col] = df_clean[col].replace('', None)
                
                # Kiểm tra whitespace strings
                if df_clean[col].dtype == 'object':
                    whitespace_mask = df_clean[col].apply(lambda x: isinstance(x, str) and x.strip() == '')
                    if whitespace_mask.any():
                        logger.warning(f"⚠️ Phát hiện whitespace string trong cột {col}, chuyển thành None")
                        df_clean[col] = df_clean[col].apply(lambda x: None if isinstance(x, str) and x.strip() == '' else x)
            
            # Bước 4: Log thông tin sau khi xử lý
            logger.info("📊 Data types và NaN values sau khi xử lý:")
            for col in df_clean.columns:
                final_nan_count = df_clean[col].isna().sum() if hasattr(df_clean[col], 'isna') else 0
                final_empty_count = (df_clean[col] == '').sum() if hasattr(df_clean[col], '__eq__') else 0
                logger.info(f"  - {col}: {df_clean[col].dtype} | NaN: {final_nan_count} | Empty: {final_empty_count}")
            
            # Bước 5: Kiểm tra cột nào có vấn đề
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
            
            # Bước 6: Debug - Kiểm tra từng giá trị trong cột VSIC_L3 (Parameter 8)
            logger.info("🔍 Debug: Kiểm tra chi tiết cột VSIC_L3 (Parameter 8):")
            if 'VSIC_L3' in df_clean.columns:
                vsic_l3_col = df_clean['VSIC_L3']
                for idx, val in enumerate(vsic_l3_col):
                    if pd.isna(val):
                        logger.info(f"  - Row {idx}: NaN -> None")
                    elif val == '':
                        logger.info(f"  - Row {idx}: Empty string -> None")
                    elif isinstance(val, str):
                        logger.info(f"  - Row {idx}: String '{val}' -> None")
                    else:
                        logger.info(f"  - Row {idx}: {val} (type: {type(val)})")
            
            # Bước 7: Đảm bảo tất cả NaN và empty string đều được chuyển thành None
            df_clean = df_clean.replace([np.nan, '', 'nan', 'NaN', 'NAN'], None)
            
            # Bước 8: Kiểm tra cuối cùng
            logger.info("�� Kiểm tra cuối cùng - Tất cả giá trị trong DataFrame:")
            for col in df_clean.columns:
                unique_vals = df_clean[col].dropna().unique()
                logger.info(f"  - {col}: {len(unique_vals)} unique values, types: {[type(v) for v in unique_vals[:5]]}")
            
            return df_clean
            
        except Exception as e:
            logger.error(f"❌ Lỗi khi làm sạch DataFrame: {e}")
            raise
                
    def run_model_segment_mapping(self, run_month):
        """
        Chạy toàn bộ workflow model segment mapping
        Args:
            run_month: Tháng chạy (format: 'YYYY-MM')
        Returns:
            DataFrame company_target đã có đầy đủ model segments
        """
        try:
            logger.info(f"Bắt đầu workflow model segment mapping cho {run_month}")
            
            # Bước 1: Lấy input data từ step 05
            company_target_input = self.get_input_data()
            
            # Bước 2: Mapping model segments
            company_target_with_segments = self.map_model_segments(company_target_input)
            
            # Bước 3: Lưu vào database
            table_name = self.save_company_target_with_segments(company_target_with_segments)
            
            logger.info(f"Hoàn thành workflow model segment mapping cho {run_month}")
            logger.info(f"Bảng lưu: {table_name}")
            
            return company_target_with_segments
            
        except Exception as e:
            logger.error(f"Lỗi trong workflow model segment mapping: {e}")
            raise

def main():
    """Main function để chạy model segment mapping workflow"""
    try:
        # Khởi tạo processor
        processor = ModelSegmentMapper()
        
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
        
        # Kết nối server 133 và 26 (nếu cần)
        conn133 = None
        conn26 = None
        
        # Kết nối databases
        processor.connect_databases(conn41, conn133, conn26)
        
        # Chạy workflow với tháng hiện tại
        from datetime import datetime
        current_date = datetime.now()
        run_month = f"{current_date.year}-{current_date.month:02d}"
        
        logger.info(f"�� Bắt đầu chạy model segment mapping cho tháng: {run_month}")
        
        # Chạy workflow
        result = processor.run_model_segment_mapping(run_month)
        
        logger.info("✅ Hoàn thành model segment mapping workflow!")
        logger.info(f"📊 Kết quả: {len(result)} bản ghi")
        
        return result
        
    except Exception as e:
        logger.error(f"❌ Lỗi trong main: {e}")
        raise

if __name__ == "__main__":
    main()