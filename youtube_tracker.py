import pandas as pd
import json
import os
import time
import logging
from datetime import datetime, timedelta, timezone
from googleapiclient.discovery import build
import glob
import sys
import matplotlib.pyplot as plt
import numpy as np
import re
from api_config import API_KEY

# 設定日誌
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

class YouTubeVideoTracker:
    """YouTube 多階段追蹤器 - 支援72h/7d/21d/30d追蹤並生成階段性圖表"""
    
    def __init__(self, api_key, date_folder=None):
        self.youtube = build('youtube', 'v3', developerKey=api_key)
        self.date_folder = date_folder
        
        if date_folder:
            self.database_file = f"tracking_{date_folder.replace('-', '_')}.json"
        else:
            self.database_file = "tracking_database.json"
            
        self.database = self._load_database()
        
        # 載入已完成日期清單
        self.completed_dates_file = "completed_dates.json"
        self.completed_dates = self._load_completed_dates()
        
        # 載入快取紀錄
        self.cache_file = "tracking_cache.json"
        self.cache = self._load_cache()
        
        # YouTube 分類對應表
        self.category_mapping = {
            '1': 'Film & Animation', '2': 'Autos & Vehicles', '10': 'Music',
            '15': 'Pets & Animals', '17': 'Sports', '19': 'Travel & Events',
            '20': 'Gaming', '22': 'People & Blogs', '23': 'Comedy',
            '24': 'Entertainment', '25': 'News & Politics', '26': 'Howto & Style',
            '27': 'Education', '28': 'Science & Technology', '29': 'Nonprofits & Activism'
        }
        
    def parse_duration_to_category(self, duration_str):
        """解析 PT 格式的 duration 並分類為短中長"""
        if pd.isna(duration_str) or not isinstance(duration_str, str) or not duration_str.startswith('PT'):
            return 'unknown'
        
        try:
            duration = duration_str[2:]
            total_seconds = 0
            
            if 'H' in duration:
                hours_part, duration = duration.split('H', 1)
                total_seconds += int(hours_part) * 3600
            
            if 'M' in duration:
                minutes_part, duration = duration.split('M', 1)
                total_seconds += int(minutes_part) * 60
            
            if 'S' in duration:
                seconds_part = duration.split('S')[0]
                total_seconds += int(seconds_part)
            
            total_minutes = total_seconds / 60
            
            if total_minutes <= 2:
                return 'short'
            elif total_minutes <= 15:
                return 'medium'
            else:
                return 'long'
                
        except Exception as e:
            logger.warning(f"無法解析 duration: {duration_str}, 錯誤: {e}")
            return 'unknown'
    
    def get_category_name(self, category_id):
        """將 categoryId 轉換為分類名稱"""
        category_id_str = str(category_id)
        return self.category_mapping.get(category_id_str, f'Category_{category_id_str}')
        
    def get_date_from_csv_path(self, csv_path):
        """從CSV路徑中提取日期"""
        date_match = re.search(r'(\d{4}-\d{2}-\d{2})', csv_path)
        if date_match:
            return date_match.group(1)
        return None
    
    def _load_completed_dates(self):
        """載入已完成日期清單"""
        if os.path.exists(self.completed_dates_file):
            try:
                with open(self.completed_dates_file, 'r', encoding='utf-8') as f:
                    return json.load(f)
            except:
                return []
        return []
    
    def _save_completed_dates(self):
        """保存已完成日期清單"""
        with open(self.completed_dates_file, 'w', encoding='utf-8') as f:
            json.dump(self.completed_dates, f, ensure_ascii=False, indent=2)
    
    def _add_completed_date(self, date_str):
        """添加日期到已完成清單"""
        if date_str not in self.completed_dates:
            self.completed_dates.append(date_str)
            self._save_completed_dates()
            logger.info(f"日期 {date_str} 已標記為完成")
    
    def _load_cache(self):
        """載入快取紀錄"""
        if os.path.exists(self.cache_file):
            try:
                with open(self.cache_file, 'r', encoding='utf-8') as f:
                    return json.load(f)
            except:
                return self._create_empty_cache()
        return self._create_empty_cache()
    
    def _create_empty_cache(self):
        """創建空的快取結構"""
        return {
            "charts_generated": {},
            "stage_completion": {},
            "date_statistics": {},  # 新增：按日期分組的統計資訊
            "api_query_cache": {},
            "file_scan_cache": {},
            "failed_videos": {}
        }
    
    def _save_cache(self):
        """保存快取紀錄"""
        with open(self.cache_file, 'w', encoding='utf-8') as f:
            json.dump(self.cache, f, ensure_ascii=False, indent=2)
    
    def _is_chart_generated(self, date_str, stage):
        """檢查圖表是否已生成"""
        return (date_str in self.cache.get('charts_generated', {}) and 
                stage in self.cache['charts_generated'][date_str])
    
    def _mark_chart_generated(self, date_str, stage):
        """標記圖表已生成"""
        if 'charts_generated' not in self.cache:
            self.cache['charts_generated'] = {}
        if date_str not in self.cache['charts_generated']:
            self.cache['charts_generated'][date_str] = {}
        
        current_time = datetime.now().isoformat()
        self.cache['charts_generated'][date_str][stage] = current_time
        self._save_cache()
        logger.info(f"標記 {date_str} 的 {stage} 階段圖表已生成")
    
    def _is_stage_completed(self, date_str, stage):
        """檢查階段是否已完成"""
        stage_key = f"{stage}_completed"
        return (date_str in self.cache.get('stage_completion', {}) and 
                stage_key in self.cache['stage_completion'][date_str])
    
    def _mark_stage_completed(self, date_str, stage, videos=None):
        """標記階段已完成，並記錄統計資訊（按日期分組）"""
        # 使用新的結構：date_statistics
        if 'date_statistics' not in self.cache:
            self.cache['date_statistics'] = {}
        if date_str not in self.cache['date_statistics']:
            self.cache['date_statistics'][date_str] = {}
        
        current_time = datetime.now().isoformat()
        
        # 基本完成資訊
        stage_info = {
            'completed_time': current_time
        }
        
        # 如果有影片數據，計算統計
        if videos:
            stage_view_key = f'views_{stage}'
            
            # 收集有效的觀看數（排除 -1 失敗的影片）
            valid_views = []
            for video in videos:
                view_count = video.get(stage_view_key)
                if view_count is not None and view_count != -1:
                    valid_views.append(view_count)
            
            if valid_views:
                total_views = sum(valid_views)
                avg_views = total_views / len(valid_views)
                median_views = sorted(valid_views)[len(valid_views) // 2]
                
                stage_info.update({
                    'total_videos': len(videos),
                    'valid_videos': len(valid_views),
                    'failed_videos': len(videos) - len(valid_views),
                    'total_views': total_views,
                    'average_views': round(avg_views, 2),
                    'median_views': median_views,
                    'max_views': max(valid_views),
                    'min_views': min(valid_views)
                })
                
                logger.info(f"📊 {date_str} - {stage} 階段統計:")
                logger.info(f"   總影片數: {len(videos)} (有效: {len(valid_views)}, 失敗: {len(videos) - len(valid_views)})")
                logger.info(f"   總觀看數: {total_views:,}")
                logger.info(f"   平均觀看: {avg_views:,.0f}")
                logger.info(f"   中位數: {median_views:,}")
        
        # 直接存在日期下的階段 key
        self.cache['date_statistics'][date_str][stage] = stage_info
        
        # 保留舊的 stage_completion 以兼容現有代碼
        if 'stage_completion' not in self.cache:
            self.cache['stage_completion'] = {}
        if date_str not in self.cache['stage_completion']:
            self.cache['stage_completion'][date_str] = {}
        self.cache['stage_completion'][date_str][f"{stage}_completed"] = current_time
        
        self._save_cache()
        logger.info(f"標記 {date_str} 的 {stage} 階段已完成")
    
    def _mark_stage_completed_24h(self, date_str, videos):
        """記錄 24h 階段統計（使用 views_initial）"""
        if 'date_statistics' not in self.cache:
            self.cache['date_statistics'] = {}
        if date_str not in self.cache['date_statistics']:
            self.cache['date_statistics'][date_str] = {}
        
        current_time = datetime.now().isoformat()
        
        # 收集 24h 觀看數（views_initial）
        valid_views = []
        for video in videos:
            view_count = video.get('views_initial', 0)
            if view_count is not None and view_count > 0:
                valid_views.append(view_count)
        
        if valid_views:
            total_views = sum(valid_views)
            avg_views = total_views / len(valid_views)
            median_views = sorted(valid_views)[len(valid_views) // 2]
            
            stage_info = {
                'completed_time': current_time,
                'total_videos': len(videos),
                'valid_videos': len(valid_views),
                'failed_videos': 0,  # 24h 時還沒有失敗的
                'total_views': total_views,
                'average_views': round(avg_views, 2),
                'median_views': median_views,
                'max_views': max(valid_views),
                'min_views': min(valid_views)
            }
            
            self.cache['date_statistics'][date_str]['24h'] = stage_info
            
            logger.info(f"📊 {date_str} - 24h 階段統計:")
            logger.info(f"   總影片數: {len(videos)} (有效: {len(valid_views)})")
            logger.info(f"   總觀看數: {total_views:,}")
            logger.info(f"   平均觀看: {avg_views:,.0f}")
            logger.info(f"   中位數: {median_views:,}")
        
        # 標記 24h 已完成
        if 'stage_completion' not in self.cache:
            self.cache['stage_completion'] = {}
        if date_str not in self.cache['stage_completion']:
            self.cache['stage_completion'][date_str] = {}
        self.cache['stage_completion'][date_str]['24h_completed'] = current_time
        
        self._save_cache()
    
    def _is_file_processed(self, filename):
        """檢查檔案是否需要重新處理"""
        if filename not in self.cache.get('file_scan_cache', {}):
            return False
        
        file_info = self.cache['file_scan_cache'][filename]
        try:
            # 檢查檔案是否存在及修改時間
            file_paths = glob.glob(f"good_bad_data/*/{filename}")
            if not file_paths:
                return True  # 檔案不存在，認為已處理
            
            file_path = file_paths[0]
            current_mtime = os.path.getmtime(file_path)
            cached_mtime = file_info.get('last_modified', 0)
            
            return current_mtime <= cached_mtime
        except:
            return False
    
    def _mark_file_processed(self, filename, file_path):
        """標記檔案已處理"""
        if 'file_scan_cache' not in self.cache:
            self.cache['file_scan_cache'] = {}
        
        try:
            mtime = os.path.getmtime(file_path)
            self.cache['file_scan_cache'][filename] = {
                'last_modified': mtime,
                'processed': True,
                'processed_time': datetime.now().isoformat()
            }
            self._save_cache()
        except:
            pass
    
    def _should_retry_video(self, video_id):
        """檢查是否應該重試失敗的影片 - 永不重試"""
        # 一旦失敗就永久停止追蹤
        return video_id not in self.cache.get('failed_videos', {})
    
    def _mark_video_failed(self, video_id):
        """標記影片失敗，永久停止追蹤"""
        if 'failed_videos' not in self.cache:
            self.cache['failed_videos'] = {}
        
        current_time = datetime.now()
        
        self.cache['failed_videos'][video_id] = {
            'failed_since': current_time.isoformat(),
            'permanently_failed': True,  # 永久失敗標記
            'failure_count': self.cache['failed_videos'].get(video_id, {}).get('failure_count', 0) + 1
        }
        self._save_cache()
        logger.info(f"影片 {video_id} 已永久標記為失敗，停止後續追蹤")
    
    def _cache_api_result(self, video_id, result):
        """快取 API 查詢結果"""
        if 'api_query_cache' not in self.cache:
            self.cache['api_query_cache'] = {}
        
        self.cache['api_query_cache'][video_id] = {
            'last_query': datetime.now().isoformat(),
            'result': result
        }
        # 只保留最近的查詢結果，避免快取過大
        if len(self.cache['api_query_cache']) > 10000:
            # 移除最舊的1000個結果
            sorted_items = sorted(self.cache['api_query_cache'].items(), 
                                key=lambda x: x[1]['last_query'])
            self.cache['api_query_cache'] = dict(sorted_items[1000:])
        
        self._save_cache()
        
    def _load_database(self):
        """載入或創建數據庫"""
        if os.path.exists(self.database_file):
            try:
                with open(self.database_file, 'r', encoding='utf-8') as f:
                    return json.load(f)
            except:
                return self._create_empty_database()
        return self._create_empty_database()
    
    def _create_empty_database(self):
        return {
            "pending_tracks": [],
            "completed_tracks": [],
            "failed_tracks": [],
            "processed_files": []
        }
    
    def _save_database(self):
        """保存數據庫"""
        with open(self.database_file, 'w', encoding='utf-8') as f:
            json.dump(self.database, f, ensure_ascii=False, indent=2)
    
    def add_videos_from_csv(self, csv_file_path):
        """從 CSV 添加影片到追蹤"""
        if not os.path.exists(csv_file_path):
            logger.error(f"檔案不存在: {csv_file_path}")
            return
        
        filename = os.path.basename(csv_file_path)
        
        # 檢查檔案是否需要重新處理
        if self._is_file_processed(filename):
            logger.info(f"檔案 {filename} 無需重新處理（未修改）")
            return
        
        date_from_path = self.get_date_from_csv_path(csv_file_path)
        if date_from_path:
            self.database_file = f"tracking_{date_from_path.replace('-', '_')}.json"
            self.database = self._load_database()
            logger.info(f"使用日期專用追蹤檔案: {self.database_file}")
        
        if filename in self.database.get('processed_files', []):
            logger.info(f"檔案 {filename} 已處理過")
            self._mark_file_processed(filename, csv_file_path)  # 更新快取
            return
        
        df = pd.read_csv(csv_file_path, encoding='utf-8')
        logger.info(f"CSV 欄位名稱: {list(df.columns)}")
        
        if len(df) > 0:
            sample_row = df.iloc[0]
            logger.info(f"第一筆數據範例:")
            logger.info(f"  categoryId: {sample_row.get('categoryId', '未找到此欄位')}")
            logger.info(f"  duration: {sample_row.get('duration', '未找到此欄位')}")
        
        added_count = 0
        
        for _, row in df.iterrows():
            video_id = row.get('videoId')
            published_at = row.get('publishedAt')
            
            if not video_id or not published_at:
                continue
            
            try:
                upload_time = datetime.strptime(published_at, '%Y-%m-%d %H:%M:%S UTC')
                upload_time = upload_time.replace(tzinfo=timezone.utc)
            except:
                continue
            
            # 計算各個追蹤時間點
            track_72h = upload_time + timedelta(hours=72)
            track_7d = upload_time + timedelta(days=7)
            track_21d = upload_time + timedelta(days=21)
            track_30d = upload_time + timedelta(days=30)
            
            category = row.get('categoryId', 'Unknown')
            duration_str = row.get('duration', '')
            length = self.parse_duration_to_category(duration_str)
            
            # 處理 tags（可能是字串或列表）
            tags = row.get('tags', [])
            if isinstance(tags, str):
                # 如果是字串，嘗試解析（可能是 JSON 格式）
                try:
                    import ast
                    tags = ast.literal_eval(tags)
                except:
                    tags = []
            elif not isinstance(tags, list):
                tags = []
            
            tracking_entry = {
                'video_id': video_id,
                'upload_time': upload_time.isoformat(),
                'track_72h': track_72h.isoformat(),
                'track_7d': track_7d.isoformat(),
                'track_21d': track_21d.isoformat(),
                'track_30d': track_30d.isoformat(),
                'category': str(category),
                'length': length,
                'duration': duration_str,
                'views_initial': int(row.get('viewCount', 0)),
                'views_72h': None,
                'views_7d': None,
                'views_21d': None,
                'views_30d': None,
                'failed_at_stage': None,
                'source_file': filename,
                
                # 新增欄位 - 從 CSV 讀取
                'title': row.get('title', ''),
                'channelSubscribers': int(row.get('channelSubscribers', 0)) if pd.notna(row.get('channelSubscribers')) else None,
                'channelTotalViews': int(row.get('channelTotalViews', 0)) if pd.notna(row.get('channelTotalViews')) else None,
                'channelVideoCount': int(row.get('channelVideoCount', 0)) if pd.notna(row.get('channelVideoCount')) else None,
                'channelPublishedAt': row.get('channelPublishedAt', ''),
                'tags': tags
            }
            
            self.database['pending_tracks'].append(tracking_entry)
            added_count += 1
        
        self.database['processed_files'].append(filename)
        self._save_database()
        
        # 標記檔案已處理
        self._mark_file_processed(filename, csv_file_path)
        
        logger.info(f"已添加 {added_count} 個影片到追蹤清單")
    
    def run_tracking(self):
        """執行多階段追蹤"""
        logger.info("開始執行追蹤...")
        
        if not self.date_folder:
            # 檢查新檔案
            self._check_new_files()
            # Daemon 模式：處理所有日期的追蹤
            self._run_all_date_tracking()
        else:
            # 單一日期模式：只處理指定日期
            self._run_single_date_tracking()
    
    def _run_all_date_tracking(self):
        """處理所有日期的追蹤（Daemon 模式）"""
        tracking_files = glob.glob("tracking_*.json")
        total_completed = 0
        
        for file in tracking_files:
            try:
                date_match = re.search(r'tracking_(\d{4}_\d{2}_\d{2})', file)
                if not date_match:
                    continue
                    
                date_str = date_match.group(1).replace('_', '-')
                logger.info(f"檢查日期 {date_str} 的追蹤狀態")
                
                # 為每個日期創建獨立的追蹤器實例
                date_tracker = YouTubeVideoTracker(api_key=self.youtube._developerKey, date_folder=date_str)
                completed = date_tracker._run_single_date_tracking()
                total_completed += completed
                
            except Exception as e:
                logger.error(f"處理檔案 {file} 時發生錯誤: {e}")
        
        logger.info(f"所有日期追蹤完成，總共成功追蹤 {total_completed} 個影片")
    
    def _run_single_date_tracking(self):
        """執行單一日期的追蹤"""
        current_time = datetime.now(timezone.utc)
        ready_videos = []
        
        for video in self.database['pending_tracks']:
            video_id = video['video_id']
            
            # 檢查是否在失敗黑名單中且未到重試時間
            if not self._should_retry_video(video_id):
                continue
            
            if video['views_72h'] is None:
                track_time = datetime.fromisoformat(video['track_72h'])
                if current_time >= track_time:
                    ready_videos.append((video, '72h'))
            elif video['views_7d'] is None:
                track_time = datetime.fromisoformat(video['track_7d'])
                if current_time >= track_time:
                    ready_videos.append((video, '7d'))
            elif video['views_21d'] is None:
                track_time = datetime.fromisoformat(video['track_21d'])
                if current_time >= track_time:
                    ready_videos.append((video, '21d'))
            elif video['views_30d'] is None:
                track_time = datetime.fromisoformat(video['track_30d'])
                if current_time >= track_time:
                    ready_videos.append((video, '30d'))
        
        if not ready_videos:
            if self.date_folder:
                logger.info(f"日期 {self.date_folder} 目前沒有影片需要追蹤")
            else:
                logger.info("目前沒有影片需要追蹤")
            self._show_status()
            return 0
        
        if self.date_folder:
            logger.info(f"日期 {self.date_folder} 發現 {len(ready_videos)} 個影片已到達追蹤時間")
        else:
            logger.info(f"發現 {len(ready_videos)} 個影片已到達追蹤時間")
        
        completed_count = 0
        
        for i in range(0, len(ready_videos), 50):
            batch = ready_videos[i:i+50]
            batch_ids = [v[0]['video_id'] for v in batch]
            
            try:
                response = self.youtube.videos().list(
                    part='statistics',
                    id=','.join(batch_ids)
                ).execute()
                
                stats_map = {}
                for item in response.get('items', []):
                    try:
                        if 'statistics' in item and 'viewCount' in item['statistics']:
                            stats_map[item['id']] = int(item['statistics']['viewCount'])
                            self._cache_api_result(item['id'], 'success')
                        else:
                            # 沒有觀看數統計，可能是被隱藏或私人影片
                            stats_map[item['id']] = -1
                            self._cache_api_result(item['id'], 'no_stats')
                            logger.warning(f"影片 {item['id']} 沒有觀看數統計")
                    except (ValueError, KeyError) as e:
                        # 處理數值轉換錯誤或其他 KeyError
                        stats_map[item['id']] = -1
                        self._cache_api_result(item['id'], 'error')
                        logger.warning(f"影片 {item['id']} 統計資料異常: {e}")
                
                # 處理 API 回應中沒有的影片（可能已刪除）
                for video, track_point in batch:
                    video_id = video['video_id']
                    if video_id not in stats_map:
                        stats_map[video_id] = -1
                        self._cache_api_result(video_id, 'not_found')
                        logger.warning(f"影片 {video_id} 未在 API 回應中找到，可能已被刪除")
                
                for video, track_point in batch:
                    video_id = video['video_id']
                    view_count = stats_map[video_id]
                    
                    if view_count != -1:
                        video[f'views_{track_point}'] = view_count
                        completed_count += 1
                    else:
                        # 影片不存在或設為私人，標記失敗並阻止後續追蹤
                        video['failed_at_stage'] = track_point
                        video[f'views_{track_point}'] = -1
                        
                        # 將所有後續階段也標記為失敗
                        stage_order = ['72h', '7d', '21d', '30d']
                        current_index = stage_order.index(track_point)
                        for future_stage in stage_order[current_index + 1:]:
                            video[f'views_{future_stage}'] = -1
                        
                        # 加入失敗黑名單
                        self._mark_video_failed(video_id)
                        
                        logger.info(f"影片 {video_id} 在 {track_point} 階段失敗（已刪除或設為私人）")
                        completed_count += 1  # 計為已處理，避免重複追蹤
                
                time.sleep(1)
                
            except Exception as e:
                logger.error(f"API 調用失敗: {e}")
                logger.info(f"當前批次影片 ID: {batch_ids}")
                break
        
        # 將完全完成的影片移到 completed_tracks
        still_pending = []
        newly_completed = []
        
        for video in self.database['pending_tracks']:
            if all(video[f'views_{tp}'] is not None for tp in ['72h', '7d', '21d', '30d']):
                newly_completed.append(video)
            else:
                still_pending.append(video)
        
        self.database['pending_tracks'] = still_pending
        self.database['completed_tracks'].extend(newly_completed)
        self._save_database()
        
        if self.date_folder:
            logger.info(f"日期 {self.date_folder} 追蹤完成，成功追蹤 {completed_count} 個影片")
        else:
            logger.info(f"追蹤完成，成功追蹤 {completed_count} 個影片")
        
        if completed_count > 0:
            self._check_and_generate_stage_charts()
        
        return completed_count
    
    def _check_and_generate_stage_charts(self):
        """檢查階段完成狀態並生成圖表"""
        tracking_files = glob.glob("tracking_*.json")
        
        for file in tracking_files:
            try:
                date_match = re.search(r'tracking_(\d{4}_\d{2}_\d{2})', file)
                if not date_match:
                    continue
                    
                date_str = date_match.group(1).replace('_', '-')
                
                if date_str in self.completed_dates:
                    continue
                
                with open(file, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                
                all_videos = data.get('pending_tracks', []) + data.get('completed_tracks', [])
                
                if not all_videos:
                    continue
                
                # 檢查各階段完成狀態（包括失敗的影片）
                all_72h_done = all(v.get('views_72h') is not None for v in all_videos)
                all_7d_done = all(v.get('views_7d') is not None for v in all_videos)
                all_21d_done = all(v.get('views_21d') is not None for v in all_videos)
                all_30d_done = all(v.get('views_30d') is not None for v in all_videos)
                
                # 確定當前完成的階段
                stage = None
                time_points = None
                
                if all_30d_done and not self._is_stage_completed(date_str, '30d'):
                    stage = '30d'
                    time_points = ['0h', '24h', '72h', '7d', '21d', '30d']
                    logger.info(f"日期 {date_str} 的30天階段已完成")
                    self._add_completed_date(date_str)
                    self._mark_stage_completed(date_str, '30d', all_videos)
                elif all_21d_done and not self._is_stage_completed(date_str, '21d'):
                    stage = '21d'
                    time_points = ['0h', '24h', '72h', '7d', '21d']
                    logger.info(f"日期 {date_str} 的21天階段已完成")
                    self._mark_stage_completed(date_str, '21d', all_videos)
                elif all_7d_done and not self._is_stage_completed(date_str, '7d'):
                    stage = '7d'
                    time_points = ['0h', '24h', '72h', '7d']
                    logger.info(f"日期 {date_str} 的7天階段已完成")
                    self._mark_stage_completed(date_str, '7d', all_videos)
                elif all_72h_done and not self._is_stage_completed(date_str, '72h'):
                    stage = '72h'
                    time_points = ['0h', '24h', '72h']
                    logger.info(f"日期 {date_str} 的72小時階段已完成")
                    self._mark_stage_completed(date_str, '72h', all_videos)
                
                # 只在階段剛完成且圖表未生成時才生成圖表
                # 移除圖表快取檢查，直接生成並覆蓋圖表
                if stage:
                    logger.info(f"為 {date_str} 重新生成 {stage} 階段圖表（覆蓋模式）")
                    self._generate_charts_for_stage(date_str, all_videos, stage, time_points)
                    self._mark_chart_generated(date_str, stage)
                
            except Exception as e:
                logger.error(f"檢查檔案 {file} 時發生錯誤: {e}")
    
    def _generate_charts_for_stage(self, date_str, all_videos, stage, time_points):
        """為特定階段生成圖表"""
        logger.info(f"為 {date_str} 生成 {stage} 階段圖表（共 {len(all_videos)} 個影片）")
        
        base_folder = f"category_chart/{date_str}"
        os.makedirs(base_folder, exist_ok=True)
        
        # 按類別分組
        categories = {}
        for video in all_videos:
            category_id = video.get('category', 'Unknown')
            category_name = self.get_category_name(category_id)
            
            if category_name not in categories:
                categories[category_name] = {}
            
            length = video.get('length', 'unknown')
            if length not in categories[category_name]:
                categories[category_name][length] = []
            
            categories[category_name][length].append(video)
        
        chart_count = 0
        for category, length_groups in categories.items():
            category_folder = os.path.join(base_folder, category)
            os.makedirs(category_folder, exist_ok=True)
            
            for length, videos in length_groups.items():
                if len(videos) >= 1:
                    chart_name = f"{category}_{length}"
                    self._create_stage_chart(videos, chart_name, category_folder, stage, time_points)
                    chart_count += 1
        
        logger.info(f"已生成 {chart_count} 個圖表")
    
    def _create_stage_chart(self, videos, group_name, folder, stage, time_points):
        """創建階段圖表（使用symlog）"""
        plt.rcParams['font.sans-serif'] = ['Arial Unicode MS', 'SimHei', 'DejaVu Sans']
        
        # 準備軌跡數據
        trajectories = []
        for video in videos:
            trajectory = [0, video.get('views_initial', 0)]  # 0h, 24h
            
            # 根據階段添加數據點，但排除失敗的數據點
            if stage == '72h':
                views_72h = video.get('views_72h', 0)
                if views_72h == -1:  # 失敗的影片
                    trajectory.append(None)  # 用None表示無效數據
                else:
                    trajectory.append(views_72h)
            elif stage == '7d':
                views_72h = video.get('views_72h', 0)
                views_7d = video.get('views_7d', 0)
                
                trajectory.append(views_72h if views_72h != -1 else None)
                trajectory.append(views_7d if views_7d != -1 else None)
            elif stage == '21d':
                views_72h = video.get('views_72h', 0)
                views_7d = video.get('views_7d', 0)
                views_21d = video.get('views_21d', 0)
                
                trajectory.append(views_72h if views_72h != -1 else None)
                trajectory.append(views_7d if views_7d != -1 else None)
                trajectory.append(views_21d if views_21d != -1 else None)
            elif stage == '30d':
                views_72h = video.get('views_72h', 0)
                views_7d = video.get('views_7d', 0)
                views_21d = video.get('views_21d', 0)
                views_30d = video.get('views_30d', 0)
                
                trajectory.append(views_72h if views_72h != -1 else None)
                trajectory.append(views_7d if views_7d != -1 else None)
                trajectory.append(views_21d if views_21d != -1 else None)
                trajectory.append(views_30d if views_30d != -1 else None)
            
            trajectories.append(trajectory)
        
        fig = plt.figure(figsize=(16, 10))
        gs = fig.add_gridspec(2, 2, width_ratios=[2, 1])

        ax1 = fig.add_subplot(gs[:, 0])   # 左邊，佔滿上下兩格
        ax2 = fig.add_subplot(gs[0, 1])   # 右上
        ax3 = fig.add_subplot(gs[1, 1])   # 右下
        fig.suptitle(f'{group_name} - {stage}階段 ({len(videos)}個影片)', fontsize=16)
        
        # 時間點設定
        time_values = {
            '72h': [0, 24, 72],
            '7d': [0, 24, 72, 168],
            '21d': [0, 24, 72, 168, 504],
            '30d': [0, 24, 72, 168, 504, 720]
        }[stage]
        
        colors = plt.cm.Set3(np.linspace(0, 1, len(trajectories)))
        
        # 圖1: 各影片軌跡 - symlog，正確處理None值
        for i, trajectory in enumerate(trajectories):
            # 分離有效數據點和時間點
            valid_times = []
            valid_views = []
            
            for j, (time_val, view_val) in enumerate(zip(time_values, trajectory)):
                if view_val is not None:
                    valid_times.append(time_val)
                    valid_views.append(view_val)
            
            if len(valid_views) >= 2:  # 至少要有2個點才能畫線
                ax1.plot(valid_times, valid_views, marker='o', linewidth=1.5, 
                        color=colors[i % 12], alpha=0.7, markersize=4)
        
        ax1.set_title('各影片觀看數軌跡')
        ax1.set_xlabel('時間')
        ax1.set_ylabel('觀看次數')
        #ax1.set_yscale('symlog', linthresh=1000)
        ax1.grid(True, alpha=0.3)
        ax1.set_xticks(time_values)
        ax1.set_xticklabels(time_points)
        
        # 圖2: 平均軌跡 - symlog，排除None值計算平均
        if trajectories:
            avg_trajectory = []
            for j in range(len(time_points)):
                valid_values = [t[j] for t in trajectories if j < len(t) and t[j] is not None]
                if valid_values:
                    avg_trajectory.append(np.mean(valid_values))
                else:
                    avg_trajectory.append(None)
            
            # 只繪製有效的平均值
            valid_avg_times = []
            valid_avg_views = []
            for time_val, avg_val in zip(time_values, avg_trajectory):
                if avg_val is not None:
                    valid_avg_times.append(time_val)
                    valid_avg_views.append(avg_val)
            
            if valid_avg_views:
                ax2.plot(valid_avg_times, valid_avg_views, marker='o', linewidth=3, 
                        markersize=8, color='red')
                ax2.set_title('平均觀看數軌跡')
                ax2.set_xlabel('時間')
                ax2.set_ylabel('平均觀看次數')
                ax2.set_yscale('symlog', linthresh=1000)
                ax2.grid(True, alpha=0.3)
                ax2.set_xticks(time_values)
                ax2.set_xticklabels(time_points)
                
                # 標註數值
                for x, y in zip(valid_avg_times, valid_avg_views):
                    ax2.annotate(f'{int(y):,}', (x, y), textcoords="offset points", 
                                xytext=(0, 10), ha='center', fontweight='bold')
        
        
        # 圖4: 成長分析 - 只計算有效數據
        if trajectories and len(trajectories[0]) >= 3:
            growth_rates = []
            final_views = []
            
            for t in trajectories:
                if len(t) >= 3 and t[1] is not None and t[1] > 0:
                    # 找到最後一個有效的觀看數
                    last_valid_views = None
                    for val in reversed(t[2:]):  # 從72h開始往後找
                        if val is not None and val != -1:
                            last_valid_views = val
                            break
                    
                    if last_valid_views is not None:
                        initial_24h_views = t[1]
                        growth_rate = ((last_valid_views - initial_24h_views) / initial_24h_views) * 100
                        growth_rates.append(growth_rate)
                        final_views.append(last_valid_views)
            
            if growth_rates:
                sizes = [max(20, min(200, v/1000)) for v in final_views]
                ax3.scatter(range(len(growth_rates)), growth_rates, s=sizes, 
                           alpha=0.6, c=final_views, cmap='viridis')
                ax3.set_title(f'24h到{stage}成長率\n(僅顯示有效數據)')
                ax3.set_xlabel('影片編號')
                ax3.set_ylabel('成長率 (%)')
                ax3.grid(True, alpha=0.3)
        
        plt.tight_layout()
        
        # 保存並覆蓋圖表
        chart_path = os.path.join(folder, f"{group_name}.png")
        plt.savefig(chart_path, dpi=300, bbox_inches='tight')
        plt.close()
    
    def _show_all_status(self):
        """顯示所有追蹤檔案狀態"""
        tracking_files = glob.glob("tracking_*.json")
        if not tracking_files:
            logger.info("沒有找到任何追蹤檔案")
            return
        
        logger.info("所有追蹤檔案狀態:")
        for file in sorted(tracking_files):
            try:
                with open(file, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                
                pending = len(data.get('pending_tracks', []))
                completed = len(data.get('completed_tracks', []))
                failed = len(data.get('failed_tracks', []))
                
                date_match = re.search(r'tracking_(\d{4}_\d{2}_\d{2})', file)
                date_str = date_match.group(1).replace('_', '-') if date_match else file
                
                status_indicator = " ✅ [已完成]" if date_str in self.completed_dates else ""
                
                logger.info(f"  {date_str}: 待追蹤 {pending}, 已完成 {completed}, 失敗 {failed}{status_indicator}")
                
            except Exception as e:
                logger.error(f"讀取 {file} 時發生錯誤: {e}")
        
        if self.completed_dates:
            logger.info(f"已完成日期: {', '.join(self.completed_dates)}")
    
    def _show_status(self):
        """顯示當前狀態"""
        pending = len(self.database['pending_tracks'])
        completed = len(self.database['completed_tracks'])
        failed = len(self.database['failed_tracks'])
        
        logger.info(f"狀態: 待追蹤 {pending}, 已完成 {completed}, 失敗 {failed}")
        
        if pending > 0:
            next_tracks = []
            for video in self.database['pending_tracks']:
                if video['views_72h'] is None:
                    next_tracks.append(('72h', video['track_72h']))
                elif video['views_7d'] is None:
                    next_tracks.append(('7d', video['track_7d']))
                elif video['views_21d'] is None:
                    next_tracks.append(('21d', video['track_21d']))
                elif video['views_30d'] is None:
                    next_tracks.append(('30d', video['track_30d']))
            
            if next_tracks:
                next_track = min(next_tracks, key=lambda x: x[1])
                next_time = datetime.fromisoformat(next_track[1])
                logger.info(f"下次追蹤: {next_time.strftime('%Y-%m-%d %H:%M')} ({next_track[0]})")

    def run_daemon(self):
        """持續偵測模式"""
        logger.info("開始持續偵測模式，每小時檢查一次")
        try:
            while True:
                self._check_new_files()
                self.run_tracking()
                logger.info("等待 1 小時...")
                time.sleep(3600)
        except KeyboardInterrupt:
            logger.info("已停止持續偵測模式")
    
    def _check_new_files(self):
        """檢查新檔案"""
        try:
            base_pattern = "good_bad_data/20*"
            date_folders = glob.glob(base_pattern)
            
            for date_folder in date_folders:
                csv_pattern = os.path.join(date_folder, "*_SELECTED.csv")
                csv_files = glob.glob(csv_pattern)
                
                for file_path in csv_files:
                    filename = os.path.basename(file_path)
                    
                    # 使用快取檢查檔案是否需要處理
                    if not self._is_file_processed(filename):
                        logger.info(f"發現需要處理的檔案: {file_path}")
                        self.add_videos_from_csv(file_path)
        except Exception as e:
            logger.error(f"檢查新檔案錯誤: {e}")
    
    def make_chart_for_date(self, date_str):
        """為指定日期生成最新階段的圖表"""
        tracking_file = f"tracking_{date_str.replace('-', '_')}.json"
        
        if not os.path.exists(tracking_file):
            logger.error(f"找不到追蹤檔案: {tracking_file}")
            return
        
        with open(tracking_file, 'r', encoding='utf-8') as f:
            data = json.load(f)
        
        all_videos = data.get('pending_tracks', []) + data.get('completed_tracks', [])
        
        if not all_videos:
            logger.error(f"日期 {date_str} 沒有影片數據")
            return
        
        # 檢查各階段完成狀態
        all_72h_done = all(v.get('views_72h') is not None for v in all_videos)
        all_7d_done = all(v.get('views_7d') is not None for v in all_videos)
        all_21d_done = all(v.get('views_21d') is not None for v in all_videos)
        all_30d_done = all(v.get('views_30d') is not None for v in all_videos)
        
        # 找到最新完成的階段
        stage = None
        time_points = None
        
        if all_30d_done:
            stage = '30d'
            time_points = ['0h', '24h', '72h', '7d', '21d', '30d']
        elif all_21d_done:
            stage = '21d'
            time_points = ['0h', '24h', '72h', '7d', '21d']
        elif all_7d_done:
            stage = '7d'
            time_points = ['0h', '24h', '72h', '7d']
        elif all_72h_done:
            stage = '72h'
            time_points = ['0h', '24h', '72h']
        
        if not stage:
            logger.error(f"日期 {date_str} 沒有任何階段完成，無法生成圖表")
            return
        
        # 生成圖表
        logger.info(f"為 {date_str} 生成 {stage} 階段圖表")
        self._generate_charts_for_stage(date_str, all_videos, stage, time_points)
        self._mark_chart_generated(date_str, stage)
        logger.info(f"圖表生成完成")

    def reset_date_tracking(self, date_str, from_stage=None):
        """重置日期追蹤"""
        if date_str in self.completed_dates:
            self.completed_dates.remove(date_str)
            self._save_completed_dates()
            logger.info(f"從完成清單移除: {date_str}")
        
        # 清除相關的快取紀錄
        self._clear_date_cache(date_str, from_stage)
        
        tracking_file = f"tracking_{date_str.replace('-', '_')}.json"
        if os.path.exists(tracking_file):
            with open(tracking_file, 'r', encoding='utf-8') as f:
                data = json.load(f)
            
            all_videos = data.get('pending_tracks', []) + data.get('completed_tracks', [])
            
            if from_stage:
                stage_order = ['72h', '7d', '21d', '30d']
                reset_stages = stage_order[stage_order.index(from_stage):]
                
                for video in all_videos:
                    # 重置指定階段及之後的數據
                    for stage in reset_stages:
                        video[f'views_{stage}'] = None
                    
                    # 如果失敗階段在重置範圍內，也要清除失敗標記
                    if video.get('failed_at_stage') in reset_stages:
                        video['failed_at_stage'] = None
                        # 從失敗黑名單移除
                        video_id = video['video_id']
                        if video_id in self.cache.get('failed_videos', {}):
                            del self.cache['failed_videos'][video_id]
                
                logger.info(f"已重置 {date_str} 從 {from_stage} 開始的追蹤")
            else:
                for video in all_videos:
                    video['views_72h'] = None
                    video['views_7d'] = None
                    video['views_21d'] = None
                    video['views_30d'] = None
                    video['failed_at_stage'] = None  # 清除失敗標記
                    
                    # 從失敗黑名單移除
                    video_id = video['video_id']
                    if video_id in self.cache.get('failed_videos', {}):
                        del self.cache['failed_videos'][video_id]
                
                logger.info(f"已完全重置 {date_str} 的追蹤")
            
            data['pending_tracks'] = all_videos
            data['completed_tracks'] = []
            data['failed_tracks'] = []
            
            with open(tracking_file, 'w', encoding='utf-8') as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
        
        self._save_cache()
        logger.info(f"重置完成: {date_str}")
    
    def _clear_date_cache(self, date_str, from_stage=None):
        """清除指定日期的快取紀錄"""
        # 清除圖表生成紀錄
        if date_str in self.cache.get('charts_generated', {}):
            if from_stage:
                stage_order = ['72h', '7d', '21d', '30d']
                reset_stages = stage_order[stage_order.index(from_stage):]
                for stage in reset_stages:
                    if stage in self.cache['charts_generated'][date_str]:
                        del self.cache['charts_generated'][date_str][stage]
            else:
                del self.cache['charts_generated'][date_str]
        
        # 清除階段完成紀錄
        if date_str in self.cache.get('stage_completion', {}):
            if from_stage:
                stage_order = ['72h', '7d', '21d', '30d']
                reset_stages = stage_order[stage_order.index(from_stage):]
                for stage in reset_stages:
                    stage_key = f"{stage}_completed"
                    if stage_key in self.cache['stage_completion'][date_str]:
                        del self.cache['stage_completion'][date_str][stage_key]
            else:
                del self.cache['stage_completion'][date_str]
        
        # 清除日期統計紀錄
        if date_str in self.cache.get('date_statistics', {}):
            if from_stage:
                stage_order = ['72h', '7d', '21d', '30d']
                reset_stages = stage_order[stage_order.index(from_stage):]
                for stage in reset_stages:
                    if stage in self.cache['date_statistics'][date_str]:
                        del self.cache['date_statistics'][date_str][stage]
            else:
                del self.cache['date_statistics'][date_str]
        
        logger.info(f"已清除 {date_str} 的相關快取紀錄")
    
    def show_cache_status(self):
        """顯示快取狀態"""
        logger.info("=== 快取狀態報告 ===")
        
        # 圖表生成狀態
        charts = self.cache.get('charts_generated', {})
        if charts:
            logger.info("已生成圖表:")
            for date, stages in charts.items():
                stage_list = list(stages.keys())
                logger.info(f"  {date}: {', '.join(stage_list)}")
        
        # 階段完成狀態
        stages = self.cache.get('stage_completion', {})
        if stages:
            logger.info("階段完成狀態:")
            for date, completed in stages.items():
                completed_list = list(completed.keys())
                logger.info(f"  {date}: {', '.join(completed_list)}")
        
        # 日期統計資訊
        date_stats = self.cache.get('date_statistics', {})
        if date_stats:
            logger.info("日期統計資訊:")
            for date, stage_data in date_stats.items():
                logger.info(f"  {date}:")
                for stage, stats in stage_data.items():
                    if 'total_views' in stats:
                        logger.info(f"    {stage}: 總觀看 {stats['total_views']:,}, 平均 {stats['average_views']:,.0f}")
        
        # 失敗影片統計
        failed = self.cache.get('failed_videos', {})
        if failed:
            logger.info(f"失敗影片黑名單: {len(failed)} 個影片")
        
        # API 查詢快取統計
        api_cache = self.cache.get('api_query_cache', {})
        if api_cache:
            logger.info(f"API 查詢快取: {len(api_cache)} 個記錄")
        
        # 檔案掃描快取統計
        file_cache = self.cache.get('file_scan_cache', {})
        if file_cache:
            logger.info(f"檔案掃描快取: {len(file_cache)} 個檔案")


def main():
    if not API_KEY:
        print("請設定 YouTube API 密鑰")
        return
    
    tracker = YouTubeVideoTracker(api_key=API_KEY)
    
    if len(sys.argv) > 1:
        command = sys.argv[1]
        
        if command == "daemon":
            tracker.run_daemon()
        elif command == "status":
            tracker._show_all_status()
        elif command == "cache":
            tracker.show_cache_status()
        elif command == "makechart" and len(sys.argv) > 2:
            date_str = sys.argv[2]
            tracker.make_chart_for_date(date_str)
        elif command == "reset" and len(sys.argv) > 2:
            date_str = sys.argv[2]
            from_stage = sys.argv[3] if len(sys.argv) > 3 else None
            tracker.reset_date_tracking(date_str, from_stage)
        elif command.endswith('.csv') or os.path.isfile(command):
            tracker.add_videos_from_csv(command)
        elif re.match(r'\d{4}-\d{2}-\d{2}', command):
            date_tracker = YouTubeVideoTracker(api_key=API_KEY, date_folder=command)
            date_tracker.run_tracking()
        else:
            print("使用方式:")
            print("  python youtube_tracker.py                                # 執行所有日期的追蹤")
            print("  python youtube_tracker.py [檔案.csv]                     # 添加特定CSV檔案")
            print("  python youtube_tracker.py 2025-09-20                    # 追蹤特定日期")
            print("  python youtube_tracker.py status                        # 檢查所有日期狀態")
            print("  python youtube_tracker.py cache                         # 檢查快取狀態")
            print("  python youtube_tracker.py makechart 2025-09-20          # 為特定日期生成圖表")
            print("  python youtube_tracker.py reset 2025-09-20              # 完全重置特定日期")
            print("  python youtube_tracker.py reset 2025-09-20 7d           # 從7天階段重置")
            print("  python youtube_tracker.py daemon                        # 持續偵測模式")
    else:
        tracker.run_tracking()


if __name__ == "__main__":
    main()