"""
export_statistics.py
將 tracking_cache.json 中的統計數據導出為 CSV
"""

import json
import csv
from datetime import datetime
import os

def export_statistics_to_csv(output_filename=None):
    """導出統計數據到 CSV"""
    
    # 載入 cache
    try:
        with open('tracking_cache.json', 'r', encoding='utf-8') as f:
            cache = json.load(f)
    except FileNotFoundError:
        print("錯誤：找不到 tracking_cache.json")
        return
    
    date_statistics = cache.get('date_statistics', {})
    
    if not date_statistics:
        print("沒有找到統計數據")
        return
    
    # 自動生成檔名（如果沒有指定）
    if not output_filename:
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        output_filename = f"tracking_statistics_{timestamp}.csv"
    
    # 準備 CSV 數據
    rows = []
    
    for date_str, stages in sorted(date_statistics.items()):
        for stage, stats in sorted(stages.items()):
            # 只處理有完整統計的階段
            if 'total_views' in stats:
                row = {
                    '日期': date_str,
                    '階段': stage,
                    '完成時間': stats.get('completed_time', ''),
                    '總影片數': stats.get('total_videos', 0),
                    '有效影片數': stats.get('valid_videos', 0),
                    '失敗影片數': stats.get('failed_videos', 0),
                    '總觀看數': stats.get('total_views', 0),
                    '平均觀看數': stats.get('average_views', 0),
                    '中位數觀看': stats.get('median_views', 0),
                    '最高觀看數': stats.get('max_views', 0),
                    '最低觀看數': stats.get('min_views', 0)
                }
                rows.append(row)
    
    if not rows:
        print("沒有可導出的數據")
        return
    
    # 寫入 CSV
    fieldnames = ['日期', '階段', '完成時間', '總影片數', '有效影片數', '失敗影片數', 
                  '總觀看數', '平均觀看數', '中位數觀看', '最高觀看數', '最低觀看數']
    
    with open(output_filename, 'w', encoding='utf-8-sig', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)
    
    print(f"已導出 {len(rows)} 筆記錄到: {output_filename}")
    print(f"涵蓋 {len(date_statistics)} 個日期")

def export_wide_format(output_filename=None):
    """導出為寬表格式（每個日期一行，階段作為欄位）"""
    
    try:
        with open('tracking_cache.json', 'r', encoding='utf-8') as f:
            cache = json.load(f)
    except FileNotFoundError:
        print("錯誤：找不到 tracking_cache.json")
        return
    
    date_statistics = cache.get('date_statistics', {})
    
    if not date_statistics:
        print("沒有找到統計數據")
        return
    
    if not output_filename:
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        output_filename = f"tracking_statistics_wide_{timestamp}.csv"
    
    # 準備寬表格式數據
    rows = []
    stages_list = ['72h', '7d', '21d', '30d']
    
    for date_str, stages in sorted(date_statistics.items()):
        row = {'日期': date_str}
        
        for stage in stages_list:
            if stage in stages and 'total_views' in stages[stage]:
                stats = stages[stage]
                prefix = stage
                row[f'{prefix}_總影片數'] = stats.get('total_videos', 0)
                row[f'{prefix}_有效影片數'] = stats.get('valid_videos', 0)
                row[f'{prefix}_總觀看數'] = stats.get('total_views', 0)
                row[f'{prefix}_平均觀看數'] = stats.get('average_views', 0)
                row[f'{prefix}_中位數'] = stats.get('median_views', 0)
            else:
                row[f'{prefix}_總影片數'] = ''
                row[f'{prefix}_有效影片數'] = ''
                row[f'{prefix}_總觀看數'] = ''
                row[f'{prefix}_平均觀看數'] = ''
                row[f'{prefix}_中位數'] = ''
        
        rows.append(row)
    
    if not rows:
        print("沒有可導出的數據")
        return
    
    # 動態生成欄位名稱
    fieldnames = ['日期']
    for stage in stages_list:
        fieldnames.extend([
            f'{stage}_總影片數',
            f'{stage}_有效影片數',
            f'{stage}_總觀看數',
            f'{stage}_平均觀看數',
            f'{stage}_中位數'
        ])
    
    with open(output_filename, 'w', encoding='utf-8-sig', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)
    
    print(f"已導出寬表格式 {len(rows)} 個日期到: {output_filename}")

