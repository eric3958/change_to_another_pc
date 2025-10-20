import requests
import time
import csv
import random
import schedule
import pytz
from datetime import datetime, timedelta
import logging
import os

# API設定
from api_config import API_KEY

# 全局變數
search_count = 0
video_count = 0
channel_count = 0
quota_usage = 0
quota_exceeded = False
current_processing_date = None
daily_quota_start = 0

# 完整的類別 ID 對照表（17 個類別）
CATEGORY_IDS = {
    'Film & Animation': '1',
    'Autos & Vehicles': '2',
    'Music': '10',
    'Pets & Animals': '15',
    'Sports': '17',
    'Short Movies': '18',
    'Travel & Events': '19',
    'Gaming': '20',
    'Videoblogging': '21',
    'People & Blogs': '22',
    'Comedy': '23',
    'Entertainment': '24',
    'News & Politics': '25',
    'Howto & Style': '26',
    'Education': '27',
    'Science & Technology': '28',
    'Nonprofits & Activism': '29'
}

MAX_RESULTS = 50

# ✅ 智能配額分配：根據類別熱門度調整頁數
# 預留 10,000 quota 做後期追蹤，實際可用：90,000 quota/天
HOT_CATEGORIES_TIER1 = ['10', '20', '24']  # Music, Gaming, Entertainment (超熱門)
HOT_CATEGORIES_TIER2 = ['22', '23', '17', '26']  # People&Blogs, Comedy, Sports, Howto (熱門)

MAX_PAGES_TIER1 = 2  # 超熱門類別每個 2 頁
MAX_PAGES_TIER2 = 2  # 熱門類別每個 2 頁
MAX_PAGES_NORMAL = 1  # 一般類別每個 1 頁

# ✅ 搜尋配置
SEARCH_QUERY = 'a'  # 所有母音，覆蓋率接近 100%
VIDEO_DURATIONS = ['long', 'medium', 'short']  # 每個類別搜尋三種長度

def get_max_pages_for_category(category_id):
    """根據類別 ID 返回最大頁數"""
    if category_id in HOT_CATEGORIES_TIER1:
        return MAX_PAGES_TIER1
    elif category_id in HOT_CATEGORIES_TIER2:
        return MAX_PAGES_TIER2
    else:
        return MAX_PAGES_NORMAL

def setup_logging():
    """設定多層級日誌系統"""
    os.makedirs('logs', exist_ok=True)
    
    formatter = logging.Formatter(
        '%(asctime)s - %(name)s - %(levelname)s - %(message)s',
        datefmt='%Y-%m-%d %H:%M:%S'
    )
    
    root_logger = logging.getLogger()
    root_logger.setLevel(logging.INFO)
    
    for handler in root_logger.handlers[:]:
        root_logger.removeHandler(handler)
    
    main_handler = logging.FileHandler('logs/youtube_collector_main.log', encoding='utf-8')
    main_handler.setFormatter(formatter)
    main_handler.setLevel(logging.INFO)
    
    error_handler = logging.FileHandler('logs/youtube_collector_errors.log', encoding='utf-8')
    error_handler.setFormatter(formatter)
    error_handler.setLevel(logging.ERROR)
    
    api_handler = logging.FileHandler('logs/youtube_api_usage.log', encoding='utf-8')
    api_handler.setFormatter(formatter)
    api_handler.setLevel(logging.INFO)
    
    daily_quota_handler = logging.FileHandler('logs/youtube_daily_quota.log', encoding='utf-8')
    daily_quota_handler.setFormatter(formatter)
    daily_quota_handler.setLevel(logging.INFO)
    
    console_handler = logging.StreamHandler()
    console_formatter = logging.Formatter(
        '%(asctime)s - %(levelname)s - %(message)s',
        datefmt='%H:%M:%S'
    )
    console_handler.setFormatter(console_formatter)
    console_handler.setLevel(logging.INFO)
    
    root_logger.addHandler(main_handler)
    root_logger.addHandler(error_handler)
    root_logger.addHandler(console_handler)
    
    api_logger = logging.getLogger('api_usage')
    api_logger.addHandler(api_handler)
    api_logger.propagate = False
    
    daily_quota_logger = logging.getLogger('daily_quota')
    daily_quota_logger.addHandler(daily_quota_handler)
    daily_quota_logger.propagate = False
    
    return root_logger, api_logger, daily_quota_logger

