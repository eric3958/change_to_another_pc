import os
import logging
from pathlib import Path
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import Flow
from google.auth.transport.requests import Request
import pickle
import re

logger = logging.getLogger(__name__)

class GoogleDriveUploaderOAuth:
    def __init__(self, credentials_path, token_path, parent_folder_id):
        """
        初始化 Google Drive OAuth 上傳器
        
        Args:
            credentials_path (str): OAuth 客戶端憑證 JSON 檔案路徑
            token_path (str): 儲存 OAuth token 的路徑
            parent_folder_id (str): Google Drive 父資料夾 ID
        """
        self.credentials_path = credentials_path
        self.token_path = token_path
        self.parent_folder_id = parent_folder_id
        self.service = None
        self.creds = None
        self._authenticate()
    
    def _authenticate(self):
        """OAuth 2.0 認證流程"""
        SCOPES = ['https://www.googleapis.com/auth/drive']
        
        # 檢查是否已有有效的 token
        if os.path.exists(self.token_path):
            with open(self.token_path, 'rb') as token:
                self.creds = pickle.load(token)
        
        # 如果沒有有效憑證，進行 OAuth 流程
        if not self.creds or not self.creds.valid:
            if self.creds and self.creds.expired and self.creds.refresh_token:
                try:
                    self.creds.refresh(Request())
                    logger.info("OAuth token 已刷新")
                except Exception as e:
                    logger.warning(f"Token 刷新失敗: {e}")
                    self.creds = None
            
            if not self.creds:
                # 啟動 OAuth 流程
                flow = Flow.from_client_secrets_file(
                    self.credentials_path, SCOPES)
                flow.redirect_uri = 'urn:ietf:wg:oauth:2.0:oob'
                
                # 獲取授權 URL
                auth_url, _ = flow.authorization_url(prompt='consent')
                
                print("=" * 60)
                print("🔐 需要 Google Drive 授權")
                print("=" * 60)
                print("請在瀏覽器中開啟以下網址進行授權：")
                print(f"\n{auth_url}\n")
                print("授權完成後，Google 會顯示一組授權碼")
                print("請將該授權碼複製並貼到下面：")
                
                # 等待用戶輸入授權碼
                authorization_code = input("請貼上授權碼: ").strip()
                
                # 完成授權流程
                flow.fetch_token(code=authorization_code)
                self.creds = flow.credentials
                
                # 儲存 token 以供未來使用
                with open(self.token_path, 'wb') as token:
                    pickle.dump(self.creds, token)
                
                logger.info("OAuth 授權完成，token 已儲存")
        
        # 建立 Google Drive API 服務
        self.service = build('drive', 'v3', credentials=self.creds)
        logger.info("Google Drive API OAuth 認證成功")
    
    def _create_folder(self, folder_name, parent_id):
        """
        建立資料夾
        
        Args:
            folder_name (str): 資料夾名稱
            parent_id (str): 父資料夾 ID
            
        Returns:
            str: 新建資料夾的 ID
        """
        try:
            # 先檢查資料夾是否已存在
            existing_folder = self._find_folder(folder_name, parent_id)
            if existing_folder:
                logger.info(f"資料夾 '{folder_name}' 已存在，使用現有資料夾")
                return existing_folder['id']
            
            # 建立新資料夾
            file_metadata = {
                'name': folder_name,
                'mimeType': 'application/vnd.google-apps.folder',
                'parents': [parent_id]
            }
            
            folder = self.service.files().create(body=file_metadata, fields='id').execute()
            logger.info(f"成功建立資料夾: {folder_name} (ID: {folder.get('id')})")
            return folder.get('id')
            
        except Exception as e:
            logger.error(f"建立資料夾失敗: {e}")
            raise
    
    def _find_folder(self, folder_name, parent_id):
        """
        尋找指定名稱的資料夾
        
        Args:
            folder_name (str): 資料夾名稱
            parent_id (str): 父資料夾 ID
            
        Returns:
            dict or None: 資料夾資訊或 None
        """
        try:
            query = f"name='{folder_name}' and mimeType='application/vnd.google-apps.folder' and '{parent_id}' in parents and trashed=false"
            results = self.service.files().list(q=query).execute()
            items = results.get('files', [])
            return items[0] if items else None
        except Exception as e:
            logger.error(f"尋找資料夾失敗: {e}")
            return None
    
    def _upload_file(self, file_path, folder_id, file_name=None):
        """
        上傳單個檔案
        
        Args:
            file_path (str): 本地檔案路徑
            folder_id (str): 目標資料夾 ID
            file_name (str): 自訂檔案名稱，若為 None 則使用原檔名
            
        Returns:
            str: 上傳檔案的 ID
        """
        try:
            if not os.path.exists(file_path):
                logger.error(f"檔案不存在: {file_path}")
                return None
            
            file_name = file_name or os.path.basename(file_path)
            
            # 檢查檔案是否已存在
            existing_file = self._find_file(file_name, folder_id)
            if existing_file:
                logger.info(f"檔案 '{file_name}' 已存在，將會覆蓋")
                # 刪除舊檔案
                self.service.files().delete(fileId=existing_file['id']).execute()
            
            file_metadata = {
                'name': file_name,
                'parents': [folder_id]
            }
            
            media = MediaFileUpload(file_path, resumable=True)
            file = self.service.files().create(
                body=file_metadata,
                media_body=media,
                fields='id'
            ).execute()
            
            file_size = os.path.getsize(file_path)
            logger.info(f"成功上傳檔案: {file_name} ({file_size} bytes) -> ID: {file.get('id')}")
            return file.get('id')
            
        except Exception as e:
            logger.error(f"上傳檔案失敗 {file_path}: {e}")
            return None
    
    def _find_file(self, file_name, parent_id):
        """
        尋找指定名稱的檔案
        
        Args:
            file_name (str): 檔案名稱
            parent_id (str): 父資料夾 ID
            
        Returns:
            dict or None: 檔案資訊或 None
        """
        try:
            query = f"name='{file_name}' and '{parent_id}' in parents and trashed=false"
            results = self.service.files().list(q=query).execute()
            items = results.get('files', [])
            return items[0] if items else None
        except Exception as e:
            logger.error(f"尋找檔案失敗: {e}")
            return None
    
    def _upload_folder_recursive(self, local_folder_path, drive_folder_id):
        """
        遞迴上傳資料夾
        
        Args:
            local_folder_path (str): 本地資料夾路徑
            drive_folder_id (str): Google Drive 目標資料夾 ID
        """
        try:
            local_path = Path(local_folder_path)
            if not local_path.exists():
                logger.error(f"本地資料夾不存在: {local_folder_path}")
                return
            
            # 上傳當前資料夾中的所有檔案
            for file_path in local_path.iterdir():
                if file_path.is_file() and not file_path.name.startswith('.DS_Store'):
                    self._upload_file(str(file_path), drive_folder_id)
                elif file_path.is_dir():
                    # 建立子資料夾並遞迴上傳
                    sub_folder_id = self._create_folder(file_path.name, drive_folder_id)
                    if sub_folder_id:
                        self._upload_folder_recursive(str(file_path), sub_folder_id)
                        
        except Exception as e:
            logger.error(f"遞迴上傳資料夾失敗: {e}")
    
    def extract_date_from_filename(self, filename):
        """
        從檔案名稱中提取日期
        
        Args:
            filename (str): 檔案名稱
            
        Returns:
            str: 日期字串 (YYYY-MM-DD)
        """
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
    
    def upload_analysis_results(self, graded_data_folder, good_bad_data_folder, target_date):
        """
        上傳分析結果到 Google Drive
        
        Args:
            graded_data_folder (str): graded_data 資料夾路徑
            good_bad_data_folder (str): good_bad_data 資料夾路徑
            target_date (str): 目標日期 (YYYY-MM-DD)
            
        Returns:
            bool: 上傳成功與否
        """
        try:
            logger.info(f"開始上傳 {target_date} 的分析結果到 Google Drive (OAuth)")
            
            # 1. 建立日期資料夾
            date_folder_id = self._create_folder(target_date, self.parent_folder_id)
            if not date_folder_id:
                logger.error(f"建立日期資料夾失敗: {target_date}")
                return False
            
            # 2. 建立 graded_data 子資料夾
            graded_folder_id = self._create_folder('graded_data', date_folder_id)
            if not graded_folder_id:
                logger.error("建立 graded_data 資料夾失敗")
                return False
            
            # 3. 上傳 graded_data 中的英文和非英文檔案
            graded_path = Path(graded_data_folder)
            if graded_path.exists():
                english_file = graded_path / f"{target_date}_english.csv"
                non_english_file = graded_path / f"{target_date}_non_english.csv"
                
                if english_file.exists():
                    self._upload_file(str(english_file), graded_folder_id)
                else:
                    logger.warning(f"找不到英文檔案: {english_file}")
                
                if non_english_file.exists():
                    self._upload_file(str(non_english_file), graded_folder_id)
                else:
                    logger.warning(f"找不到非英文檔案: {non_english_file}")
            else:
                logger.warning(f"graded_data 資料夾不存在: {graded_data_folder}")
            
            # 4. 建立 good_bad_data 子資料夾並上傳整個資料夾
            good_bad_folder_id = self._create_folder('good_bad_data', date_folder_id)
            if not good_bad_folder_id:
                logger.error("建立 good_bad_data 資料夾失敗")
                return False
            
            if Path(good_bad_data_folder).exists():
                self._upload_folder_recursive(good_bad_data_folder, good_bad_folder_id)
            else:
                logger.warning(f"good_bad_data 資料夾不存在: {good_bad_data_folder}")
            
            logger.info(f"✅ {target_date} 的所有檔案上傳完成！")
            return True
            
        except Exception as e:
            logger.error(f"上傳分析結果失敗: {e}")
            return False