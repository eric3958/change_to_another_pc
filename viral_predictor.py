"""
viral_predictor.py
YouTube 爆款規律挖掘系統 V2.0
新增：標題、頻道數據、標籤分析
"""

import json
import pandas as pd
import numpy as np
from pathlib import Path
from collections import defaultdict, Counter
from datetime import datetime
import re

class PatternMinerV2:
    """規律挖掘器 V2 - 完整特徵分析"""
    
    def __init__(self):
        self.category_mapping = {
            '1': 'Film & Animation', '2': 'Autos & Vehicles', '10': 'Music',
            '15': 'Pets & Animals', '17': 'Sports', '19': 'Travel & Events',
            '20': 'Gaming', '22': 'People & Blogs', '23': 'Comedy',
            '24': 'Entertainment', '25': 'News & Politics', '26': 'Howto & Style',
            '27': 'Education', '28': 'Science & Technology', '29': 'Nonprofits & Activism'
        }
        self.discovered_rules = []
    
    def load_all_tracking_data(self, folder_path='.'):
        """載入所有追蹤檔案"""
        tracking_files = list(Path(folder_path).glob('tracking_*.json'))
        
        all_videos = []
        for file in tracking_files:
            with open(file, 'r', encoding='utf-8') as f:
                data = json.load(f)
            
            videos = data.get('pending_tracks', []) + data.get('completed_tracks', [])
            complete = [v for v in videos if (v.get('views_7d') is not None and v.get('views_7d') != -1) 
                       or (v.get('views_30d') is not None and v.get('views_30d') != -1)]
            all_videos.extend(complete)
        
        return all_videos
    
    def analyze_title(self, title):
        """分析標題特徵"""
        if not title or not isinstance(title, str):
            return {
                'length': 0,
                'has_number': False,
                'has_question': False,
                'has_exclamation': False,
                'emoji_count': 0,
                'word_count': 0,
                'has_colon': False,
                'uppercase_ratio': 0
            }
        
        # 標題長度
        length = len(title)
        
        # 字數（粗略估計）
        word_count = len(title.split())
        
        # 是否有數字
        has_number = bool(re.search(r'\d', title))
        
        # 標點符號
        has_question = '?' in title or '？' in title
        has_exclamation = '!' in title or '！' in title
        has_colon = ':' in title or '：' in title
        
        # 表情符號（簡單檢測）
        emoji_pattern = re.compile("["
            u"\U0001F600-\U0001F64F"  # emoticons
            u"\U0001F300-\U0001F5FF"  # symbols & pictographs
            u"\U0001F680-\U0001F6FF"  # transport & map symbols
            u"\U0001F1E0-\U0001F1FF"  # flags
            "]+", flags=re.UNICODE)
        emoji_count = len(emoji_pattern.findall(title))
        
        # 大寫字母比例
        if length > 0:
            uppercase_count = sum(1 for c in title if c.isupper())
            uppercase_ratio = uppercase_count / length
        else:
            uppercase_ratio = 0
        
        return {
            'length': length,
            'has_number': has_number,
            'has_question': has_question,
            'has_exclamation': has_exclamation,
            'emoji_count': emoji_count,
            'word_count': word_count,
            'has_colon': has_colon,
            'uppercase_ratio': uppercase_ratio
        }
    
    def categorize_channel_size(self, subscribers):
        """頻道規模分類"""
        if subscribers is None:
            return 'Unknown'
        
        if subscribers < 1000:
            return 'Micro'      # 微型
        elif subscribers < 10000:
            return 'Small'      # 小型
        elif subscribers < 100000:
            return 'Medium'     # 中型
        elif subscribers < 1000000:
            return 'Large'      # 大型
        else:
            return 'Mega'       # 超大型
    
    def calculate_channel_age(self, published_at):
        """計算頻道年齡（年）"""
        if not published_at:
            return None
        
        try:
            pub_date = datetime.fromisoformat(published_at.replace('Z', '+00:00'))
            age_days = (datetime.now(pub_date.tzinfo) - pub_date).days
            return age_days / 365.25
        except:
            return None
    
    def prepare_dataset(self, videos):
        """準備增強數據集"""
        dataset = []
        
        for v in videos:
            # 選擇最終觀看數
            if v.get('views_30d') is not None and v.get('views_30d') != -1:
                final_views = v['views_30d']
                stage = '30d'
            elif v.get('views_7d') is not None and v.get('views_7d') != -1:
                final_views = v['views_7d']
                stage = '7d'
            else:
                continue
            
            is_viral = final_views > 100000
            
            views_24h = v.get('views_initial', 0)
            if views_24h > 0:
                growth_rate = (final_views - views_24h) / views_24h
            else:
                growth_rate = 0
            
            # 分析標題
            title_features = self.analyze_title(v.get('title', ''))
            
            # 頻道數據
            subscribers = v.get('channelSubscribers')
            total_views = v.get('channelTotalViews', 0)
            video_count = v.get('channelVideoCount', 0)
            
            # 頻道指標
            channel_size = self.categorize_channel_size(subscribers)
            channel_age = self.calculate_channel_age(v.get('channelPublishedAt'))
            
            # 平均每片觀看數
            if video_count > 0 and total_views:
                avg_views_per_video = total_views / video_count
            else:
                avg_views_per_video = 0
            
            # 標籤數量
            tags = v.get('tags', [])
            if isinstance(tags, list):
                tag_count = len(tags)
            else:
                tag_count = 0
            
            record = {
                'video_id': v['video_id'],
                'category': v.get('category', 'Unknown'),
                'category_name': self.category_mapping.get(str(v.get('category', '')), 'Unknown'),
                'length': v.get('length', 'unknown'),
                
                # 觀看數據
                'views_24h': views_24h,
                'views_72h': v.get('views_72h', 0) if v.get('views_72h') != -1 else 0,
                'final_views': final_views,
                'stage': stage,
                'is_viral': is_viral,
                'growth_rate': growth_rate,
                
                # 標題特徵
                'title_length': title_features['length'],
                'title_has_number': title_features['has_number'],
                'title_has_question': title_features['has_question'],
                'title_has_exclamation': title_features['has_exclamation'],
                'title_emoji_count': title_features['emoji_count'],
                'title_word_count': title_features['word_count'],
                'title_has_colon': title_features['has_colon'],
                'title_uppercase_ratio': title_features['uppercase_ratio'],
                
                # 頻道特徵
                'channel_size': channel_size,
                'channel_subscribers': subscribers if subscribers else 0,
                'channel_total_views': total_views,
                'channel_video_count': video_count,
                'channel_age_years': channel_age,
                'channel_avg_views_per_video': avg_views_per_video,
                
                # 標籤
                'tag_count': tag_count,
                
                'failed': v.get('failed_at_stage') is not None
            }
            
            dataset.append(record)
        
        return pd.DataFrame(dataset)
    
    def analyze_title_features(self, df):
        """分析標題特徵規律"""
        rules = []
        total = len(df)
        
        print(f"\n{'='*70}")
        print("📝 標題特徵分析")
        print(f"{'='*70}\n")
        
        # 1. 標題長度分析
        print("📏 標題長度區間爆款率:")
        length_bins = [0, 30, 50, 70, 100, 200]
        length_labels = ['很短(<30)', '短(30-50)', '中等(50-70)', '長(70-100)', '很長(>100)']
        
        df['title_length_category'] = pd.cut(df['title_length'], 
                                            bins=length_bins, 
                                            labels=length_labels, 
                                            include_lowest=True)
        
        for cat in length_labels:
            cat_df = df[df['title_length_category'] == cat]
            if len(cat_df) >= 10:
                viral_count = len(cat_df[cat_df['is_viral'] == True])
                viral_rate = viral_count / len(cat_df)
                print(f"  {cat:15} → {viral_rate:>6.1%} ({viral_count}/{len(cat_df)})")
                
                if viral_rate > 0.3:
                    rules.append({
                        'type': 'title_length',
                        'condition': f"標題長度: {cat}",
                        'viral_rate': viral_rate,
                        'sample_size': len(cat_df),
                        'confidence': len(cat_df) / total
                    })
        
        # 2. 標題特殊元素
        print("\n✨ 標題特殊元素影響:")
        
        features = {
            'title_has_number': '包含數字',
            'title_has_question': '包含問號',
            'title_has_exclamation': '包含驚嘆號',
            'title_has_colon': '包含冒號',
        }
        
        for col, label in features.items():
            has_feature = df[df[col] == True]
            no_feature = df[df[col] == False]
            
            if len(has_feature) >= 10 and len(no_feature) >= 10:
                viral_with = len(has_feature[has_feature['is_viral'] == True]) / len(has_feature)
                viral_without = len(no_feature[no_feature['is_viral'] == True]) / len(no_feature)
                
                diff = viral_with - viral_without
                print(f"  {label:12} → 有:{viral_with:>6.1%} vs 無:{viral_without:>6.1%} (差異:{diff:>+.1%})")
                
                if abs(diff) > 0.1:  # 差異超過 10%
                    rules.append({
                        'type': 'title_feature',
                        'condition': f"標題{label}",
                        'viral_rate': viral_with,
                        'comparison': viral_without,
                        'difference': diff,
                        'sample_size': len(has_feature),
                        'confidence': len(has_feature) / total
                    })
        
        # 3. 表情符號影響
        print("\n😀 表情符號數量:")
        df['emoji_category'] = pd.cut(df['title_emoji_count'], 
                                     bins=[-1, 0, 2, 5, 100],
                                     labels=['無', '少量(1-2)', '中等(3-5)', '很多(>5)'])
        
        for cat in ['無', '少量(1-2)', '中等(3-5)', '很多(>5)']:
            cat_df = df[df['emoji_category'] == cat]
            if len(cat_df) >= 5:
                viral_count = len(cat_df[cat_df['is_viral'] == True])
                viral_rate = viral_count / len(cat_df)
                print(f"  {cat:12} → {viral_rate:>6.1%} ({viral_count}/{len(cat_df)})")
        
        return rules
    
    def analyze_channel_features(self, df):
        """分析頻道特徵規律"""
        rules = []
        total = len(df)
        
        print(f"\n{'='*70}")
        print("📺 頻道特徵分析")
        print(f"{'='*70}\n")
        
        # 1. 頻道規模影響
        print("👥 頻道規模爆款率:")
        size_order = ['Micro', 'Small', 'Medium', 'Large', 'Mega']
        
        for size in size_order:
            size_df = df[df['channel_size'] == size]
            if len(size_df) >= 5:
                viral_count = len(size_df[size_df['is_viral'] == True])
                viral_rate = viral_count / len(size_df)
                
                size_labels = {
                    'Micro': '微型(<1K)',
                    'Small': '小型(1K-10K)',
                    'Medium': '中型(10K-100K)',
                    'Large': '大型(100K-1M)',
                    'Mega': '超大型(>1M)'
                }
                
                print(f"  {size_labels[size]:20} → {viral_rate:>6.1%} ({viral_count}/{len(size_df)})")
                
                if viral_rate > 0.3:
                    rules.append({
                        'type': 'channel_size',
                        'condition': f"頻道規模: {size_labels[size]}",
                        'viral_rate': viral_rate,
                        'sample_size': len(size_df),
                        'confidence': len(size_df) / total
                    })
        
        # 2. 頻道年齡分析
        print("\n⏰ 頻道年齡爆款率:")
        df_with_age = df[df['channel_age_years'].notna()]
        
        if len(df_with_age) >= 20:
            df_with_age['age_category'] = pd.cut(df_with_age['channel_age_years'],
                                                 bins=[0, 1, 3, 5, 10, 100],
                                                 labels=['新手(<1年)', '成長期(1-3年)', 
                                                        '成熟期(3-5年)', '資深(5-10年)', '元老(>10年)'])
            
            for cat in ['新手(<1年)', '成長期(1-3年)', '成熟期(3-5年)', '資深(5-10年)', '元老(>10年)']:
                cat_df = df_with_age[df_with_age['age_category'] == cat]
                if len(cat_df) >= 5:
                    viral_count = len(cat_df[cat_df['is_viral'] == True])
                    viral_rate = viral_count / len(cat_df)
                    print(f"  {cat:15} → {viral_rate:>6.1%} ({viral_count}/{len(cat_df)})")
                    
                    if viral_rate > 0.3:
                        rules.append({
                            'type': 'channel_age',
                            'condition': f"頻道年齡: {cat}",
                            'viral_rate': viral_rate,
                            'sample_size': len(cat_df),
                            'confidence': len(cat_df) / total
                        })
        
        # 3. 頻道平均表現
        print("\n📊 頻道平均每片觀看數:")
        df_with_avg = df[df['channel_avg_views_per_video'] > 0]
        
        if len(df_with_avg) >= 20:
            df_with_avg['avg_views_category'] = pd.cut(df_with_avg['channel_avg_views_per_video'],
                                                       bins=[0, 1000, 10000, 100000, 1000000, np.inf],
                                                       labels=['低(<1K)', '中低(1K-10K)', 
                                                              '中等(10K-100K)', '高(100K-1M)', '極高(>1M)'])
            
            for cat in ['低(<1K)', '中低(1K-10K)', '中等(10K-100K)', '高(100K-1M)', '極高(>1M)']:
                cat_df = df_with_avg[df_with_avg['avg_views_category'] == cat]
                if len(cat_df) >= 5:
                    viral_count = len(cat_df[cat_df['is_viral'] == True])
                    viral_rate = viral_count / len(cat_df)
                    print(f"  {cat:15} → {viral_rate:>6.1%} ({viral_count}/{len(cat_df)})")
        
        return rules
    
    def analyze_tag_features(self, df):
        """分析標籤特徵"""
        rules = []
        total = len(df)
        
        print(f"\n{'='*70}")
        print("🏷️  標籤特徵分析")
        print(f"{'='*70}\n")
        
        print("📊 標籤數量爆款率:")
        df['tag_category'] = pd.cut(df['tag_count'],
                                   bins=[-1, 0, 5, 10, 20, 1000],
                                   labels=['無標籤', '少(1-5)', '中等(6-10)', '多(11-20)', '極多(>20)'])
        
        for cat in ['無標籤', '少(1-5)', '中等(6-10)', '多(11-20)', '極多(>20)']:
            cat_df = df[df['tag_category'] == cat]
            if len(cat_df) >= 5:
                viral_count = len(cat_df[cat_df['is_viral'] == True])
                viral_rate = viral_count / len(cat_df)
                print(f"  {cat:12} → {viral_rate:>6.1%} ({viral_count}/{len(cat_df)})")
                
                if viral_rate > 0.3 and len(cat_df) >= 10:
                    rules.append({
                        'type': 'tag_count',
                        'condition': f"標籤數量: {cat}",
                        'viral_rate': viral_rate,
                        'sample_size': len(cat_df),
                        'confidence': len(cat_df) / total
                    })
        
        return rules
    
    def discover_advanced_combo_rules(self, df):
        """發現進階組合規則"""
        rules = []
        total = len(df)
        
        print(f"\n{'='*70}")
        print("🔀 進階組合規律分析")
        print(f"{'='*70}\n")
        
        # 1. 頻道規模 × 類別
        print("📺 頻道規模 × 類別:")
        for size in ['Small', 'Medium', 'Large', 'Mega']:
            for cat in df['category_name'].unique():
                combo_df = df[(df['channel_size'] == size) & (df['category_name'] == cat)]
                
                if len(combo_df) >= 10:
                    viral_count = len(combo_df[combo_df['is_viral'] == True])
                    viral_rate = viral_count / len(combo_df)
                    
                    if viral_rate > 0.5:
                        print(f"  {size:10} × {cat:20} → {viral_rate:>6.1%} ({viral_count}/{len(combo_df)})")
                        
                        rules.append({
                            'type': 'advanced_combo',
                            'condition': f"頻道{size} × {cat}",
                            'viral_rate': viral_rate,
                            'sample_size': len(combo_df),
                            'confidence': len(combo_df) / total
                        })
        
        # 2. 標題特徵 × 24h觀看數
        print("\n📝 標題有數字 × 24h觀看數:")
        thresholds = [5000, 10000, 20000]
        
        for threshold in thresholds:
            has_number = df[(df['title_has_number'] == True) & (df['views_24h'] > threshold)]
            
            if len(has_number) >= 5:
                viral_count = len(has_number[has_number['is_viral'] == True])
                viral_rate = viral_count / len(has_number)
                
                if viral_rate > 0.6:
                    print(f"  標題有數字 + 24h>{threshold:>6,} → {viral_rate:>6.1%} ({viral_count}/{len(has_number)})")
                    
                    rules.append({
                        'type': 'advanced_combo',
                        'condition': f"標題有數字 + 24h觀看>{threshold:,}",
                        'viral_rate': viral_rate,
                        'sample_size': len(has_number),
                        'confidence': len(has_number) / total
                    })
        
        # 3. 頻道規模 × 成長速度
        print("\n🚀 頻道規模 × 早期成長速度:")
        df_with_72h = df[df['views_72h'] > 0].copy()
        
        if len(df_with_72h) > 20:
            df_with_72h['growth_24_to_72'] = (df_with_72h['views_72h'] - df_with_72h['views_24h']) / df_with_72h['views_24h']
            
            for size in ['Medium', 'Large', 'Mega']:
                high_growth = df_with_72h[(df_with_72h['channel_size'] == size) & 
                                         (df_with_72h['growth_24_to_72'] > 2.0)]
                
                if len(high_growth) >= 5:
                    viral_count = len(high_growth[high_growth['is_viral'] == True])
                    viral_rate = viral_count / len(high_growth)
                    
                    if viral_rate > 0.5:
                        print(f"  {size:10} + 成長>2x → {viral_rate:>6.1%} ({viral_count}/{len(high_growth)})")
                        
                        rules.append({
                            'type': 'advanced_combo',
                            'condition': f"頻道{size} + 早期高成長",
                            'viral_rate': viral_rate,
                            'sample_size': len(high_growth),
                            'confidence': len(high_growth) / total
                        })
        
        return rules
    
    def generate_prediction_rules(self, rules):
        """生成可執行的預測規則"""
        sorted_rules = sorted(rules, 
                            key=lambda x: (x['viral_rate'], x['sample_size']), 
                            reverse=True)
        
        print(f"\n{'='*70}")
        print(f"🎯 發現的預測規則（按準確度排序）")
        print(f"{'='*70}\n")
        
        for i, rule in enumerate(sorted_rules[:20], 1):
            print(f"{i:2}. 【{rule['type']:18}】{rule['condition']}")
            print(f"    → 爆紅機率: {rule['viral_rate']:.1%}")
            print(f"    → 樣本數: {rule['sample_size']} (信心度: {rule['confidence']:.1%})")
            
            if 'difference' in rule:
                print(f"    → 效果提升: {rule['difference']:+.1%}")
            
            print()
        
        return sorted_rules
    
    def save_rules(self, rules, filename='viral_predictor_rules.json'):
        """保存發現的規則"""
        output = {
            'version': '2.0',
            'total_rules': len(rules),
            'discovery_time': pd.Timestamp.now().isoformat(),
            'rules': rules
        }
        
        with open(filename, 'w', encoding='utf-8') as f:
            json.dump(output, f, ensure_ascii=False, indent=2)
        
        print(f"✅ 規則已保存至: {filename}")
    
    def run_analysis(self):
        """執行完整分析"""
        print("="*70)
        print("viral_predictor.py - YouTube 爆款規律挖掘系統 V2.0")
        print("新增：標題、頻道、標籤特徵分析")
        print("="*70)
        
        print("\n📂 載入所有追蹤數據...")
        videos = self.load_all_tracking_data()
        
        if len(videos) == 0:
            print("❌ 沒有找到完整的追蹤數據")
            return
        
        print(f"✓ 載入 {len(videos)} 個完整追蹤的影片")
        
        df = self.prepare_dataset(videos)
        print(f"✓ 有效樣本: {len(df)} 個")
        
        if len(df) < 30:
            print("\n⚠️  警告：樣本數較少，發現的規律可能不夠可靠")
            print("   建議累積至少 100+ 個完整樣本後再進行分析\n")
        
        # 各項分析
        all_rules = []
        
        # 標題分析
        title_rules = self.analyze_title_features(df)
        all_rules.extend(title_rules)
        
        # 頻道分析
        channel_rules = self.analyze_channel_features(df)
        all_rules.extend(channel_rules)
        
        # 標籤分析
        tag_rules = self.analyze_tag_features(df)
        all_rules.extend(tag_rules)
        
        # 進階組合規則
        combo_rules = self.discover_advanced_combo_rules(df)
        all_rules.extend(combo_rules)
        
        # 生成最終規則
        final_rules = self.generate_prediction_rules(all_rules)
        
        # 保存規則
        self.save_rules(final_rules)
        
        # 總結
        print(f"\n{'='*70}")
        print(f"📋 分析總結")
        print(f"{'='*70}")
        print(f"總樣本數: {len(df)}")
        print(f"爆款影片: {len(df[df['is_viral']==True])} ({len(df[df['is_viral']==True])/len(df):.1%})")
        print(f"發現規則: {len(all_rules)} 條")
        print(f"高價值規則: {len([r for r in all_rules if r['viral_rate'] > 0.6])} 條 (>60%準確率)")
        print(f"{'='*70}\n")


def main():
    miner = PatternMinerV2()
    miner.run_analysis()


if __name__ == "__main__":
    main()