def export_summary(output_filename=None):
    """導出摘要統計（比較不同階段）"""
    
    try:
        with open('tracking_cache.json', 'r', encoding='utf-8') as f:
            cache = json.load(f)
    except FileNotFoundError:
        print("錯誤：找不到 tracking_cache.json")
        return
    
    date_statistics = cache.get('date_statistics', {})
    
    if not date_statistics:
        print("沒有找到統計數據")
        return
    
    if not output_filename:
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        output_filename = f"tracking_summary_{timestamp}.csv"
    
    # 計算每個日期的成長數據
    rows = []
    
    for date_str, stages in sorted(date_statistics.items()):
        row = {'日期': date_str}
        
        # 72h 數據
        if '72h' in stages and 'average_views' in stages['72h']:
            row['72h平均觀看'] = stages['72h']['average_views']
        
        # 7d 數據
        if '7d' in stages and 'average_views' in stages['7d']:
            row['7d平均觀看'] = stages['7d']['average_views']
            
            # 計算成長率
            if '72h' in stages and 'average_views' in stages['72h']:
                views_72h = stages['72h']['average_views']
                views_7d = stages['7d']['average_views']
                if views_72h > 0:
                    growth_rate = ((views_7d - views_72h) / views_72h) * 100
                    row['72h到7d成長率%'] = round(growth_rate, 2)
        
        # 21d 數據
        if '21d' in stages and 'average_views' in stages['21d']:
            row['21d平均觀看'] = stages['21d']['average_views']
        
        # 30d 數據
        if '30d' in stages and 'average_views' in stages['30d']:
            row['30d平均觀看'] = stages['30d']['average_views']
            
            # 計算整體成長率
            if '72h' in stages and 'average_views' in stages['72h']:
                views_72h = stages['72h']['average_views']
                views_30d = stages['30d']['average_views']
                if views_72h > 0:
                    growth_rate = ((views_30d - views_72h) / views_72h) * 100
                    row['72h到30d成長率%'] = round(growth_rate, 2)
        
        # 影片數
        if '30d' in stages:
            row['總影片數'] = stages['30d'].get('total_videos', 0)
        elif '7d' in stages:
            row['總影片數'] = stages['7d'].get('total_videos', 0)
        
        rows.append(row)
    
    if not rows:
        print("沒有可導出的數據")
        return
    
    fieldnames = ['日期', '總影片數', '72h平均觀看', '7d平均觀看', '72h到7d成長率%', 
                  '21d平均觀看', '30d平均觀看', '72h到30d成長率%']
    
    with open(output_filename, 'w', encoding='utf-8-sig', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames, extrasaction='ignore')
        writer.writeheader()
        writer.writerows(rows)
    
    print(f"已導出摘要統計 {len(rows)} 個日期到: {output_filename}")

def main():
    import sys
    
    print("="*70)
    print("統計數據導出工具")
    print("="*70)
    
    if len(sys.argv) > 1:
        mode = sys.argv[1]
        output_file = sys.argv[2] if len(sys.argv) > 2 else None
        
        if mode == "wide":
            print("\n導出模式：寬表格式（每個日期一行）\n")
            export_wide_format(output_file)
        elif mode == "summary":
            print("\n導出模式：摘要統計（含成長率）\n")
            export_summary(output_file)
        elif mode == "long":
            print("\n導出模式：長表格式（每個階段一行）\n")
            export_statistics_to_csv(output_file)
        else:
            print("\n使用方式：")
            print("  python export_statistics.py long [檔名]    # 長表格式（預設）")
            print("  python export_statistics.py wide [檔名]    # 寬表格式")
            print("  python export_statistics.py summary [檔名] # 摘要統計")
            print("\n若不指定檔名，會自動以時間戳命名")
    else:
        print("\n導出模式：長表格式（每個階段一行）\n")
        export_statistics_to_csv()
        
        print("\n提示：也可以使用其他格式：")
        print("  python export_statistics.py wide     # 寬表格式")
        print("  python export_statistics.py summary  # 摘要統計")

if __name__ == "__main__":
    main()