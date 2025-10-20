import pandas as pd
import numpy as np
import sys
import re
import math
import os
from datetime import datetime, timezone

def extract_date_from_filename(filename):
    """從檔案名稱中提取日期"""
    import re
    
    # 提取檔案名稱（不包含路徑）
    basename = os.path.basename(filename)
    
    # 使用正規表達式匹配 YYYY-MM-DD 格式的日期
    date_pattern = r'(\d{4}-\d{2}-\d{2})'
    match = re.search(date_pattern, basename)
    
    if match:
        return match.group(1)
    else:
        # 如果沒有找到日期，使用當前日期作為預設
        from datetime import datetime
        return datetime.now().strftime('%Y-%m-%d')

def filter_videos_by_target_date(df, target_date_str):
    """
    根據美東時間的目標日期篩選影片，考慮時區轉換
    美東時間的完整一天 = UTC時間的 04:00:00 到次日 04:00:00
    
    Args:
        df: 包含影片數據的DataFrame
        target_date_str: 目標日期字符串，格式如 '2025-09-16' (美東時間的日期)
    
    Returns:
        篩選後的DataFrame
    """
    from datetime import datetime, timedelta
    import pandas as pd
    import pytz
    
    print(f"\n開始日期篩選（考慮美東時區）...")
    print(f"目標日期 (美東時間): {target_date_str}")
    print(f"篩選前數據: {len(df)} 筆")
    
    if len(df) == 0:
        print("沒有數據需要篩選")
        return df
    
    # 解析目標日期
    try:
        target_date = datetime.strptime(target_date_str, '%Y-%m-%d').date()
        print(f"解析的目標日期: {target_date}")
        
        # 計算美東時間的目標日期範圍，轉換為UTC
        et = pytz.timezone('US/Eastern')
        utc = pytz.timezone('UTC')
        
        # 美東時間的目標日期 00:00:00 - 23:59:59
        et_start = et.localize(datetime.combine(target_date, datetime.min.time()))
        et_end = et.localize(datetime.combine(target_date, datetime.max.time()))
        
        # 轉換為UTC時間
        utc_start = et_start.astimezone(utc)
        utc_end = et_end.astimezone(utc)
        
        print(f"美東時間範圍: {et_start.strftime('%Y-%m-%d %H:%M:%S %Z')} ~ {et_end.strftime('%Y-%m-%d %H:%M:%S %Z')}")
        print(f"UTC時間範圍: {utc_start.strftime('%Y-%m-%d %H:%M:%S %Z')} ~ {utc_end.strftime('%Y-%m-%d %H:%M:%S %Z')}")
        
    except ValueError as e:
        print(f"日期格式錯誤: {e}")
        print("跳過日期篩選，保留所有數據")
        return df
    
    # 檢查 publishedAt 欄位
    if 'publishedAt' not in df.columns:
        print("警告: 找不到 publishedAt 欄位，跳過日期篩選")
        return df
    
    # 篩選在UTC時間範圍內的影片
    valid_videos = []
    invalid_videos = []
    parse_errors = 0
    
    for idx, row in df.iterrows():
        published_at_str = row.get('publishedAt', '')
        
        try:
            # 解析影片發布時間（UTC）
            video_datetime = _parse_published_datetime_utc(published_at_str)
            
            if video_datetime:
                # 檢查是否在UTC時間範圍內
                if utc_start <= video_datetime <= utc_end:
                    valid_videos.append(idx)
                else:
                    # 轉換為美東時間顯示
                    video_et = video_datetime.astimezone(et)
                    invalid_videos.append((idx, video_et.date(), published_at_str))
            else:
                parse_errors += 1
                if parse_errors <= 5:  # 只顯示前5個錯誤
                    print(f"無法解析日期: {published_at_str}")
        except Exception as e:
            parse_errors += 1
            if parse_errors <= 5:
                print(f"日期解析錯誤: {published_at_str} - {e}")
    
    # 篩選結果
    df_filtered = df.loc[valid_videos].copy()
    
    # 顯示篩選結果
    print(f"\n篩選結果:")
    print(f"  美東時間目標日期 ({target_date}) 的影片: {len(valid_videos)} 筆")
    print(f"  其他日期的影片: {len(invalid_videos)} 筆")
    print(f"  日期解析錯誤: {parse_errors} 筆")
    print(f"  最終保留: {len(df_filtered)} 筆")
    
    # 顯示被移除的影片日期分布（美東時間）
    if invalid_videos:
        print(f"\n被移除的影片日期分布（美東時間）:")
        date_counts = {}
        for _, video_date, _ in invalid_videos:
            date_str = str(video_date)
            date_counts[date_str] = date_counts.get(date_str, 0) + 1
        
        for date_str, count in sorted(date_counts.items()):
            print(f"  {date_str}: {count} 筆")
    
    return df_filtered

def _parse_published_datetime_utc(published_at_str):
    """
    解析 publishedAt 字符串並返回 UTC 時間的 datetime object
    
    Args:
        published_at_str: 發布時間字符串 (如: "2025-09-16T05:55:49Z")
        
    Returns:
        UTC timezone aware datetime object 或 None
    """
    from datetime import datetime
    import pandas as pd
    import pytz
    
    if not published_at_str or pd.isna(published_at_str):
        return None
        
    date_str = str(published_at_str).strip()
    
    # 檢查常見的無效值
    if date_str.lower() in ['', 'nan', 'null', 'n/a', 'none']:
        return None
    
    try:
        utc = pytz.timezone('UTC')
        published_at = None
        
        # 格式1: ISO格式帶Z (如: 2025-09-16T05:55:49Z)
        if 'Z' in date_str:
            try:
                published_at = datetime.fromisoformat(date_str.replace('Z', '+00:00'))
            except:
                pass
        
        # 格式2: 標準ISO格式
        if published_at is None:
            try:
                published_at = datetime.fromisoformat(date_str)
            except:
                pass
        
        # 格式3: pandas to_datetime (更寬鬆的解析)
        if published_at is None:
            try:
                published_at = pd.to_datetime(date_str, utc=True).to_pydatetime()
            except:
                pass
        
        # 格式4: 嘗試常見格式
        if published_at is None:
            common_formats = [
                '%Y-%m-%d %H:%M:%S UTC',
                '%Y-%m-%d %H:%M:%S',
                '%Y-%m-%dT%H:%M:%S.%fZ',
                '%Y-%m-%dT%H:%M:%SZ',
                '%Y-%m-%dT%H:%M:%S',
                '%Y-%m-%d'
            ]
            for fmt in common_formats:
                try:
                    published_at = datetime.strptime(date_str, fmt)
                    break
                except:
                    continue
        
        if published_at:
            # 確保有時區資訊，如果沒有則設為UTC
            if published_at.tzinfo is None:
                published_at = utc.localize(published_at)
            else:
                # 轉換為UTC時區
                published_at = published_at.astimezone(utc)
            
            return published_at
        else:
            return None
            
    except Exception:
        return None