logger, api_logger, daily_quota_logger = setup_logging()

def get_target_time_range():
    """計算目標兩小時時段的時間範圍"""
    et = pytz.timezone('US/Eastern')
    utc = pytz.timezone('UTC')
    
    now_utc = datetime.now(utc)
    now_et = now_utc.astimezone(et)
    
    current_hour = now_et.hour
    
    if current_hour == 0:
        target_date = now_et.date() - timedelta(days=2)
        target_start_hour = 22
        target_end_hour = 23
        target_end_minute = 59
        target_end_second = 59
        is_final_collection = True
        time_period = "22:00-23:59"
    else:
        target_date = now_et.date() - timedelta(days=1)
        target_start_hour = current_hour - 2
        target_end_hour = current_hour - 1
        target_end_minute = 59
        target_end_second = 59
        is_final_collection = False
        time_period = f"{target_start_hour:02d}:00-{target_end_hour:02d}:59"
    
    start_et = et.localize(datetime(
        target_date.year,
        target_date.month,
        target_date.day,
        target_start_hour,
        0, 0
    ))
    
    end_et = et.localize(datetime(
        target_date.year,
        target_date.month,
        target_date.day,
        target_end_hour,
        target_end_minute,
        target_end_second
    ))
    
    start_utc = start_et.astimezone(utc)
    end_utc = end_et.astimezone(utc)
    
    start_time = start_utc.strftime('%Y-%m-%dT%H:%M:%SZ')
    end_time = end_utc.strftime('%Y-%m-%dT%H:%M:%SZ')
    date_str = target_date.strftime('%Y-%m-%d')
    
    logger.info(f"目標時間計算完成:")
    logger.info(f"  目標日期: {date_str}")
    logger.info(f"  目標時段: {time_period}")
    logger.info(f"  是否為最後一次收集: {is_final_collection}")
    
    return start_time, end_time, date_str, time_period, is_final_collection

def load_existing_video_ids(filename):
    """載入已存在檔案中的videoId"""
    video_ids = set()
    if os.path.exists(filename):
        try:
            with open(filename, 'r', encoding='utf-8') as f:
                reader = csv.reader(f)
                next(reader, None)
                for row in reader:
                    if len(row) > 1:
                        video_ids.add(row[1])
            logger.info(f"載入了 {len(video_ids)} 個已存在的videoId")
        except Exception as e:
            logger.error(f"載入現有videoId時發生錯誤: {e}")
    else:
        logger.info("檔案不存在，這是第一次收集")
    
    return video_ids

def safe_request(url, params):
    """安全的API請求，包含超時處理和間隔控制"""
    global search_count, video_count, channel_count, quota_usage, quota_exceeded

    if 'search' in url:
        search_count += 1
        quota_usage += 100
        api_logger.info(f"Search API調用 #{search_count}, 累計quota: {quota_usage}")
        interval = random.uniform(2.5, 4.0)
        time.sleep(interval)
    elif 'videos' in url:
        video_count += 1
        quota_usage += 1
        api_logger.info(f"Videos API調用 #{video_count}, 累計quota: {quota_usage}")
        interval = random.uniform(0.8, 1.5)
        time.sleep(interval)
    elif 'channels' in url:
        channel_count += 1
        quota_usage += 1
        api_logger.info(f"Channels API調用 #{channel_count}, 累計quota: {quota_usage}")
        interval = random.uniform(0.8, 1.5)
        time.sleep(interval)

    try:
        params['key'] = API_KEY
        response = requests.get(url, params=params, timeout=30)
        data = response.json()

        if response.status_code == 403 or 'error' in data:
            reason = data.get("error", {}).get("errors", [{}])[0].get("reason", "")
            if reason in ['quotaExceeded', 'dailyLimitExceeded', 'userRateLimitExceeded']:
                logger.warning(f"[!] API配額已達上限")
                api_logger.warning(f"QUOTA EXCEEDED - Total usage: {quota_usage}")
                quota_exceeded = True
                return None
            else:
                logger.error(f"[!] API error: {data}")
                return None
        
        return data
        
    except requests.Timeout:
        logger.error(f"API請求超時 (30秒)")
        return None
    except Exception as e:
        logger.error(f"API請求異常: {e}")
        return None

