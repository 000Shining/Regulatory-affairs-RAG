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
    
    def upload_document(self, file, metadata):
        """Main upload function"""
        try:
            if not self.allowed_file(file.filename):
                return {'status': 'error', 'message': 'File type not allowed'}
            
            # Generate unique filename
            original_filename = secure_filename(file.filename)
            file_extension = original_filename.rsplit('.', 1)[1].lower()
            unique_filename = f"{uuid.uuid4().hex}.{file_extension}"
            
            # Save file
            upload_path = os.path.join(self.config.UPLOAD_FOLDER, unique_filename)
            file.save(upload_path)
            
            # Also copy to PDF folder for web access (if PDF)
            if file_extension == 'pdf':
                pdf_path = os.path.join(self.config.PDF_FOLDER, unique_filename)
                shutil.copy(upload_path, pdf_path)
            
            # Extract content based on file type
            if file_extension == 'pdf':
                content = self.extract_pdf_content(upload_path)
            else:
                content = self.extract_docx_content(upload_path)
            
            # Detect language
            detected_language = self.detect_language(content['text'])
            
            # Handle effective_date conversion safely
            effective_date = None
            if metadata.get('effective_date'):
                try:
                    effective_date = datetime.strptime(metadata.get('effective_date'), '%Y-%m-%d')
                except ValueError:
                    print(f"Warning: Invalid effective_date format: {metadata.get('effective_date')}")
            
            # Handle tags conversion
            tags = []
            if metadata.get('tags'):
                if isinstance(metadata['tags'], str):
                    tags = [tag.strip() for tag in metadata['tags'].split(',') if tag.strip()]
                elif isinstance(metadata['tags'], list):
                    tags = metadata['tags']
            
            # Prepare document data
            document_data = {
                'filename': unique_filename,
                'original_name': original_filename,
                'file_path': upload_path,
                'file_size': os.path.getsize(upload_path),
                'file_format': file_extension,
                'upload_time': datetime.now(),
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
                'display_name': metadata.get('display_name', original_filename)  # 显示名称
            }
            
            # Insert into database
            result = self.db.documents.insert_one(document_data)
            
            # 更新集合文档计数
            if metadata.get('collection'):
                self._update_collection_count(metadata.get('collection'))
            
            return {
                'status': 'success',
                'doc_id': str(result.inserted_id),
                'filename': unique_filename,
                'language': detected_language,
                'collection': metadata.get('collection')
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