def main():
    # 檢查命令行參數，如果沒有提供則使用預設路徑
    if len(sys.argv) == 3:
        input_path = sys.argv[1]
        output_path = sys.argv[2]  # 保持相容性，但實際不使用
    elif len(sys.argv) == 2:
        input_path = sys.argv[1]
    elif len(sys.argv) == 1:
        # 沒有提供參數時使用預設路徑
        input_path = "./video_data/youtube_data_2025-09-04_EDT_17-20_collected-at-22.csv"
        print("使用預設輸入檔案:", input_path)
    else:
        print("使用方法:")
        print("  python en_filter_grade.py                           # 使用預設路徑")
        print("  python en_filter_grade.py path/to/input.csv         # 指定輸入檔案")
        print("  python en_filter_grade.py path/to/input.csv path/to/output.csv  # 指定路徑(相容性)")
        print("")
        print("輸出檔案將自動命名為 YYYY-MM-DD_english.csv 和 YYYY-MM-DD_non_english.csv")
        return
    
    # 檢查輸入檔案是否存在
    if not os.path.exists(input_path):
        print(f"錯誤: 找不到輸入檔案 {input_path}")
        if len(sys.argv) == 1:
            print("請確認檔案路徑或將 CSV 檔案放在 ./video_data/ 目錄下")
        return
    
    # 從輸入檔案名稱中提取日期
    extracted_date = extract_date_from_filename(input_path)
    print(f"從檔案名稱提取的日期: {extracted_date}")
    
    # 預期的欄位列表
    expected_video_fields = [
        "videoId", "title", "description", "channelId", "channelTitle", 
        "publishedAt", "tags", "categoryId", "liveBroadcastContent", 
        "defaultLanguage", "duration", "dimension", "definition", 
        "caption", "licensedContent", "projection", "viewCount", 
        "likeCount", "dislikeCount", "favoriteCount", "commentCount", 
        "topicCategories", "videoUrl"
    ]
    
    expected_channel_fields = [
        "channelSubscribers", "channelTotalViews", "channelVideoCount",
        "channelDescription", "channelPublishedAt", "customUrl", 
        "country", "hiddenSubscriberCount", "relatedPlaylistsUploads",
        "channelKeywords", "unsubscribedTrailer", "channelDefaultLanguage",
        "channelTopicCategories"
    ]
    
    # 讀取 CSV
    print(f"讀取檔案: {input_path}")
    try:
        df = pd.read_csv(input_path, encoding='utf-8')
    except UnicodeDecodeError:
        try:
            df = pd.read_csv(input_path, encoding='utf-8-sig')
        except:
            df = pd.read_csv(input_path, encoding='big5')
    
    print(f"原始數據: {len(df)} 行, {len(df.columns)} 欄")
    
    # =================== 日期篩選 ===================
    # 根據檔案名稱提取的日期篩選影片
    if extracted_date and extracted_date != datetime.now().strftime('%Y-%m-%d'):  # 不是預設日期
        df = filter_videos_by_target_date(df, extracted_date)
        if len(df) == 0:
            print("篩選後沒有符合日期條件的影片，程序結束")
            return
    else:
        print("未指定特定日期或使用預設日期，跳過日期篩選")
    # ====================================================
    
    # =================== 新增：國家過濾 ===================
    print(f"\n根據國家進行初步過濾...")
    print(f"過濾前數據: {len(df)} 筆")
    
    if 'country' in df.columns:
        # 統計過濾前的國家分布
        country_counts = df['country'].fillna('Empty').value_counts()
        print(f"\n過濾前國家分布（前10名）:")
        for country, count in country_counts.head(10).items():
            print(f"  {country}: {count} 筆")
        
        # 保留 US, GB (英国), CA (加拿大) 和空白
        df_filtered = df[
            (df['country'] == 'US') | 
            (df['country'] == 'GB') | 
            (df['country'] == 'CA') | 
            (df['country'].isna()) | 
            (df['country'] == '') |
            (df['country'] == 'nan')
        ].copy()
        
        # 計算被過濾的數量
        removed_count = len(df) - len(df_filtered)
        removed_countries = df[~df.index.isin(df_filtered.index)]['country'].fillna('Empty').value_counts()
        
        print(f"\n過濾結果:")
        print(f"  保留 (US + 空白): {len(df_filtered)} 筆")
        print(f"  移除 (其他國家): {removed_count} 筆")
        
        if removed_count > 0:
            print(f"\n被移除的國家分布（前10名）:")
            for country, count in removed_countries.head(10).items():
                print(f"  {country}: {count} 筆")
        
        df = df_filtered
        
        if len(df) == 0:
            print("\n過濾後沒有數據，程序結束")
            return
    else:
        print("警告: 找不到 country 欄位，跳過國家過濾")
    # ====================================================
    
    # 檢查必要欄位
    print("\n檢查必要欄位:")
    required_fields = [
        "videoId", "title", "channelId", "channelTitle", "publishedAt",
        "viewCount", "likeCount", "commentCount", "channelSubscribers"
    ]
    
    missing_required = []
    for field in required_fields:
        if field in df.columns:
            print(f"  ✅ {field}")
        else:
            missing_required.append(field)
            print(f"  ❌ {field} (必要欄位缺少)")
    
    if missing_required:
        print(f"\n錯誤: 缺少必要欄位 {missing_required}")
        print("無法繼續處理，請檢查 CSV 檔案格式")
        return
    
    # 處理 tags 欄位 - 轉換為 REPEATED STRING 格式
    print(f"\n處理tags欄位...")
    if 'tags' in df.columns:
        df['tags'] = df['tags'].apply(_process_tags_for_bigquery)
        print("已處理tags欄位格式（BigQuery REPEATED STRING 相容）")
    else:
        df['tags'] = None
        print("tags欄位不存在，已添加並設為NULL")
    
    # 數據類型標準化 - 確保與 BigQuery 相容
    print(f"\n標準化數據類型...")
    df = _standardize_data_types(df)
    
    # 轉換觀看數為數值格式，但保留所有記錄
    print(f"\n轉換數值格式...")
    df['viewCount'] = pd.to_numeric(df['viewCount'], errors='coerce').fillna(0).astype('int64')
    df['likeCount'] = pd.to_numeric(df['likeCount'], errors='coerce').fillna(0).astype('int64')
    df['commentCount'] = pd.to_numeric(df['commentCount'], errors='coerce').fillna(0).astype('int64')
    df['channelSubscribers'] = pd.to_numeric(df['channelSubscribers'], errors='coerce').fillna(0).astype('int64')
    
    zero_views = len(df[df['viewCount'] == 0])
    print(f"發現 {zero_views} 筆觀看數為0的影片（將保留這些記錄）")
    print(f"保留數據: {len(df)} 行")
    
    # 檢查所有預期欄位
    print("\n完整欄位檢查:")
    available_fields = list(df.columns)
    missing_optional = []
    
    for field in expected_video_fields + expected_channel_fields:
        if field in available_fields:
            print(f"  ✅ {field}")
        else:
            missing_optional.append(field)
            print(f"  ❌ {field} (選用欄位缺少)")
    
    if missing_optional:
        print(f"\n缺少 {len(missing_optional)} 個選用欄位: {missing_optional}")
        print("程序將使用預設值繼續執行")
    
    # =================== 在刪除欄位前進行語言檢測 ===================
    print(f"\n進行語言檢測（使用完整字段）...")
    
    # 用于调试：记录可疑案例
    suspicious_cases = []
    
    def detect_with_logging(row):
        title = _safe_str(row.get('title', ''))
        description = _safe_str(row.get('description', ''))
        channel_desc = _safe_str(row.get('channelDescription', ''))
        
        # 检查各字段是否有非拉丁字符
        title_has_non_latin = _has_non_latin_chars(title)
        desc_has_non_latin = _has_non_latin_chars(description)
        channel_has_non_latin = _has_non_latin_chars(channel_desc)
        
        result = _detect_video_language(row)
        
        # 记录可疑案例：标题是纯英文+emoji，但被判定为非英文
        # 这意味着是 description 或 channel_desc 导致的
        if result == 'non_english' and not title_has_non_latin and len(title) > 10:
            trigger_fields = []
            if desc_has_non_latin:
                trigger_fields.append('description')
            if channel_has_non_latin:
                trigger_fields.append('channel_desc')
            
            suspicious_cases.append({
                'title': title[:100],
                'country': row.get('country', 'N/A'),
                'trigger': ' + '.join(trigger_fields) if trigger_fields else 'unknown',
                'result': result
            })
        
        return result
    
    df['detected_language'] = df.apply(detect_with_logging, axis=1)
    
    language_counts = df['detected_language'].value_counts()
    print(f"語言檢測結果:")
    for lang, count in language_counts.items():
        print(f"  {lang}: {count} 筆")
    
    # 显示可疑案例供检查
    if suspicious_cases:
        print(f"\n⚠️  发现 {len(suspicious_cases)} 个标题看起来是英文，但被判定为非英文的案例:")
        print("(可能是描述或频道描述含有非英文内容)")
        for i, case in enumerate(suspicious_cases[:10], 1):
            print(f"{i}. [{case['country']}] 触发字段: {case['trigger']}")
            print(f"   标题: {case['title']}")
        if len(suspicious_cases) > 10:
            print(f"... 还有 {len(suspicious_cases) - 10} 个，已省略")
        print(f"\n💡 这些案例大多是正确的判定（标题英文但内容非英文）")
    # ================================================================
    
    # 添加評分計算（在删除字段之前！）
    print(f"\n計算評分欄位...")
    df = calculate_scores(df)
    
    # 定義要刪除的欄位
    fields_to_remove = [
        "description", "liveBroadcastContent", "dimension", 
        "definition", "caption", "licensedContent", "projection", 
        "topicCategories", "customUrl", "hiddenSubscriberCount", 
        "relatedPlaylistsUploads", "channelKeywords", "unsubscribedTrailer", 
        "channelDefaultLanguage", "channelTopicCategories", 
        "channelDescription", "defaultLanguage"
    ]
    
    # 移除不需要的欄位
    print(f"\n移除不需要的欄位:")
    removed_count = 0
    for field in fields_to_remove:
        if field in df.columns:
            df = df.drop(columns=[field])
            print(f"  ✅ 已移除: {field}")
            removed_count += 1
        else:
            print(f"  ⏭️  欄位不存在: {field}")
    
    print(f"\n已移除 {removed_count} 個欄位")
    print(f"剩餘欄位數: {len(df.columns)}")
    print(f"保留的欄位: {list(df.columns)}")
    
    # 確保所有欄位名稱符合 BigQuery 規範
    print(f"\n檢查欄位名稱...")
    df = _fix_column_names_for_bigquery(df)
    
    # 最後處理 NULL 值和數據類型
    print(f"\n最後數據清理...")
    df = _final_cleanup_for_bigquery(df)
    
    # 最後過濾觀看數為0的影片
    print(f"\n過濾觀看數為0的影片（在所有計算完成後）...")
    original_count = len(df)
    df_filtered = df[df['viewCount'] > 0]
    filtered_count = original_count - len(df_filtered)
    print(f"已移除 {filtered_count} 筆觀看數為0的影片")
    print(f"最終保留數據: {len(df_filtered)} 行")
    
    # 根據語言分離數據
    print(f"\n按語言分離數據...")
    df_english = df_filtered[df_filtered['detected_language'] == 'english']
    df_non_english = df_filtered[df_filtered['detected_language'] == 'non_english']
    
    print(f"英文影片: {len(df_english)} 筆")
    print(f"非英文影片: {len(df_non_english)} 筆")
    
    # 移除 detected_language 欄位（不需要在最終輸出中）
    if 'detected_language' in df_english.columns:
        df_english = df_english.drop(columns=['detected_language'])
        df_non_english = df_non_english.drop(columns=['detected_language'])
    
    # 創建graded_data資料夾（如果不存在）
    current_dir = os.path.dirname(os.path.abspath(__file__))
    graded_data_dir = os.path.join(current_dir, "graded_data")
    os.makedirs(graded_data_dir, exist_ok=True)

    # 使用提取的日期生成輸出檔案名稱
    english_output_path = os.path.join(graded_data_dir, f"{extracted_date}_english.csv")
    non_english_output_path = os.path.join(graded_data_dir, f"{extracted_date}_non_english.csv")

    print(f"\n輸出檔案:")
    print(f"   英文影片: {english_output_path}")
    print(f"   非英文影片: {non_english_output_path}")

    # 輸出兩個檔案 - 使用 BigQuery 友好的格式
    print(f"\n儲存為 BigQuery 相容格式到 graded_data 資料夾...")

    if len(df_english) > 0:
        df_english.to_csv(english_output_path, index=False, encoding='utf-8', na_rep='', date_format='%Y-%m-%d %H:%M:%S UTC')
        print(f"英文影片數據已儲存到: {english_output_path}")
        print(f"   數據: {len(df_english)} 行, {len(df_english.columns)} 欄")
    else:
        print("沒有英文影片數據，跳過英文檔案輸出")

    if len(df_non_english) > 0:
        df_non_english.to_csv(non_english_output_path, index=False, encoding='utf-8', na_rep='', date_format='%Y-%m-%d %H:%M:%S UTC')
        print(f"非英文影片數據已儲存到: {non_english_output_path}")
        print(f"   數據: {len(df_non_english)} 行, {len(df_non_english.columns)} 欄")
    else:
        print("沒有非英文影片數據，跳過非英文檔案輸出")


