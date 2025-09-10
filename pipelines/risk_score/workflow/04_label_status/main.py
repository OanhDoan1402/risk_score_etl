"""
Task 04: Label Status - Cập nhật và tạo các bảng label status
Mục đích: 
- Kiểm tra kết quả từ Task 01 (có pull data quý mới không)
- Nếu có: Process bảng HDN_ABR_Enterprise_Status
- Nếu không: Chạy SQL để tạo các bảng khác
Schedule: Chạy sau khi có data mới từ Task 01
"""

import pandas as pd
import pyodbc
import yaml
import logging
import os
from datetime import datetime
from typing import Dict, List, Optional

# Setup logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

class LabelStatusProcessor:
    """Class để xử lý label status cho các doanh nghiệp"""
    
    def __init__(self, config_path: str = "config/label_status.yaml"):
        """Khởi tạo với config file"""
        self.config = self._load_config(config_path)
        self.abr_profile_conn = None
        self.target_conn = None
        
    def _load_config(self, config_path: str) -> Dict:
        """Load config từ YAML file"""
        try:
            with open(config_path, 'r', encoding='utf-8') as file:
                return yaml.safe_load(file)
        except Exception as e:
            logger.error(f"Không thể load config: {e}")
            raise
    
    def _connect_abr_profile_db(self) -> bool:
        """Kết nối database ABR_Profile trên server 41"""
        try:
            conn_str = (
                f"DRIVER={{ODBC Driver 17 for SQL Server}};"
                f"SERVER={self.config['abr_profile']['host']};"
                f"DATABASE={self.config['abr_profile']['database']};"
                f"UID={self.config['abr_profile']['username']};"
                f"PWD={self.config['abr_profile']['password']};"
                f"Connection Timeout=30;"
                f"Command Timeout=30;"
                f"TrustServerCertificate=yes;"
                f"Encrypt=no"
            )
            
            self.abr_profile_conn = pyodbc.connect(conn_str)
            logger.info("✅ Kết nối database ABR_Profile thành công")
            return True
        except Exception as e:
            logger.error(f"❌ Không thể kết nối database ABR_Profile: {e}")
            return False

    def _connect_target_db(self) -> bool:
        """Kết nối database target (41)"""
        try:
            conn_str = (
                f"DRIVER={{ODBC Driver 17 for SQL Server}};"
                f"SERVER={self.config['target']['host']};"
                f"DATABASE={self.config['target']['database']};"
                f"UID={self.config['target']['username']};"
                f"PWD={self.config['target']['password']};"
                f"Command Timeout=30;"
                f"TrustServerCertificate=yes;"
                f"Encrypt=no"
            )
            self.target_conn = pyodbc.connect(conn_str)
            logger.info("✅ Kết nối database target thành công")
            return True
        except Exception as e:
            logger.error(f"❌ Không thể kết nối database target: {e}")
            return False

    def _check_task01_result(self) -> Optional[str]:
        """Kiểm tra kết quả từ Task 01 - có pull data quý mới không"""
        try:
            logger.info("🔄 Kiểm tra kết quả từ Task 01...")
            
            # Phương án 1: Kiểm tra log file của Task 01
            log_file_path = os.path.join(os.path.dirname(__file__), '..', '01_extract_133_to_41', 'logs', 'extract.log')
            if os.path.exists(log_file_path):
                logger.info(f"✅ Tìm thấy log file: {log_file_path}")
                quarter_from_log = self._parse_log_file(log_file_path)
                if quarter_from_log:
                    return quarter_from_log
            
            # Phương án 2: Kiểm tra database - xem có bảng Stox mới nào được tạo không
            logger.info("🔄 Kiểm tra database để tìm bảng Stox mới...")
            return self._check_new_stox_tables()
            
        except Exception as e:
            logger.error(f"❌ Lỗi khi check kết quả Task 01: {e}")
            return None

    def _parse_log_file(self, log_file_path: str) -> Optional[str]:
        """Parse log file để tìm thông tin về quý mới"""
        try:
            with open(log_file_path, 'r', encoding='utf-8') as file:
                content = file.read()
                
            # Tìm pattern "Pull Stox QX_YYYY thành công"
            import re
            pattern = r"Pull Stox (Q\d+_\d{4}) thành công"
            match = re.search(pattern, content)
            
            if match:
                quarter = match.group(1)
                logger.info(f"✅ Tìm thấy trong log: Pull Stox {quarter} thành công")
                return quarter
            else:
                logger.info("ℹ️ Không tìm thấy thông tin pull Stox mới trong log")
                return None
                
        except Exception as e:
            logger.error(f"❌ Lỗi khi parse log file: {e}")
            return None

    def _check_new_stox_tables(self) -> Optional[str]:
        """Kiểm tra database để tìm bảng Stox mới"""
        try:
            # Kiểm tra bảng Stox mới nhất trên ABR_Profile
            sql = """
            SELECT TABLE_NAME
            FROM INFORMATION_SCHEMA.TABLES 
            WHERE TABLE_NAME LIKE 'Stox_Layout1_File1_Q%_%'
                AND TABLE_SCHEMA = 'dbo'
                AND TABLE_NAME LIKE '%_20%'
            ORDER BY 
                CAST(SUBSTRING(TABLE_NAME, CHARINDEX('_20', TABLE_NAME) + 1, 4) AS INT) DESC,
                CAST(SUBSTRING(TABLE_NAME, CHARINDEX('Q', TABLE_NAME) + 1, 1) AS INT) DESC
            """
            
            cursor = self.abr_profile_conn.cursor()
            cursor.execute(sql)
            results = cursor.fetchall()
            
            if results:
                latest_table = results[0][0]
                logger.info(f"✅ Bảng Stox mới nhất trên 41: {latest_table}")
                
                # Parse quý từ tên bảng
                quarter = self._parse_quarter_from_table_name(latest_table)
                
                # Kiểm tra xem bảng này có data mới không (so sánh với lần chạy trước)
                if self._is_new_data_available(quarter):
                    logger.info(f"✅ Phát hiện data quý mới: {quarter}")
                    return quarter
                else:
                    logger.info(f"ℹ️ Bảng {quarter} đã có data, không phải mới")
                    return None
            else:
                logger.info("ℹ️ Không tìm thấy bảng Stox nào trên 41")
                return None
                
        except Exception as e:
            logger.error(f"❌ Lỗi khi check database: {e}")
            return None

    def _parse_quarter_from_table_name(self, table_name: str) -> str:
        """Parse quý từ tên bảng Stox"""
        try:
            # Format: Stox_Layout1_File1_Q4_2024
            if '_Q' in table_name and '_20' in table_name:
                parts = table_name.split('_')
                for i, part in enumerate(parts):
                    if part.startswith('Q') and i + 1 < len(parts) and parts[i + 1].startswith('20'):
                        quarter = part
                        year = parts[i + 1]
                        return f"{quarter}_{year}"
            
            return "Q0_0000"
            
        except Exception as e:
            logger.error(f"❌ Lỗi khi parse quý từ {table_name}: {e}")
            return "Q0_0000"

    def _is_new_data_available(self, quarter: str) -> bool:
        """Kiểm tra xem quý này có data mới không (so sánh với lần chạy trước)"""
        try:
            # Kiểm tra bảng HDN_ABR_Enterprise_Status có data của quý này chưa
            record_date_id = self._get_record_date_id(quarter)
            
            sql = f"""
            SELECT COUNT(*) 
            FROM ABR_Profile..HDN_ABR_Enterprise_Status 
            WHERE RECORD_DATE_ID = '{record_date_id}'
            """
            
            cursor = self.abr_profile_conn.cursor()
            cursor.execute(sql)
            result = cursor.fetchone()
            count = result[0] if result else 0
            
            if count == 0:
                logger.info(f"✅ Quý {quarter} chưa có data trong HDN_ABR_Enterprise_Status")
                return True
            else:
                logger.info(f"ℹ️ Quý {quarter} đã có {count} records trong HDN_ABR_Enterprise_Status")
                return False
                
        except Exception as e:
            logger.error(f"❌ Lỗi khi kiểm tra data mới: {e}")
            return False

    def _get_record_date_id(self, quarter: str) -> str:
        """Tạo RECORD_DATE_ID từ quý (ví dụ: Q4_2024 → 202404)"""
        try:
            if quarter == "Q0_0000":
                return "000000"
            
            quarter_num = quarter.split('_')[0][1:]  # 4
            year = quarter.split('_')[1]            # 2024
            
            return f"{year}{quarter_num.zfill(2)}"  # 202404
            
        except Exception as e:
            logger.error(f"❌ Lỗi khi tạo RECORD_DATE_ID: {e}")
            return "000000"

    def process_enterprise_status(self, quarter: str) -> bool:
        """Process bảng HDN_ABR_Enterprise_Status với data quý mới"""
        try:
            logger.info(f"🔄 Process HDN_ABR_Enterprise_Status với quý {quarter}...")
            
            # Tạo RECORD_DATE_ID
            record_date_id = self._get_record_date_id(quarter)
            logger.info(f"📅 RECORD_DATE_ID: {record_date_id}")
            
            # Bước 1: Insert data từ Stox table
            insert_sql = f"""
            INSERT INTO ABR_Profile..HDN_ABR_Enterprise_Status
            ([LAST_UPDATED_DATE]
                  ,[LAST_AMENDMENT_DATE]
                  ,[ENT_INTERNAL_CODE]
                  ,ENTERPRISE_ID
                  ,[ENT_TAX_CODE]
                  ,[VIETNAMESE_NAME]
                  ,[REGISTRATION_DATE]
                  ,[NBRS_ENT_STATUS]
                  ,[GDT_ENT_STATUS]
                  ,[AMENDMENT_TYPE_NAME], RECORD_DATE_ID
            )
            SELECT [LAST_UPDATED_DATE]
                  ,[LAST_AMENDMENT_DATE]
                  ,[ENT_INTERNAL_CODE]
                  ,ENTERPRISE_ID
                  ,[ENT_TAX_CODE]
                  ,[VIETNAMESE_NAME]
                  ,[REGISTRATION_DATE]
                  ,[NBRS_ENT_STATUS]
                  ,[GDT_ENT_STATUS]
                  ,[AMENDMENT_TYPE_NAME]
                  , '{record_date_id}' as RECORD_DATE_ID
                  FROM Stox_Layout1_File1_{quarter};
            """
            
            cursor = self.abr_profile_conn.cursor()
            cursor.execute(insert_sql)
            logger.info(f"✅ Insert data từ Stox_Layout1_File1_{quarter} thành công")
            
            # Bước 2: Thêm cột OrganizationIdAdded nếu chưa có
            try:
                alter_sql = """
                ALTER TABLE ABR_Profile..HDN_ABR_Enterprise_Status  
                ADD OrganizationIdAdded VARCHAR(255);
                """
                cursor.execute(alter_sql)
                logger.info("✅ Thêm cột OrganizationIdAdded thành công")
            except Exception as e:
                # Cột đã tồn tại, bỏ qua
                logger.info("ℹ️ Cột OrganizationIdAdded đã tồn tại")
            
            # Bước 3: Update OrganizationIdAdded
            update_sql = """
            UPDATE t1
            SET t1.OrganizationIdAdded = t2.OrganizationId
            FROM ABR_Profile..HDN_ABR_Enterprise_Status t1
            LEFT JOIN ABR_Profile..stx_cpf_ABR_MappingOrganCodeAndEnterpriseId_Master_model t2 
                ON t1.enterprise_id = t2.enterprise_id
            WHERE t1.ent_tax_code is null;
            """
            
            cursor.execute(update_sql)
            logger.info("✅ Update OrganizationIdAdded thành công")
            
            self.abr_profile_conn.commit()
            logger.info(f"✅ Hoàn thành process HDN_ABR_Enterprise_Status cho quý {quarter}")
            return True
            
        except Exception as e:
            logger.error(f"❌ Lỗi khi process HDN_ABR_Enterprise_Status: {e}")
            self.abr_profile_conn.rollback()
            return False

    def create_enterprise_status_new(self) -> bool:
        """Tạo bảng odtk_ABR_Enterprise_Status_NEW"""
        try:
            logger.info("🆕 Tạo bảng odtk_ABR_Enterprise_Status_NEW...")
            
            # Đọc SQL script từ file
            sql_file = os.path.join(os.path.dirname(__file__), "sql", "create_enterprise_status_new.sql")
            with open(sql_file, 'r', encoding='utf-8') as file:
                sql = file.read()
            
            # Thực thi SQL
            cursor = self.abr_profile_conn.cursor()
            cursor.execute(sql)
            self.abr_profile_conn.commit()
            
            logger.info("✅ Tạo odtk_ABR_Enterprise_Status_NEW thành công")
            return True
            
        except Exception as e:
            logger.error(f"❌ Lỗi khi tạo odtk_ABR_Enterprise_Status_NEW: {e}")
            # Nếu lỗi là do table không tồn tại, thử tạo bảng trước
            if "Invalid object name" in str(e) or "does not exist" in str(e):
                logger.info("🔄 Thử tạo bảng odtk_ABR_Enterprise_Status_NEW trước...")
                try:
                    # Tạo bảng trống trước
                    create_table_sql = """
                    IF NOT EXISTS (SELECT * FROM INFORMATION_SCHEMA.TABLES WHERE TABLE_NAME = 'odtk_ABR_Enterprise_Status_NEW')
                    CREATE TABLE ABR_Profile..odtk_ABR_Enterprise_Status_NEW (
                        OrganizationId VARCHAR(255),
                        Year_Status INT,
                        Not_Active INT
                    )
                    """
                    cursor.execute(create_table_sql)
                    self.abr_profile_conn.commit()
                    logger.info("✅ Tạo bảng odtk_ABR_Enterprise_Status_NEW trước thành công")
                    
                    # Thử chạy lại SQL gốc
                    cursor.execute(sql)
                    self.abr_profile_conn.commit()
                    logger.info("✅ Tạo odtk_ABR_Enterprise_Status_NEW thành công sau khi tạo bảng")
                    return True
                except Exception as e2:
                    logger.error(f"❌ Lỗi khi tạo bảng trước: {e2}")
                    self.abr_profile_conn.rollback()
                    return False
            else:
                self.abr_profile_conn.rollback()
                return False

    def create_label_status(self) -> bool:
        """Tạo bảng odtk_Label_Status"""
        try:
            logger.info("🏷️ Tạo bảng odtk_Label_Status...")
            
            # Đọc SQL script từ file
            sql_file = os.path.join(os.path.dirname(__file__), "sql", "create_label_status.sql")
            with open(sql_file, 'r', encoding='utf-8') as file:
                sql = file.read()Ch
            
            # Thực thi SQL
            cursor = self.target_conn.cursor()
            cursor.execute(sql)
            self.target_conn.commit()
            
            logger.info("✅ Tạo odtk_Label_Status thành công")
            return True
            
        except Exception as e:
            logger.error(f"❌ Lỗi khi tạo odtk_Label_Status: {e}")
            # Nếu lỗi là do drop table không tồn tại, thử tạo bảng trực tiếp
            if "does not exist" in str(e) or "Invalid object name" in str(e):
                logger.info("🔄 Thử tạo bảng odtk_Label_Status trực tiếp...")
                try:
                    # Tạo bảng trống trước
                    create_table_sql = f"""
                    IF NOT EXISTS (SELECT * FROM INFORMATION_SCHEMA.TABLES WHERE TABLE_NAME = 'odtk_Label_Status')
                    CREATE TABLE DA_test_new..odtk_Label_Status (
                        OrganizationId {self.config['settings']['label_status_columns']['OrganizationId']},
                        Year_Status {self.config['settings']['label_status_columns']['Year_Status']},
                        Label_Status {self.config['settings']['label_status_columns']['Label_Status']}, 
                        UpdateDate {self.config['settings']['label_status_columns']['UpdateDate']}
                    )
                    """
                    cursor.execute(create_table_sql)
                    self.target_conn.commit()
                    logger.info("✅ Tạo bảng odtk_Label_Status trực tiếp thành công")
                    return True
                except Exception as e2:
                    logger.error(f"❌ Lỗi khi tạo bảng trực tiếp: {e2}")
                    self.target_conn.rollback()
                    return False
            else:
                self.target_conn.rollback()
                return False

    def create_model_label_status(self) -> bool:
        """Tạo bảng model_Label_Status_odtk"""
        try:
            logger.info("🆕 Tạo bảng model_Label_Status_odtk...")
            
            # Đọc SQL script từ file
            sql_file = os.path.join(os.path.dirname(__file__), "sql", "create_model_label_status.sql")
            with open(sql_file, 'r', encoding='utf-8') as file:
                sql = file.read()
            
            # Thực thi SQL
            cursor = self.target_conn.cursor()
            cursor.execute(sql)
            self.target_conn.commit()
            
            logger.info("✅ Tạo model_Label_Status_odtk thành công")
            return True
            
        except Exception as e:
            logger.error(f"❌ Lỗi khi tạo model_Label_Status_odtk: {e}")
            # Nếu lỗi là do drop table không tồn tại, thử tạo bảng trực tiếp
            if "does not exist" in str(e) or "Invalid object name" in str(e):
                logger.info("🔄 Thử tạo bảng model_Label_Status_odtk trực tiếp...")
                try:
                    # Tạo bảng trống trước
                    create_table_sql = f"""
                    IF NOT EXISTS (SELECT * FROM INFORMATION_SCHEMA.TABLES WHERE TABLE_NAME = 'model_Label_Status_odtk')
                    CREATE TABLE DA_test_new..model_Label_Status_odtk (
                        OrganizationId {self.config['settings']['model_label_status_columns']['OrganizationId']},
                        Year_Status {self.config['settings']['model_label_status_columns']['Year_Status']},
                        Label_Status {self.config['settings']['model_label_status_columns']['Label_Status']},
                        Type {self.config['settings']['model_label_status_columns']['Type']},
                        RN {self.config['settings']['model_label_status_columns']['RN']},
                        year_report {self.config['settings']['model_label_status_columns']['year_report']},
                        UpdateDate {self.config['settings']['model_label_status_columns']['UpdateDate']}
                    )
                    """
                    cursor.execute(create_table_sql)
                    self.target_conn.commit()
                    logger.info("✅ Tạo bảng model_Label_Status_odtk trực tiếp thành công")
                    return True
                except Exception as e2:
                    logger.error(f"❌ Lỗi khi tạo bảng trực tiếp: {e2}")
                    self.target_conn.rollback()
                    return False
            else:
                self.target_conn.rollback()
                return False

    def run_label_status_processing(self) -> Dict[str, bool]:
        """Chạy toàn bộ quá trình xử lý label status"""
        logger.info("=" * 80)
        logger.info("🚀 BẮT ĐẦU TASK 04: LABEL STATUS PROCESSING")
        logger.info("=" * 80)
        
        results = {}
        
        try:
            # Kết nối databases
            if not self._connect_abr_profile_db():
                raise Exception("❌ Không thể kết nối database ABR_Profile")
            
            if not self._connect_target_db():
                raise Exception("❌ Không thể kết nối database target")
            
            # Bước 1: Kiểm tra kết quả từ Task 01 (không chạy lại logic)
            logger.info("�� BƯỚC 1: Kiểm tra kết quả từ Task 01")
            new_quarter = self._check_task01_result()
            
            if new_quarter:
                # Bước 2: Process HDN_ABR_Enterprise_Status
                logger.info(f"�� BƯỚC 2: Process HDN_ABR_Enterprise_Status với quý {new_quarter}")
                results['process_enterprise_status'] = self.process_enterprise_status(new_quarter)
            else:
                logger.info("ℹ️ Không có data quý mới từ Task 01, bỏ qua bước process HDN_ABR_Enterprise_Status")
                results['process_enterprise_status'] = True  # Skip thành công
            
            # Bước 3: Tạo odtk_ABR_Enterprise_Status_NEW
            logger.info("�� BƯỚC 3: Tạo odtk_ABR_Enterprise_Status_NEW")
            results['create_enterprise_status_new'] = self.create_enterprise_status_new()
            
            # Bước 4: Tạo odtk_Label_Status
            logger.info("🏷️ BƯỚC 4: Tạo odtk_Label_Status")
            results['create_label_status'] = self.create_label_status()
            
            # Bước 5: Tạo model_Label_Status_odtk
            logger.info("�� BƯỚC 5: Tạo model_Label_Status_odtk")
            results['create_model_label_status'] = self.create_model_label_status()
            
            logger.info("✅ HOÀN THÀNH TASK 04: LABEL STATUS PROCESSING")
            return results
            
        except Exception as e:
            logger.error(f"❌ Lỗi trong run_label_status_processing: {e}")
            raise
        finally:
            # Đóng connections
            if self.abr_profile_conn:
                self.abr_profile_conn.close()
            if self.target_conn:
                self.target_conn.close()
            logger.info("🔒 Đã đóng tất cả connections")

def main():
    """Main function để chạy label status processing"""
    try:
        processor = LabelStatusProcessor()
        results = processor.run_label_status_processing()
        
        # Summary kết quả
        success_count = sum(results.values())
        total_count = len(results)
        
        logger.info("=" * 80)
        logger.info("🎯 KẾT QUẢ TASK 04: LABEL STATUS")
        logger.info("=" * 80)
        logger.info(f"Thành công: {success_count}/{total_count}")
        
        for step, success in results.items():
            status = "✅" if success else "❌"
            logger.info(f"{status} {step}")
        
        return results
        
    except Exception as e:
        logger.error(f"❌ Lỗi trong main: {e}")
        raise

if __name__ == "__main__":
    main()