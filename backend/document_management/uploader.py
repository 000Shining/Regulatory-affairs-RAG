import os
import uuid
import shutil
from datetime import datetime
from werkzeug.utils import secure_filename
import fitz  # PyMuPDF
from docx import Document
from langdetect import detect
from PIL import Image
import io
from paddleocr import PaddleOCR
from pymongo import MongoClient
from config.config import Config

class DocumentUploader:
    def __init__(self):
        self.config = Config()
        self.client = MongoClient(self.config.MONGODB_URI)
        self.db = self.client[self.config.DB_NAME]
        self.ocr = PaddleOCR(use_angle_cls=True, lang='en')
        
    def allowed_file(self, filename):
        """Check if file extension is allowed"""
        return '.' in filename and \
               filename.rsplit('.', 1)[1].lower() in self.config.ALLOWED_EXTENSIONS
    
    def detect_language(self, text_sample):
        """Detect document language"""
        try:
            detected = detect(text_sample[:1000])  # Use first 1000 chars
            language_map = {
                'en': 'english',
                'zh-cn': 'chinese',
                'zh-tw': 'chinese',
                'pt': 'portuguese',
                'ja': 'japanese'
            }
            return language_map.get(detected, 'english')
        except:
            return 'english'
    
    def extract_pdf_content(self, file_path):
        """Extract text and images from PDF"""
        doc = fitz.open(file_path)
        content = {
            'text': '',
            'images': [],
            'page_count': len(doc)
        }
        
        for page_num in range(len(doc)):
            page = doc[page_num]
            
            # Extract text
            text = page.get_text()
            content['text'] += f"\n--- Page {page_num + 1} ---\n{text}"
            
            # Extract images
            image_list = page.get_images()
            for img_index, img in enumerate(image_list):
                try:
                    xref = img[0]
                    base_image = doc.extract_image(xref)
                    image_bytes = base_image["image"]
                    
                    # Save image temporarily for OCR
                    img_path = f"/tmp/temp_img_{uuid.uuid4().hex}.png"
                    with open(img_path, "wb") as img_file:
                        img_file.write(image_bytes)
                    
                    # Perform OCR on image
                    ocr_result = self.ocr.ocr(img_path, cls=True)
                    ocr_text = ""
                    if ocr_result and ocr_result[0]:
                        for line in ocr_result[0]:
                            ocr_text += line[1][0] + "\n"
                    
                    content['images'].append({
                        'page_number': page_num + 1,
                        'image_index': img_index,
                        'ocr_text': ocr_text
                    })
                    
                    # Clean up temp file
                    os.remove(img_path)
                except Exception as e:
                    print(f"Error processing image: {e}")
        
        doc.close()
        return content
    
    def extract_docx_content(self, file_path):
        """Extract text and images from DOCX"""
        doc = Document(file_path)
        content = {
            'text': '',
            'images': [],
            'page_count': len(doc.paragraphs)
        }
        
        # Extract text
        for para in doc.paragraphs:
            content['text'] += para.text + "\n"
        
        # Extract images from document
        for rel in doc.part.rels.values():
            if "image" in rel.target_ref:
                try:
                    image = rel.target_part.blob
                    img_path = f"/tmp/temp_img_{uuid.uuid4().hex}.png"
                    with open(img_path, "wb") as img_file:
                        img_file.write(image)
                    
                    # Perform OCR
                    ocr_result = self.ocr.ocr(img_path, cls=True)
                    ocr_text = ""
                    if ocr_result and ocr_result[0]:
                        for line in ocr_result[0]:
                            ocr_text += line[1][0] + "\n"
                    
                    content['images'].append({
                        'ocr_text': ocr_text
                    })
                    
                    os.remove(img_path)
                except Exception as e:
                    print(f"Error processing DOCX image: {e}")
        
        return content

    def _sanitize_filename(self, filename):
        """确保文件名符合要求：仅限数字、字母、.、_、-，最大128字符"""
        import re
        if not filename:
            return ""
        # 移除非允许字符（但保留扩展名中的点）
        sanitized = re.sub(r'[^A-Za-z0-9._-]', '', filename)
        # 限制长度
        if len(sanitized) > 128:
            sanitized = sanitized[:128]
        return sanitized

    def _parse_date(self, date_str):
        """解析日期字符串"""
        if not date_str:
            return None
        try:
            if '/' in date_str:
                return datetime.strptime(date_str, '%Y/%m/%d')
            else:
                return datetime.strptime(date_str, '%Y-%m-%d')
        except ValueError:
            print(f"Warning: Invalid date format: {date_str}")
            return None

    def _validate_and_process_tags(self, tags_input):
        """验证和处理标签"""
        tags = []
        if not tags_input:
            return tags
            
        # 处理标签输入
        if isinstance(tags_input, str):
            tag_list = [tag.strip() for tag in tags_input.split(',') if tag.strip()]
        elif isinstance(tags_input, list):
            tag_list = tags_input
        else:
            return tags
        
        # 验证每个标签
        for tag in tag_list:
            if len(tag) > 32:
                print(f"Tag too long: {tag}")
                continue
                
            # 验证标签格式：仅限数字和字母
            import re
            if not re.match(r'^[A-Za-z0-9]+$', tag):
                print(f"Invalid tag format: {tag}")
                continue
                
            tags.append(tag)
            
            # 添加到标签列表（如果不存在）
            self._add_tag_to_list(tag)
        
        return tags[:8]  # 最多8个标签

    def _add_tag_to_list(self, tag):
        """添加标签到全局标签列表"""
        try:
            # 检查标签是否已存在
            existing_tag = self.db.tags.find_one({'name': tag})
            if not existing_tag:
                self.db.tags.insert_one({
                    'name': tag,
                    'usage_count': 1,
                    'created_at': datetime.now()
                })
            else:
                # 更新使用计数
                self.db.tags.update_one(
                    {'name': tag},
                    {'$inc': {'usage_count': 1}}
                )
        except Exception as e:
            print(f"Error adding tag to list: {e}")
    
    def upload_document(self, file, metadata):
        """Main upload function"""
        try:
            if not self.allowed_file(file.filename):
                return {'status': 'error', 'message': 'File type not allowed'}
            
            # 使用用户提供的文件名（包含扩展名）
            user_file_name = metadata.get('file_name', '').strip()
            if user_file_name:
                # 用户输入的文件名可能包含扩展名，我们保留它
                file_name_with_ext = self._sanitize_filename(user_file_name)
            else:
                # 使用原始文件名
                file_name_with_ext = secure_filename(file.filename)
                file_name_with_ext = self._sanitize_filename(file_name_with_ext)
            
            # 如果文件名为空，使用UUID作为后备
            if not file_name_with_ext:
                file_extension = file.filename.rsplit('.', 1)[1].lower()
                file_name_with_ext = f"{uuid.uuid4().hex}.{file_extension}"
            
            # 确保文件名有正确的扩展名
            original_extension = file.filename.rsplit('.', 1)[1].lower()
            if not file_name_with_ext.endswith(f'.{original_extension}'):
                file_name_with_ext = f"{file_name_with_ext}.{original_extension}"
            
            # Save file to UPLOAD_FOLDER
            upload_path = os.path.join(self.config.UPLOAD_FOLDER, file_name_with_ext)
            file.save(upload_path)
            
            # Also copy to PDF folder for web access (if PDF)
            if original_extension == 'pdf':
                pdf_path = os.path.join(self.config.PDF_FOLDER, file_name_with_ext)
                shutil.copy(upload_path, pdf_path)
            
            # Extract content based on file type
            if original_extension == 'pdf':
                content = self.extract_pdf_content(upload_path)
            elif original_extension in ['docx', 'doc']:
                content = self.extract_docx_content(upload_path)
            else:
                # 对于其他文件类型（txt, xlsx等），只提取基本信息
                content = {
                    'text': 'Content extraction not supported for this file type',
                    'images': [],
                    'page_count': 1
                }
                # 对于txt文件，尝试读取内容
                if original_extension == 'txt':
                    try:
                        with open(upload_path, 'r', encoding='utf-8') as f:
                            content['text'] = f.read()
                    except:
                        content['text'] = 'Could not read text content'
            
            # Detect language
            detected_language = self.detect_language(content['text'])
            
            # Handle effective_date conversion safely
            effective_date = self._parse_date(metadata.get('effective_date'))
            
            # Handle tags with validation
            tags = self._validate_and_process_tags(metadata.get('tags'))
            
            # Prepare document data
            document_data = {
                'filename': file_name_with_ext,
                'file_name': file_name_with_ext,  # 用户输入的文件名（包含扩展名）
                'original_name': file.filename,
                'file_path': upload_path,
                'file_size': os.path.getsize(upload_path),
                'file_format': original_extension,
                'upload_time': datetime.now(),
                'update_time': datetime.now(),  # 新增：更新时间
                'country': metadata.get('country'),
                'document_type': metadata.get('document_type'),
                'regulation_id': metadata.get('regulation_id'),
                'issuing_authority': metadata.get('issuing_authority'),
                'effective_date': effective_date,
                'version': metadata.get('version', ''),
                'language': detected_language,
                'content_text': content['text'],
                'extracted_images': content['images'],
                'page_count': content['page_count'],
                'processing_status': 'completed',
                'last_updated': datetime.now(),
                'collection': metadata.get('collection'),
                'tags': tags,
                'display_name': metadata.get('display_name', file.filename),
                'status': metadata.get('status', 'Draft')  # 新增：状态字段
            }
            
            # Insert into database
            result = self.db.documents.insert_one(document_data)
            
            # 更新集合文档计数
            if metadata.get('collection'):
                self._update_collection_count(metadata.get('collection'))
            
            return {
                'status': 'success',
                'doc_id': str(result.inserted_id),
                'filename': file_name_with_ext,
                'file_name': file_name_with_ext,
                'language': detected_language,
                'collection': metadata.get('collection'),
                'status': metadata.get('status', 'Draft')
            }
            
        except Exception as e:
            return {'status': 'error', 'message': str(e)}
    
    def _update_collection_count(self, collection_name):
        """更新集合文档计数"""
        try:
            collection_doc = self.db.collections.find_one({'name': collection_name})
            if collection_doc:
                document_count = self.db.documents.count_documents({'collection': collection_name})
                self.db.collections.update_one(
                    {'name': collection_name},
                    {'$set': {'document_count': document_count}}
                )
        except Exception as e:
            print(f"Error updating collection count: {e}")