def _detect_video_language(row):
    """改进的语言检测 - 优先检测非拉丁字符"""
    
    # 收集所有可用的文本字段
    title = _safe_str(row.get('title', ''))
    description = _safe_str(row.get('description', ''))
    channel_title = _safe_str(row.get('channelTitle', ''))
    channel_desc = _safe_str(row.get('channelDescription', ''))
    tags = _safe_str(row.get('tags', ''))
    country = _safe_str(row.get('country', ''))
    
    # 步骤0: 一票否决 - 只要标题或描述中有非拉丁字符，直接判定为非英文
    priority_fields = [title, description, channel_desc]
    for field in priority_fields:
        if _has_non_latin_chars(field):
            return 'non_english'
    
    # 步骤1: 如果API语言字段明确是英文，先采信但需验证
    api_lang = _detect_language_from_api_fields(row)
    if api_lang == 'english':
        # API说是英文，但要验证标题是否真的像英文
        # 如果标题完全没有常见英文词，可能是罗马化的其他语言
        if _title_looks_like_english(title):
            return 'english'  # API说英文 + 标题像英文 → 采信
        # 否则继续后续检测（不直接采信API）
    
    # 步骤2: 如果country是US，倾向于判定为英文（除非有明显非英文特征）
    is_us = (country == 'US')
    
    # 步骤3: 多字段加权评分
    scores = {
        'english': 0,
        'non_english': 0
    }
    
    # 如果是US，给予英文基础分
    if is_us:
        scores['english'] += 20
    
    # 检测各字段（给予不同权重）
    fields_weights = [
        (description, 40),      # 描述最重要
        (channel_desc, 30),     # 频道描述
        (title, 15),            # 标题权重提高（比标签重要）
        (tags, 5),              # 标签权重降低（常用英文做SEO）
        (channel_title, 5)      # 频道名称
    ]
    
    for text, weight in fields_weights:
        if text and len(text.strip()) > 0:
            lang = _detect_language_from_text(text)
            scores[lang] += weight
    
    # 步骤4: 判定逻辑 - 降低门槛到45%
    total_score = scores['english'] + scores['non_english']
    
    if total_score == 0:
        # 如果是US且没有文本信息，判定为英文
        return 'english' if is_us else 'non_english'
    
    english_ratio = scores['english'] / total_score
    
    # 宽松门槛：45% 以上就判定为英文（从70%降低）
    if english_ratio >= 0.45:
        return 'english'
    else:
        return 'non_english'


