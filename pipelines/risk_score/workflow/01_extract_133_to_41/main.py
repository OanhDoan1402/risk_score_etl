"""
Task 01: Extract Data từ Database 133 → Database 41 + Server 39 → Server 41
Mục đích: 
- Luồng 1: Kéo dữ liệu Stox từ server 39 (Biinform_ExporttoHDD) về 41 (ABR_Profile) - chỉ quý mới
- Luồng 2: Kéo 4 bảng từ server 133 về 41 theo logic:
  + BalanceSheet & IncomeStatement: EXCEPT logic (insert mới, remove cũ) vào FiinGate
  + OrganizationInformation & Organization_Group: Full load (truncate + insert) vào FiinGate
Schedule: Ngày 28 hàng tháng
"""

import pandas as pd
import pyodbc
import yaml
import logging
import re
from datetime import datetime
from typing import Dict, List, Optional

# Setup logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

class DataExtractor:
    """Class để extract data theo logic mới: 39→41 (Stox) + 133→41 (4 bảng)"""
    
    def __init__(self, config_path: str = "config/table_mapping.yaml"):
        """Khởi tạo với config file"""
        self.config = self._load_config(config_path)
        self.source_conn = None  # 133
        self.target_conn = None  # 41 - DA_test_new
        self.target_fiinbox_conn = None  # 41 - FiinGate
        self.raw_39_conn = None  # 39 - Biinform_ExporttoHDD
        self.abr_profile_conn = None  # 41 - ABR_Profile
        
    def _load_config(self, config_path: str) -> Dict:
        """Load config từ YAML file"""
        try:
            with open(config_path, 'r', encoding='utf-8') as file:
                return yaml.safe_load(file)
        except Exception as e:
            logger.error(f"Không thể load config: {e}")
            raise
    
    def run_extract_optimized(self) -> Dict[str, bool]:
        """Chạy toàn bộ quá trình extract với logic mới"""
        start_time = datetime.now()
        logger.info("🚀 BẮT ĐẦU TASK 01: EXTRACT DATA THEO LOGIC MỚI")
        logger.info("=" * 80)
        logger.info("🎯 LUỒNG 1: Check và pull data từ 39 → 41 (Stox - chỉ quý mới)")
        logger.info("🎯 LUỒNG 2: Process 133 → 41 (4 bảng theo logic mới)")
        logger.info("=" * 80)
        
        try:
            # Luồng 1: Check và pull data từ server 39 về 41 (Stox data - chỉ quý mới)
            logger.info("\n📊 LUỒNG 1: EXTRACT 39 → 41 (STOX DATA - CHỈ QUÝ MỚI)")
            stox_results = self.extract_39_to_41()
            
            # Luồng 2: Process 133 → 41 theo logic mới
            logger.info("\n📊 LUỒNG 2: EXTRACT 133 → 41 (4 BẢNG - LOGIC MỚI)")
            main_results = self.extract_133_to_41_new_logic()
            
            # Kết hợp kết quả
            all_results = {**stox_results, **main_results}
            
            # In performance summary
            self._print_performance_summary(all_results, start_time)
            
            return all_results
            
        except Exception as e:
            logger.error(f"❌ Lỗi trong run_extract_optimized: {e}")
            raise

    def extract_39_to_41(self) -> Dict[str, bool]:
        """Luồng 1: Extract data từ server 39 (Biinform_ExporttoHDD) về 41 (ABR_Profile) - chỉ quý mới"""
        logger.info("=" * 80)
        logger.info("🚀 BẮT ĐẦU LUỒNG 1: EXTRACT 39 → 41 (STOX DATA - CHỈ QUÝ MỚI)")
        logger.info("=" * 80)
        
        results = {}
        
        try:
            # Kết nối databases
            if not self._connect_raw_39_db():
                raise Exception("❌ Không thể kết nối database 39 (Biinform_ExporttoHDD)")
            
            if not self._connect_abr_profile_db():
                raise Exception("❌ Không thể kết nối database ABR_Profile trên 41")
            
            # Bước 1: Kiểm tra quý mới từ server 39 (Biinform_ExporttoHDD)
            logger.info("🔍 BƯỚC 1: KIỂM TRA QUÝ MỚI TỪ SERVER 39 (Biinform_ExporttoHDD)")
            quarter_check = self._check_new_quarter_available()
            
            if quarter_check['has_new']:
                logger.info(f"🎯 {quarter_check['message']}")
                
                # Tự động pull data quý mới
                new_quarter = quarter_check['new_quarter']
                logger.info(f"🔄 Tự động pull data quý mới: {new_quarter}")
                
                stox_success = self._pull_stox_data_from_39(new_quarter)
                results[f"stox_{new_quarter}"] = stox_success
                
                if stox_success:
                    logger.info(f"✅ Pull Stox {new_quarter} thành công")
                else:
                    logger.error(f"❌ Pull Stox {new_quarter} thất bại")
            else:
                logger.info(f"ℹ️ {quarter_check['message']}")
                results["stox_check"] = True
            
            logger.info("✅ HOÀN THÀNH LUỒNG 1: EXTRACT 39 → 41")
            return results
            
        except Exception as e:
            logger.error(f"❌ Lỗi trong extract_39_to_41: {e}")
            raise
        finally:
            # Đóng connections
            if hasattr(self, 'raw_39_conn') and self.raw_39_conn:
                self.raw_39_conn.close()
            if hasattr(self, 'abr_profile_conn') and self.abr_profile_conn:
                self.abr_profile_conn.close()
            logger.info("🔒 Đã đóng connections 39 và ABR_Profile")

    def extract_133_to_41_new_logic(self) -> Dict[str, bool]:
        """Luồng 2: Extract 4 bảng từ server 133 về 41 theo LOGIC MỚI"""
        logger.info("=" * 80)
        logger.info("🚀 BẮT ĐẦU LUỒNG 2: EXTRACT 133 → 41 (4 BẢNG - LOGIC MỚI)")
        logger.info("=" * 80)
        logger.info("🎯 Logic mới:")
        logger.info("  - BalanceSheet & IncomeStatement: EXCEPT logic (insert mới, remove cũ) vào FiinGate")
        logger.info("  - OrganizationInformation & Organization_Group: Full load (truncate + insert) vào FiinGate")
        logger.info("=" * 80)
        
        results = {}
        
        try:
            # Kết nối source 133
            if not self._connect_source_db():
                raise Exception("❌ Không thể kết nối database 133")
            
            # Kết nối target databases
            if not self._connect_target_fiinbox_db():
                raise Exception("❌ Không thể kết nối database FiinGate trên 41")
            
            # Extract từng bảng theo logic mới
            for table_config in self.config['tables']:
                table_name = table_config['name']
                
                # Chỉ xử lý 4 bảng chính (không phải Stox)
                if "Stox" in table_name:
                    continue
                
                logger.info(f"\n📊 BẢNG: {table_name}")
                
                try:
                    if "BalanceSheet" in table_name or "IncomeStatement" in table_name:
                        # Logic đặc biệt cho BalanceSheet & IncomeStatement: EXCEPT logic
                        success = self._extract_balance_income_with_except_logic(table_name)
                    elif "Organization" in table_name:
                        # Logic đặc biệt cho Organization tables: Full load (truncate + insert)
                        success = self._extract_organization_with_full_load(table_name)
                    else:
                        logger.error(f"❌ Không hỗ trợ table: {table_name}")
                        success = False
                    
                    results[table_name] = success
                    
                    if success:
                        logger.info(f"✅ {table_name}: THÀNH CÔNG")
                    else:
                        logger.error(f"❌ {table_name}: THẤT BẠI")
                        
                except Exception as e:
                    logger.error(f"❌ Lỗi khi extract {table_name}: {e}")
                    results[table_name] = False
            
            logger.info("✅ HOÀN THÀNH LUỒNG 2: EXTRACT 133 → 41 (4 BẢNG - LOGIC MỚI)")
            return results
            
        except Exception as e:
            logger.error(f"❌ Lỗi trong extract_133_to_41_new_logic: {e}")
            raise
        finally:
            # Đóng connections
            if hasattr(self, 'source_conn') and self.source_conn:
                self.source_conn.close()
            if hasattr(self, 'target_fiinbox_conn') and self.target_fiinbox_conn:
                self.target_fiinbox_conn.close()
            logger.info("🔒 Đã đóng connections 133 và FiinGate")

    def _extract_balance_income_with_except_logic(self, table_name: str) -> bool:
        """Logic đặc biệt cho BalanceSheet & IncomeStatement: EXCEPT logic (insert mới, remove cũ)"""
        try:
            logger.info(f"🔄 Bắt đầu EXCEPT logic cho {table_name}...")
            
            # Bước 1: Lấy data từ 133 (FiinGate) - SỬ DỤNG CHUNKED PROCESSING
            logger.info(f"📥 Bước 1: Lấy data từ 133 (FiinGate) theo chunks...")
            df_source = self._extract_balance_income_data_from_133_chunked(table_name)
            
            if df_source.empty:
                logger.warning(f"⚠️ {table_name}: Không có data từ source 133")
                return True
            
            # Bước 2: Lấy data hiện tại từ 41 (FiinGate)
            logger.info(f"📥 Bước 2: Lấy data hiện tại từ 41 (FiinGate)...")
            df_target = self._get_current_fiinbox_data_from_41(table_name)
            
            # Bước 3: Áp dụng EXCEPT logic
            logger.info(f"🔄 Bước 3: Áp dụng EXCEPT logic (insert mới, remove cũ)...")
            success = self._apply_except_logic_to_fiinbox(table_name, df_source, df_target)
            
            if success:
                logger.info(f"✅ Hoàn thành EXCEPT logic cho {table_name}")
                return True
            else:
                logger.error(f"❌ Thất bại khi áp dụng EXCEPT logic cho {table_name}")
                return False
                
        except Exception as e:
            logger.error(f"❌ Lỗi trong EXCEPT logic cho {table_name}: {e}")
            return False

    def _extract_organization_with_full_load(self, table_name: str) -> bool:
        """Logic đặc biệt cho Organization tables: Full load (truncate + insert)"""
        try:
            logger.info(f"🔄 Bắt đầu full load cho {table_name}...")
            
            # Bước 1: Truncate bảng ở 41 (FiinGate)
            logger.info(f"🗑️ Bước 1: Truncate bảng {table_name} ở 41 (FiinGate)...")
            self._truncate_fiinbox_table(table_name)
            
            # Bước 2: Lấy toàn bộ data từ 133
            logger.info(f"📥 Bước 2: Lấy toàn bộ data từ 133...")
            df = self._extract_organization_data_from_133(table_name)
            
            if df.empty:
                logger.warning(f"⚠️ {table_name}: Không có data từ source 133")
                return True
            
            # Bước 3: Insert toàn bộ data vào 41 (FiinGate) - SỬ DỤNG RAW SQL
            logger.info(f"📥 Bước 3: Insert toàn bộ data vào 41 (FiinGate)...")
            success = self._insert_dataframe_to_sql_server(table_name, df, if_exists='append')
            
            if success:
                self.target_fiinbox_conn.commit()
                logger.info(f"✅ Hoàn thành full load cho {table_name}: {len(df):,} rows vào FiinGate")
                return True
            else:
                logger.error(f"❌ Thất bại khi insert data vào {table_name}")
                return False
            
        except Exception as e:
            logger.error(f"❌ Lỗi trong full load cho {table_name}: {e}")
            if hasattr(self, 'target_fiinbox_conn') and self.target_fiinbox_conn:
                self.target_fiinbox_conn.rollback()
            return False

    def _extract_balance_income_data_from_133_chunked(self, table_name: str) -> pd.DataFrame:
        """Extract data từ 133 (FiinGate) cho BalanceSheet & IncomeStatement theo chunks để tránh memory overflow"""
        try:
            logger.info(f"🔄 Bắt đầu extract {table_name} từ 133 theo chunks...")
            
            if "BalanceSheet" in table_name:
                # Đếm tổng số rows trước
                count_sql = """
                SELECT COUNT(*) as total_rows 
                FROM FiinGate..FGFB_COFS_DR_BalanceSheet
                WHERE RecordStatusId = 1 AND IsHistory = 0
                """
                extract_sql = """
                SELECT * FROM FiinGate..FGFB_COFS_DR_BalanceSheet
                WHERE RecordStatusId = 1 AND IsHistory = 0
                ORDER BY (SELECT NULL)
                OFFSET {offset} ROWS
                FETCH NEXT {chunk_size} ROWS ONLY
                """
            elif "IncomeStatement" in table_name:
                count_sql = """
                SELECT COUNT(*) as total_rows 
                FROM FiinGate..FGFB_COFS_DR_IncomeStatement
                WHERE RecordStatusId = 1 AND IsHistory = 0
                """
                extract_sql = """
                SELECT * FROM FiinGate..FGFB_COFS_DR_IncomeStatement
                WHERE RecordStatusId = 1 AND IsHistory = 0
                ORDER BY (SELECT NULL)
                OFFSET {offset} ROWS
                FETCH NEXT {chunk_size} ROWS ONLY
                """
            else:
                return pd.DataFrame()
            
            # Lấy tổng số rows
            logger.info(f"🔍 Bước 1: Đếm tổng số rows...")
            cursor = self.source_conn.cursor()
            cursor.execute(count_sql)
            total_rows = cursor.fetchone()[0]
            logger.info(f"📊 Tổng số rows cần xử lý: {total_rows:,}")
            
            if total_rows == 0:
                logger.warning(f"⚠️ {table_name}: Không có data từ source 133")
                return pd.DataFrame()
            
            # Xử lý theo chunks để tránh memory overflow
            chunk_size = 50000  # 50k rows mỗi chunk
            all_chunks = []
            offset = 0
            total_batches = (total_rows + chunk_size - 1) // chunk_size
            
            logger.info(f"📦 Chia thành {total_batches} chunks, mỗi chunk {chunk_size:,} rows")
            logger.info(f"⏱️ Bắt đầu extract lúc: {datetime.now().strftime('%H:%M:%S')}")
            
            while offset < total_rows:
                batch_num = offset // chunk_size + 1
                current_chunk_size = min(chunk_size, total_rows - offset)
                
                logger.info(f"🔄 Chunk {batch_num}/{total_batches}: Xử lý rows {offset:,} - {offset + current_chunk_size:,}")
                
                # Thực thi query cho chunk hiện tại
                chunk_sql = extract_sql.format(offset=offset, chunk_size=current_chunk_size)
                
                start_time = datetime.now()
                chunk_df = pd.read_sql(chunk_sql, self.source_conn)
                end_time = datetime.now()
                chunk_duration = (end_time - start_time).total_seconds()
                
                logger.info(f"✅ Chunk {batch_num}: {len(chunk_df):,} rows trong {chunk_duration:.2f}s")
                logger.info(f"📊 Memory usage chunk {batch_num}: {chunk_df.memory_usage(deep=True).sum() / 1024**2:.2f} MB")
                
                # Tối ưu memory cho chunk này
                chunk_df = self._optimize_dataframe_memory(chunk_df)
                
                all_chunks.append(chunk_df)
                
                # Log tiến độ
                processed_rows = offset + current_chunk_size
                progress = (processed_rows / total_rows) * 100
                logger.info(f" Tiến độ: {processed_rows:,}/{total_rows:,} ({progress:.1f}%)")
                
                offset += chunk_size
            
            # Kết hợp tất cả chunks
            logger.info(f"🔧 Bước cuối: Kết hợp {len(all_chunks)} chunks...")
            start_time = datetime.now()
            
            if all_chunks:
                final_df = pd.concat(all_chunks, ignore_index=True)
                end_time = datetime.now()
                concat_duration = (end_time - start_time).total_seconds()
                
                logger.info(f"✅ Hoàn thành extract {table_name}: {len(final_df):,} rows")
                logger.info(f"📊 Tổng memory usage: {final_df.memory_usage(deep=True).sum() / 1024**3:.2f} GB")
                logger.info(f"⏱️ Thời gian kết hợp chunks: {concat_duration:.2f}s")
                
                # Log sample data để kiểm tra
                if not final_df.empty:
                    logger.info(f"📋 Sample columns: {list(final_df.columns[:5])}...")
                    logger.info(f"🔍 Sample data types: {final_df.dtypes.head().to_dict()}")
                
                return final_df
            else:
                logger.warning(f"⚠️ {table_name}: Không có chunks nào được tạo")
                return pd.DataFrame()
                
        except Exception as e:
            logger.error(f"❌ Lỗi khi extract {table_name} từ 133: {e}")
            return pd.DataFrame()

    def _extract_organization_data_from_133(self, table_name: str) -> pd.DataFrame:
        """Extract data từ 133 cho Organization tables theo chunks để tránh memory overflow"""
        try:
            logger.info(f"🔄 Bắt đầu extract {table_name} từ 133 theo chunks...")
            
            if "OrganizationInformation" in table_name:
                # Đếm tổng số rows trước
                count_sql = """
                SELECT COUNT(*) as total_rows 
                FROM FGFB_COIN_DR_OrganizationInformation
                WHERE RecordStatusId = 1 AND IsHistory = 0
                """
                extract_sql = """
                SELECT * FROM FGFB_COIN_DR_OrganizationInformation
                WHERE RecordStatusId = 1 AND IsHistory = 0
                ORDER BY (SELECT NULL)
                OFFSET {offset} ROWS
                FETCH NEXT {chunk_size} ROWS ONLY
                """
            elif "Organization_Group" in table_name:
                count_sql = """
                SELECT COUNT(*) as total_rows 
                FROM FGFB_COIN_DR_Organization_Group
                WHERE RecordStatusId = 1 AND IsHistory = 0
                """
                extract_sql = """
                SELECT * FROM FGFB_COIN_DR_Organization_Group
                WHERE RecordStatusId = 1 AND IsHistory = 0
                ORDER BY (SELECT NULL)
                OFFSET {offset} ROWS
                FETCH NEXT {chunk_size} ROWS ONLY
                """
            else:
                return pd.DataFrame()
            
            # Lấy tổng số rows
            logger.info(f"🔍 Bước 1: Đếm tổng số rows...")
            cursor = self.source_conn.cursor()
            cursor.execute(count_sql)
            total_rows = cursor.fetchone()[0]
            logger.info(f"📊 Tổng số rows cần xử lý: {total_rows:,}")
            
            if total_rows == 0:
                logger.warning(f"⚠️ {table_name}: Không có data từ source 133")
                return pd.DataFrame()
            
            # Xử lý theo chunks để tránh memory overflow
            chunk_size = 100000  # 100k rows mỗi chunk (Organization tables thường nhỏ hơn)
            all_chunks = []
            offset = 0
            total_batches = (total_rows + chunk_size - 1) // chunk_size
            
            logger.info(f"📦 Chia thành {total_batches} chunks, mỗi chunk {chunk_size:,} rows")
            logger.info(f"⏱️ Bắt đầu extract lúc: {datetime.now().strftime('%H:%M:%S')}")
            
            while offset < total_rows:
                batch_num = offset // chunk_size + 1
                current_chunk_size = min(chunk_size, total_rows - offset)
                
                logger.info(f"🔄 Chunk {batch_num}/{total_batches}: Xử lý rows {offset:,} - {offset + current_chunk_size:,}")
                
                # Thực thi query cho chunk hiện tại
                chunk_sql = extract_sql.format(offset=offset, chunk_size=current_chunk_size)
                
                start_time = datetime.now()
                chunk_df = pd.read_sql(chunk_sql, self.source_conn)
                end_time = datetime.now()
                chunk_duration = (end_time - start_time).total_seconds()
                
                logger.info(f"✅ Chunk {batch_num}: {len(chunk_df):,} rows trong {chunk_duration:.2f}s")
                logger.info(f"📊 Memory usage chunk {batch_num}: {chunk_df.memory_usage(deep=True).sum() / 1024**2:.2f} MB")
                
                # Tối ưu memory cho chunk này
                chunk_df = self._optimize_dataframe_memory(chunk_df)
                
                all_chunks.append(chunk_df)
                
                # Log tiến độ
                processed_rows = offset + current_chunk_size
                progress = (processed_rows / total_rows) * 100
                logger.info(f" Tiến độ: {processed_rows:,}/{total_rows:,} ({progress:.1f}%)")
                
                offset += chunk_size
            
            # Kết hợp tất cả chunks
            logger.info(f"🔧 Bước cuối: Kết hợp {len(all_chunks)} chunks...")
            start_time = datetime.now()
            
            if all_chunks:
                final_df = pd.concat(all_chunks, ignore_index=True)
                end_time = datetime.now()
                concat_duration = (end_time - start_time).total_seconds()
                
                logger.info(f"✅ Hoàn thành extract {table_name}: {len(final_df):,} rows")
                logger.info(f"📊 Tổng memory usage: {final_df.memory_usage(deep=True).sum() / 1024**3:.2f} GB")
                logger.info(f"⏱️ Thời gian kết hợp chunks: {concat_duration:.2f}s")
                
                # Log sample data để kiểm tra
                if not final_df.empty:
                    logger.info(f"📋 Sample columns: {list(final_df.columns[:5])}...")
                    logger.info(f"🔍 Sample data types: {final_df.dtypes.head().to_dict()}")
                
                return final_df
            else:
                logger.warning(f"⚠️ {table_name}: Không có chunks nào được tạo")
                return pd.DataFrame()
                
        except Exception as e:
            logger.error(f"❌ Lỗi khi extract {table_name} từ 133: {e}")
            return pd.DataFrame()

    def _optimize_dataframe_memory(self, df: pd.DataFrame) -> pd.DataFrame:
        """Tối ưu memory usage của DataFrame"""
        try:
            initial_memory = df.memory_usage(deep=True).sum() / 1024**2  # MB
            logger.info(f"🔧 Tối ưu memory usage...")
            logger.info(f"📊 Memory trước khi tối ưu: {initial_memory:.2f} MB")
            
            # Chuyển đổi numeric columns sang smaller types
            for col in df.select_dtypes(include=['float64']).columns:
                df[col] = pd.to_numeric(df[col], downcast='float')
            
            for col in df.select_dtypes(include=['int64']).columns:
                df[col] = pd.to_numeric(df[col], downcast='integer')
            
            # Chuyển đổi object columns sang category nếu có thể
            for col in df.select_dtypes(include=['object']).columns:
                if df[col].nunique() / len(df) < 0.5:  # Nếu unique values < 50%
                    df[col] = df[col].astype('category')
            
            final_memory = df.memory_usage(deep=True).sum() / 1024**2  # MB
            memory_saved = initial_memory - final_memory
            
            if memory_saved > 0:
                logger.info(f"💾 Memory sau khi tối ưu: {final_memory:.2f} MB")
                logger.info(f"💾 Tiết kiệm được: {memory_saved:.2f} MB ({memory_saved/initial_memory*100:.1f}%)")
            else:
                logger.info(f"💾 Memory sau khi tối ưu: {final_memory:.2f} MB (không thay đổi)")
            
            return df
            
        except Exception as e:
            logger.warning(f"⚠️ Không thể tối ưu memory: {e}")
            return df

    def _get_current_fiinbox_data_from_41(self, table_name: str) -> pd.DataFrame:
        """Lấy data hiện tại từ 41 (FiinGate)"""
        try:
            logger.info(f"🔄 Bắt đầu lấy data hiện tại từ 41 (FiinGate) cho {table_name}...")
            
            sql = f"""
            SELECT * FROM {table_name}
            WHERE RecordStatusId = 1 AND IsHistory = 0
            """
            
            logger.info(f"🔍 Đang thực thi query: {sql}")
            
            # Thêm progress tracking
            start_time = datetime.now()
            logger.info(f"⏱️ Bắt đầu query lúc: {start_time.strftime('%H:%M:%S')}")
            
            df = pd.read_sql(sql, self.target_fiinbox_conn)
            
            end_time = datetime.now()
            duration = (end_time - start_time).total_seconds()
            
            logger.info(f"✅ Lấy data hiện tại từ 41 (FiinGate) {table_name}: {len(df):,} rows trong {duration:.2f}s")
            logger.info(f"📊 Memory usage: {df.memory_usage(deep=True).sum() / 1024**3:.2f} GB")
            
            return df
            
        except Exception as e:
            logger.error(f"❌ Lỗi khi lấy data hiện tại từ 41 (FiinGate) {table_name}: {e}")
            return pd.DataFrame()

    def _truncate_fiinbox_table(self, table_name: str) -> bool:
        """Truncate bảng ở 41 (FiinGate)"""
        try:
            sql = f"TRUNCATE TABLE {table_name}"
            cursor = self.target_fiinbox_conn.cursor()
            cursor.execute(sql)
            logger.info(f"✅ Đã truncate bảng {table_name} ở 41 (FiinGate)")
            return True
            
        except Exception as e:
            logger.error(f"❌ Lỗi khi truncate bảng {table_name}: {e}")
            return False

    def _apply_except_logic_to_fiinbox(self, table_name: str, df_source: pd.DataFrame, df_target: pd.DataFrame) -> bool:
        """Áp dụng EXCEPT logic: insert mới, remove cũ dựa trên ModificationId"""
        try:
            logger.info(f"🔄 Áp dụng EXCEPT logic cho {table_name}...")
            logger.info(f"📊 Dữ liệu đầu vào:")
            logger.info(f"  - Source (133): {len(df_source):,} rows")
            logger.info(f"  - Target (41): {len(df_target):,} rows")
            
            if df_target.empty:
                # Nếu FiinGate trống, insert toàn bộ data từ source
                logger.info(f"📥 FiinGate trống, insert toàn bộ {len(df_source):,} rows...")
                
                start_time = datetime.now()
                logger.info(f"⏱️ Bắt đầu insert lúc: {start_time.strftime('%H:%M:%S')}")
                
                # Sử dụng raw SQL INSERT thay vì pd.to_sql để tránh lỗi SQLite
                success = self._insert_dataframe_to_sql_server(table_name, df_source, if_exists='replace')
                
                if success:
                    end_time = datetime.now()
                    duration = (end_time - start_time).total_seconds()
                    logger.info(f"✅ Đã insert toàn bộ data vào FiinGate {table_name} trong {duration:.2f}s")
                    return True
                else:
                    logger.error(f"❌ Thất bại khi insert data vào {table_name}")
                    return False
            
            # So sánh ModificationId để tìm records mới và cũ
            logger.info(f"🔍 Bước 1: So sánh ModificationId...")
            
            source_mod_ids = set(df_source['ModificationId'].astype(str))
            target_mod_ids = set(df_target['ModificationId'].astype(str))
            
            # Records cần insert (có ở source nhưng không có ở target)
            to_insert = df_source[df_source['ModificationId'].astype(str).isin(source_mod_ids - target_mod_ids)]
            
            # Records cần delete (có ở target nhưng không có ở source)
            to_delete = df_target[df_target['ModificationId'].astype(str).isin(target_mod_ids - source_mod_ids)]
            
            logger.info(f"📊 EXCEPT Logic Summary:")
            logger.info(f"  - Source records (133): {len(df_source):,}")
            logger.info(f"  - Target records (41): {len(df_target):,}")
            logger.info(f"  - Records cần insert: {len(to_insert):,}")
            logger.info(f"  - Records cần delete: {len(to_delete):,}")
            
            # Bước 1: Delete records cũ
            if not to_delete.empty:
                logger.info(f"🗑️ Bước 1: Delete {len(to_delete):,} records cũ...")
                start_time = datetime.now()
                self._delete_old_records_from_fiinbox(table_name, to_delete)
                end_time = datetime.now()
                duration = (end_time - start_time).total_seconds()
                logger.info(f"✅ Hoàn thành delete trong {duration:.2f}s")
            
            # Bước 2: Insert records mới
            if not to_insert.empty:
                logger.info(f"📥 Bước 2: Insert {len(to_insert):,} records mới...")
                start_time = datetime.now()
                success = self._insert_dataframe_to_sql_server(table_name, to_insert, if_exists='append')
                end_time = datetime.now()
                duration = (end_time - start_time).total_seconds()
                
                if success:
                    logger.info(f"✅ Hoàn thành insert trong {duration:.2f}s")
                else:
                    logger.error(f"❌ Thất bại khi insert records mới")
                    return False
            
            # Bước 3: Commit transaction
            logger.info(f"💾 Bước 3: Commit transaction...")
            self.target_fiinbox_conn.commit()
            
            logger.info(f"✅ Hoàn thành EXCEPT logic cho {table_name}")
            return True
            
        except Exception as e:
            logger.error(f"❌ Lỗi khi áp dụng EXCEPT logic cho {table_name}: {e}")
            if hasattr(self, 'target_fiinbox_conn') and self.target_fiinbox_conn:
                self.target_fiinbox_conn.rollback()
            return False

    def _insert_dataframe_to_sql_server(self, table_name: str, df: pd.DataFrame, if_exists: str = 'append') -> bool:
        """Insert DataFrame vào SQL Server sử dụng raw SQL thay vì pd.to_sql"""
        try:
            if df.empty:
                return True
            
            logger.info(f"📥 Bắt đầu insert {len(df):,} rows vào {table_name}...")
            
            # Nếu if_exists='replace', truncate bảng trước
            if if_exists == 'replace':
                logger.info(f"🗑️ Truncate bảng {table_name} trước khi insert...")
                self._truncate_fiinbox_table(table_name)
            
            # Lấy danh sách columns
            columns = list(df.columns)
            columns_str = ', '.join([f'[{col}]' for col in columns])
            
            # Tạo placeholders cho VALUES clause
            placeholders = ', '.join(['?' for _ in columns])
            
            # SQL INSERT statement
            insert_sql = f"INSERT INTO {table_name} ({columns_str}) VALUES ({placeholders})"
            
            # Chia thành batches để tránh memory issues
            batch_size = 1000
            total_batches = (len(df) + batch_size - 1) // batch_size
            
            logger.info(f"📦 Chia thành {total_batches} batches, mỗi batch {batch_size} rows")
            
            cursor = self.target_fiinbox_conn.cursor()
            total_inserted = 0
            
            for i in range(0, len(df), batch_size):
                batch_num = i // batch_size + 1
                batch_df = df.iloc[i:i + batch_size]
                
                logger.info(f"🔄 Batch {batch_num}/{total_batches}: Insert {len(batch_df)} rows...")
                
                # Convert batch DataFrame thành list of tuples
                batch_data = [tuple(row) for row in batch_df.values]
                
                # Execute batch insert
                cursor.executemany(insert_sql, batch_data)
                inserted_count = len(batch_df)
                total_inserted += inserted_count
                
                logger.info(f"✅ Batch {batch_num}: Đã insert {inserted_count} rows")
                logger.info(f" Tiến độ: {total_inserted:,}/{len(df):,} ({total_inserted/len(df)*100:.1f}%)")
            
            logger.info(f"✅ Hoàn thành insert: {total_inserted:,} rows vào {table_name}")
            return True
            
        except Exception as e:
            logger.error(f"❌ Lỗi khi insert data vào {table_name}: {e}")
            return False

    def _delete_old_records_from_fiinbox(self, table_name: str, df_to_delete: pd.DataFrame) -> bool:
        """Delete records cũ từ FiinGate dựa trên ModificationId"""
        try:
            if df_to_delete.empty:
                return True
            
            # Lấy danh sách ModificationId cần delete
            mod_ids_to_delete = df_to_delete['ModificationId'].tolist()
            total_to_delete = len(mod_ids_to_delete)
            
            logger.info(f"🗑️ Bắt đầu delete {total_to_delete:,} records cũ từ {table_name}...")
            
            # Chia thành batches để tránh SQL parameter limit
            batch_size = 1000
            total_deleted = 0
            total_batches = (total_to_delete + batch_size - 1) // batch_size
            
            logger.info(f"📦 Chia thành {total_batches} batches, mỗi batch {batch_size} records")
            
            for i in range(0, len(mod_ids_to_delete), batch_size):
                batch = mod_ids_to_delete[i:i + batch_size]
                batch_num = i // batch_size + 1
                
                logger.info(f"🔄 Batch {batch_num}/{total_batches}: Xử lý {len(batch)} records...")
                
                # Tạo placeholders cho IN clause
                placeholders = ','.join(['?' for _ in batch])
                
                sql = f"""
                DELETE FROM {table_name}
                WHERE ModificationId IN ({placeholders})
                """
                
                cursor = self.target_fiinbox_conn.cursor()
                cursor.execute(sql, batch)
                deleted_count = cursor.rowcount
                total_deleted += deleted_count
                
                logger.info(f"✅ Batch {batch_num}: Đã delete {deleted_count} records")
                logger.info(f"�� Tiến độ: {total_deleted:,}/{total_to_delete:,} ({total_deleted/total_to_delete*100:.1f}%)")
            
            logger.info(f"✅ Tổng cộng đã delete {total_deleted:,} records cũ từ {table_name}")
            return True
            
        except Exception as e:
            logger.error(f"❌ Lỗi khi delete records cũ từ {table_name}: {e}")
            return False

    def _insert_new_records_to_fiinbox(self, table_name: str, df_to_insert: pd.DataFrame) -> bool:
        """Insert records mới vào FiinGate"""
        try:
            if df_to_insert.empty:
                return True
            
            logger.info(f"📥 Bắt đầu insert {len(df_to_insert):,} records mới vào {table_name}...")
            
            # Thêm progress tracking
            start_time = datetime.now()
            logger.info(f"⏱️ Bắt đầu insert lúc: {start_time.strftime('%H:%M:%S')}")
            
            # Insert data mới
            df_to_insert.to_sql(table_name, self.target_fiinbox_conn, if_exists='append', index=False, method='multi')
            
            end_time = datetime.now()
            duration = (end_time - start_time).total_seconds()
            
            logger.info(f"✅ Đã insert {len(df_to_insert):,} records mới vào {table_name} trong {duration:.2f}s")
            return True
            
        except Exception as e:
            logger.error(f"❌ Lỗi khi insert records mới vào {table_name}: {e}")
            return False

    # ==================== CÁC HÀM PHỤC VỤ CHO LUỒNG 1 (39→41) ====================
    
    def _connect_raw_39_db(self) -> bool:
        """Kết nối database 39 (Biinform_ExporttoHDD)"""
        try:
            conn_str = (
                f"DRIVER={{ODBC Driver 17 for SQL Server}};"
                f"SERVER={self.config['raw_39']['host']},{self.config['raw_39']['port']};"
                f"DATABASE={self.config['raw_39']['database']};"
                f"UID={self.config['raw_39']['username']};"
                f"PWD={self.config['raw_39']['password']};"
                f"Connection Timeout=30;"
                f"Command Timeout=30;"
                f"TrustServerCertificate=yes;"
                f"Encrypt=no"
            )
            
            self.raw_39_conn = pyodbc.connect(conn_str)
            logger.info("✅ Kết nối database 39 (Biinform_ExporttoHDD) thành công")
            return True
        except Exception as e:
            logger.error(f"❌ Không thể kết nối database 39 (Biinform_ExporttoHDD): {e}")
            return False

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

    def _connect_source_db(self) -> bool:
        """Kết nối database 133 (source)"""
        try:
            if self.config['source']['port'] != 1433:
                conn_str = (
                    f"DRIVER={{ODBC Driver 17 for SQL Server}};"
                    f"SERVER={self.config['source']['host']},{self.config['source']['port']};"
                    f"DATABASE={self.config['source']['database']};"
                    f"UID={self.config['source']['username']};"
                    f"PWD={self.config['source']['password']};"
                    f"Connection Timeout=30;"
                    f"Command Timeout=30;"
                    f"TrustServerCertificate=yes;"
                    f"Encrypt=no"
                )
            else:
                conn_str = (
                    f"DRIVER={{ODBC Driver 17 for SQL Server}};"
                    f"SERVER={self.config['source']['host']};"
                    f"DATABASE={self.config['source']['database']};"
                    f"UID={self.config['source']['username']};"
                    f"PWD={self.config['source']['password']};"
                    f"Connection Timeout=30;"
                    f"Command Timeout=30;"
                    f"TrustServerCertificate=yes;"
                    f"Encrypt=no"
                )
            
            self.source_conn = pyodbc.connect(conn_str)
            logger.info("✅ Kết nối database 133 thành công")
            return True
        except Exception as e:
            logger.error(f"❌ Không thể kết nối database 133: {e}")
            return False

    def _connect_target_fiinbox_db(self) -> bool:
        """Kết nối database FiinGate trên server 41"""
        try:
            conn_str = (
                f"DRIVER={{ODBC Driver 17 for SQL Server}};"
                f"SERVER={self.config['target_fiinbox']['host']};"
                f"DATABASE={self.config['target_fiinbox']['database']};"
                f"UID={self.config['target_fiinbox']['username']};"
                f"PWD={self.config['target_fiinbox']['password']};"
                f"Command Timeout=30;"
                f"TrustServerCertificate=yes;"
                f"Encrypt=no"
            )
            self.target_fiinbox_conn = pyodbc.connect(conn_str)
            logger.info("✅ Kết nối database FiinGate thành công")
            return True
        except Exception as e:
            logger.error(f"❌ Không thể kết nối database FiinGate: {e}")
            return False

    def _parse_quarter_from_table_name(self, table_name: str) -> str:
        """Parse quý từ tên bảng Stox"""
        try:
            # Format: Stox_Layout1_File1_Q1_2024
            if '_Q' in table_name and '_20' in table_name:
                parts = table_name.split('_')
                for i, part in enumerate(parts):
                    if part.startswith('Q') and i + 1 < len(parts) and parts[i + 1].startswith('20'):
                        quarter = part
                        year = parts[i + 1]
                        return f"{quarter}_{year}"
            
            logger.warning(f"⚠️ Không thể parse quý từ tên bảng: {table_name}")
            return "Q0_0000"
            
        except Exception as e:
            logger.error(f"❌ Lỗi khi parse quý từ {table_name}: {e}")
            return "Q0_0000"

    def _get_current_quarter_on_41(self) -> str:
        """Lấy quý hiện tại (max) trên server 41 - database ABR_Profile"""
        try:
            sql = """
            SELECT TABLE_NAME
            FROM INFORMATION_SCHEMA.TABLES 
            WHERE TABLE_NAME LIKE 'Stox_Layout1_File1_Q%_%'
                AND TABLE_NAME LIKE '%_20%'
            ORDER BY 
                CAST(SUBSTRING(TABLE_NAME, CHARINDEX('_20', TABLE_NAME) + 1, 4) AS INT) DESC,
                CAST(SUBSTRING(TABLE_NAME, CHARINDEX('Q', TABLE_NAME) + 1, 1) AS INT) DESC
            """
            
            cursor = self.abr_profile_conn.cursor()
            cursor.execute(sql)
            results = cursor.fetchall()
            
            if results:
                table_name = results[0][0]
                quarter = self._parse_quarter_from_table_name(table_name)
                logger.info(f"✅ Quý hiện tại trên 41 (ABR_Profile): {quarter}")
                return quarter
            else:
                logger.warning("⚠️ Không tìm thấy bảng Stox nào trên 41 (ABR_Profile)")
                return "Q0_0000"
                
        except Exception as e:
            logger.error(f"❌ Lỗi khi lấy quý hiện tại trên 41: {e}")
            return "Q0_0000"

    def _get_latest_quarter_on_39(self) -> str:
        """Lấy quý mới nhất trên server 39 (Biinform_ExporttoHDD)"""
        try:
            sql = """
            SELECT TABLE_NAME
            FROM INFORMATION_SCHEMA.TABLES 
            WHERE TABLE_NAME LIKE 'Stox_Layout1_File1_Q%_%'
                AND TABLE_NAME LIKE '%_20%'
            ORDER BY 
                CAST(SUBSTRING(TABLE_NAME, CHARINDEX('_20', TABLE_NAME) + 1, 4) AS INT) DESC,
                CAST(SUBSTRING(TABLE_NAME, CHARINDEX('Q', TABLE_NAME) + 1, 1) AS INT) DESC
            """
            
            cursor = self.raw_39_conn.cursor()
            cursor.execute(sql)
            results = cursor.fetchall()
            
            if results:
                table_name = results[0][0]
                quarter = self._parse_quarter_from_table_name(table_name)
                logger.info(f"✅ Quý mới nhất trên 39 (Biinform_ExporttoHDD): {quarter}")
                return quarter
            else:
                logger.warning("⚠️ Không tìm thấy bảng Stox nào trên 39 (Biinform_ExporttoHDD)")
                return "Q0_0000"
                
        except Exception as e:
            logger.error(f"❌ Lỗi khi lấy quý mới nhất trên 39: {e}")
            return "Q0_0000"

    def _check_new_quarter_available(self) -> Dict:
        """Kiểm tra có quý mới từ server 39 (Biinform_ExporttoHDD) không"""
        try:
            current_41 = self._get_current_quarter_on_41()
            latest_39 = self._get_latest_quarter_on_39()
            
            # Parse quý để so sánh
            current_quarter = int(current_41.split('_')[0][1:])
            current_year = int(current_41.split('_')[1])
            latest_quarter = int(latest_39.split('_')[0][1:])
            latest_year = int(latest_39.split('_')[1])
            
            has_new = False
            if latest_year > current_year:
                has_new = True
            elif latest_year == current_year and latest_quarter > current_quarter:
                has_new = True
            
            if has_new:
                return {
                    'has_new': True,
                    'current_quarter': current_41,
                    'new_quarter': latest_39,
                    'message': f'🎯 Có data mới: {latest_39} (hiện tại: {current_41})'
                }
            else:
                return {
                    'has_new': False,
                    'message': f'ℹ️ Không có data mới (hiện tại: {current_41})'
                }
                
        except Exception as e:
            logger.error(f"❌ Lỗi khi kiểm tra quý mới: {e}")
            return {'has_new': False, 'message': f'❌ Lỗi: {e}'}

    def _pull_stox_data_from_39(self, quarter: str) -> bool:
        """Pull bảng Stox từ server 39 (Biinform_ExporttoHDD) về 41 (ABR_Profile)"""
        try:
            table_name = f"Stox_Layout1_File1_{quarter}"
            
            # Extract data từ 39 (Biinform_ExporttoHDD)
            sql = f"SELECT * FROM {table_name}"
            df = pd.read_sql(sql, self.raw_39_conn)
            
            if df.empty:
                logger.warning(f"⚠️ Bảng {table_name} trên 39 không có dữ liệu")
                return False
            
            # Load vào 41 (ABR_Profile) - tạo bảng mới sử dụng raw SQL
            logger.info(f"📥 Đang load {len(df):,} rows vào 41 (ABR_Profile)...")
            
            # Sử dụng raw SQL INSERT thay vì pd.to_sql
            success = self._insert_dataframe_to_abr_profile(table_name, df, if_exists='replace')
            
            if success:
                self.abr_profile_conn.commit()
                logger.info(f"✅ Đã pull {len(df):,} rows từ {table_name} (39) về {table_name} (41 - ABR_Profile)")
                return True
            else:
                logger.error(f"❌ Thất bại khi load data vào ABR_Profile")
                return False
            
        except Exception as e:
            logger.error(f"❌ Lỗi khi pull {table_name} từ 39: {e}")
            return False

    def _insert_dataframe_to_abr_profile(self, table_name: str, df: pd.DataFrame, if_exists: str = 'replace') -> bool:
        """Insert DataFrame vào ABR_Profile database sử dụng raw SQL"""
        try:
            if df.empty:
                return True
            
            logger.info(f"📥 Bắt đầu insert {len(df):,} rows vào ABR_Profile.{table_name}...")
            
            # Nếu if_exists='replace', drop và tạo bảng mới
            if if_exists == 'replace':
                logger.info(f"🗑️ Drop và tạo lại bảng {table_name}...")
                cursor = self.abr_profile_conn.cursor()
                
                # Drop bảng nếu tồn tại
                drop_sql = f"IF OBJECT_ID('{table_name}', 'U') IS NOT NULL DROP TABLE {table_name}"
                cursor.execute(drop_sql)
                
                # Tạo bảng mới với cấu trúc từ DataFrame
                create_sql = self._generate_create_table_sql(table_name, df)
                cursor.execute(create_sql)
                
                logger.info(f"✅ Đã tạo bảng {table_name} với {len(df.columns)} columns")
            
            # Lấy danh sách columns
            columns = list(df.columns)
            columns_str = ', '.join([f'[{col}]' for col in columns])
            
            # Tạo placeholders cho VALUES clause
            placeholders = ', '.join(['?' for _ in columns])
            
            # SQL INSERT statement
            insert_sql = f"INSERT INTO {table_name} ({columns_str}) VALUES ({placeholders})"
            
            # Chia thành batches để tránh memory issues
            batch_size = 1000
            total_batches = (len(df) + batch_size - 1) // batch_size
            
            logger.info(f"📦 Chia thành {total_batches} batches, mỗi batch {batch_size} rows")
            
            cursor = self.abr_profile_conn.cursor()
            total_inserted = 0
            
            for i in range(0, len(df), batch_size):
                batch_num = i // batch_size + 1
                batch_df = df.iloc[i:i + batch_size]
                
                logger.info(f"🔄 Batch {batch_num}/{total_batches}: Insert {len(batch_df)} rows...")
                
                # Convert batch DataFrame thành list of tuples
                batch_data = [tuple(row) for row in batch_df.values]
                
                # Execute batch insert
                cursor.executemany(insert_sql, batch_data)
                inserted_count = len(batch_df)
                total_inserted += inserted_count
                
                logger.info(f"✅ Batch {batch_num}: Đã insert {inserted_count} rows")
                logger.info(f" Tiến độ: {total_inserted:,}/{len(df):,} ({total_inserted/len(df)*100:.1f}%)")
            
            logger.info(f"✅ Hoàn thành insert: {total_inserted:,} rows vào ABR_Profile.{table_name}")
            return True
            
        except Exception as e:
            logger.error(f"❌ Lỗi khi insert data vào ABR_Profile.{table_name}: {e}")
            return False

    def _generate_create_table_sql(self, table_name: str, df: pd.DataFrame) -> str:
        """Tạo SQL CREATE TABLE statement từ DataFrame"""
        try:
            # Map pandas dtypes sang SQL Server types
            type_mapping = {
                'int64': 'BIGINT',
                'int32': 'INT',
                'float64': 'FLOAT',
                'float32': 'REAL',
                'object': 'NVARCHAR(MAX)',
                'string': 'NVARCHAR(MAX)',
                'datetime64[ns]': 'DATETIME2',
                'bool': 'BIT'
            }
            
            columns_def = []
            for col, dtype in df.dtypes.items():
                sql_type = type_mapping.get(str(dtype), 'NVARCHAR(MAX)')
                columns_def.append(f"[{col}] {sql_type}")
            
            create_sql = f"""
            CREATE TABLE {table_name} (
                {', '.join(columns_def)}
            )
            """
            
            return create_sql
            
        except Exception as e:
            logger.error(f"❌ Lỗi khi tạo CREATE TABLE SQL: {e}")
            # Fallback: tạo bảng với tất cả columns là NVARCHAR(MAX)
            columns_def = [f"[{col}] NVARCHAR(MAX)" for col in df.columns]
            create_sql = f"""
            CREATE TABLE {table_name} (
                {', '.join(columns_def)}
            )
            """
            return create_sql

    def _print_performance_summary(self, results: Dict[str, bool], start_time: datetime):
        """In summary về performance sau khi extract"""
        try:
            end_time = datetime.now()
            total_duration = (end_time - start_time).total_seconds()
            
            logger.info("=" * 80)
            logger.info("📊 PERFORMANCE SUMMARY - TASK 01 LOGIC MỚI")
            logger.info("=" * 80)
            
            # Tính toán performance
            success_count = sum(results.values())
            total_count = len(results)
            success_rate = (success_count / total_count * 100) if total_count > 0 else 0
            
            logger.info(f"⏱️  Tổng thời gian chạy: {total_duration:.2f} giây")
            logger.info(f"📈 Success rate: {success_rate:.1f}% ({success_count}/{total_count})")
            logger.info(f"🚀 Tốc độ trung bình: {total_duration/total_count:.2f}s/table")
            
            # Chi tiết từng table
            logger.info("\n📋 Chi tiết từng table:")
            for table_name, success in results.items():
                status = "✅ THÀNH CÔNG" if success else "❌ THẤT BẠI"
                logger.info(f"  {status} - {table_name}")
            
            logger.info(f"\n🎯 LOGIC MỚI:")
            logger.info(f"  🔄 LUỒNG 1: Check và pull data từ 39 → 41 (Stox - chỉ quý mới)")
            logger.info(f"  🔄 LUỒNG 2: Process 133 → 41 theo logic mới")
            logger.info(f"  📊 BalanceSheet & IncomeStatement: EXCEPT logic (insert mới, remove cũ)")
            logger.info(f"  📊 Organization tables: Full load (truncate + insert)")
            
            logger.info("=" * 80)
            
        except Exception as e:
            logger.error(f"❌ Lỗi khi in performance summary: {e}")

def main():
    """Main function để chạy extract theo logic mới"""
    try:
        extractor = DataExtractor()
        
        # Sử dụng method logic mới
        logger.info("🚀 SỬ DỤNG PHIÊN BẢN LOGIC MỚI")
        results = extractor.run_extract_optimized()
        
        # Summary kết quả
        success_count = sum(results.values())
        total_count = len(results)
        
        logger.info("=" * 80)
        logger.info("🎯 KẾT QUẢ TASK 01: EXTRACT DATA LOGIC MỚI")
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