def get_videos_details_batch(video_ids):
    """批量獲取影片詳細資訊"""
    global quota_exceeded
    
    if quota_exceeded:
        return []
    
    videos = []
    
    for i in range(0, len(video_ids), 50):
        if quota_exceeded:
            break
            
        batch_ids = video_ids[i:i+50]
        
        url = 'https://www.googleapis.com/youtube/v3/videos'
        params = {
            'part': 'snippet,contentDetails,statistics,topicDetails',
            'id': ','.join(batch_ids)
        }
        
        data = safe_request(url, params)
        if data is None:
            break
            
        if 'items' in data:
            videos.extend(data['items'])
        
        if i + 50 < len(video_ids):
            time.sleep(random.uniform(1.0, 2.0))
    
    return videos

def get_channels_details_batch(channel_ids):
    """批量獲取頻道詳細資訊"""
    global quota_exceeded
    
    if quota_exceeded:
        return []
    
    channels = []
    unique_channel_ids = list(set(channel_ids))
    
    for i in range(0, len(unique_channel_ids), 50):
        if quota_exceeded:
            break
            
        batch_ids = unique_channel_ids[i:i+50]
        
        url = 'https://www.googleapis.com/youtube/v3/channels'
        params = {
            'part': 'snippet,statistics,contentDetails,brandingSettings,topicDetails',
            'id': ','.join(batch_ids)
        }
        
        data = safe_request(url, params)
        if data is None:
            break
            
        if 'items' in data:
            channels.extend(data['items'])
        
        if i + 50 < len(unique_channel_ids):
            time.sleep(random.uniform(1.0, 2.0))
    
    return channels

def extract_video_info(video):
    """提取影片資訊"""
    snippet = video.get('snippet', {})
    contentDetails = video.get('contentDetails', {})
    statistics = video.get('statistics', {})
    topicDetails = video.get('topicDetails', {})

    return {
        "videoId": video.get("id", ""),
        "title": snippet.get("title", ""),
        "description": snippet.get("description", ""),
        "channelId": snippet.get("channelId", ""),
        "channelTitle": snippet.get("channelTitle", ""),
        "publishedAt": snippet.get("publishedAt", ""),
        "tags": ", ".join(snippet.get("tags", [])) if snippet.get("tags") else "",
        "categoryId": snippet.get("categoryId", ""),
        "liveBroadcastContent": snippet.get("liveBroadcastContent", ""),
        "defaultLanguage": snippet.get("defaultLanguage", ""),
        "duration": contentDetails.get("duration", ""),
        "dimension": contentDetails.get("dimension", ""),
        "definition": contentDetails.get("definition", ""),
        "caption": contentDetails.get("caption", ""),
        "licensedContent": contentDetails.get("licensedContent", False),
        "projection": contentDetails.get("projection", ""),
        "viewCount": int(statistics.get("viewCount", 0) or 0),
        "likeCount": int(statistics.get("likeCount", 0) or 0),
        "dislikeCount": int(statistics.get("dislikeCount", 0) or 0),
        "favoriteCount": int(statistics.get("favoriteCount", 0) or 0),
        "commentCount": int(statistics.get("commentCount", 0) or 0),
        "topicCategories": ", ".join(topicDetails.get("topicCategories", [])) if topicDetails.get("topicCategories") else "",
        "videoUrl": f"https://www.youtube.com/watch?v={video.get('id', '')}"
    }