def _detect_language_from_api_fields(row):
    """从API提供的语言字段检测"""
    video_lang = _safe_str(row.get('defaultLanguage', '')).lower()
    channel_lang = _safe_str(row.get('channelDefaultLanguage', '')).lower()
    
    # 检查是否为英文
    english_codes = ['en', 'en-us', 'en-gb', 'en-ca', 'en-au']
    
    if any(video_lang.startswith(code) for code in english_codes):
        return 'english'
    elif any(channel_lang.startswith(code) for code in english_codes):
        return 'english'
    elif video_lang or channel_lang:
        # 有明确的非英文语言标示
        return 'non_english'
    else:
        # 没有语言信息
        return 'unknown'


def _title_looks_like_english(title):
    """快速检查标题是否看起来像英文（用于API验证）"""
    if not title or len(title.strip()) < 3:
        return False
    
    # 移除hashtags和特殊字符
    text = re.sub(r'#\w+', '', title.lower())
    words = re.findall(r'\b[a-z]+\b', text)
    
    if len(words) < 2:
        return False
    
    # 超高频英文词（这些词在罗马化印地语等语言中几乎不会出现）
    super_common_words = {
        'the', 'and', 'or', 'to', 'of', 'in', 'for', 'on', 'with', 'at', 'by', 'from',
        'is', 'are', 'was', 'were', 'be', 'have', 'has', 'had',
        'a', 'an', 'this', 'that', 'how', 'what', 'why', 'when', 'where',
        'you', 'i', 'we', 'my', 'your', 'our',
        'video', 'new', 'best', 'top', 'first'
    }
    
    # 检查是否有至少1个超高频词
    has_super_common = any(word in super_common_words for word in words)
    
    # 或者有明显的英文语法特征（2个以上）
    grammar_features = sum(1 for word in words if len(word) > 3 and (
        word.endswith('ing') or word.endswith('ed') or word.endswith('ly')
    ))
    
    # 满足任一条件就认为标题像英文
    return has_super_common or grammar_features >= 2


def _has_non_latin_chars(text):
    """检测文本中是否包含非英文字符（排除基本拉丁字母、emoji、符号）"""
    if not text or len(text.strip()) < 1:
        return False
    
    # 检查是否包含非基本拉丁字符（排除英文、数字、标点、emoji）
    
    for char in text:
        code_point = ord(char)
        
        # 允许：基本拉丁字符和扩展（英文、数字、标点、重音字母）
        if code_point <= 0x024F:  # Basic Latin + Latin-1 + Latin Extended-A/B
            continue
        
        # 允许：各种常用符号和emoji范围
        if 0x2000 <= code_point <= 0x2BFF:  # 通用标点、货币、箭头、数学、技术符号、装饰符号
            continue
        
        if 0x3000 <= code_point <= 0x303F:  # CJK标点（但要排除汉字）
            continue
            
        if 0xFE00 <= code_point <= 0xFEFF:  # 变体选择器、半宽全宽形式
            continue
        
        if 0x1F000 <= code_point <= 0x1FFFF:  # Emoji、符号、象形文字
            continue
        
        # 如果到这里，说明是真正的非拉丁文字（中文、日文、印地语等）
        return True
    
    return False


