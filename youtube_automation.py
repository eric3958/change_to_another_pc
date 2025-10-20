import os
import time
import logging
import subprocess
import sys
import re
from watchdog.observers import Observer
from watchdog.events import FileSystemEventHandler
from pathlib import Path
from google_drive_uploader_oauth import GoogleDriveUploaderOAuth


# 設定日誌
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('automation.log'),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)

class CSVProcessor(FileSystemEventHandler):
    def __init__(self, watch_folder, python_filter_script, ai_analysis_script, 
                 credentials_path, drive_folder_id):
        self.watch_folder = watch_folder
        self.python_filter_script = python_filter_script
        self.ai_analysis_script = ai_analysis_script
        self.processed_files = set()
        
        # 初始化 Google Drive 上傳器
        self.drive_uploader = GoogleDriveUploaderOAuth(
            "/Users/wenjianhong/Documents/youtube_scraper/credentials/oauth_credentials.json",
            "/Users/wenjianhong/Documents/youtube_scraper/credentials/oauth_token.pickle", 
            drive_folder_id
            )       
        logger.info("Google Drive 上傳器初始化完成")
        
    def on_created(self, event):
        """新文件創建 - YouTube API場景，需要等待數據寫入"""
        if self._should_skip_file(event):
            return
            
        file_path = event.src_path
        if file_path in self.processed_files:
            return
            
        self.processed_files.add(file_path)
        logger.info(f"檢測到新建CSV文件: {file_path}")
        logger.info("等待5分鐘讓YouTube API完成數據寫入...")
        
        time.sleep(300)  # 5分鐘
        
        logger.info("開始處理...")
        self._process_file(file_path)
    
    def on_modified(self, event):
        """文件修改 - 複製貼上場景，短暫等待即可"""
        if self._should_skip_file(event):
            return
            
        file_path = event.src_path
        if file_path in self.processed_files:
            return
            
        self.processed_files.add(file_path)
        logger.info(f"檢測到修改CSV文件: {file_path}")
        
        time.sleep(2)  # 2秒
        
        self._process_file(file_path)
    
    def on_moved(self, event):
        """檔案重命名事件 - 處理從 .tmp 改為 .csv 的情況"""
        if event.is_directory:
            return
            
        # 檢查是否是從 .tmp 改為 .csv
        if (event.src_path.endswith('.tmp') and 
            event.dest_path.endswith('.csv')):
            
            logger.info(f"檢測到檔案重命名: {os.path.basename(event.src_path)} → {os.path.basename(event.dest_path)}")
            
            # 檢查是否已處理過
            if event.dest_path in self.processed_files:
                logger.info(f"檔案 {event.dest_path} 已處理過，跳過")
                return
                
            self.processed_files.add(event.dest_path)
            
            # 短暫等待確保檔案完全寫入完成
            logger.info("等待2秒確保檔案寫入完成...")
            time.sleep(2)
            
            logger.info("開始處理重命名後的CSV檔案...")
            self._process_file(event.dest_path)
        
        # 也檢查其他可能的重命名情況（例如直接重命名 CSV 檔案）
        elif (not event.src_path.endswith('.csv') and 
              event.dest_path.endswith('.csv') and
              not self._should_skip_renamed_file(event.dest_path)):
            
            logger.info(f"檢測到檔案重命名為CSV: {os.path.basename(event.dest_path)}")
            
            if event.dest_path in self.processed_files:
                return
                
            self.processed_files.add(event.dest_path)
            time.sleep(2)
            self._process_file(event.dest_path)
    
    def _should_skip_file(self, event):
        """判斷是否應該跳過處理的文件"""
        if event.is_directory or not event.src_path.endswith('.csv'):
            return True
            
        filename = os.path.basename(event.src_path)
        
        # 跳過系統文件和已處理的文件
        skip_patterns = [
            '.DS_Store', 
            'filtered_',  # 舊的命名格式
            '_english.csv', 
            '_non_english.csv',
            'automation.log'  # 日誌文件
        ]
        return any(pattern in filename for pattern in skip_patterns)
    
    def _should_skip_renamed_file(self, file_path):
        """判斷重命名的檔案是否應該跳過"""
        filename = os.path.basename(file_path)
        
        skip_patterns = [
            '.DS_Store', 
            'filtered_',
            '_english.csv', 
            '_non_english.csv',
            'automation.log'
        ]
        return any(pattern in filename for pattern in skip_patterns)
    
    def _extract_date_from_filename(self, filename):
        """從檔案名稱中提取日期"""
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
    
    def _process_file(self, file_path):
        """執行完整處理流程"""
        try:
            logger.info(f"開始處理文件: {file_path}")
            
            # 步驟1: Python filter
            filtered_file = self._run_filter(file_path)
            if not filtered_file:
                logger.error("Filter處理失敗")
                return
            
            # 步驟2: AI分析
            success = self._run_ai_analysis(filtered_file)
            if success:
                logger.info("AI分析完成，開始上傳到 Google Drive...")
                
                # 步驟3: 上傳到 Google Drive
                self._upload_to_google_drive(filtered_file)
                
                logger.info("處理完成，檢查good_bad_data資料夾和Google Drive查看結果")
            else:
                logger.error("AI分析失敗")
                
        except Exception as e:
            logger.error(f"處理文件時發生錯誤: {e}")
    
    def _upload_to_google_drive(self, filtered_file):
        """上傳分析結果到 Google Drive"""
        try:
            # 從檔案名稱提取目標日期
            target_date = self._extract_date_from_filename(filtered_file)
            logger.info(f"準備上傳日期 {target_date} 的分析結果")
            
            # 設定資料夾路徑
            base_dir = Path(self.python_filter_script).parent
            graded_data_folder = base_dir / "graded_data"
            good_bad_data_folder = base_dir / "good_bad_data"
            
            # 執行上傳
            success = self.drive_uploader.upload_analysis_results(
                str(graded_data_folder),
                str(good_bad_data_folder),
                target_date
            )
            
            if success:
                logger.info("🎉 Google Drive 上傳完成！")
            else:
                logger.error("❌ Google Drive 上傳失敗")
                
        except Exception as e:
            logger.error(f"Google Drive 上傳過程中發生錯誤: {e}")
    
    def _run_filter(self, input_file):
        """執行Python filter"""
        try:
            # 從輸入檔案名稱提取日期
            extracted_date = self._extract_date_from_filename(input_file)
            logger.info(f"從檔案名稱提取的日期: {extracted_date}")
            
            script_dir = Path(self.python_filter_script).parent
            graded_data_dir = script_dir / "graded_data"
            graded_data_dir.mkdir(exist_ok=True)
            
            # 預期的輸出檔案路徑（基於新的命名規則）
            expected_english_file = graded_data_dir / f"{extracted_date}_english.csv"
            expected_non_english_file = graded_data_dir / f"{extracted_date}_non_english.csv"
            
            logger.info(f"預期的英文檔案: {expected_english_file}")
            logger.info(f"預期的非英文檔案: {expected_non_english_file}")
            
            # 檢查是否已經存在處理過的檔案
            if expected_english_file.exists():
                logger.info(f"發現已存在的英文檔案: {expected_english_file}")
                user_input = input(f"檔案 {expected_english_file.name} 已存在，是否覆蓋? (y/n): ")
                if user_input.lower() != 'y':
                    logger.info("使用現有檔案")
                    return str(expected_english_file)
            
            # 執行 filter 腳本
            cmd = [sys.executable, self.python_filter_script, input_file]
            logger.info(f"執行Filter命令: {' '.join(cmd)}")
            logger.info(f"工作目錄: {script_dir}")
            
            result = subprocess.run(
                cmd, 
                cwd=script_dir, 
                capture_output=True, 
                text=True, 
                timeout=600,
                encoding='utf-8'
            )
            
            logger.info(f"Filter返回碼: {result.returncode}")
            
            if result.stdout:
                logger.info(f"Filter輸出:\n{result.stdout}")
            
            if result.stderr:
                logger.warning(f"Filter錯誤輸出:\n{result.stderr}")
            
            if result.returncode == 0:
                # 檢查英文檔案是否存在
                if expected_english_file.exists():
                    file_size = expected_english_file.stat().st_size
                    logger.info(f"Filter完成，找到英文檔案: {expected_english_file} (大小: {file_size} bytes)")
                    return str(expected_english_file)
                else:
                    # 如果預期檔案不存在，搜尋可能的檔案
                    logger.warning(f"預期的英文檔案不存在: {expected_english_file}")
                    
                    # 搜尋所有可能的英文檔案
                    possible_patterns = [
                        f"*{extracted_date}*english.csv",
                        f"{extracted_date}_english.csv",
                        f"*english.csv"
                    ]
                    
                    for pattern in possible_patterns:
                        possible_files = list(graded_data_dir.glob(pattern))
                        if possible_files:
                            # 按修改時間排序，取最新的
                            latest_file = max(possible_files, key=lambda f: f.stat().st_mtime)
                            logger.info(f"找到可能的英文檔案: {latest_file}")
                            return str(latest_file)
                    
                    # 列出 graded_data 目錄中的所有檔案供除錯
                    all_files = list(graded_data_dir.glob("*.csv"))
                    logger.warning(f"graded_data 目錄中的所有CSV檔案: {[f.name for f in all_files]}")
            else:
                logger.error(f"Filter執行失敗，返回碼: {result.returncode}")
                if result.stderr:
                    logger.error(f"Filter錯誤詳情: {result.stderr}")
            
            return None
            
        except subprocess.TimeoutExpired:
            logger.error("Filter執行超時 (10分鐘)")
            return None
        except Exception as e:
            logger.error(f"Filter執行錯誤: {e}")
            return None
    
    def _run_ai_analysis(self, filtered_file):
        """執行AI分析"""
        try:
            script_dir = Path(self.ai_analysis_script).parent
            
            logger.info(f"準備執行AI分析，輸入檔案: {filtered_file}")
            
            # 檢查輸入檔案是否存在
            if not os.path.exists(filtered_file):
                logger.error(f"AI分析輸入檔案不存在: {filtered_file}")
                return False
            
            file_size = os.path.getsize(filtered_file)
            logger.info(f"輸入檔案大小: {file_size} bytes")
            
            cmd = [sys.executable, self.ai_analysis_script, filtered_file]
            logger.info(f"執行AI分析命令: {' '.join(cmd)}")
            logger.info(f"AI分析工作目錄: {script_dir}")
            
            result = subprocess.run(
                cmd, 
                cwd=script_dir, 
                capture_output=True, 
                text=True, 
                timeout=1800,  # 30分鐘超時
                encoding='utf-8'
            )
            
            logger.info(f"AI分析返回碼: {result.returncode}")
            
            if result.stdout:
                logger.info(f"AI分析輸出:\n{result.stdout}")
            
            if result.stderr:
                logger.warning(f"AI分析錯誤輸出:\n{result.stderr}")
            
            if result.returncode == 0:
                logger.info("AI分析完成")
                return True
            else:
                logger.error(f"AI分析失敗，返回碼: {result.returncode}")
                return False
                
        except subprocess.TimeoutExpired:
            logger.error("AI分析執行超時 (30分鐘)")
            return False
        except Exception as e:
            logger.error(f"AI分析錯誤: {e}")
            return False

    def manual_process(self, file_path):
        """手動處理指定檔案"""
        if not os.path.exists(file_path):
            logger.error(f"檔案不存在: {file_path}")
            return False
            
        if not file_path.endswith('.csv'):
            logger.error("只能處理 CSV 檔案")
            return False
            
        logger.info(f"手動處理檔案: {file_path}")
        
        # 避免重複處理
        if file_path in self.processed_files:
            logger.info(f"檔案已處理過: {file_path}")
            return True
            
        self.processed_files.add(file_path)
        self._process_file(file_path)
        return True