def extract_channel_info(channel):
    """提取頻道資訊"""
    snippet = channel.get('snippet', {})
    statistics = channel.get('statistics', {})
    contentDetails = channel.get('contentDetails', {})
    brandingSettings = channel.get('brandingSettings', {})
    topicDetails = channel.get('topicDetails', {})

    brandingSnippet = brandingSettings.get('channel', {})
    brandingKeywords = brandingSettings.get('channel', {}).get('keywords', "")

    return {
        "channelId": channel.get("id", ""),
        "channelTitle": snippet.get("title", ""),
        "channelDescription": snippet.get("description", ""),
        "channelPublishedAt": snippet.get("publishedAt", ""),
        "customUrl": snippet.get("customUrl", ""),
        "country": snippet.get("country", ""),
        "channelSubscribers": int(statistics.get("subscriberCount", 0) or 0),
        "channelTotalViews": int(statistics.get("viewCount", 0) or 0),
        "channelVideoCount": int(statistics.get("videoCount", 0) or 0),
        "hiddenSubscriberCount": statistics.get("hiddenSubscriberCount", False),
        "relatedPlaylistsUploads": contentDetails.get("relatedPlaylists", {}).get("uploads", ""),
        "channelKeywords": brandingKeywords,
        "unsubscribedTrailer": brandingSnippet.get("unsubscribedTrailer", ""),
        "channelDefaultLanguage": brandingSnippet.get("defaultLanguage", ""),
        "channelTopicCategories": ", ".join(topicDetails.get("topicCategories", [])) if topicDetails.get("topicCategories") else ""
    }

def clean_data(data_dict):
    """資料清理"""
    for key, val in data_dict.items():
        if val is None:
            if 'Count' in key or 'viewCount' in key or 'videoCount' in key:
                data_dict[key] = 0
            elif isinstance(val, bool):
                data_dict[key] = False
            else:
                data_dict[key] = ""
    return data_dict

def get_video_count(start_time, end_time, category_name, category_id, video_duration, csv_writer, existing_video_ids):
    """收集影片數據並過濾重複"""
    global quota_exceeded
    
    if quota_exceeded:
        logger.info(f"配額已耗盡，跳過類別: {category_name}")
        return 0, 0
    
    # ✅ 根據類別獲取最大頁數
    max_pages = get_max_pages_for_category(category_id)
    
    count = 0
    duplicate_count = 0
    next_page_token = None
    batch_video_ids = []
    batch_channel_ids = []
    seen_video_ids = set()
    page_count = 0
    
    # 判斷類別層級
    if category_id in HOT_CATEGORIES_TIER1:
        category_tier = "超熱門"
    elif category_id in HOT_CATEGORIES_TIER2:
        category_tier = "熱門"
    else:
        category_tier = "一般"
    
    logger.info(f"搜尋: {category_name} [{category_tier}] - {video_duration} - 最多 {max_pages} 頁")

    while True:
        if quota_exceeded:
            break
        
        if page_count >= max_pages:
            break
            
        page_count += 1
        
        url = 'https://www.googleapis.com/youtube/v3/search'
        params = {
            'part': 'id',
            'type': 'video',
            'q': SEARCH_QUERY,
            'videoCategoryId': category_id,
            'maxResults': MAX_RESULTS,
            'order': 'viewCount',
            'regionCode': 'US',
            'relevanceLanguage': 'en',
            'videoDuration': video_duration,
            'videoCaption': 'any',
            'safeSearch': 'none',
            'publishedAfter': start_time,
            'publishedBefore': end_time
        }
        
        if next_page_token:
            params['pageToken'] = next_page_token

        data = safe_request(url, params)
        if data is None:
            break
        
        if 'items' not in data:
            break

        page_video_ids = []
        for item in data['items']:
            video_id = item['id'].get('videoId')
            if not video_id or video_id in seen_video_ids:
                continue
            
            if video_id in existing_video_ids:
                duplicate_count += 1
                continue
                
            seen_video_ids.add(video_id)
            page_video_ids.append(video_id)

        batch_video_ids.extend(page_video_ids)

        if len(batch_video_ids) >= 50 or 'nextPageToken' not in data or page_count >= max_pages:
            if batch_video_ids and not quota_exceeded:
                videos_data = get_videos_details_batch(batch_video_ids)
                if quota_exceeded:
                    break
                
                for video in videos_data:
                    channel_id = video.get('snippet', {}).get('channelId')
                    if channel_id:
                        batch_channel_ids.append(channel_id)
                
                channels_data = get_channels_details_batch(batch_channel_ids)
                if quota_exceeded:
                    break
                    
                channel_dict = {c['id']: extract_channel_info(c) for c in channels_data}
                
                for video in videos_data:
                    video_info = extract_video_info(video)
                    channel_id = video_info['channelId']
                    channel_info = channel_dict.get(channel_id, {})
                    
                    full_info = {**video_info, **channel_info, 'category': category_name}
                    full_info = clean_data(full_info)
                    
                    row_data = [
                        full_info.get('category', ''),
                        full_info.get('videoId', ''), full_info.get('title', ''),
                        full_info.get('description', ''), full_info.get('publishedAt', ''),
                        full_info.get('categoryId', ''), full_info.get('tags', ''),
                        full_info.get('liveBroadcastContent', ''), full_info.get('defaultLanguage', ''),
                        full_info.get('videoUrl', ''),
                        full_info.get('duration', ''), full_info.get('dimension', ''),
                        full_info.get('definition', ''), full_info.get('caption', ''),
                        full_info.get('licensedContent', ''), full_info.get('projection', ''),
                        full_info.get('viewCount', 0), full_info.get('likeCount', 0),
                        full_info.get('dislikeCount', 0), full_info.get('favoriteCount', 0),
                        full_info.get('commentCount', 0),
                        full_info.get('topicCategories', ''),
                        full_info.get('channelId', ''), full_info.get('channelTitle', ''),
                        full_info.get('channelDescription', ''), full_info.get('channelPublishedAt', ''),
                        full_info.get('customUrl', ''), full_info.get('country', ''),
                        full_info.get('channelDefaultLanguage', ''),
                        full_info.get('channelSubscribers', 0), full_info.get('channelTotalViews', 0),
                        full_info.get('channelVideoCount', 0), full_info.get('hiddenSubscriberCount', False),
                        full_info.get('relatedPlaylistsUploads', ''), full_info.get('channelKeywords', ''),
                        full_info.get('unsubscribedTrailer', ''), full_info.get('channelTopicCategories', '')
                    ]
                    
                    csv_writer.writerow(row_data)
                    count += 1
                
                batch_video_ids = []
                batch_channel_ids = []

        if 'nextPageToken' in data and not quota_exceeded and page_count < max_pages:
            next_page_token = data['nextPageToken']
            time.sleep(random.uniform(1.5, 2.5))
        else:
            break

    logger.info(f"  {category_name}-{video_duration} 完成: 新增 {count}, 重複 {duplicate_count}")
    return count, duplicate_count