def _detect_language_from_text(text):
    """文本语言检测 - 优先检测非拉丁字符，并检测英文词汇密度"""
    if not text or len(text.strip()) < 5:
        return 'non_english'
    
    text = text.lower()
    
    # 步骤1：优先检测非拉丁字符（如中文、日文等）
    non_latin_patterns = [
        (r'[一-龯]', 1.0),           # 中文
        (r'[ぁ-んァ-ヶー]', 1.0),    # 日文
        (r'[가-힣]', 1.0),           # 韩文
        (r'[а-яёА-ЯЁ]', 1.0),       # 俄文
        (r'[\u0600-\u06FF]', 1.0),  # 阿拉伯文
        (r'[\u0E00-\u0E7F]', 1.0),  # 泰文
        (r'[\u0900-\u097F]', 1.0),  # 天城文（印地语等）
        (r'[\u0980-\u09FF]', 1.0),  # 孟加拉文
    ]
    
    non_latin_score = 0
    for pattern, weight in non_latin_patterns:
        matches = re.findall(pattern, text, re.IGNORECASE)
        if matches:
            non_latin_score += len(matches) * weight
    
    # 如果有非拉丁字符，直接判定为非英文
    if non_latin_score >= 1:
        return 'non_english'
    
    # 步骤2：移除标签和特殊字符，提取纯文本词汇
    # 移除 hashtags
    text_without_tags = re.sub(r'#\w+', '', text)
    # 移除链接
    text_without_tags = re.sub(r'http\S+|www\.\S+', '', text_without_tags)
    # 提取单词（只保留字母）
    words = re.findall(r'\b[a-z]+\b', text_without_tags)
    
    if len(words) < 3:
        return 'non_english'
    
    # 步骤3：检测英文词汇（扩充词库，包括常用动词、名词、形容词）
    common_english_words = {
        # 基础功能词
        'the', 'and', 'or', 'but', 'in', 'on', 'at', 'to', 'for', 'of', 'with', 'by', 'from',
        'is', 'are', 'was', 'were', 'be', 'been', 'being', 'have', 'has', 'had', 'do', 'does', 'did',
        'will', 'would', 'could', 'should', 'can', 'may', 'might', 'must', 'shall',
        'i', 'you', 'he', 'she', 'it', 'we', 'they', 'me', 'him', 'her', 'us', 'them',
        'my', 'your', 'his', 'her', 'its', 'our', 'their',
        'this', 'that', 'these', 'those', 'what', 'which', 'who', 'when', 'where', 'why', 'how',
        'if', 'then', 'than', 'as', 'so', 'about', 'into', 'through', 'before', 'after',
        'all', 'any', 'some', 'no', 'not', 'very', 'too', 'also', 'just', 'more', 'most',
        # 常用形容词/副词
        'new', 'first', 'last', 'long', 'good', 'great', 'best', 'better', 'little', 'own',
        'other', 'old', 'right', 'big', 'high', 'small', 'large', 'next', 'early', 'young',
        'best', 'worst', 'top', 'full', 'free', 'easy', 'hard', 'real', 'true', 'bad',
        # 常用动词
        'like', 'get', 'make', 'go', 'see', 'know', 'take', 'come', 'think', 'look', 'want',
        'give', 'use', 'find', 'tell', 'ask', 'work', 'feel', 'try', 'leave', 'call',
        'play', 'show', 'help', 'need', 'become', 'learn', 'watch', 'read', 'buy', 'build',
        # YouTube常用词
        'video', 'watch', 'subscribe', 'channel', 'tutorial', 'review', 'guide', 'tips',
        'how', 'best', 'top', 'amazing', 'awesome', 'epic', 'ultimate', 'perfect',
        'life', 'world', 'day', 'time', 'year', 'way', 'thing', 'man', 'woman', 'child',
        'people', 'home', 'part', 'place', 'case', 'story', 'music', 'game', 'food'
    }
    
    # 计算英文词汇比例
    english_word_count = sum(1 for word in words if word in common_english_words)
    english_word_ratio = english_word_count / len(words) if len(words) > 0 else 0
    
    # 步骤4：检测英文语法特征（ing, ed, ly结尾，以及复数s）
    english_patterns_count = 0
    for word in words:
        if len(word) > 3:  # 至少4个字母
            if word.endswith('ing') or word.endswith('ed') or word.endswith('ly'):
                english_patterns_count += 1
            elif word.endswith('s') and not word.endswith('ss'):  # 复数
                english_patterns_count += 0.5
    
    # 步骤5：综合判定（更宽松的标准）
    # 满足以下任一条件即判定为英文：
    # 1. 至少15%的英文常用词（从25%降低）
    # 2. 有1个以上英文常用词 + 至少1个英文语法特征
    # 3. 有2个以上英文语法特征（即使没有常用词）
    
    if english_word_ratio >= 0.15:  # 降低到15%
        return 'english'
    elif english_word_count >= 1 and english_patterns_count >= 1:  # 放宽条件
        return 'english'
    elif english_patterns_count >= 2:  # 纯语法特征判定
        return 'english'
    else:
        # 默认判定为非英文
        return 'non_english'


def _process_tags_for_bigquery(tag_value):
    """處理 tags 欄位，轉換為 BigQuery REPEATED STRING 格式"""
    # 如果是空值或 NaN
    if pd.isna(tag_value) or tag_value == '' or str(tag_value).strip() == '':
        return None  # BigQuery 的 REPEATED 欄位使用 NULL
    
    tag_str = str(tag_value).strip()
    
    # 如果已經是 N/A 或 nan
    if tag_str.lower() in ['n/a', 'nan', 'none']:
        return None
    
    # 按逗號分割標籤
    tags = [tag.strip() for tag in tag_str.split(',')]
    
    # 清理標籤
    cleaned_tags = []
    for tag in tags:
        # 移除前後空白和可能的引號
        cleaned_tag = tag.strip().strip('"\'')
        if cleaned_tag:  # 確保標籤不為空
            # 清理可能導致 BigQuery 問題的字符
            cleaned_tag = re.sub(r'[^\w\s\-\u4e00-\u9fff]', '', cleaned_tag)  # 保留中英文、數字、空白、連字號
            if cleaned_tag.strip():
                cleaned_tags.append(cleaned_tag.strip())
    
    # 如果清理後沒有有效標籤
    if not cleaned_tags:
        return None
    
    # 返回 JSON 陣列格式的字串（BigQuery 可以解析）
    import json
    return json.dumps(cleaned_tags, ensure_ascii=False)

def _standardize_data_types(df):
    """標準化數據類型以符合 BigQuery"""
    
    # 處理日期時間欄位
    datetime_columns = ['publishedAt', 'channelPublishedAt']
    for col in datetime_columns:
        if col in df.columns:
            df[col] = pd.to_datetime(df[col], errors='coerce', utc=True)
            # 轉換為字串格式，BigQuery 可以自動識別
            df[col] = df[col].dt.strftime('%Y-%m-%d %H:%M:%S UTC')
    
    # 處理布林欄位
    boolean_columns = ['hiddenSubscriberCount']
    for col in boolean_columns:
        if col in df.columns:
            df[col] = df[col].astype('boolean')
    
    # 處理整數欄位
    integer_columns = [
        'viewCount', 'likeCount', 'dislikeCount', 'favoriteCount', 
        'commentCount', 'channelSubscribers', 'channelTotalViews', 
        'channelVideoCount', 'categoryId'
    ]
    for col in integer_columns:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors='coerce').fillna(0).astype('int64')
    
    # 處理字串欄位 - 清理可能導致問題的字符
    string_columns = [
        'videoId', 'title', 'channelId', 'channelTitle', 'videoUrl', 'country'
    ]
    for col in string_columns:
        if col in df.columns:
            df[col] = df[col].astype(str)
            # 移除可能導致 CSV 解析問題的字符
            df[col] = df[col].str.replace(r'[\r\n\t]', ' ', regex=True)
            df[col] = df[col].str.replace('"', '""')  # 轉義雙引號
    
    return df

