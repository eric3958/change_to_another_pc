import json
import glob
import re
from datetime import datetime

def calculate_stage_statistics(videos, stage):
    """計算指定階段的統計資訊"""
    stage_view_key = f'views_{stage}'
    
    # 收集有效的觀看數（排除 -1 失敗的影片）
    valid_views = []
    for video in videos:
        view_count = video.get(stage_view_key)
        if view_count is not None and view_count != -1:
            valid_views.append(view_count)
    
    if not valid_views:
        return None
    
    total_views = sum(valid_views)
    avg_views = total_views / len(valid_views)
    median_views = sorted(valid_views)[len(valid_views) // 2]
    
    return {
        'total_videos': len(videos),
        'valid_videos': len(valid_views),
        'failed_videos': len(videos) - len(valid_views),
        'total_views': total_views,
        'average_views': round(avg_views, 2),
        'median_views': median_views,
        'max_views': max(valid_views),
        'min_views': min(valid_views)
    }

def calculate_24h_statistics(videos):
    """計算 24h 階段的統計資訊（使用 views_initial）"""
    valid_views = []
    for video in videos:
        view_count = video.get('views_initial', 0)
        if view_count is not None and view_count > 0:
            valid_views.append(view_count)
    
    if not valid_views:
        return None
    
    total_views = sum(valid_views)
    avg_views = total_views / len(valid_views)
    median_views = sorted(valid_views)[len(valid_views) // 2]
    
    return {
        'total_videos': len(videos),
        'valid_videos': len(valid_views),
        'failed_videos': 0,  # 24h 時還沒有失敗的
        'total_views': total_views,
        'average_views': round(avg_views, 2),
        'median_views': median_views,
        'max_views': max(valid_views),
        'min_views': min(valid_views)
    }

def migrate_cache():
    """遷移 tracking_cache.json 到新格式"""
    
    # 載入舊的 cache
    try:
        with open('tracking_cache.json', 'r', encoding='utf-8') as f:
            cache = json.load(f)
    except FileNotFoundError:
        print("❌ 找不到 tracking_cache.json")
        return
    
    # 備份原始檔案
    backup_filename = f'tracking_cache_backup_{datetime.now().strftime("%Y%m%d_%H%M%S")}.json'
    with open(backup_filename, 'w', encoding='utf-8') as f:
        json.dump(cache, f, ensure_ascii=False, indent=2)
    print(f"✅ 已備份原始檔案到: {backup_filename}")
    
    # 初始化新結構
    if 'date_statistics' not in cache:
        cache['date_statistics'] = {}
    
    # 獲取所有已完成的階段
    stage_completion = cache.get('stage_completion', {})
    
    if not stage_completion:
        print("⚠️  沒有找到任何已完成的階段記錄")
        return
    
    print(f"\n開始遷移 {len(stage_completion)} 個日期的數據...\n")
    
    # 遍歷每個日期
    for date_str, stages in stage_completion.items():
        print(f"處理日期: {date_str}")
        
        # 初始化該日期的統計結構
        if date_str not in cache['date_statistics']:
            cache['date_statistics'][date_str] = {}
        
        # 讀取對應的 tracking JSON
        tracking_file = f"tracking_{date_str.replace('-', '_')}.json"
        
        try:
            with open(tracking_file, 'r', encoding='utf-8') as f:
                tracking_data = json.load(f)
            
            all_videos = tracking_data.get('pending_tracks', []) + tracking_data.get('completed_tracks', [])
            
            if not all_videos:
                print(f"  ⚠️  {tracking_file} 沒有影片數據，跳過")
                continue
            
            # 先補充 24h 統計（如果還沒有）
            if '24h' not in cache['date_statistics'][date_str]:
                stats_24h = calculate_24h_statistics(all_videos)
                if stats_24h:
                    # 使用最早完成階段的時間作為 24h 的完成時間
                    earliest_time = None
                    for stage_key, completed_time in stages.items():
                        if earliest_time is None or completed_time < earliest_time:
                            earliest_time = completed_time
                    
                    stats_24h['completed_time'] = earliest_time if earliest_time else datetime.now().isoformat()
                    cache['date_statistics'][date_str]['24h'] = stats_24h
                    print(f"  ✅ 24h: 總觀看 {stats_24h['total_views']:,}, 平均 {stats_24h['average_views']:,.0f}")
            
            # 檢查每個已完成的階段
            for stage_key, completed_time in stages.items():
                # stage_key 格式是 "72h_completed", "7d_completed" 等
                stage = stage_key.replace('_completed', '')
                
                # 檢查是否已經有統計資訊
                if stage in cache['date_statistics'][date_str]:
                    print(f"  ✓ {stage} 已有統計資訊，跳過")
                    continue
                
                # 計算統計資訊
                stats = calculate_stage_statistics(all_videos, stage)
                
                if stats:
                    # 添加完成時間
                    stats['completed_time'] = completed_time
                    
                    # 保存統計資訊
                    cache['date_statistics'][date_str][stage] = stats
                    
                    print(f"  ✅ {stage}: 總觀看 {stats['total_views']:,}, 平均 {stats['average_views']:,.0f}")
                else:
                    print(f"  ⚠️  {stage} 無有效數據")
            
        except FileNotFoundError:
            print(f"  ❌ 找不到 {tracking_file}")
        except Exception as e:
            print(f"  ❌ 處理 {tracking_file} 時發生錯誤: {e}")
        
        print()
    
    # 保存新的 cache
    with open('tracking_cache.json', 'w', encoding='utf-8') as f:
        json.dump(cache, f, ensure_ascii=False, indent=2)
    
    print("="*70)
    print("✅ 遷移完成！")
    print(f"已更新 {len(cache['date_statistics'])} 個日期的統計資訊")
    print("="*70)
    
    # 顯示摘要
    print("\n📊 統計摘要:")
    for date_str, stage_data in sorted(cache['date_statistics'].items()):
        print(f"\n{date_str}:")
        for stage, stats in sorted(stage_data.items()):
            if 'total_views' in stats:
                print(f"  {stage:4} → 總觀看: {stats['total_views']:>12,} | 平均: {stats['average_views']:>10,.0f} | 影片數: {stats['valid_videos']}")

if __name__ == "__main__":
    migrate_cache()