import pandas as pd
import logging
from typing import Dict
from datetime import datetime

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

class CompanyTargetUpdater:
    """Cập nhật bảng Company Target"""
    
    def __init__(self):
        """Khởi tạo với config cố định"""
        self.config = {
            'years_back': 9,  # Số năm lùi
            'report_form_ids': [1, 8, 9, 10, 11, 12, 13, 14, 15, 16, 43],
            'group_id_range': [79, 82],
            'target_table': 'odtk_company_target'  # Bảng target
        }
        self.conn133 = None
        self.conn41 = None
        
    def get_dynamic_min_year(self) -> int:
        """Tính toán min year động: năm hiện tại - 9"""
        current_year = datetime.now().year
        min_year = current_year - self.config['years_back']
        logger.info(f"Năm hiện tại: {current_year}, Min ReportYear: >= {min_year}")
        return min_year
        
    def connect_databases(self, conn133, conn41):
        """Kết nối databases"""
        self.conn133 = conn133
        self.conn41 = conn41
        logger.info("Đã kết nối databases")
    
    def get_company_target_pre(self) -> pd.DataFrame:
        """Lấy danh sách OrganizationId"""
        try:
            # Lấy min year động
            min_year = self.get_dynamic_min_year()
            
            sql = f"""
            SELECT DISTINCT a.OrganizationId 
            FROM DA_test_new..FGFB_COFS_DR_IncomeStatement a 
            LEFT JOIN DA_test_new..FGFB_COFS_DR_BalanceSheet b ON a.OrganizationId = b.OrganizationId 
                                                               AND a.PeriodId = b.PeriodId 
                                                               AND b.RecordStatusId = 1 AND b.IsHistory = 0
            WHERE 1=1 AND a.RecordStatusId = 1 AND a.IsHistory = 0 AND a.ReportYear >= {min_year}
                AND (a.ReportFormId IN ({','.join(map(str, self.config['report_form_ids']))}) 
                    OR b.ReportFormId IN ({','.join(map(str, self.config['report_form_ids']))}))
            """
            
            logger.info(f"Đang lấy company_target_pre với ReportYear >= {min_year}...")
            company_target_pre = pd.read_sql(sql, self.conn41)
            logger.info(f"Đã lấy {len(company_target_pre)} OrganizationId từ company_target_pre")
            
            return company_target_pre
            
        except Exception as e:
            logger.error(f"Lỗi khi lấy company_target_pre: {e}")
            raise
    
    def get_not_company(self) -> pd.DataFrame:
        """Lấy danh sách OrganizationId cần loại trừ"""
        try:
            min_group_id, max_group_id = self.config['group_id_range']
            
            sql = f"""
            SELECT DISTINCT OrganizationId 
            FROM FiinGate..FGFB_COIN_DR_Organization_Group 
            WHERE 1 = 1 AND RecordStatusId = 1 AND IsHistory = 0
                AND (GroupId BETWEEN {min_group_id} AND {max_group_id}
                     OR GroupId IN (    SELECT DISTINCT GroupId FROM FGFB_COIN_DR_Group 
                                        WHERE 1 = 1 AND RecordStatusId = 1 AND IsHistory = 0
                                        AND ParentGroupId BETWEEN {min_group_id} AND {max_group_id}
                     ))
            """
            
            logger.info("Đang lấy not_company...")
            not_company = pd.read_sql(sql, self.conn133)
            logger.info(f"Đã lấy {len(not_company)} OrganizationId cần loại trừ")
            
            return not_company
            
        except Exception as e:
            logger.error(f"Lỗi khi lấy not_company: {e}")
            raise
    
    def update_company_target(self) -> pd.DataFrame:
        """Cập nhật bảng Company Target"""
        try:
            logger.info("Bắt đầu cập nhật Company Target...")
            
            # Bước 1: Lấy company_target_pre
            company_target_pre = self.get_company_target_pre()
            
            # Bước 2: Lấy not_company
            not_company = self.get_not_company()
            
            # Bước 3: Loại trừ not_company
            company_target = company_target_pre[~company_target_pre['OrganizationId'].isin(not_company['OrganizationId'])]
            
            logger.info(f"Hoàn thành! Company Target có {len(company_target)} OrganizationId")
            
            return company_target
            
        except Exception as e:
            logger.error(f"Lỗi khi cập nhật Company Target: {e}")
            raise


    def save_to_database(self, company_target: pd.DataFrame, table_name: str = None):
        """Lưu Company Target vào bảng DA_test_new.odtk_company_target"""
        try:
            if table_name is None:
                table_name = self.config['target_table']
            
            # Kiểm tra bảng có tồn tại không
            check_sql = f"""
            SELECT COUNT(*) 
            FROM INFORMATION_SCHEMA.TABLES 
            WHERE TABLE_NAME = 'odtk_company_target'
            """
            
            cursor = self.conn41.cursor()
            cursor.execute(check_sql)
            table_exists = cursor.fetchone()[0] > 0
            
            if not table_exists:
                # Tạo bảng nếu chưa có
                create_sql = f"""
                CREATE TABLE {table_name} (
                    OrganizationId INT PRIMARY KEY,
                    CreatedDate DATETIME DEFAULT GETDATE(),
                    UpdatedDate DATETIME DEFAULT GETDATE()
                )
                """
                cursor.execute(create_sql)
                self.conn41.commit()
                logger.info(f"Đã tạo bảng {table_name}")
            else:
                logger.info(f"Bảng {table_name} đã tồn tại")
            
            # Lưu dữ liệu sử dụng cursor thay vì pandas.to_sql
            if table_exists:
                # Xóa dữ liệu cũ
                delete_sql = f"DELETE FROM {table_name}"
                cursor.execute(delete_sql)
            
            # Insert dữ liệu mới
            for _, row in company_target.iterrows():
                insert_sql = f"INSERT INTO {table_name} (OrganizationId) VALUES (?)"
                org_id = int(row['OrganizationId'])
                cursor.execute(insert_sql, (org_id,))
            
            self.conn41.commit()
            cursor.close()
            
            logger.info(f"Đã lưu {len(company_target)} records vào bảng {table_name} trên database 41")
            
        except Exception as e:
            logger.error(f"Lỗi khi lưu vào database: {e}")
            raise


    def _ensure_table_exists(self, table_name: str):
        """Đảm bảo bảng target tồn tại trước khi insert"""
        try:
            # Kiểm tra bảng có tồn tại không
            check_sql = f"""
            SELECT COUNT(*) 
            FROM INFORMATION_SCHEMA.TABLES 
            WHERE TABLE_SCHEMA = 'odtk' 
            AND TABLE_NAME = 'company_target'
            """
            
            result = pd.read_sql(check_sql, self.conn41)
            table_exists = result.iloc[0, 0] > 0
            
            if not table_exists:
                # Tạo bảng nếu chưa có
                create_sql = f"""
                CREATE TABLE {table_name} (
                    OrganizationId INT PRIMARY KEY,
                    CreatedDate DATETIME DEFAULT GETDATE(),
                    UpdatedDate DATETIME DEFAULT GETDATE()
                )
                """
                self.conn41.execute(create_sql)
                self.conn41.commit()
                logger.info(f"Đã tạo bảng {table_name}")
            else:
                logger.info(f"Bảng {table_name} đã tồn tại")

            if table_exists:
                # Xóa dữ liệu cũ
                delete_sql=f"DELETE FROM {table_name}"
                cursor.execute(delete_sql)

            for _, row in company_target.iterrows():
                insert_sql = f"INSERT INTO {table_name} (OrganizationId) VALUES (?)"
                org_id = int(row['OrganizationId'])
                cursor.execute(insert_sql, (org_id,))
            
            self.conn41.commit()
            cursor.close()
            logger.info(f"Đã lưu {len(company_target)} records vào bảng {table_name} trên database 41")
        except Exception as e:
            logger.error(f"Lỗi khi kiểm tra/tạo bảng: {e}")
            raise