def _fix_column_names_for_bigquery(df):
    """修正欄位名稱以符合 BigQuery 規範"""
    
    # BigQuery 欄位名稱規則：
    # - 只能包含字母、數字、底線
    # - 必須以字母或底線開始
    # - 長度不超過 300 字符
    
    column_mapping = {}
    for col in df.columns:
        new_col = col
        # 移除或替換無效字符
        new_col = re.sub(r'[^a-zA-Z0-9_]', '_', new_col)
        # 確保以字母或底線開始
        if new_col and new_col[0].isdigit():
            new_col = '_' + new_col
        # 限制長度
        if len(new_col) > 300:
            new_col = new_col[:300]
        
        if new_col != col:
            column_mapping[col] = new_col
    
    if column_mapping:
        df = df.rename(columns=column_mapping)
        print(f"  已重命名 {len(column_mapping)} 個欄位以符合 BigQuery 規範")
    
    return df

def _final_cleanup_for_bigquery(df):
    """最終清理以確保 BigQuery 相容性"""
    
    # 處理無限值和 NaN
    df = df.replace([np.inf, -np.inf], None)
    
    # 確保數值欄位沒有 NaN
    numeric_columns = df.select_dtypes(include=[np.number]).columns
    for col in numeric_columns:
        df[col] = df[col].fillna(0)
    
    # 確保字串欄位的 NaN 被轉換為空字串
    string_columns = df.select_dtypes(include=['object']).columns
    for col in string_columns:
        if col != 'tags':  # tags 欄位保持 None
            df[col] = df[col].fillna('')
    
    return df

def _generate_bigquery_schema_info(df):
    """生成 BigQuery schema 建議"""
    
    print("\n建議的 BigQuery Table Schema:")
    print("可以使用以下 SQL 創建表格:")
    print("\nCREATE TABLE `your_project.your_dataset.youtube_analysis` (")
    
    schema_lines = []
    for col in df.columns:
        dtype = df[col].dtype
        
        if col == 'tags':
            bq_type = "ARRAY<STRING>"
        elif 'publishedAt' in col or 'At' in col:
            bq_type = "TIMESTAMP"
        elif dtype in ['int64', 'int32']:
            bq_type = "INTEGER"
        elif dtype in ['float64', 'float32']:
            bq_type = "FLOAT"
        elif dtype == 'boolean':
            bq_type = "BOOLEAN"
        else:
            bq_type = "STRING"
        
        schema_lines.append(f"  {col} {bq_type}")
    
    print(",\n".join(schema_lines))
    print(");")
    
    print(f"\n載入數據的建議 SQL:")
    print(f"LOAD DATA INTO `your_project.your_dataset.youtube_analysis`")
    print(f"FROM FILES (")
    print(f"  format = 'CSV',")
    print(f"  uris = ['gs://your-bucket/youtube_analysis_result.csv']")
    print(f");")

# 以下函數保持原樣，但加入更好的錯誤處理

def _safe_int(value):
    """安全轉換為整數"""
    try:
        if pd.isna(value) or value == '' or value == 'nan':
            return 0
        return int(float(str(value).replace(',', '')))
    except:
        return 0

def _safe_float(value):
    """安全轉換為浮點數"""
    try:
        if pd.isna(value) or value == '' or value == 'nan':
            return 0.0
        return float(str(value).replace(',', ''))
    except:
        return 0.0

def _safe_str(value):
    """安全轉換為字串"""
    if pd.isna(value) or value is None:
        return ""
    return str(value).strip()

def _safe_bool(value):
    """安全轉換為布林值"""
    if pd.isna(value) or value == '' or value == 'nan':
        return False
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.lower() in ['true', '1', 'yes', 'on']
    return bool(value)

def calculate_scores(df):
    """計算所有評分欄位"""
    print("開始計算全域統計...")
    global_stats = _calculate_global_stats(df)
    
    # 诊断 duration 问题
    print("\n===== Duration 字段诊断 =====")
    print(f"总影片数: {len(df)}")
    
    empty_duration = df['duration'].isna().sum()
    print(f"Duration 为空: {empty_duration} 筆")
    
    if 'duration' in df.columns:
        has_duration = df['duration'].notna()
        valid_format = df[has_duration]['duration'].astype(str).str.startswith('PT')
        invalid_count = len(df[has_duration]) - valid_format.sum()
        print(f"Duration 格式无效（不是PT开头）: {invalid_count} 筆")
        
        if invalid_count > 0:
            print("无效格式示例:")
            invalid_samples = df[has_duration & ~valid_format]['duration'].head(5)
            for val in invalid_samples:
                print(f"  - {val}")
    
    print("計算各項評分...")
    scores = []
    
    for idx, row in df.iterrows():
        if idx % 100 == 0:
            print(f"處理進度: {idx}/{len(df)}")
        
        video_dict = row.to_dict()
        
        # 添加時長相關欄位
        duration_str = _safe_str(video_dict.get('duration', ''))
        duration_seconds = _parse_duration_to_seconds(duration_str)
        duration_category = _categorize_duration(duration_seconds)
        
        # 計算各項評分
        explosion_score = _calculate_explosion_potential_v2(video_dict, global_stats)
        newbie_score = _calculate_newbie_activity_v2(video_dict)
        uniqueness_score = _calculate_content_uniqueness_v2(video_dict, df)
        momentum_score = _calculate_growth_momentum_v2(video_dict)
        engagement_score = _calculate_engagement_score(video_dict)
        technical_score = _calculate_technical_quality_score(video_dict)
        authority_score = _calculate_channel_authority_score(video_dict)
        
        # 計算機會分數
        opportunity_score = (
            explosion_score * 0.30 +
            newbie_score * 0.25 +
            momentum_score * 0.20 +
            engagement_score * 0.15 +
            technical_score * 0.10 +
            authority_score * 0.00
        )
        
        scores.append({
            'duration_seconds': duration_seconds,
            'duration_category': duration_category,
            'explosion_score': round(explosion_score, 2),
            'newbie_score': round(newbie_score, 2),
            'uniqueness_score': round(uniqueness_score, 2),
            'momentum_score': round(momentum_score, 2),
            'engagement_score': round(engagement_score, 2),
            'technical_quality_score': round(technical_score, 2),
            'channel_authority_score': round(authority_score, 2),
            'opportunity_score': round(opportunity_score, 2)
        })
    
    # 將評分添加到原始數據框 - 使用 reset_index 确保索引匹配
    scores_df = pd.DataFrame(scores)
    
    # 重置 df 的索引以确保按位置匹配
    df = df.reset_index(drop=True)
    
    # 现在可以安全地按位置赋值
    for col in scores_df.columns:
        df[col] = scores_df[col].values  # 使用 .values 确保按位置赋值
    
    return df

