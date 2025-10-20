import pandas as pd
import sys
import json
import os
import glob
import re
from datetime import datetime
import logging
import matplotlib.pyplot as plt
import numpy as np
import google.generativeai as genai
import time
from collections import deque
from api_config import GEMINI_API_KEY

# 設定日誌
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

# 設定matplotlib中文字體
plt.rcParams['font.sans-serif'] = ['Arial Unicode MS', 'SimHei', 'DejaVu Sans']
plt.rcParams['axes.unicode_minus'] = False

def extract_date_from_filename(filename):
    """從檔案名稱中提取日期"""
    basename = os.path.basename(filename)
    date_pattern = r'(\d{4}-\d{2}-\d{2})'
    match = re.search(date_pattern, basename)
    if match:
        return match.group(1)
    else:
        return datetime.now().strftime('%Y-%m-%d')

def get_youtube_category_mapping():
    """YouTube categoryId 對應的類別名稱映射表"""
    return {
        1: "Film_and_Animation", 2: "Autos_and_Vehicles", 10: "Music",
        15: "Pets_and_Animals", 17: "Sports", 19: "Travel_and_Events",
        20: "Gaming", 22: "People_and_Blogs", 23: "Comedy",
        24: "Entertainment", 25: "News_and_Politics", 26: "Howto_and_Style",
        27: "Education", 28: "Science_and_Technology", 29: "Nonprofits_and_Activism",
        30: "Movies", 31: "Anime_and_Manga", 32: "Action_and_Adventure",
        33: "Classics", 34: "Documentary", 35: "Drama", 36: "Family",
        37: "Foreign", 38: "Horror", 39: "Sci_Fi_and_Fantasy",
        40: "Thriller", 41: "Shorts", 42: "Shows", 43: "Trailers"
    }

def convert_category_id_to_name(category_id):
    """將 categoryId 轉換為類別名稱"""
    mapping = get_youtube_category_mapping()
    if pd.isna(category_id):
        return "Unknown"
    try:
        cat_id = int(float(str(category_id)))
        return mapping.get(cat_id, f"Unknown_ID_{cat_id}")
    except (ValueError, TypeError):
        return f"Invalid_ID_{category_id}"


class RateLimiter:
    """API 速率限制器"""
    def __init__(self, max_calls=15, time_window=60):
        self.max_calls = max_calls
        self.time_window = time_window
        self.calls = deque()
    
    def wait_if_needed(self):
        """檢查並等待以遵守速率限制"""
        now = time.time()
        
        # 移除超過時間窗口的記錄
        while self.calls and now - self.calls[0] > self.time_window:
            self.calls.popleft()
        
        # 如果達到限制，等待
        if len(self.calls) >= self.max_calls:
            sleep_time = self.time_window - (now - self.calls[0]) + 1
            logger.info(f"⏳ 達到 API rate limit，等待 {sleep_time:.1f} 秒...")
            time.sleep(sleep_time)
            self.calls.popleft()
        
        self.calls.append(now)


class JudgmentKnowledgeManager:
    """知識庫管理器（精簡版）"""
    
    def __init__(self, knowledge_file="judgment_knowledge.json"):
        self.knowledge_file = knowledge_file
        self.knowledge = self._load_knowledge()
    
    def _load_knowledge(self):
        """載入歷史判斷依據知識庫"""
        if os.path.exists(self.knowledge_file):
            try:
                with open(self.knowledge_file, 'r', encoding='utf-8') as f:
                    knowledge = json.load(f)
                if "inflection_insights" not in knowledge:
                    knowledge["inflection_insights"] = []
                logger.info(f"📚 載入歷史知識庫: {knowledge['metadata']['total_analysis_sessions']} 次分析記錄")
                return knowledge
            except Exception as e:
                logger.error(f"載入知識庫失敗: {e}")
                return self._create_empty_knowledge()
        else:
            logger.info("首次運行，創建新的知識庫")
            return self._create_empty_knowledge()
    
    def _create_empty_knowledge(self):
        """創建空的知識庫結構"""
        return {
            "metadata": {
                "created_date": datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
                "last_updated": datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
                "total_analysis_sessions": 0,
                "total_videos_analyzed": 0,
                "version": "2.0-AI"
            },
            "inflection_insights": []
        }
    
    def save_analysis_session(self, session_info):
        """保存分析會話"""
        current_time = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        
        self.knowledge["metadata"]["last_updated"] = current_time
        self.knowledge["metadata"]["total_analysis_sessions"] += 1
        
        session_info["timestamp"] = current_time
        self.knowledge["inflection_insights"].append(session_info)
        
        # 只保留最近 20 次
        if len(self.knowledge["inflection_insights"]) > 20:
            self.knowledge["inflection_insights"] = self.knowledge["inflection_insights"][-20:]
        
        self._save_knowledge()
        logger.info(f"💾 已保存第 {self.knowledge['metadata']['total_analysis_sessions']} 次分析")
    
    def _save_knowledge(self):
        """保存知識庫到檔案"""
        try:
            with open(self.knowledge_file, 'w', encoding='utf-8') as f:
                json.dump(self.knowledge, f, ensure_ascii=False, indent=2)
        except Exception as e:
            logger.error(f"保存知識庫失敗: {e}")