def validate_paths(paths_config):
    """驗證所有路徑是否存在"""
    all_valid = True
    
    for path, name in paths_config:
        if not os.path.exists(path):
            logger.error(f"{name}不存在: {path}")
            all_valid = False
        else:
            logger.info(f"✓ {name}: {path}")
    
    return all_valid

def main():
    """主程序"""
    logger.info("=" * 60)
    logger.info("YouTube 自動化處理系統啟動")
    logger.info("=" * 60)
    
    # 路徑配置
    WATCH_FOLDER = "/Users/wenjianhong/Documents/youtube_scraper/video_data"
    PYTHON_FILTER_SCRIPT = "/Users/wenjianhong/Documents/youtube_scraper/en_filter_grade.py"
    AI_ANALYSIS_SCRIPT = "/Users/wenjianhong/Documents/youtube_scraper/geminiAI.py"
    
    # Google Drive 配置
    CREDENTIALS_PATH = "/Users/wenjianhong/Documents/youtube_scraper/credentials/youtube-drive-472216-3829949ae36b.json"
    DRIVE_FOLDER_ID = "1yLEpZWhrW03FeRPHzmDQ2YcfK5rKOTCK"
    
    # 檢查是否為手動處理模式
    if len(sys.argv) > 1 and sys.argv[1] == "process":
        if len(sys.argv) > 2:
            file_path = sys.argv[2]
            logger.info(f"手動處理模式，處理檔案: {file_path}")
            
            # 創建處理器並手動處理
            handler = CSVProcessor(
                WATCH_FOLDER, 
                PYTHON_FILTER_SCRIPT, 
                AI_ANALYSIS_SCRIPT,
                CREDENTIALS_PATH,
                DRIVE_FOLDER_ID
            )
            
            success = handler.manual_process(file_path)
            if success:
                logger.info("手動處理完成")
            else:
                logger.error("手動處理失敗")
            return
        else:
            print("用法: python automation.py process <csv_file_path>")
            return
    
    # 檢查路徑存在
    paths_config = [
        (WATCH_FOLDER, "監控資料夾"),
        (PYTHON_FILTER_SCRIPT, "Filter腳本"),
        (AI_ANALYSIS_SCRIPT, "AI分析腳本"),
        (CREDENTIALS_PATH, "Google Drive 憑證檔案")
    ]
    
    logger.info("檢查系統路徑...")
    if not validate_paths(paths_config):
        logger.error("路徑驗證失敗，程序退出")
        return
    
    # 顯示配置資訊
    logger.info("系統配置:")
    logger.info(f"  監控資料夾: {WATCH_FOLDER}")
    logger.info(f"  Filter腳本: {PYTHON_FILTER_SCRIPT}")
    logger.info(f"  AI分析腳本: {AI_ANALYSIS_SCRIPT}")
    logger.info(f"  Google Drive 憑證: {CREDENTIALS_PATH}")
    logger.info(f"  Google Drive 目標資料夾 ID: {DRIVE_FOLDER_ID}")
    logger.info(f"  輸出檔案格式: YYYY-MM-DD_english.csv 和 YYYY-MM-DD_non_english.csv")
    
    # 創建處理器和觀察者
    handler = CSVProcessor(
        WATCH_FOLDER, 
        PYTHON_FILTER_SCRIPT, 
        AI_ANALYSIS_SCRIPT,
        CREDENTIALS_PATH,
        DRIVE_FOLDER_ID
    )
    observer = Observer()
    observer.schedule(handler, WATCH_FOLDER, recursive=False)
    
    # 啟動監控
    observer.start()
    logger.info("=" * 60)
    logger.info(f"開始監控資料夾: {WATCH_FOLDER}")
    logger.info("處理規則:")
    logger.info("  ● YouTube API新文件: 等待5分鐘後處理")
    logger.info("  ● 手動複製文件: 等待2秒後處理")
    logger.info("  ● 檔案重命名(.tmp→.csv): 等待2秒後處理")
    logger.info("  ● 跳過已處理的檔案 (_english.csv, _non_english.csv)")
    logger.info("  ● AI分析完成後自動上傳到 Google Drive")
    logger.info("控制:")
    logger.info("  ● 按 Ctrl+C 停止監控")
    logger.info("  ● 手動處理: python automation.py process <檔案路徑>")
    logger.info("=" * 60)
    
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        logger.info("\n收到停止信號，正在關閉監控...")
        observer.stop()
        logger.info("監控已停止")
    except Exception as e:
        logger.error(f"系統錯誤: {e}")
        observer.stop()
    
    observer.join()
    logger.info("YouTube 自動化處理系統已退出")

if __name__ == "__main__":
    main()