def _calculate_global_stats(df):
    """計算全域統計資料用於標準化"""
    stats = {}
    
    try:
        # 觀看數統計
        view_counts = pd.to_numeric(df['viewCount'], errors='coerce').fillna(0)
        stats['view_percentiles'] = np.percentile(view_counts, [25, 50, 75, 90, 95])
        
        # 訂閱數統計
        if 'channelSubscribers' in df.columns:
            sub_counts = pd.to_numeric(df['channelSubscribers'], errors='coerce').fillna(0)
            valid_subs = sub_counts[sub_counts > 0]
            if len(valid_subs) > 0:
                stats['sub_percentiles'] = np.percentile(valid_subs, [25, 50, 75, 90, 95])
            else:
                stats['sub_percentiles'] = [100, 1000, 10000, 100000, 1000000]
        else:
            stats['sub_percentiles'] = [100, 1000, 10000, 100000, 1000000]
        
        # 頻道總觀看數統計
        if 'channelTotalViews' in df.columns:
            channel_views = pd.to_numeric(df['channelTotalViews'], errors='coerce').fillna(0)
            valid_channel_views = channel_views[channel_views > 0]
            if len(valid_channel_views) > 0:
                stats['channel_view_percentiles'] = np.percentile(valid_channel_views, [25, 50, 75, 90, 95])
            else:
                stats['channel_view_percentiles'] = [1000, 10000, 100000, 1000000, 10000000]
        else:
            stats['channel_view_percentiles'] = [1000, 10000, 100000, 1000000, 10000000]
            
    except Exception as e:
        print(f"全域統計計算錯誤: {e}")
        # 預設統計值
        stats = {
            'view_percentiles': [100, 1000, 5000, 20000, 100000],
            'sub_percentiles': [100, 1000, 10000, 100000, 1000000],
            'channel_view_percentiles': [1000, 10000, 100000, 1000000, 10000000]
        }
    
    return stats

def _calculate_explosion_potential_v2(video, global_stats):
    """改進的爆紅潛力計算"""
    try:
        subs = max(1, _safe_int(video.get('channelSubscribers', 1)))
        view_count = _safe_int(video.get('viewCount', 0))
        like_count = _safe_int(video.get('likeCount', 0))
        comment_count = _safe_int(video.get('commentCount', 0))
        
        view_sub_ratio = view_count / subs
        
        # 使用對數縮放避免極端值
        if view_sub_ratio > 0:
            log_ratio = math.log10(max(0.1, view_sub_ratio))
            if log_ratio > 0:
                score = min(70, 35 + log_ratio * 15)
            else:
                score = max(0, 35 + log_ratio * 35)
        else:
            score = 0
            
        # 根據絕對觀看數調整
        view_percentiles = global_stats['view_percentiles']
        if view_count > view_percentiles[4]:  # 前5%
            score *= 1.3
        elif view_count > view_percentiles[3]:  # 前10%
            score *= 1.2
        elif view_count > view_percentiles[2]:  # 前25%
            score *= 1.1
            
        # 互動熱度加成
        if view_count > 0:
            engagement_ratio = (like_count + comment_count * 5) / view_count
            engagement_bonus = min(30, engagement_ratio * 10000)
            score += engagement_bonus
            
    except Exception as e:
        print(f"爆紅潛力計算錯誤: {e}")
        score = 50
        
    return min(100, max(0, score))

def _parse_duration_to_seconds(duration_str):
    """解析 YouTube 時長格式為秒數"""
    if not duration_str:
        return 0
    
    # 轉換為字串並清理
    duration_str = str(duration_str).strip()
    
    # 如果不是 YouTube 標準格式，返回0
    if not duration_str.startswith('PT'):
        return 0
    
    total_seconds = 0
    try:
        # 使用正規表達式來匹配所有的時間單位
        matches = re.findall(r'(\d+)([HMS])', duration_str)
        
        for value, unit in matches:
            value = int(value)
            if unit == 'H':
                total_seconds += value * 3600
            elif unit == 'M':
                total_seconds += value * 60
            elif unit == 'S':
                total_seconds += value
                
    except Exception as e:
        print(f"時長解析錯誤 {duration_str}: {e}")
        return 0
            
    return total_seconds

def _categorize_duration(total_seconds):
    """根據影片長度分類"""
    if total_seconds == 0:
        return "unknown"
    elif total_seconds <= 120:  # 2分鐘以內
        return "short"
    elif total_seconds <= 900:  # 2-15分鐘 (900秒 = 15分鐘)
        return "medium"
    else:  # 15分鐘以上
        return "long"

def _analyze_duration(duration_str):
    """分析影片時長評分"""
    total_seconds = _parse_duration_to_seconds(duration_str)
    
    # 時長評分邏輯
    if 30 <= total_seconds <= 600:  # 30秒到10分鐘
        return 20
    elif 600 < total_seconds <= 1800:  # 10-30分鐘
        return 15
    elif total_seconds > 1800:  # 超過30分鐘
        return 10
    else:
        return 5

def _days_since_published(published_at_str):
    """計算發布天數 - 改進版本"""
    try:
        # 檢查空值
        if not published_at_str or pd.isna(published_at_str):
            return 1
            
        date_str = str(published_at_str).strip()
        
        # 檢查常見的無效值
        if date_str.lower() in ['', 'nan', 'null', 'n/a', 'none']:
            return 1
        
        # 嘗試多種日期格式解析
        published_at = None
        
        # 格式1: ISO格式帶Z
        if 'Z' in date_str:
            try:
                published_at = datetime.fromisoformat(date_str.replace('Z', '+00:00'))
            except:
                pass
        
        # 格式2: 標準ISO格式
        if published_at is None:
            try:
                published_at = datetime.fromisoformat(date_str)
            except:
                pass
        
        # 格式3: pandas to_datetime (更寬鬆的解析)
        if published_at is None:
            try:
                published_at = pd.to_datetime(date_str, utc=True).to_pydatetime()
            except:
                pass
        
        # 格式4: 嘗試常見格式
        if published_at is None:
            common_formats = [
                '%Y-%m-%d %H:%M:%S UTC',
                '%Y-%m-%d %H:%M:%S',
                '%Y-%m-%dT%H:%M:%S.%fZ',
                '%Y-%m-%dT%H:%M:%SZ',
                '%Y-%m-%dT%H:%M:%S',
                '%Y-%m-%d'
            ]
            for fmt in common_formats:
                try:
                    published_at = datetime.strptime(date_str, fmt)
                    if published_at.tzinfo is None:
                        published_at = published_at.replace(tzinfo=timezone.utc)
                    break
                except:
                    continue
        
        if published_at is None:
            # print(f"⚠️  無法解析日期格式: {date_str}")
            return 1
        
        # 確保有時區資訊
        if published_at.tzinfo is None:
            published_at = published_at.replace(tzinfo=timezone.utc)
        
        now = datetime.now(timezone.utc)
        delta = now - published_at
        
        # 計算天數，至少返回1天
        days = max(1, delta.days + delta.seconds / 86400)
        
        # 防止未來日期導致負數
        return max(1, days)
        
    except Exception as e:
        # 靜默處理，只在debug時顯示
        # print(f"日期計算錯誤 '{published_at_str}': {e}")
        return 1

