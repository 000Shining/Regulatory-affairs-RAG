import os
import uuid
import shutil
from datetime import datetime
from werkzeug.utils import secure_filename
import fitz
from docx import Document
from langdetect import detect
from paddleocr import PaddleOCR
from pymongo import MongoClient
from config.config import Config
import re

class DocumentUploader:
    def __init__(self):
        self.config = Config()
        self.client = MongoClient(self.config.MONGODB_URI)
        self.db = self.client[self.config.DB_NAME]
        self.ocr = PaddleOCR(use_angle_cls=True, lang='en')
        
    def allowed_file(self, filename):
        return '.' in filename and \
               filename.rsplit('.', 1)[1].lower() in self.config.ALLOWED_EXTENSIONS
    
    def detect_language(self, text_sample):
        try:
            detected = detect(text_sample[:1000])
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
        doc = fitz.open(file_path)
        content = {
            'text': '',
            'images': [],
            'page_count': len(doc)
        }
        
        for page_num in range(len(doc)):
            page = doc[page_num]
            text = page.get_text()
            content['text'] += f"\n--- Page {page_num + 1} ---\n{text}"
            
            image_list = page.get_images()
            for img_index, img in enumerate(image_list):
                try:
                    xref = img[0]
                    base_image = doc.extract_image(xref)
                    image_bytes = base_image["image"]
                    
                    img_path = f"/tmp/temp_img_{uuid.uuid4().hex}.png"
                    with open(img_path, "wb") as img_file:
                        img_file.write(image_bytes)
                    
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
                    
                    os.remove(img_path)
                except Exception as e:
                    print(f"Error processing image: {e}")
        
        doc.close()
        return content
    
    def extract_docx_content(self, file_path):
        doc = Document(file_path)
        content = {
            'text': '',
            'images': [],
            'page_count': len(doc.paragraphs)
        }
        
        for para in doc.paragraphs:
            content['text'] += para.text + "\n"
        
        for rel in doc.part.rels.values():
            if "image" in rel.target_ref:
                try:
                    image = rel.target_part.blob
                    img_path = f"/tmp/temp_img_{uuid.uuid4().hex}.png"
                    with open(img_path, "wb") as img_file:
                        img_file.write(image)
                    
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
        if not filename:
            return ""
        sanitized = re.sub(r'[^A-Za-z0-9._-]', '', filename)
        if len(sanitized) > 128:
            sanitized = sanitized[:128]
        return sanitized

    def _parse_date(self, date_str):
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
        tags = []
        if not tags_input:
            return tags
            
        if isinstance(tags_input, str):
            tag_list = [tag.strip() for tag in tags_input.split(',') if tag.strip()]
        elif isinstance(tags_input, list):
            tag_list = tags_input
        else:
            return tags
        
        for tag in tag_list:
            if len(tag) > 32:
                print(f"Tag too long: {tag}")
                continue
                
            if not re.match(r'^[A-Za-z0-9]+$', tag):
                print(f"Invalid tag format: {tag}")
                continue
                
            tags.append(tag)
            self._add_tag_to_list(tag)
        
        return tags[:8]

    def _add_tag_to_list(self, tag):
        try:
            existing_tag = self.db.tags.find_one({'name': tag})
            if not existing_tag:
                self.db.tags.insert_one({
                    'name': tag,
                    'usage_count': 1,
                    'created_at': datetime.now()
                })
            else:
                self.db.tags.update_one(
                    {'name': tag},
                    {'$inc': {'usage_count': 1}}
                )
        except Exception as e:
            print(f"Error adding tag to list: {e}")
    
    def upload_document(self, file, metadata):
        try:
            if not self.allowed_file(file.filename):
                return {'status': 'error', 'message': 'File type not allowed'}
            
            user_file_name = metadata.get('file_name', '').strip()
            if user_file_name:
                file_name_with_ext = self._sanitize_filename(user_file_name)
            else:
                file_name_with_ext = secure_filename(file.filename)
                file_name_with_ext = self._sanitize_filename(file_name_with_ext)
            
            if not file_name_with_ext:
                file_extension = file.filename.rsplit('.', 1)[1].lower()
                file_name_with_ext = f"{uuid.uuid4().hex}.{file_extension}"
            
            original_extension = file.filename.rsplit('.', 1)[1].lower()
            if not file_name_with_ext.endswith(f'.{original_extension}'):
                file_name_with_ext = f"{file_name_with_ext}.{original_extension}"
            
            upload_path = os.path.join(self.config.UPLOAD_FOLDER, file_name_with_ext)
            file.save(upload_path)
            
            if original_extension == 'pdf':
                pdf_path = os.path.join(self.config.PDF_FOLDER, file_name_with_ext)
                shutil.copy(upload_path, pdf_path)
            
            if original_extension == 'pdf':
                content = self.extract_pdf_content(upload_path)
            elif original_extension in ['docx', 'doc']:
                content = self.extract_docx_content(upload_path)
            else:
                content = {
                    'text': 'Content extraction not supported for this file type',
                    'images': [],
                    'page_count': 1
                }
                if original_extension == 'txt':
                    try:
                        with open(upload_path, 'r', encoding='utf-8') as f:
                            content['text'] = f.read()
                    except:
                        content['text'] = 'Could not read text content'
            
            detected_language = self.detect_language(content['text'])
            effective_date = self._parse_date(metadata.get('effective_date'))
            tags = self._validate_and_process_tags(metadata.get('tags'))
            
            document_data = {
                'filename': file_name_with_ext,
                'file_name': file_name_with_ext,
                'original_name': file.filename,
                'file_path': upload_path,
                'file_size': os.path.getsize(upload_path),
                'file_format': original_extension,
                'upload_time': datetime.now(),
                'update_time': datetime.now(),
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
                'status': metadata.get('status', 'Draft')
            }
            
            result = self.db.documents.insert_one(document_data)
            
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