def main():
    try:
        # Khởi tạo updater
        updater = CompanyTargetUpdater()
        
        # Kết nối databases trực tiếp (cho test)
        import pyodbc
        
        # Kết nối database 133
        conn133 = pyodbc.connect(
            f"DRIVER={{ODBC Driver 17 for SQL Server}};"
            f"SERVER=113.160.94.133,63836;"
            f"DATABASE=FiinGate;"
            f"UID=BI.BA.Select;"
            f"PWD=lsdlwiEkmNDF09)(DNFNk878;"
            f"TrustServerCertificate=yes;"
            f"Encrypt=no;"
        )
        
        # Kết nối database 41
        conn41 = pyodbc.connect(
            f"DRIVER={{ODBC Driver 17 for SQL Server}};"
            f"SERVER=192.168.1.41,1433;"
            f"DATABASE=DA_test_new;"
            f"UID=BI_Model.ADMIN;"
            f"PWD=BI_Model.ADMIN@123;"
            f"TrustServerCertificate=yes;"
            f"Encrypt=no;"
        )
        
        # Kết nối vào updater
        updater.connect_databases(conn133, conn41)
        
        # Cập nhật Company Target
        company_target = updater.update_company_target()
        
        # Lưu vào bảng DA_test_new.odtk_company_target trên database 41
        updater.save_to_database(company_target)
        
        logger.info("Hoàn thành cập nhật Company Target!")
        
        # Đóng connections
        conn133.close()
        conn41.close()
        
    except Exception as e:
        logger.error(f"Lỗi trong main: {e}")
        raise

if __name__ == "__main__":
    main()