def collect_hourly_data():
    """每兩小時數據收集函數"""
    global search_count, video_count, channel_count, quota_usage, quota_exceeded
    global current_processing_date, daily_quota_start
    
    try:
        start_time, end_time, date_str, time_period, is_final_collection = get_target_time_range()
        
        if current_processing_date is None:
            current_processing_date = date_str
            daily_quota_start = quota_usage
        elif current_processing_date != date_str:
            current_processing_date = date_str
        
        start_quota = quota_usage
        search_count = video_count = channel_count = 0
        quota_exceeded = False
        
        os.makedirs('video_data', exist_ok=True)
        
        tmp_filename = f'video_data/youtube_data_{date_str}.tmp'
        final_filename = f'video_data/youtube_data_{date_str}.csv'
        
        existing_video_ids = load_existing_video_ids(tmp_filename)
        is_new_file = not os.path.exists(tmp_filename)
        
        logger.info("=" * 80)
        logger.info(f"開始收集 {time_period} 時段")
        logger.info(f"檔案: {'新建' if is_new_file else '追加'}")
        logger.info("=" * 80)
        
        mode = 'w' if is_new_file else 'a'
        with open(tmp_filename, mode=mode, newline='', encoding='utf-8') as csv_file:
            csv_writer = csv.writer(csv_file)
            
            if is_new_file:
                csv_writer.writerow([
                    'category', 'videoId', 'title', 'description', 'publishedAt', 'categoryId', 'tags',
                    'liveBroadcastContent', 'defaultLanguage', 'videoUrl',
                    'duration', 'dimension', 'definition', 'caption', 'licensedContent', 'projection',
                    'viewCount', 'likeCount', 'dislikeCount', 'favoriteCount', 'commentCount',
                    'topicCategories',
                    'channelId', 'channelTitle', 'channelDescription', 'channelPublishedAt',
                    'customUrl', 'country', 'channelDefaultLanguage',
                    'channelSubscribers', 'channelTotalViews', 'channelVideoCount', 'hiddenSubscriberCount',
                    'relatedPlaylistsUploads', 'channelKeywords', 'unsubscribedTrailer', 'channelTopicCategories'
                ])
            
            total_new_videos = 0
            total_duplicates = 0
            completed_queries = 0
            
            for i, (category_name, category_id) in enumerate(CATEGORY_IDS.items(), 1):
                if quota_exceeded:
                    logger.info(f"配額耗盡，跳過剩餘類別")
                    break
                    
                logger.info(f"[{i}/{len(CATEGORY_IDS)}] {category_name}")
                
                if i > 1:
                    time.sleep(random.uniform(2.0, 3.0))
                
                for duration_idx, video_duration in enumerate(VIDEO_DURATIONS, 1):
                    if quota_exceeded:
                        break
                    
                    new_count, dup_count = get_video_count(
                        start_time, end_time, category_name, category_id,
                        video_duration, csv_writer, existing_video_ids
                    )
                    total_new_videos += new_count
                    total_duplicates += dup_count
                    completed_queries += 1
                    
                    if duration_idx < len(VIDEO_DURATIONS):
                        time.sleep(random.uniform(1.0, 1.5))
                
                if quota_exceeded:
                    break
        
        if is_final_collection and os.path.exists(tmp_filename):
            os.rename(tmp_filename, final_filename)
            logger.info(f"✅ 完成24小時收集: {final_filename}")
            daily_quota_start = quota_usage
        
        collection_quota = quota_usage - start_quota
        
        logger.info("=" * 80)
        logger.info(f"收集完成！")
        logger.info(f"新增: {total_new_videos}, 重複: {total_duplicates}")
        logger.info(f"本時段配額: {collection_quota}")
        logger.info(f"累計配額: {quota_usage}")
        logger.info("=" * 80)
        
    except Exception as e:
        logger.error(f"收集錯誤: {e}", exc_info=True)