def _calculate_technical_quality_score(video):
    """技術品質評分"""
    score = 50  # 基礎分數
    
    try:
        # 解析度評分
        definition = _safe_str(video.get('definition', '')).lower()
        if definition == 'hd':
            score += 20
        elif definition == 'sd':
            score += 10
            
        # 字幕評分
        caption = video.get('caption', '')
        if _safe_bool(caption):
            score += 15
            
        # 授權內容評分
        licensed = _safe_bool(video.get('licensedContent', False))
        if licensed:
            score += 10
            
        # 直播內容類型
        live_content = _safe_str(video.get('liveBroadcastContent', '')).lower()
        if live_content == 'live':
            score += 15
        elif live_content == 'upcoming':
            score += 10
            
        # 時長評分
        duration_str = _safe_str(video.get('duration', ''))
        duration_score = _analyze_duration(duration_str)
        score += duration_score
        
    except Exception as e:
        print(f"技術品質評分計算錯誤: {e}")
        
    return min(100, max(0, score))

def _calculate_channel_authority_score(video):
    """頻道權威度評分"""
    score = 0
    
    try:
        total_views = _safe_int(video.get('channelTotalViews', 0))
        video_count = _safe_int(video.get('channelVideoCount', 0))
        subscribers = _safe_int(video.get('channelSubscribers', 0))
        
        # 頻道總觀看數評分
        if total_views > 10000000:  # 1000萬+
            score += 30
        elif total_views > 1000000:  # 100萬+
            score += 25
        elif total_views > 100000:  # 10萬+
            score += 20
        elif total_views > 10000:  # 1萬+
            score += 15
        else:
            score += 10
            
        # 影片數量評分（表示活躍度）
        if video_count > 1000:
            score += 20
        elif video_count > 100:
            score += 15
        elif video_count > 10:
            score += 10
        else:
            score += 5
            
        # 國家/地區設定評分
        country = _safe_str(video.get('country', ''))
        if country and country != 'nan':
            score += 5
            
    except Exception as e:
        print(f"頻道權威度評分計算錯誤: {e}")
        score = 50
        
    return min(100, max(0, score))

def _calculate_content_uniqueness_v2(video, df):
    """內容獨特性計算 - 簡化版本"""
    try:
        # 由於要比較整個數據集，這裡用簡化邏輯
        category_id = _safe_str(video.get('categoryId', ''))
        title = _safe_str(video.get('title', ''))
        
        # 基礎獨特性分數
        score = 70
        
        # 標題長度評分
        if len(title) > 50:
            score += 15
        elif len(title) > 30:
            score += 10
        elif len(title) > 10:
            score += 5
        
        # 分類常見度評分（簡化）
        common_categories = ['10', '22', '24', '26']  # Music, People & Blogs, Entertainment, Howto & Style
        if category_id not in common_categories:
            score += 15
        
    except Exception as e:
        print(f"內容獨特性計算錯誤: {e}")
        score = 50
        
    return min(100, max(0, score))

def _calculate_newbie_activity_v2(video):
    """改進的新手活躍度計算"""
    try:
        subs = _safe_int(video.get('channelSubscribers', 0))
        video_count = _safe_int(video.get('channelVideoCount', 0))
        view_count = _safe_int(video.get('viewCount', 0))
        
        if subs <= 0:
            return 30
            
        view_sub_ratio = view_count / subs
        
        # 基礎評分
        if subs < 1000:
            base_score = min(80, view_sub_ratio * 15 + 20)
        elif subs < 5000:
            base_score = min(80, view_sub_ratio * 12 + 15)
        elif subs < 20000:
            base_score = min(80, view_sub_ratio * 8 + 10)
        elif subs < 100000:
            base_score = min(80, view_sub_ratio * 5 + 5)
        else:
            base_score = min(80, view_sub_ratio * 2)
        
        # 影片數量調整
        if video_count < 10:
            video_bonus = 20
        elif video_count < 50:
            video_bonus = 15
        elif video_count < 100:
            video_bonus = 10
        else:
            video_bonus = 0
            
        score = base_score + video_bonus
        
    except Exception as e:
        print(f"新手活躍度計算錯誤: {e}")
        score = 50
        
    return min(100, max(0, score))

def _calculate_growth_momentum_v2(video):
    """改進的成長動能計算"""
    try:
        days_since_published = _days_since_published(video.get('publishedAt', ''))
        view_count = _safe_int(video.get('viewCount', 0))
        like_count = _safe_int(video.get('likeCount', 0))
        comment_count = _safe_int(video.get('commentCount', 0))
        
        if days_since_published <= 0:
            days_since_published = 1
        
        # 計算各項日均指標
        daily_views = view_count / days_since_published
        daily_likes = like_count / days_since_published
        daily_comments = comment_count / days_since_published
        
        # 使用對數縮放
        view_momentum = min(50, math.log10(max(1, daily_views)) * 10)
        engagement_momentum = min(30, math.log10(max(1, daily_likes + daily_comments)) * 6)
        
        # 新鮮度獎勵
        freshness_bonus = max(0, 20 - days_since_published * 2) if days_since_published < 10 else 0
        
        score = view_momentum + engagement_momentum + freshness_bonus
        
    except Exception as e:
        print(f"成長動能計算錯誤: {e}")
        score = 50
        
    return min(100, max(0, score))

def _calculate_engagement_score(video):
    """重新設計的互動參與度計算"""
    try:
        view_count = max(1, _safe_int(video.get('viewCount', 1)))
        like_count = _safe_int(video.get('likeCount', 0))
        comment_count = _safe_int(video.get('commentCount', 0))
        
        # 計算互動率（轉換為千分比，更符合YouTube實際範圍）
        like_per_mille = (like_count / view_count) * 1000      # 每千次觀看的點讚數
        comment_per_mille = (comment_count / view_count) * 1000  # 每千次觀看的評論數
        
        # 基於實際YouTube數據的合理評分（使用對數尺度避免極端值）
        def _rate_to_score(rate, perfect_value, max_score):
            """將比率轉換為分數，使用對數尺度"""
            if rate <= 0:
                return 0
            # 使用log1p平滑處理，perfect_value對應max_score
            log_rate = math.log1p(rate)
            log_perfect = math.log1p(perfect_value)
            score = min(max_score, (log_rate / log_perfect) * max_score)
            return round(score, 2)
        
        # YouTube典型值：優秀影片點讚率50‰，評論率10‰
        like_score = _rate_to_score(like_per_mille, 50, 60)      # 點讚最多60分
        comment_score = _rate_to_score(comment_per_mille, 10, 40) # 評論最多40分
        
        # 互動絕對數獎勵（避免小樣本誤差）
        absolute_bonus = 0
        if like_count >= 1000:
            absolute_bonus += min(10, math.log10(like_count) * 2)
        if comment_count >= 100:
            absolute_bonus += min(5, math.log10(comment_count))
        
        score = like_score + comment_score + absolute_bonus
        
        # 確保合理的分數範圍
        score = min(100, max(0, score))
        
        return round(score, 2)
        
    except Exception as e:
        print(f"互動參與度計算錯誤: {e}")
        return 50

if __name__ == "__main__":
    main()