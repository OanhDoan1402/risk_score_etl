"""
Model Transform Module - 09_model_transform
Thực hiện WOE transformation, tính sigma và block scores

Chức năng chính:
1. WOE (Weight of Evidence) transformation
2. Tính toán sigma (coefficient × WoE)
3. Tính block scores (block_1, block_2)
4. Tính điểm cuối cùng cho từng biến và tổng điểm
"""

import pandas as pd
import numpy as np
import yaml
import logging
from pathlib import Path
from typing import Dict, List, Tuple, Optional
import warnings
warnings.filterwarnings('ignore')

# Setup logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

class ModelTransformer:
    """
    Class thực hiện chuyển đổi mô hình scoring
    """
    
    def __init__(self, config_path: str):
        """
        Khởi tạo ModelTransformer
        
        Args:
            config_path: Đường dẫn đến file config
        """
        self.config = self._load_config(config_path)
        self.scoring_params = self.config['scoring']
        self.blocks = self.config['blocks']
        self.financial_ratios = self.config['financial_ratios']
        
        # Tính toán factor và offset cho scoring
        self.factor = self.scoring_params['pdo'] / np.log(2)
        self.offset = self.scoring_params['target_score'] - self.factor * np.log(self.scoring_params['odds'])
        
        logger.info(f"Scoring parameters loaded: factor={self.factor:.2f}, offset={self.offset:.2f}")
    
    def _load_config(self, config_path: str) -> Dict:
        """Load configuration file"""
        try:
            with open(config_path, 'r', encoding='utf-8') as file:
                config = yaml.safe_load(file)
            logger.info("Configuration loaded successfully")
            return config
        except Exception as e:
            logger.error(f"Error loading config: {e}")
            raise
    
    def load_model_coefficients(self, model_path: str) -> pd.DataFrame:
        """
        Load model coefficients từ Excel file "Financial + Full Non-financial Model + Test - 20250602.xlsx"
        
        Args:
            model_path: Đường dẫn đến file Excel chứa coefficients
            
        Returns:
            DataFrame chứa coefficients và WoE values
        """
        try:
            # Đọc tất cả sheets và concatenate
            xls = pd.ExcelFile(model_path)
            df_model_full = pd.DataFrame()
            
            for sheet_name in xls.sheet_names[:-1]:  # Bỏ qua sheet cuối
                df_model = pd.read_excel(model_path, sheet_name=sheet_name)
                df_model['Segment2'] = sheet_name
                df_model_full = pd.concat([df_model_full, df_model])
            
            # Chuẩn hóa tên segment
            df_model_full['Segment'] = self._normalize_segment_names(df_model_full['Segment2'])
            
            # Lấy coefficients
            df_model_coef = df_model_full[['Feature name', 'Coefficients', 'Segment']].drop_duplicates()
            
            # Merge với woe_trend để lấy Meaning và Group (như trong notebook)
            # Lưu ý: cần có file "Financial Model + Test - 20250305.xlsx" để lấy woe_trend
            try:
                woe_trend_path = r"G:\diskF\Huyen\Scorecard\Financial Model + Test - 20250305.xlsx"
                woe_trend = pd.read_excel(woe_trend_path)
                
                df_model_full = df_model_full.drop(columns=['Meaning', 'Group'], errors='ignore').merge(
                    woe_trend[['Code', 'Meaning', 'Group']], 
                    how='left', 
                    left_on=['Feature name'], 
                    right_on=['Code']
                ).drop(columns=['Code'])
                
                # Chuẩn hóa tên Group như trong notebook
                df_model_full['Group'] = df_model_full['Group'].replace({
                    'Efficiency (Activity) Ratios': 'Efficiency Ratios',
                    'Leverage (Solvency) Ratios': 'Leverage Ratios'
                })
                
                logger.info("Successfully merged with woe_trend data")
                
            except Exception as e:
                logger.warning(f"Could not load woe_trend data: {e}. Continuing without Meaning and Group columns.")
            
            logger.info(f"Model coefficients loaded: {len(df_model_coef)} records")
            return df_model_full, df_model_coef
            
        except Exception as e:
            logger.error(f"Error loading model coefficients: {e}")
            raise
    
    def load_block_models(self, block_model_path: str) -> pd.DataFrame:
        """
        Load block models từ Excel file
        
        Args:
            block_model_path: Đường dẫn đến file block models
            
        Returns:
            DataFrame chứa block models với coefficients và WoE
        """
        try:
            block_models = pd.DataFrame()
            
            for sheet_name in ['Model_organization_lv', 'Model_industry_lv']:
                block_model = pd.read_excel(block_model_path, sheet_name=sheet_name)
                block_model['Block'] = 2 if sheet_name == 'Model_industry_lv' else 1
                block_models = pd.concat([block_models, block_model])
            
            block_models = block_models.reset_index(drop=True)
            block_models = block_models[['Feature name', 'Coefficients', 'Bin', 'WoE', 'Block']]
            
            logger.info(f"Block models loaded: {len(block_models)} records")
            return block_models
            
        except Exception as e:
            logger.error(f"Error loading block models: {e}")
            raise
    
    def _normalize_segment_names(self, segment_series: pd.Series) -> pd.Series:
        """
        Chuẩn hóa tên segment để khớp với dữ liệu
        
        Args:
            segment_series: Series chứa tên segment gốc
            
        Returns:
            Series chứa tên segment đã chuẩn hóa
        """
        segment_mapping = {
            'Model_Manu': 'Manufacturing',
            'Model_RE': 'RealEstate', 
            'Model_Sale': 'WholesaleRetail',
            'Model_Construct': 'Construction',
            'Model_Other': 'MicroSMESME',
            'Model_MicroSMESME_Large': 'Other_Large',
            'Model_MicroSMESME_MicroSMESME': 'Other_MicroSMESME',
            'Model_Large': 'LargeCorp'
        }
        
        normalized = segment_series.replace(segment_mapping)
        
        # Đảo thứ tự: Industry_CompanySize
        normalized = normalized.str.split("_", expand=True)
        if len(normalized.columns) >= 2:
            normalized = normalized[1] + "_" + normalized[0]
        else:
            normalized = normalized[0]
            
        return normalized
    
    def create_woe_bins(self, df: pd.DataFrame, variable: str, bins: List[str]) -> pd.Series:
        """
        Tạo WOE bins cho biến liên tục
        
        Args:
            df: DataFrame chứa dữ liệu
            variable: Tên biến cần tạo bins
            bins: Danh sách bins từ model
            
        Returns:
            Series chứa WoE values
        """
        try:
            # Xử lý bins: loại bỏ 2 bins cuối (last bin và missing bin)
            valid_bins = bins[:-2]
            
            # Tạo bin edges từ string
            bin_edges = [-np.inf] + [float(x[1:-1]) for x in valid_bins.str.split(",", expand=True)[1]] + [np.inf]
            
            # Tạo categorical bins
            woe_bins = pd.cut(df[variable], 
                             bins=bin_edges, 
                             right=False, 
                             include_lowest=True)
            
            # Map với WoE values
            woe_mapping = dict(zip(bins, bins))  # Placeholder - cần thay bằng WoE values thực tế
            woe_values = woe_bins.astype(str).replace("nan", 'Missing').map(woe_mapping)
            
            return woe_values
            
        except Exception as e:
            logger.error(f"Error creating WOE bins for {variable}: {e}")
            return pd.Series([np.nan] * len(df))
    
    def calculate_sigma_variables(self, df: pd.DataFrame, block_models: pd.DataFrame) -> pd.DataFrame:
        """
        Tính toán sigma variables (coefficient × WoE) cho block models
        
        Args:
            df: DataFrame chứa dữ liệu
            block_models: DataFrame chứa block models
            
        Returns:
            DataFrame với các cột sigma mới
        """
        try:
            df_result = df.copy()
            
            for block_num in range(1, 3):
                block_vars = block_models[block_models['Block'] == block_num]
                
                for _, row in block_vars.iterrows():
                    var_name = row['Feature name']
                    
                    if var_name == 'Intercept':
                        continue
                    
                    # Xử lý biến categorical (flag variables)
                    if var_name in ['Flag_Insurance_Debt_12M', 'Flag_Tax_Debt_12M', 
                                   'Flag_Insurance_Debt_12M_Lag1', 'Flag_Tax_Debt_12M_Lag1']:
                        
                        df_result[f"sigma_{var_name}"] = (
                            df_result[var_name].astype(int).astype(str).map(
                                dict(zip(block_vars[block_vars['Feature name'] == var_name]['Bin'], 
                                       block_vars[block_vars['Feature name'] == var_name]['Coefficients']))
                            ) * 
                            df_result[var_name].astype(int).astype(str).map(
                                dict(zip(block_vars[block_vars['Feature name'] == var_name]['Bin'], 
                                       block_vars[block_vars['Feature name'] == var_name]['WoE']))
                            )
                        )
                    
                    else:
                        # Xử lý biến liên tục
                        bins = block_vars[block_vars['Feature name'] == var_name]['Bin']
                        coefficients = block_vars[block_vars['Feature name'] == var_name]['Coefficients']
                        woe_values = block_vars[block_vars['Feature name'] == var_name]['WoE']
                        
                        # Tạo bins và map values
                        valid_bins = bins[:-2]  # Loại bỏ 2 bins cuối
                        bin_edges = [-np.inf] + [float(x[1:-1]) for x in valid_bins.str.split(",", expand=True)[1]] + [np.inf]
                        
                        # Tạo coefficient bins
                        coef_bins = pd.cut(df_result[var_name], 
                                          bins=bin_edges, 
                                          right=False, 
                                          include_lowest=True)
                        coef_values = coef_bins.astype(str).replace("nan", 'Missing').map(
                            dict(zip(bins, coefficients))
                        )
                        
                        # Tạo WoE bins
                        woe_bins = pd.cut(df_result[var_name], 
                                         bins=bin_edges, 
                                         right=False, 
                                         include_lowest=True)
                        woe_values_mapped = woe_bins.astype(str).replace("nan", 'Missing').map(
                            dict(zip(bins, woe_values))
                        )
                        
                        # Tính sigma = coefficient × WoE
                        df_result[f"sigma_{var_name}"] = coef_values * woe_values_mapped
            
            logger.info("Sigma variables calculated successfully")
            return df_result
            
        except Exception as e:
            logger.error(f"Error calculating sigma variables: {e}")
            raise
    
    def calculate_block_scores(self, df: pd.DataFrame, block_models: pd.DataFrame) -> pd.DataFrame:
        """
        Tính toán block scores (block_1, block_2)
        
        Args:
            df: DataFrame chứa dữ liệu
            block_models: DataFrame chứa block models
            
        Returns:
            DataFrame với các cột block scores
        """
        try:
            df_result = df.copy()
            
            # Tính block_1 (organization level - không có 'LV' trong tên)
            block1_cols = [col for col in df_result.filter(regex='sigma').columns if 'LV' not in col]
            block1_intercept = block_models[block_models['Block'] == 1]['Coefficients'].iloc[0]
            
            df_result['block_1'] = df_result[block1_cols].sum(axis=1) + block1_intercept
            
            # Tính block_2 (industry level - có 'LV' trong tên)
            block2_cols = [col for col in df_result.filter(regex='sigma').columns if 'LV' in col]
            block2_intercept = block_models[block_models['Block'] == 2]['Coefficients'].iloc[0]
            
            df_result['block_2'] = df_result[block2_cols].sum(axis=1) + block2_intercept
            
            logger.info("Block scores calculated successfully")
            return df_result
            
        except Exception as e:
            logger.error(f"Error calculating block scores: {e}")
            raise
    
    def transform_financial_variables(self, df: pd.DataFrame, model_coef: pd.DataFrame) -> pd.DataFrame:
        """
        Chuyển đổi biến tài chính thành WoE và sigma
        
        Args:
            df: DataFrame chứa dữ liệu
            model_coef: DataFrame chứa model coefficients
            
        Returns:
            DataFrame với các cột WoE và sigma cho biến tài chính
        """
        try:
            df_result = df.copy()
            
            for segment in df_result['Segment'].unique():
                segment_data = df_result[df_result['Segment'] == segment]
                segment_model = model_coef[model_coef['Segment'] == segment]
                
                # Lấy danh sách biến tài chính (RT variables)
                fin_vars = [var for var in segment_model['Feature name'].unique() if 'RT' in var]
                
                for var in fin_vars:
                    if var in ['Intercept', 'block_1', 'block_2']:
                        continue
                    
                    # Lấy bins và coefficients cho biến này
                    var_model = segment_model[segment_model['Feature name'] == var]
                    bins = var_model['Bin']
                    coefficients = var_model['Coefficients']
                    woe_values = var_model['WoE']
                    
                    # Tạo bins (loại bỏ 2 bins cuối)
                    valid_bins = bins[:-2]
                    bin_edges = [-np.inf] + [float(x[1:-1]) for x in valid_bins.str.split(",", expand=True)[1]] + [np.inf]
                    
                    # Tạo coefficient bins
                    coef_bins = pd.cut(segment_data[var], 
                                      bins=bin_edges, 
                                      right=False, 
                                      include_lowest=True)
                    coef_values = coef_bins.astype(str).replace("nan", 'Missing').map(
                        dict(zip(bins, coefficients))
                    )
                    
                    # Tạo WoE bins
                    woe_bins = pd.cut(segment_data[var], 
                                     bins=bin_edges, 
                                     right=False, 
                                     include_lowest=True)
                    woe_values_mapped = woe_bins.astype(str).replace("nan", 'Missing').map(
                        dict(zip(bins, woe_values))
                    )
                    
                    # Tính sigma = coefficient × WoE
                    sigma_values = coef_values * woe_values_mapped
                    
                    # Tạo WoE values
                    woe_final = woe_values_mapped
                    
                    # Cập nhật vào DataFrame gốc
                    df_result.loc[df_result['Segment'] == segment, f"sigma_{var}"] = sigma_values
                    df_result.loc[df_result['Segment'] == segment, f"WoE_{var}"] = woe_final
            
            logger.info("Financial variables transformed successfully")
            return df_result
            
        except Exception as e:
            logger.error(f"Error transforming financial variables: {e}")
            raise
    
    def calculate_individual_scores(self, df: pd.DataFrame, model_coef: pd.DataFrame, 
                                  block_models: pd.DataFrame) -> pd.DataFrame:
        """
        Tính điểm cho từng biến riêng biệt theo logic trong notebook
        
        Args:
            df: DataFrame chứa dữ liệu
            model_coef: DataFrame chứa model coefficients
            block_models: DataFrame chứa block models
            
        Returns:
            DataFrame với các cột Score cho từng biến
        """
        try:
            df_result = df.copy()
            
            # Tính toán các tham số cần thiết
            block_var = block_models.groupby('Block', as_index=False).agg(count=('Feature name', 'nunique'))
            block_var = block_var.merge(
                block_models[block_models['Feature name'] == 'Intercept'][['Block', 'Coefficients']], 
                on='Block'
            ).rename(columns={'Block': 'Segment', 'Coefficients': 'Intercept'})
            block_var['Segment'] = block_var['Segment'].replace({1: 'block_1', 2: 'block_2'})
            block_var['count'] = block_var['count'] - 1
            block_var['Intercept'] = block_var['Intercept'] / block_var['count']
            
            # Lấy financial ratios
            ls_fin_vars_fn = [x for x in model_coef['Feature name'].unique() if 'RT' in x]
            ls_org_vars_fn = ['NoEmployees', 'Yrs_since_operation', 'Flag_Tax_Debt_12M']
            ls_ind_vars_fn = ['Mean_TTM_Bad_rate_Growth_LV1', 'Mean_TTM_NewlyRegistered_rate_Growth_LV1', 
                             'Avg_Bad_rate_Value_12M_LV2', 'Mean_TTM_NewlyRegistered_rate_Growth_LV2', 
                             'Avg_Bad_rate_Value_12M_LV3', 'Mean_TTM_NewlyRegistered_rate_Growth_LV3']
            
            # Tính score cho organization variables (block 1)
            for var in ls_org_vars_fn:
                df_result[f'Score_{var}'] = np.round(
                    df_result['Offset_block_1'] - self.factor * (
                        (df_result[f'sigma_{var}'] + 
                         block_var[block_var['Segment'] == 'block_1']['Intercept'].iloc[0]) * 
                        df_result['block_1_Coef'] + 
                        df_result['Intercept_block_1']
                    )
                )
            
            # Tính score cho industry variables (block 2)
            for var in ls_ind_vars_fn:
                df_result[f'Score_{var}'] = np.round(
                    df_result['Offset_block_2'] - self.factor * (
                        (df_result[f'sigma_{var}'] + 
                         block_var[block_var['Segment'] == 'block_2']['Intercept'].iloc[0]) * 
                        df_result['block_2_Coef'] + 
                        df_result['Intercept_block_2']
                    )
                )
            
            # Tính score cho financial variables
            for var in ls_fin_vars_fn:
                df_result[f'Score_{var}'] = np.round(
                    df_result['Offset'] - self.factor * (
                        df_result[f'sigma_{var}'] + df_result['Intercept']
                    )
                )
            
            # Tính tổng điểm
            df_result['Score'] = df_result.filter(regex='Score_').sum(axis=1)
            
            logger.info("Individual scores calculated successfully")
            return df_result
            
        except Exception as e:
            logger.error(f"Error calculating individual scores: {e}")
            raise
    
    def transform_data(self, df: pd.DataFrame, model_path: str, block_model_path: str) -> pd.DataFrame:
        """
        Thực hiện toàn bộ quá trình transform dữ liệu
        
        Args:
            df: DataFrame chứa dữ liệu đầu vào
            model_path: Đường dẫn đến file model coefficients
            block_model_path: Đường dẫn đến file block models
            
        Returns:
            DataFrame đã được transform với các cột score
        """
        try:
            logger.info("Starting data transformation process...")
            
            # Load models
            model_full, model_coef = self.load_model_coefficients(model_path)
            block_models = self.load_block_models(block_model_path)
            
            # Tạo segment column
            df['CompanySize2'] = df['CompanySize'].replace({'MicroSME': 'MicroSMESME', 'SME': 'MicroSMESME'})
            df['Segment'] = df['CompanySize2'] + "_" + df['Industry']
            df = df.drop(columns=['CompanySize2'])
            
            # Tính sigma variables cho block models
            df = self.calculate_sigma_variables(df, block_models)
            
            # Tính block scores
            df = self.calculate_block_scores(df, block_models)
            
            # Transform financial variables
            df = self.transform_financial_variables(df, model_coef)
            
            # Tính toán các tham số offset và intercept cho scoring
            df = self._calculate_scoring_parameters(df, model_coef, block_models)
            
            # Tính điểm cho từng biến
            df = self.calculate_individual_scores(df, model_coef, block_models)
            
            # Xử lý các trường hợp Label_Status = 1 (inactive companies)
            mask = df['Label_Status'] == 1
            score_cols = df.filter(regex='Score').columns
            df.loc[mask, score_cols] = df.loc[mask, score_cols].fillna(0)
            
            logger.info("Data transformation completed successfully")
            return df
            
        except Exception as e:
            logger.error(f"Error in data transformation: {e}")
            raise
    
    def _calculate_scoring_parameters(self, df: pd.DataFrame, model_coef: pd.DataFrame, 
                                    block_models: pd.DataFrame) -> pd.DataFrame:
        """
        Tính toán các tham số offset và intercept cho scoring
        
        Args:
            df: DataFrame chứa dữ liệu
            model_coef: DataFrame chứa model coefficients
            block_models: DataFrame chứa block models
            
        Returns:
            DataFrame với các cột offset và intercept
        """
        try:
            df_result = df.copy()
            
            # Tính toán các tham số như trong notebook
            block_var = block_models.groupby('Block', as_index=False).agg(count=('Feature name', 'nunique'))
            block_var = block_var.merge(
                block_models[block_models['Feature name'] == 'Intercept'][['Block', 'Coefficients']], 
                on='Block'
            ).rename(columns={'Block': 'Segment', 'Coefficients': 'Intercept'})
            block_var['Segment'] = block_var['Segment'].replace({1: 'block_1', 2: 'block_2'})
            block_var['count'] = block_var['count'] - 1
            block_var['Intercept'] = block_var['Intercept'] / block_var['count']
            
            # Lấy financial ratios
            df_model_full_ratios = model_coef[model_coef['Group'].notnull()]
            count_vars = df_model_full_ratios.groupby('Segment', as_index=False).agg(count=('Feature name', 'nunique'))
            count_vars = count_vars.reset_index(drop=True)
            count_vars['count_offset_divider'] = np.nan
            count_vars.loc[~count_vars['Segment'].str.contains('block'), 'count_offset_divider'] = count_vars['count'] + 2
            
            count_vars['Offset'] = self.offset / count_vars['count_offset_divider']
            count_vars['Offset_block_1'] = count_vars['Offset'] / 3
            count_vars['Offset_block_2'] = count_vars['Offset'] / 6
            
            # Merge với intercept
            count_vars = count_vars.merge(
                model_coef[model_coef['Feature name'] == 'Intercept'].drop(columns='Feature name'), 
                how='left', on='Segment'
            )
            
            count_vars['Intercept'] = count_vars['Coefficients'] / count_vars['count_offset_divider']
            count_vars['Intercept_block_1'] = count_vars['Intercept'] / 3
            count_vars['Intercept_block_2'] = count_vars['Intercept'] / 6
            
            # Merge với block coefficients
            count_vars = count_vars.drop(columns='Coefficients').merge(
                model_coef[model_coef['Feature name'] == 'block_1'].drop(columns='Feature name'), 
                how='left', on='Segment'
            ).rename(columns={'Coefficients': 'block_1_Coef'}).merge(
                model_coef[model_coef['Feature name'] == 'block_2'].drop(columns='Feature name'), 
                how='left', on='Segment'
            ).rename(columns={'Coefficients': 'block_2_Coef'})
            
            # Merge vào DataFrame chính
            df_result = df_result.merge(
                count_vars[['Segment'] + count_vars.filter(regex='Offset').columns.tolist() + 
                          count_vars.filter(regex='Intercept').columns.tolist()], 
                how='left', on='Segment'
            )
            
            df_result = df_result.merge(
                count_vars[['Segment'] + count_vars.filter(regex='Coef').columns.tolist()], 
                how='left', on='Segment'
            )
            
            logger.info("Scoring parameters calculated successfully")
            return df_result
            
        except Exception as e:
            logger.error(f"Error calculating scoring parameters: {e}")
            raise
    
    def save_results(self, df: pd.DataFrame, output_path: str):
        """
        Lưu kết quả transform
        
        Args:
            df: DataFrame chứa kết quả
            output_path: Đường dẫn lưu file
        """
        try:
            # Lưu dưới dạng pickle
            df.to_pickle(output_path)
            logger.info(f"Results saved to {output_path}")
            
            # Lưu dưới dạng CSV để dễ xem
            csv_path = output_path.replace('.pkl', '.csv')
            df.to_csv(csv_path, index=False)
            logger.info(f"Results also saved to {csv_path}")
            
        except Exception as e:
            logger.error(f"Error saving results: {e}")
            raise