def main():
    """主程式"""
    logger.info("=" * 80)
    logger.info("YouTube 數據收集器啟動（智能配額分配）")
    logger.info("=" * 80)
    
    # 計算配額
    tier1_quota = len(HOT_CATEGORIES_TIER1) * len(VIDEO_DURATIONS) * MAX_PAGES_TIER1 * 100
    tier2_quota = len(HOT_CATEGORIES_TIER2) * len(VIDEO_DURATIONS) * MAX_PAGES_TIER2 * 100
    normal_quota = (17 - len(HOT_CATEGORIES_TIER1) - len(HOT_CATEGORIES_TIER2)) * len(VIDEO_DURATIONS) * MAX_PAGES_NORMAL * 100
    total_quota_per_period = tier1_quota + tier2_quota + normal_quota
    daily_quota = total_quota_per_period * 12
    
    logger.info(f"配額分配:")
    logger.info(f"  超熱門 (Music, Gaming, Entertainment): {MAX_PAGES_TIER1} 頁")
    logger.info(f"  熱門 (People&Blogs, Comedy, Sports, Howto): {MAX_PAGES_TIER2} 頁")
    logger.info(f"  一般 (其他): {MAX_PAGES_NORMAL} 頁")
    logger.info(f"  每時段: {total_quota_per_period:,} quota")
    logger.info(f"  每天: {daily_quota:,} quota")
    logger.info(f"  追蹤預留: {100000 - daily_quota:,} quota")
    logger.info("=" * 80)
    
    for hour in [1, 3, 5, 7, 9, 11, 13, 15, 17, 19, 21, 23]:
        schedule.every().day.at(f"{hour:02d}:00").do(collect_hourly_data)
    
    logger.info("開始等待排程...")
    
    while True:
        try:
            schedule.run_pending()
            time.sleep(30)
        except KeyboardInterrupt:
            logger.info("程式中斷")
            break
        except Exception as e:
            logger.error(f"排程錯誤: {e}", exc_info=True)
            time.sleep(60)

if __name__ == "__main__":
    if len(os.sys.argv) > 1 and os.sys.argv[1] == "test":
        logger.info("測試模式")
        collect_hourly_data()
    else:
        main()