class StratifiedInflectionAnalyzer:
    """分層拐點分析器（AI 增強版 - 細緻百分位數）"""
    
    def __init__(self, use_ai=False, api_key=None, delay_per_stratum=3):
        self.stratified_inflection_results = {}
        self.use_ai = use_ai
        self.delay_per_stratum = delay_per_stratum  # 每個分層完成後的延遲秒數
        
        if use_ai and api_key:
            genai.configure(api_key=api_key)
            self.model = genai.GenerativeModel('gemini-2.5-flash')
            self.rate_limiter = RateLimiter(max_calls=15, time_window=60)
            logger.info("🤖 AI 拐點分析已啟用（Gemini 2.5 Flash）")
            logger.info("📊 使用超細緻百分位數分析（21個點）")
            logger.info(f"⏱️  每個分層完成後延遲 {delay_per_stratum} 秒")
        else:
            self.model = None
            logger.info("📈 使用傳統拐點檢測方法")
    
    def apply_stratified_opportunity_filtering(self, df, save_stratified_files=True, 
                                              output_base_folder='good_bad_data', date_str=None):
        """應用分層篩選邏輯"""
        logger.info("=" * 60)
        logger.info("開始分層拐點分析")
        logger.info("=" * 60)
        
        required_cols = ['opportunity_score', 'category', 'video_length_category', 'channelSubscribers']
        missing_cols = [col for col in required_cols if col not in df.columns]
        
        if missing_cols:
            logger.error(f"❌ 缺少必要欄位: {missing_cols}")
            return df, pd.DataFrame()
        
        groups = df.groupby(['category', 'video_length_category'])
        logger.info(f"\n發現 {len(groups)} 個分層組合:")
        for (category, length), group_df in groups:
            logger.info(f"  - {category} × {length}: {len(group_df)} 筆")
        
        all_kept = []
        all_rejected = []
        
        total_stratums = len(groups)
        current_stratum = 0
        
        for (category, video_length), group_df in groups:
            current_stratum += 1
            
            logger.info(f"\n{'='*60}")
            logger.info(f"分析: {category} × {video_length} [{current_stratum}/{total_stratums}]")
            logger.info(f"{'='*60}")
            
            kept, rejected = self._analyze_single_stratum(group_df, category, video_length)
            all_kept.append(kept)
            all_rejected.append(rejected)
            
            if save_stratified_files and date_str:
                self._save_stratum_files(kept, rejected, category, video_length, 
                                        output_base_folder, date_str)
            
            # ✨ 每個分層完成後延遲（避免 API 請求過快）
            if self.use_ai and current_stratum < total_stratums and self.delay_per_stratum > 0:
                logger.info(f"⏳ 等待 {self.delay_per_stratum} 秒後繼續下一個分層...")
                time.sleep(self.delay_per_stratum)
        
        final_kept = pd.concat(all_kept, ignore_index=True) if all_kept else pd.DataFrame()
        final_rejected = pd.concat(all_rejected, ignore_index=True) if all_rejected else pd.DataFrame()
        
        logger.info(f"\n{'='*60}")
        logger.info(f"✅ 分層分析完成")
        logger.info(f"總保留: {len(final_kept)} 筆，總淘汰: {len(final_rejected)} 筆")
        logger.info(f"{'='*60}")
        
        return final_kept, final_rejected
    
    def _analyze_single_stratum(self, stratum_df, category, video_length):
        """分析單一分層"""
        stratum_key = f"{category}_{video_length}"
        total_count = len(stratum_df)
        score_threshold = 60
        
        logger.info(f"📊 數據量: {total_count} 筆")
        
        if total_count < 20:
            logger.warning(f"⚠️  數據量不足 20 筆，僅使用分數篩選")
            kept = stratum_df[stratum_df['opportunity_score'] >= score_threshold].copy()
            rejected = stratum_df[stratum_df['opportunity_score'] < score_threshold].copy()
            kept['selection_reason'] = f'high_score_auto_qualified(≥{score_threshold})'
            kept['stratum'] = stratum_key
            rejected['rejection_reason'] = f'low_score_insufficient_data_for_inflection(<{score_threshold})'
            rejected['stratum'] = stratum_key
            
            logger.info(f"  ✅ 高分通過: {len(kept)} 筆")
            logger.info(f"  ❌ 低分淘汰: {len(rejected)} 筆")
            return kept, rejected
        
        high_score = stratum_df[stratum_df['opportunity_score'] >= score_threshold].copy()
        low_score = stratum_df[stratum_df['opportunity_score'] < score_threshold].copy()
        
        high_score['selection_reason'] = f'high_score_auto_qualified(≥{score_threshold})'
        high_score['stratum'] = stratum_key
        
        logger.info(f"  ✅ 高分自動晉級: {len(high_score)} 筆")
        logger.info(f"  🔍 低分待拐點救援: {len(low_score)} 筆")
        
        if len(low_score) == 0:
            return high_score, pd.DataFrame()
        
        logger.info(f"  🚀 開始{'AI' if self.use_ai else '傳統'}拐點檢測救援...")
        rescued, still_rejected = self._inflection_rescue(low_score, category, video_length)
        
        if len(rescued) > 0:
            rescued['stratum'] = stratum_key
        if len(still_rejected) > 0:
            still_rejected['stratum'] = stratum_key
            still_rejected['rejection_reason'] = f'low_score_failed_inflection_rescue_{stratum_key}'
        
        kept = pd.concat([high_score, rescued], ignore_index=True)
        
        logger.info(f"  ✅ 拐點救援: {len(rescued)} 筆")
        logger.info(f"  ❌ 最終淘汰: {len(still_rejected)} 筆")
        logger.info(f"  📈 本層保留率: {len(kept)/total_count*100:.1f}%")
        
        return kept, still_rejected
    
    def _inflection_rescue(self, low_score_df, category, video_length):
        """對低分數據執行拐點救援（只用訂閱數）"""
        stratum_key = f"{category}_{video_length}"
        
        if 'channelSubscribers' not in low_score_df.columns:
            logger.warning("⚠️  缺少 channelSubscribers 欄位")
            return pd.DataFrame(), low_score_df
        
        subscriber_data = low_score_df['channelSubscribers'].dropna()
        
        if len(subscriber_data) < 10:
            logger.info(f"    ⚠️  訂閱數數據不足10筆，無法分析拐點")
            return pd.DataFrame(), low_score_df
        
        # 使用 AI 或傳統方法找拐點
        if self.use_ai and self.model:
            threshold = self._ai_find_inflection_threshold(
                subscriber_data, 
                low_score_df,
                stratum_key
            )
        else:
            threshold = self._traditional_find_inflection_threshold(subscriber_data)
        
        if threshold is None:
            logger.info(f"    ⚠️  未找到有效拐點，全部淘汰")
            return pd.DataFrame(), low_score_df
        
        # 根據拐點救援
        rescued = low_score_df[low_score_df['channelSubscribers'] >= threshold].copy()
        rejected = low_score_df[low_score_df['channelSubscribers'] < threshold].copy()
        
        if len(rescued) > 0:
            rescued['selection_reason'] = f'inflection_rescued_subscribers≥{threshold}'
        
        rescue_rate = len(rescued) / len(low_score_df) * 100 if len(low_score_df) > 0 else 0
        
        logger.info(f"    🎯 訂閱數拐點: {threshold:,}")
        logger.info(f"    ✅ 救援: {len(rescued)} 筆 ({rescue_rate:.1f}%)")
        logger.info(f"    ❌ 淘汰: {len(rejected)} 筆")
        
        # 記錄結果
        self.stratified_inflection_results[stratum_key] = {
            'category': category,
            'video_length': video_length,
            'total_low_score': len(low_score_df),
            'threshold': threshold,
            'rescued_count': len(rescued),
            'rescue_rate': rescue_rate,
            'method': 'ai' if self.use_ai else 'traditional'
        }
        
        return rescued, rejected
    
    def _ai_find_inflection_threshold(self, subscriber_data, full_df, stratum_key):
        """使用 AI 找出訂閱數拐點（細緻百分位數分析）"""
        try:
            # 控制 API 調用速率
            self.rate_limiter.wait_if_needed()
            
            # 1. 生成超細緻統計摘要
            stats = self._generate_fine_statistics_summary(subscriber_data, full_df)
            
            # 2. 生成 prompt
            prompt = self._create_fine_inflection_prompt(stats, stratum_key)
            
            # 3. 調用 AI
            logger.info(f"    🤖 調用 AI 分析拐點（細緻百分位數）...")
            response = self.model.generate_content(prompt)
            
            # 4. 解析結果
            result = self._parse_ai_response(response.text)
            
            if result and result.get('threshold'):
                logger.info(f"    💡 AI 建議拐點: {result['threshold']:,}")
                logger.info(f"    📊 信心度: {result.get('confidence', 0):.2f}")
                logger.info(f"    📝 理由: {result.get('reason', 'N/A')}")
                
                # 如果信心度夠高，採用 AI 建議
                if result.get('confidence', 0) >= 0.6:
                    return result['threshold']
                else:
                    logger.warning(f"    ⚠️  AI 信心度不足(<0.6)，改用傳統方法")
                    return self._traditional_find_inflection_threshold(subscriber_data)
            else:
                logger.warning(f"    ⚠️  AI 未返回有效結果")
                return self._traditional_find_inflection_threshold(subscriber_data)
                
        except Exception as e:
            logger.error(f"    ❌ AI 分析失敗: {e}，改用傳統方法")
            return self._traditional_find_inflection_threshold(subscriber_data)
    
    def _generate_fine_statistics_summary(self, subscriber_data, full_df):
        """生成超細緻統計摘要（21個百分位數 + 斷層分析 + 密度分析）"""
        
        # 基本統計
        stats = {
            'total_count': len(subscriber_data),
            'min': int(subscriber_data.min()),
            'max': int(subscriber_data.max()),
            'mean': int(subscriber_data.mean()),
            'median': int(subscriber_data.median()),
            'std': int(subscriber_data.std())
        }
        
        # ✨ 超細緻百分位數（每5%一個點）
        fine_percentiles = list(range(0, 101, 5))  # 0, 5, 10, 15, ..., 95, 100
        stats['percentiles'] = {}
        percentile_values = []
        
        for p in fine_percentiles:
            value = int(subscriber_data.quantile(p/100))
            stats['percentiles'][f'P{p}'] = value
            percentile_values.append((p, value))
        
        # ✨ 額外的關鍵百分位（極值）
        for p in [1, 2, 3, 97, 98, 99]:
            stats['percentiles'][f'P{p}'] = int(subscriber_data.quantile(p/100))
        
        # ✨ 百分位數差異分析（找斷層）
        percentile_gaps = {}
        max_gap_rate = 0
        max_gap_info = None
        
        for i in range(len(percentile_values) - 1):
            p1, v1 = percentile_values[i]
            p2, v2 = percentile_values[i + 1]
            
            gap = v2 - v1
            gap_rate = gap / v1 if v1 > 0 else 0
            
            percentile_gaps[f'P{p1}-P{p2}'] = {
                'gap': gap,
                'gap_rate': round(gap_rate, 3)
            }
            
            # 記錄最大斷層
            if gap_rate > max_gap_rate:
                max_gap_rate = gap_rate
                max_gap_info = {
                    'range': f'P{p1}-P{p2}',
                    'from': v1,
                    'to': v2,
                    'gap': gap,
                    'gap_rate': gap_rate
                }
        
        stats['percentile_gaps'] = percentile_gaps
        stats['max_gap'] = max_gap_info
        
        # ✨ 密度分析（找集中區域）
        n_bins = 20
        hist, bin_edges = np.histogram(subscriber_data, bins=n_bins)
        
        density_info = []
        for i in range(len(hist)):
            if hist[i] > 0:
                density_info.append({
                    'range_start': int(bin_edges[i]),
                    'range_end': int(bin_edges[i+1]),
                    'range': f'{int(bin_edges[i]):,}-{int(bin_edges[i+1]):,}',
                    'count': int(hist[i]),
                    'density': round(hist[i] / len(subscriber_data), 3)
                })
        
        # 排序並保留密度最高的前10名
        density_info.sort(key=lambda x: x['density'], reverse=True)
        stats['high_density_zones'] = density_info[:10]
        
        # 抽樣（均勻分布的代表性樣本）
        sample_size = min(15, len(full_df))
        sample_indices = subscriber_data.sort_values().iloc[
            [int(i * len(subscriber_data) / sample_size) for i in range(sample_size)]
        ].index
        
        stats['samples'] = [
            {
                'video_id': full_df.loc[idx, 'videoId'] if 'videoId' in full_df.columns else f'video_{idx}',
                'subscribers': int(subscriber_data.loc[idx])
            }
            for idx in sample_indices
        ]
        
        return stats
    
    def _create_fine_inflection_prompt(self, stats, stratum_key):
        """生成超細緻的 AI prompt"""
        
        # 格式化百分位數（更易讀）
        percentile_rows = []
        for p in range(0, 101, 10):
            row_values = []
            for i in range(0, 10, 5):
                key = f'P{p+i}'
                if key in stats['percentiles']:
                    row_values.append(f"{key}: {stats['percentiles'][key]:,}")
            percentile_rows.append("  " + " | ".join(row_values))
        
        percentile_str = "\n".join(percentile_rows)
        
        # 最大斷層資訊
        max_gap = stats['max_gap']
        max_gap_str = f"{max_gap['range']}: {max_gap['from']:,} → {max_gap['to']:,} (增長 {max_gap['gap_rate']:.1%})"
        
        prompt = f"""你是數據分析專家。分析訂閱數拐點。

**任務**: 找出 {stratum_key} 分層中，低分影片(<60分)的訂閱數拐點。

**數據概況** (共 {stats['total_count']} 筆):
- 範圍: {stats['min']:,} ~ {stats['max']:,}
- 平均: {stats['mean']:,} | 中位數: {stats['median']:,} | 標準差: {stats['std']:,}

**細緻百分位數**:
{percentile_str}

**關鍵觀察**:
- 最大增長斷層: {max_gap_str}
- P1-P25 區間: {stats['percentiles']['P1']:,} ~ {stats['percentiles']['P25']:,}
- P25-P50 區間: {stats['percentiles']['P25']:,} ~ {stats['percentiles']['P50']:,}
- P50-P75 區間: {stats['percentiles']['P50']:,} ~ {stats['percentiles']['P75']:,}
- P75-P99 區間: {stats['percentiles']['P75']:,} ~ {stats['percentiles']['P99']:,}

**高密度區域** (數據集中的地方):
{chr(10).join([f"  - {zone['range']}: {zone['count']}筆 (密度{zone['density']:.1%})" for zone in stats['high_density_zones'][:5]])}

**代表性樣本** (從低到高):
{chr(10).join([f"  - ID:{s['video_id'][:8]}... 訂閱:{s['subscribers']:,}" for s in stats['samples'][:10]])}

**分析要點**:
1. 找出訂閱數的自然斷點（百分位數間突然增長的地方）
2. 考慮高密度區域（數據集中的地方）
3. 拐點應在 P30-P70 之間較合理（避免太極端）
4. 拐點以上的影片應該佔 30-70%（保持救援平衡）
5. 若數據分布平滑無明顯斷層，選擇中位數附近

**回覆格式** (純JSON，不要其他文字):
{{"threshold": 12000, "confidence": 0.88, "reason": "P45-P50間有3倍增長斷層"}}

confidence: 0-1 (1=非常確定)
reason: 20字內說明選擇此拐點的主要依據
"""
        
        return prompt
    
    def _parse_ai_response(self, response_text):
        """解析 AI 回應"""
        try:
            # 清理回應
            response_text = response_text.strip()
            
            # 移除可能的 markdown 標記
            if response_text.startswith('```json'):
                response_text = response_text[7:]
            if response_text.startswith('```'):
                response_text = response_text[3:]
            if response_text.endswith('```'):
                response_text = response_text[:-3]
            
            # 解析 JSON
            result = json.loads(response_text.strip())
            
            # 驗證必要欄位
            if 'threshold' in result:
                return {
                    'threshold': int(result['threshold']),
                    'confidence': float(result.get('confidence', 0)),
                    'reason': result.get('reason', '')
                }
            else:
                return None
                
        except json.JSONDecodeError as e:
            logger.error(f"JSON 解析失敗: {e}")
            logger.error(f"回應內容: {response_text[:200]}")
            return None
        except Exception as e:
            logger.error(f"解析 AI 回應失敗: {e}")
            return None
    
    def _traditional_find_inflection_threshold(self, subscriber_data):
        """傳統方法找拐點（備用）"""
        try:
            # 簡單使用中位數作為拐點
            threshold = int(subscriber_data.median())
            logger.info(f"    📊 傳統方法：使用中位數作為拐點 = {threshold:,}")
            return threshold
            
        except Exception as e:
            logger.error(f"傳統拐點檢測失敗: {e}")
            return None
    
    def _save_stratum_files(self, kept_data, rejected_data, category, video_length, 
                           output_base_folder, date_str):
        """保存單一分層的詳細檔案"""
        try:
            safe_category = "".join(c for c in str(category) if c.isalnum() or c in (' ', '-', '_')).rstrip()
            safe_category = safe_category.replace(' ', '_')
            
            date_folder = os.path.join(output_base_folder, date_str)
            category_folder = os.path.join(date_folder, 'categories', safe_category, video_length)
            
            if not os.path.exists(category_folder):
                os.makedirs(category_folder)
            
            stratum_key = f"{safe_category}_{video_length}"
            
            if len(kept_data) > 0:
                selected_filename = os.path.join(category_folder, f'{date_str}_{stratum_key}_SELECTED.csv')
                kept_data.to_csv(selected_filename, index=False, encoding='utf-8')
                logger.info(f"  💾 保留數據: {os.path.basename(selected_filename)} ({len(kept_data)}筆)")
            
            if len(rejected_data) > 0:
                rejected_filename = os.path.join(category_folder, f'{date_str}_{stratum_key}_REJECTED.csv')
                rejected_data.to_csv(rejected_filename, index=False, encoding='utf-8')
                logger.info(f"  💾 淘汰數據: {os.path.basename(rejected_filename)} ({len(rejected_data)}筆)")
            
            self._save_single_stratum_log(category_folder, date_str, stratum_key, 
                                         category, video_length, kept_data, rejected_data)
            
        except Exception as e:
            logger.error(f"保存分層檔案失敗: {e}")
    
    def _save_single_stratum_log(self, category_folder, date_str, stratum_key, 
                                 category, video_length, kept_data, rejected_data):
        """保存單一分層的分析日誌"""
        try:
            log_filename = os.path.join(category_folder, f'{date_str}_{stratum_key}_analysis_log.txt')
            stratum_result = self.stratified_inflection_results.get(stratum_key, {})
            
            with open(log_filename, 'w', encoding='utf-8') as f:
                f.write(f"【{category} × {video_length}】分層拐點分析報告\n")
                f.write("=" * 70 + "\n\n")
                f.write(f"分析時間: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
                f.write(f"數據日期: {date_str}\n")
                f.write(f"分析方法: {'AI增強（細緻百分位數）' if stratum_result.get('method') == 'ai' else '傳統方法'}\n\n")
                
                total_data = len(kept_data) + len(rejected_data)
                f.write("數據統計\n" + "=" * 70 + "\n")
                f.write(f"總數據量: {total_data} 筆\n")
                f.write(f"保留數據: {len(kept_data)} 筆 ({len(kept_data)/total_data*100:.1f}%)\n")
                f.write(f"淘汰數據: {len(rejected_data)} 筆 ({len(rejected_data)/total_data*100:.1f}%)\n\n")
                
                if stratum_result:
                    f.write("拐點救援詳情\n" + "=" * 70 + "\n")
                    f.write(f"低分數據總數: {stratum_result.get('total_low_score', 0)} 筆\n")
                    if stratum_result.get('threshold'):
                        f.write(f"訂閱數拐點: {stratum_result['threshold']:,}\n")
                        f.write(f"救援成功: {stratum_result.get('rescued_count', 0)} 筆\n")
                        f.write(f"救援率: {stratum_result.get('rescue_rate', 0):.1f}%\n")
            
            logger.info(f"  📝 分析日誌: {os.path.basename(log_filename)}")
        except Exception as e:
            logger.error(f"保存分層日誌失敗: {e}")


class SimplifiedInflectionAnalyzer:
    """簡化版拐點分析器 - 整合 AI 增強分層分析"""
    
    def __init__(self, use_ai=False, api_key=None, delay_per_stratum=3):
        self.min_days = 30
        self.knowledge_manager = JudgmentKnowledgeManager()
        self.current_data_date = None
        
        # 傳遞 AI 參數給分層分析器
        self.stratified_analyzer = StratifiedInflectionAnalyzer(
            use_ai=use_ai, 
            api_key=api_key,
            delay_per_stratum=delay_per_stratum  # 傳遞延遲參數
        )
        
    def _calculate_efficiency_metrics(self, df):
        """計算效率指標"""
        logger.info("📊 計算效率指標...")
        
        if 'channelPublishedAt' in df.columns:
            def calculate_age_days(x):
                if pd.notna(x):
                    published_date = pd.to_datetime(x)
                    if published_date.tz is not None:
                        published_date = published_date.tz_convert('UTC').tz_localize(None)
                    current_time = datetime.now()
                    return (current_time - published_date).days
                else:
                    return self.min_days
            df['channel_age_days'] = df['channelPublishedAt'].apply(calculate_age_days)
        else:
            df['channel_age_days'] = self.min_days
        
        df['adjusted_days'] = df['channel_age_days'].apply(lambda x: max(x, self.min_days))
        
        if 'channelSubscribers' in df.columns:
            df['subscribers_efficiency'] = df['channelSubscribers'] / np.sqrt(df['adjusted_days'])
        if 'channelTotalViews' in df.columns:
            df['views_efficiency'] = df['channelTotalViews'] / np.sqrt(df['adjusted_days'])
        
        return df

    def process_youtube_csv_with_filtering(self, file_path):
        """處理 YouTube CSV 數據（使用 AI 增強分層分析）"""
        logger.info(f"🚀 開始處理檔案: {file_path}")
        
        try:
            self.current_data_date = extract_date_from_filename(file_path)
            logger.info(f"📅 提取的數據日期: {self.current_data_date}")
            
            df_full = pd.read_csv(file_path, encoding='utf-8')
            logger.info(f"📊 原始數據: {len(df_full)} 行")
            
            df_full = self._auto_add_missing_columns(df_full)
            df_full = self._calculate_efficiency_metrics(df_full)
            
            df_filtered, df_rejected = self.stratified_analyzer.apply_stratified_opportunity_filtering(
                df_full,
                save_stratified_files=True,
                output_base_folder='good_bad_data',
                date_str=self.current_data_date
            )
            
            logger.info(f"✅ 篩選後數據: {len(df_filtered)} 行")
            
            base_folder = 'good_bad_data'
            date_folder = os.path.join(base_folder, self.current_data_date)
            if not os.path.exists(date_folder):
                os.makedirs(date_folder)
            
            kept_filename = os.path.join(date_folder, f'{self.current_data_date}_SELECTED.csv')
            df_filtered.to_csv(kept_filename, index=False, encoding='utf-8')
            logger.info(f"💾 精選數據已儲存: {kept_filename}")
            
            if len(df_rejected) > 0:
                rejected_filename = os.path.join(date_folder, f'{self.current_data_date}_REJECTED.csv')
                df_rejected.to_csv(rejected_filename, index=False, encoding='utf-8')
                logger.info(f"💾 淘汰數據已儲存: {rejected_filename}")
            
            # 保存分析會話到知識庫
            session_info = {
                'date': self.current_data_date,
                'total_videos': len(df_full),
                'selected_count': len(df_filtered),
                'rejected_count': len(df_rejected),
                'stratums': len(self.stratified_analyzer.stratified_inflection_results),
                'use_ai': self.stratified_analyzer.use_ai
            }
            self.knowledge_manager.save_analysis_session(session_info)
            
        except Exception as e:
            logger.error(f"❌ 處理檔案時發生錯誤: {e}")
            raise
            
        # 生成統計摘要
        self._generate_summary_statistics(df_filtered, date_folder, self.current_data_date)
        
        # 生成排序曲線圖
        self._generate_sorted_curve_charts(df_filtered, date_folder, self.current_data_date)
        
        logger.info("🎉 篩選處理完成!")
        return True
    
    def _auto_add_missing_columns(self, df):
        """自動補充缺失的欄位"""
        logger.info("🔍 檢查並補充必要欄位...")
        
        if 'category' not in df.columns and 'categoryId' in df.columns:
            logger.info("  📝 從 categoryId 自動生成 category 欄位")
            df['category'] = df['categoryId'].apply(convert_category_id_to_name)
        elif 'category' not in df.columns:
            logger.warning("  ⚠️  找不到 category 或 categoryId 欄位，使用預設值 'Unknown'")
            df['category'] = 'Unknown'
        
        if 'video_length_category' not in df.columns and 'duration_category' in df.columns:
            logger.info("  📝 從 duration_category 複製到 video_length_category")
            df['video_length_category'] = df['duration_category']
            
            length_dist = df['video_length_category'].value_counts()
            logger.info("  影片長度分布:")
            for length_type, count in length_dist.items():
                logger.info(f"    - {length_type}: {count} 筆")
        elif 'video_length_category' not in df.columns:
            logger.warning("  ⚠️  找不到 video_length_category 或 duration_category 欄位，使用預設值 'unknown'")
            df['video_length_category'] = 'unknown'
        
        return df
    
    def _generate_summary_statistics(self, df_filtered, output_folder, date_str):
        """生成統計摘要 CSV（橫向格式：以長度為欄位）"""
        logger.info("\n" + "=" * 60)
        logger.info("📊 生成統計摘要")
        logger.info("=" * 60)
        
        try:
            # 確保有必要的欄位
            required_cols = ['category', 'video_length_category', 'viewCount']
            missing_cols = [col for col in required_cols if col not in df_filtered.columns]
            
            if missing_cols:
                logger.warning(f"⚠️  缺少必要欄位 {missing_cols}，無法生成統計摘要")
                return
            
            # 按類別統計，每個類別一行
            categories = df_filtered['category'].unique()
            summary_rows = []
            
            for category in categories:
                cat_df = df_filtered[df_filtered['category'] == category]
                
                row_data = {'category': category}
                
                # 對每種長度（short, medium, long）統計
                for length in ['short', 'medium', 'long']:
                    length_df = cat_df[cat_df['video_length_category'] == length]
                    view_data = length_df['viewCount'].dropna()
                    
                    if len(view_data) > 0:
                        row_data[f'{length}_count'] = len(length_df)
                        row_data[f'{length}_total_views'] = int(view_data.sum())
                        row_data[f'{length}_avg_views'] = int(view_data.mean())
                        row_data[f'{length}_median_views'] = int(view_data.median())
                    else:
                        row_data[f'{length}_count'] = 0
                        row_data[f'{length}_total_views'] = 0
                        row_data[f'{length}_avg_views'] = 0
                        row_data[f'{length}_median_views'] = 0
                
                summary_rows.append(row_data)
                
                # 在終端顯示
                logger.info(f"\n📌 {category}")
                logger.info(f"  短影片: {row_data['short_count']}筆, 總觀看{row_data['short_total_views']:,}, 平均{row_data['short_avg_views']:,}, 中位數{row_data['short_median_views']:,}")
                logger.info(f"  中影片: {row_data['medium_count']}筆, 總觀看{row_data['medium_total_views']:,}, 平均{row_data['medium_avg_views']:,}, 中位數{row_data['medium_median_views']:,}")
                logger.info(f"  長影片: {row_data['long_count']}筆, 總觀看{row_data['long_total_views']:,}, 平均{row_data['long_avg_views']:,}, 中位數{row_data['long_median_views']:,}")
            
            # 轉換為 DataFrame
            summary_df = pd.DataFrame(summary_rows)
            
            # 排序（按類別名稱）
            summary_df = summary_df.sort_values('category')
            
            # 調整欄位順序
            column_order = ['category']
            for length in ['short', 'medium', 'long']:
                column_order.extend([
                    f'{length}_count',
                    f'{length}_total_views', 
                    f'{length}_avg_views',
                    f'{length}_median_views'
                ])
            
            summary_df = summary_df[column_order]
            
            # 保存 CSV
            summary_filename = os.path.join(output_folder, f'{date_str}_SUMMARY_STATISTICS.csv')
            summary_df.to_csv(summary_filename, index=False, encoding='utf-8')
            
            logger.info(f"\n✅ 統計摘要已儲存: {summary_filename}")
            logger.info(f"📊 共包含 {len(summary_df)} 個類別的統計資訊")
            logger.info(f"💡 格式：每個類別一行，可橫向比較短中長影片")
            
            # 生成總體統計
            self._generate_overall_summary(df_filtered, output_folder, date_str)
            
        except Exception as e:
            logger.error(f"❌ 生成統計摘要失敗: {e}")
    
    def _generate_overall_summary(self, df_filtered, output_folder, date_str):
        """生成總體統計摘要"""
        try:
            logger.info("\n" + "=" * 60)
            logger.info("📈 總體統計")
            logger.info("=" * 60)
            
            # 按類別統計
            category_stats = []
            for category in df_filtered['category'].unique():
                cat_df = df_filtered[df_filtered['category'] == category]
                view_data = cat_df['viewCount'].dropna()
                
                if len(view_data) > 0:
                    category_stats.append({
                        'category': category,
                        'total_count': len(cat_df),
                        'total_views': int(view_data.sum()),
                        'avg_views': int(view_data.mean()),
                        'median_views': int(view_data.median())
                    })
            
            cat_summary_df = pd.DataFrame(category_stats)
            cat_summary_df = cat_summary_df.sort_values('total_views', ascending=False)
            
            # 保存類別統計
            cat_filename = os.path.join(output_folder, f'{date_str}_CATEGORY_SUMMARY.csv')
            cat_summary_df.to_csv(cat_filename, index=False, encoding='utf-8')
            
            logger.info(f"✅ 類別統計已儲存: {cat_filename}")
            
            # 顯示 Top 5 類別
            logger.info("\n🏆 Top 5 類別（按總觀看數）:")
            for idx, row in cat_summary_df.head(5).iterrows():
                logger.info(f"  {row['category']}: {row['total_views']:,} 次觀看 ({row['total_count']} 筆)")
            
            # 按長度統計
            length_stats = []
            for length in df_filtered['video_length_category'].unique():
                len_df = df_filtered[df_filtered['video_length_category'] == length]
                view_data = len_df['viewCount'].dropna()
                
                if len(view_data) > 0:
                    length_stats.append({
                        'video_length': length,
                        'total_count': len(len_df),
                        'total_views': int(view_data.sum()),
                        'avg_views': int(view_data.mean()),
                        'median_views': int(view_data.median())
                    })
            
            len_summary_df = pd.DataFrame(length_stats)
            
            # 排序
            length_order = {'short': 1, 'medium': 2, 'long': 3, 'unknown': 4}
            len_summary_df['order'] = len_summary_df['video_length'].map(length_order).fillna(999)
            len_summary_df = len_summary_df.sort_values('order').drop('order', axis=1)
            
            # 保存長度統計
            len_filename = os.path.join(output_folder, f'{date_str}_LENGTH_SUMMARY.csv')
            len_summary_df.to_csv(len_filename, index=False, encoding='utf-8')
            
            logger.info(f"✅ 長度統計已儲存: {len_filename}")
            
            # 顯示長度統計
            logger.info("\n📏 影片長度統計:")
            for idx, row in len_summary_df.iterrows():
                logger.info(f"  {row['video_length']}: {row['total_views']:,} 次觀看 ({row['total_count']} 筆)")
            
        except Exception as e:
            logger.error(f"❌ 生成總體統計失敗: {e}")
    
    def _generate_sorted_curve_charts(self, df_filtered, output_folder, date_str):
        """生成排序曲線圖（3張：短中長）"""
        logger.info("\n" + "=" * 60)
        logger.info("📈 生成排序曲線圖")
        logger.info("=" * 60)
        
        try:
            # 確保有必要的欄位
            if 'viewCount' not in df_filtered.columns:
                logger.warning("⚠️  缺少 viewCount 欄位，無法生成曲線圖")
                return
            
            # 創建 charts 資料夾
            charts_folder = os.path.join(output_folder, 'charts')
            if not os.path.exists(charts_folder):
                os.makedirs(charts_folder)
            
            # 定義顏色（為每個類別分配固定顏色）
            categories = sorted(df_filtered['category'].unique())
            colors = plt.cm.tab20(np.linspace(0, 1, len(categories)))
            category_colors = dict(zip(categories, colors))
            
            # 對每種長度生成一張圖
            lengths = ['short', 'medium', 'long']
            length_names = {'short': '短影片', 'medium': '中影片', 'long': '長影片'}
            
            for length in lengths:
                logger.info(f"\n📊 生成 {length_names[length]} 排序曲線圖...")
                
                # 創建圖表
                plt.figure(figsize=(14, 8))
                
                # 篩選該長度的數據
                length_df = df_filtered[df_filtered['video_length_category'] == length]
                
                if len(length_df) == 0:
                    logger.warning(f"  ⚠️  沒有 {length_names[length]} 數據，跳過")
                    plt.close()
                    continue
                
                # 統計每個類別繪製了多少條線
                plotted_count = 0
                
                # 對每個類別畫一條曲線
                for category in categories:
                    cat_df = length_df[length_df['category'] == category]
                    
                    if len(cat_df) == 0:
                        continue
                    
                    # 提取觀看數並排序（從小到大）
                    view_data = cat_df['viewCount'].dropna()
                    
                    if len(view_data) < 2:  # 至少要2個點才能畫線
                        continue
                    
                    sorted_views = view_data.sort_values().values
                    
                    # X軸：序列（1, 2, 3, ...）
                    x = range(1, len(sorted_views) + 1)
                    
                    # Y軸：觀看數
                    y = sorted_views
                    
                    # 畫線
                    plt.plot(x, y, label=f'{category} ({len(sorted_views)}筆)', 
                            color=category_colors[category], linewidth=2, alpha=0.8)
                    
                    plotted_count += 1
                    logger.info(f"  ✅ {category}: {len(sorted_views)} 筆")
                
                if plotted_count == 0:
                    logger.warning(f"  ⚠️  {length_names[length]} 沒有足夠數據繪圖")
                    plt.close()
                    continue
                
                # 設定圖表樣式
                plt.xlabel('影片序列（按觀看數由小到大排序）', fontsize=12, fontweight='bold')
                plt.ylabel('觀看數', fontsize=12, fontweight='bold')
                plt.title(f'{length_names[length]}排序曲線圖 - 各類別表現對比\n數據日期: {date_str}', 
                         fontsize=14, fontweight='bold', pad=20)
                
                # 格式化Y軸（觀看數用千分位）
                ax = plt.gca()
                ax.yaxis.set_major_formatter(plt.FuncFormatter(lambda x, p: f'{int(x):,}'))
                
                # 網格
                plt.grid(True, alpha=0.3, linestyle='--')
                
                # 圖例（放在右側，不擋住曲線）
                plt.legend(loc='center left', bbox_to_anchor=(1, 0.5), 
                          fontsize=10, framealpha=0.9)
                
                # 調整佈局
                plt.tight_layout()
                
                # 保存圖表
                chart_filename = os.path.join(charts_folder, f'{date_str}_{length}_sorted_curve.png')
                plt.savefig(chart_filename, dpi=300, bbox_inches='tight')
                plt.close()
                
                logger.info(f"  💾 已保存: {os.path.basename(chart_filename)}")
            
            logger.info(f"\n✅ 排序曲線圖已保存到: {charts_folder}")
            
        except Exception as e:
            logger.error(f"❌ 生成排序曲線圖失敗: {e}")
            import traceback
            logger.error(traceback.format_exc())


def main():
    """主函數 - AI 增強分層拐點分析系統"""
    
    # ========== 配置區 ==========
    USE_AI = True  # 設為 False 可關閉 AI，使用傳統方法
    DELAY_PER_STRATUM = 3  # 每個分層完成後延遲幾秒（避免 API 請求過快）
    # ============================
    
    if len(sys.argv) > 1:
        csv_file_path = sys.argv[1]
        print(f"📂 使用命令行指定的檔案: {csv_file_path}")
    else:
        search_patterns = [
            "graded_data/*_english.csv",
            "*_english.csv",
            "youtube_analysis_result_english.csv"
        ]
        
        csv_file_path = None
        for pattern in search_patterns:
            files = glob.glob(pattern)
            if files:
                csv_file_path = max(files, key=os.path.getmtime)
                print(f"🔍 自動找到最新檔案: {csv_file_path}")
                break
        
        if csv_file_path is None:
            print("❌ 找不到任何英文數據檔案")
            return
    
    if not os.path.exists(csv_file_path):
        print(f"❌ 找不到檔案: {csv_file_path}")
        return
    
    # 初始化分析器
    analyzer = SimplifiedInflectionAnalyzer(
        use_ai=USE_AI, 
        api_key=API_KEY if USE_AI else None,
        delay_per_stratum=DELAY_PER_STRATUM
    )
    
    print("=" * 60)
    print("🎯 YouTube 分層拐點分析系統（AI 增強版）")
    print("=" * 60)
    print(f"📂 檔案: {csv_file_path}")
    print(f"🤖 AI 模式: {'啟用（Gemini 1.5 Flash + 細緻百分位數）' if USE_AI else '關閉（傳統方法）'}")
    if USE_AI:
        print(f"⏱️  分層延遲: 每個分層完成後等待 {DELAY_PER_STRATUM} 秒")
    print("\n✨ 功能:")
    print("  1. 按 category × video_length 分層分析")
    print("  2. 高分(≥60)自動晉級，低分(<60)拐點救援")
    print("  3. 只用訂閱數判斷拐點（21個百分位數+密度分析）")
    print("  4. 生成詳細的分層報告\n")
    
    print("🚀 執行分層拐點篩選...")
    print("=" * 60)
    
    filtering_success = analyzer.process_youtube_csv_with_filtering(file_path=csv_file_path)
    
    if not filtering_success:
        print("❌ 數據篩選失敗")
        return
    
    print("\n" + "=" * 60)
    print("🎉 分析完成！")
    print("=" * 60)
    print("\n📁 檢查 good_bad_data 資料夾:")
    print("  good_bad_data/YYYY-MM-DD/")
    print("  ├── YYYY-MM-DD_SELECTED.csv                    # 所有保留的影片")
    print("  ├── YYYY-MM-DD_REJECTED.csv                    # 所有淘汰的影片")
    print("  ├── YYYY-MM-DD_SUMMARY_STATISTICS.csv          # 📊 各分層統計摘要")
    print("  ├── YYYY-MM-DD_CATEGORY_SUMMARY.csv            # 📊 類別統計摘要")
    print("  ├── YYYY-MM-DD_LENGTH_SUMMARY.csv              # 📊 長度統計摘要")
    print("  ├── charts/                                     # 📈 圖表資料夾")
    print("  │   ├── YYYY-MM-DD_short_sorted_curve.png      # 短影片排序曲線圖")
    print("  │   ├── YYYY-MM-DD_medium_sorted_curve.png     # 中影片排序曲線圖")
    print("  │   └── YYYY-MM-DD_long_sorted_curve.png       # 長影片排序曲線圖")
    print("  └── categories/")
    print("      └── CategoryName/")
    print("          ├── short/")
    print("          │   ├── YYYY-MM-DD_CategoryName_short_SELECTED.csv")
    print("          │   ├── YYYY-MM-DD_CategoryName_short_REJECTED.csv")
    print("          │   └── YYYY-MM-DD_CategoryName_short_analysis_log.txt")
    print("          ├── medium/")
    print("          └── long/")
    
    if USE_AI:
        print("\n💡 AI 分析摘要:")
        results = analyzer.stratified_analyzer.stratified_inflection_results
        if results:
            total_rescued = sum(r['rescued_count'] for r in results.values())
            total_low_score = sum(r['total_low_score'] for r in results.values())
            avg_rescue_rate = total_rescued / total_low_score * 100 if total_low_score > 0 else 0
            
            print(f"  - 分析分層數: {len(results)} 個")
            print(f"  - 總低分數據: {total_low_score} 筆")
            print(f"  - AI 救援成功: {total_rescued} 筆")
            print(f"  - 平均救援率: {avg_rescue_rate:.1f}%")
    
    print("\n" + "=" * 60)
    print("⚙️  配置說明")
    print("=" * 60)
    print("如需調整設定，請編輯程式中的配置區（約第 627 行）：")
    print(f"  - USE_AI = {USE_AI}  # True=啟用AI, False=傳統方法")
    print(f"  - DELAY_PER_STRATUM = {DELAY_PER_STRATUM}  # 每個分層完成後延遲秒數")
    print("  - 建議延遲: 2-5 秒（避免觸發 API 限制）")
    print("=" * 60)


if __name__ == "__main__":
    main()