def main():
    """
    Hàm main để chạy model transform
    """
    try:
        # Đường dẫn config
        config_path = "config/model_transform_config.yaml"
        
        # Khởi tạo transformer
        transformer = ModelTransformer(config_path)
        
        # Đường dẫn input data (cần thay đổi theo thực tế)
        input_data_path = "../../08_financial_variables_mapping/output/scoring_sample_with_financial_vars.pkl"
        
        # Đường dẫn model files - sử dụng file thực tế từ notebook
        # File chính chứa Financial Model với nhiều sheets (Manufacturing, Construction, RealEstate, etc.)
        model_path = r"G:\diskF\Huyen\Scorecard\Finalized Models\Financial + Full Non-financial Model + Test - 20250602.xlsx"
        
        # File chứa Block Models (organization level và industry level)
        block_model_path = r"G:\diskF\Huyen\Scorecard\Finalized Models\Non-financial Model + Test - 20250602.xlsx"
        
        # File woe_trend để lấy Meaning và Group (được load trong load_model_coefficients)
        # woe_trend_path = r"G:\diskF\Huyen\Scorecard\Financial Model + Test - 20250305.xlsx"
        
        # Đường dẫn output
        output_path = "output/scoring_sample_transformed.pkl"
        
        # Load input data
        logger.info("Loading input data...")
        df_input = pd.read_pickle(input_data_path)
        
        # Transform data
        logger.info("Transforming data...")
        df_transformed = transformer.transform_data(df_input, model_path, block_model_path)
        
        # Lưu kết quả
        logger.info("Saving results...")
        transformer.save_results(df_transformed, output_path)
        
        logger.info("Model transform process completed successfully!")
        
    except Exception as e:
        logger.error(f"Error in main process: {e}")
        raise


if __name__ == "__main__":
    main()
