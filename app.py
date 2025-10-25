import sys
import os

# Add the project root directory to the Python path.
project_root = os.path.dirname(os.path.abspath(__file__))
sys.path.append(project_root)

from flask import Flask, request, jsonify, render_template, send_from_directory, session
from pymongo import MongoClient
from bson import ObjectId
from config.config import Config
from backend.document_management.uploader import DocumentUploader
from backend.document_management.embedding_processor import EmbeddingProcessor
from backend.qa.qa_system import QASystem
from utils.validators import DocumentValidator
from utils.data_fetchers import DataFetcher

app = Flask(__name__)

"""
Routes
"""

app.config.from_object(Config)

# Initialize components
uploader = DocumentUploader()
embedding_processor = EmbeddingProcessor()
qa_system = QASystem()
data_fetcher = DataFetcher()

# MongoDB client
client = MongoClient(app.config['MONGODB_URI'])
db = client[app.config['DB_NAME']]

# Routes
@app.route('/')
def index():
    """Homepage"""
    return render_template('index.html')

@app.route('/upload')
def upload_page():
    """Document upload page"""
    return render_template('upload.html')

@app.route('/documents')
def documents_page():
    """Document list page"""
    return render_template('documents.html')

@app.route('/chat')
def qa_page():
    """QA interface page"""
    return render_template('chat.html')

@app.route('/collections')
def collection_page():
    """collection list page"""
    return render_template('collection.html')    

# API Endpoints

@app.route('/api/documents/upload', methods=['POST'])
def upload_document():
    """Handle document upload with validation"""
    try:
        from datetime import datetime
        
        # Check if file exists
        if 'file' not in request.files:
            return jsonify({'status': 'error', 'message': 'No file provided'}), 400
        
        file = request.files['file']
        if file.filename == '':
            return jsonify({'status': 'error', 'message': 'No file selected'}), 400
        
        # Prepare metadata - 确保获取所有字段
        metadata = {
            'country': request.form.get('country', '').strip(),
            'document_type': request.form.get('document_type', '').strip(),
            'regulation_id': request.form.get('regulation_id', '').strip(),
            'issuing_authority': request.form.get('issuing_authority', '').strip(),
            'effective_date': request.form.get('effective_date', '').strip(),
            'version': request.form.get('version', '').strip(),
            'collection': request.form.get('collection', '').strip(),
            'tags': request.form.get('tags', '').strip(),
            'file_name': request.form.get('file_name', '').strip(),  # 使用用户输入的文件名
            'status': request.form.get('status', '').strip(),  # 确保获取status字段
            'display_name': request.form.get('file_name', file.filename).strip(),  # 使用用户输入的文件名作为display_name
            'update_time': datetime.now(),
            'upload_time': datetime.now(),
            'filename': file.filename  # 保留原始文件名
        }
        
        # Parse tags
        if metadata['tags']:
            tags_list = [tag.strip() for tag in metadata['tags'].split(',') if tag.strip()]
            metadata['tags'] = tags_list
        else:
            metadata['tags'] = []
        
        # 验证所有字段
        is_valid, errors = DocumentValidator.validate_all(file, metadata)
        
        if not is_valid:
            return jsonify({
                'status': 'error',
                'message': 'Validation failed',
                'errors': errors
            }), 400
        
        # 额外的文件大小检查
        file.seek(0, os.SEEK_END)
        file_size = file.tell()
        file.seek(0)
        
        is_valid, error = DocumentValidator.validate_file_size(file_size)
        if not is_valid:
            return jsonify({'status': 'error', 'message': error}), 400
        
        # 上传文档
        result = uploader.upload_document(file, metadata)
        
        if result['status'] == 'success':
            # 添加新标签到标签列表
            for tag in metadata['tags']:
                data_fetcher.add_tag_to_list(tag)
            
            # 在后台处理嵌入
            doc_id = ObjectId(result['doc_id'])
            embedding_processor.process_document(doc_id)
        
        return jsonify(result)
    
    except Exception as e:
        return jsonify({
            'status': 'error',
            'message': f'Upload failed: {str(e)}'
        }), 500
    
    except Exception as e:
        return jsonify({
            'status': 'error',
            'message': f'Upload failed: {str(e)}'
        }), 500

@app.route('/api/documents', methods=['GET'])
def list_documents():
    """Get list of all documents with pagination and filtering"""
    try:
        # Get filter parameters
        country = request.args.get('country')
        doc_type = request.args.get('document_type')
        collection = request.args.get('collection')
        status = request.args.get('status')
        search = request.args.get('search')
        page = int(request.args.get('page', 1))
        limit = int(request.args.get('limit', 20))
        
        # Build query
        query = {}
        if country:
            query['country'] = country
        if doc_type:
            query['document_type'] = doc_type
        if collection:
            query['collection'] = collection
        if status:
            query['status'] = status
        if search:
            query['file_name'] = {'$regex': search, '$options': 'i'}
        
        # Calculate pagination
        skip = (page - 1) * limit
        
        # Get total count
        total = db.documents.count_documents(query)
        
        # Get documents with pagination and sorting by update_time (newest first)
        documents = list(db.documents.find(query)
                         .sort('update_time', -1)
                         .skip(skip)
                         .limit(limit))
        
        # Convert ObjectId to string and format dates
        for doc in documents:
            doc['_id'] = str(doc['_id'])
            if 'upload_time' in doc:
                doc['upload_time'] = doc['upload_time'].isoformat()
            if 'update_time' in doc:
                doc['update_time'] = doc['update_time'].isoformat()
            if 'effective_date' in doc and doc['effective_date']:
                doc['effective_date'] = doc['effective_date'].isoformat()
        
        return jsonify({
            'status': 'success', 
            'documents': documents,
            'total': total,
            'page': page,
            'limit': limit
        })
    
    except Exception as e:
        return jsonify({'status': 'error', 'message': str(e)}), 500

# New API endpoints for data fetching

@app.route('/api/countries', methods=['GET'])
def get_countries():
    """Get list of all countries"""
    try:
        countries = data_fetcher.get_all_countries()
        return jsonify({'status': 'success', 'countries': countries})
    except Exception as e:
        return jsonify({'status': 'error', 'message': str(e)}), 500

@app.route('/api/collections/list', methods=['GET'])
def get_collections_list():
    """Get list of all collections"""
    try:
        collections = data_fetcher.get_collection_list()
        return jsonify({'status': 'success', 'collections': collections})
    except Exception as e:
        return jsonify({'status': 'error', 'message': str(e)}), 500

@app.route('/api/tags', methods=['GET'])
def get_tags():
    """Get list of all tags or search tags"""
    try:
        search_term = request.args.get('search', '')
        if search_term:
            tags = data_fetcher.search_similar_tags(search_term)
        else:
            tags = data_fetcher.get_tag_list()
        return jsonify({'status': 'success', 'tags': tags})
    except Exception as e:
        return jsonify({'status': 'error', 'message': str(e)}), 500

@app.route('/api/validate/field', methods=['POST'])
def validate_field():
    """Validate a single field"""
    try:
        data = request.get_json()
        field_name = data.get('field')
        field_value = data.get('value')
        
        if field_name == 'regulation_id':
            is_valid, error = DocumentValidator.validate_regulation_id(field_value)
        elif field_name == 'issuing_authority':
            is_valid, error = DocumentValidator.validate_issuing_authority(field_value)
        elif field_name == 'tag':
            is_valid, error = DocumentValidator.validate_tag(field_value)
        elif field_name == 'version':
            is_valid, error = DocumentValidator.validate_version(field_value)
        elif field_name == 'effective_date':
            is_valid, error = DocumentValidator.validate_effective_date(field_value)
        else:
            return jsonify({'status': 'error', 'message': 'Unknown field'}), 400
        
        return jsonify({
            'status': 'success',
            'valid': is_valid,
            'error': error
        })
    
    except Exception as e:
        return jsonify({'status': 'error', 'message': str(e)}), 500

@app.route('/api/collections', methods=['GET'])
def list_collections():
    """Get list of all collections"""
    try:
        collections = list(db.collections.find().sort('name', 1))
        
        # Convert ObjectId to string
        for coll in collections:
            coll['_id'] = str(coll['_id'])
            if 'created_at' in coll:
                coll['created_at'] = coll['created_at'].isoformat()
        
        return jsonify({'status': 'success', 'collections': collections})
    
    except Exception as e:
        return jsonify({'status': 'error', 'message': str(e)}), 500

@app.route('/api/collections/<collection_name>', methods=['GET'])
def get_collection_documents(collection_name):
    """Get documents for a specific collection"""
    try:
        # Get documents for this collection
        documents = list(db.documents.find({'collection': collection_name}).sort('upload_time', -1))
        
        # Get collection info
        collection_info = db.collections.find_one({'name': collection_name})
        
        # Convert ObjectId to string
        for doc in documents:
            doc['_id'] = str(doc['_id'])
            if 'upload_time' in doc:
                doc['upload_time'] = doc['upload_time'].isoformat()
        
        if collection_info:
            collection_info['_id'] = str(collection_info['_id'])
            if 'created_at' in collection_info:
                collection_info['created_at'] = collection_info['created_at'].isoformat()
        
        return jsonify({
            'status': 'success', 
            'documents': documents,
            'collection': collection_info,
            'count': len(documents)
        })
    
    except Exception as e:
        return jsonify({'status': 'error', 'message': str(e)}), 500

@app.route('/api/chat/ask', methods=['POST'])
def ask_question():
    """Handle question asking"""
    try:
        data = request.get_json()
        question = data.get('question')
        session_id = data.get('session_id')
        
        if not question:
            return jsonify({'status': 'error', 'message': 'No question provided'}), 400
        
        result = qa_system.ask_question(question, session_id)
        return jsonify({'status': 'success', 'result': result})
    
    except Exception as e:
        return jsonify({'status': 'error', 'message': str(e)}), 500

@app.route('/api/chat/continue', methods=['POST'])
def continue_conversation():
    """Handle multi-round conversation"""
    try:
        data = request.get_json()
        session_id = data.get('session_id')
        question = data.get('question')
        
        if not session_id or not question:
            return jsonify({'status': 'error', 'message': 'Session ID and question required'}), 400
        
        result = qa_system.multi_round_conversation(session_id, question)
        return jsonify({'status': 'success', 'result': result})
    
    except Exception as e:
        return jsonify({'status': 'error', 'message': str(e)}), 500

@app.route('/api/chat/history/<session_id>', methods=['GET'])
def get_qa_history(session_id):
    """Get QA session history"""
    try:
        history = list(db.qa_sessions.find({'session_id': session_id}).sort('timestamp', 1))
        
        for record in history:
            record['_id'] = str(record['_id'])
            record['timestamp'] = record['timestamp'].isoformat()
        
        return jsonify({'status': 'success', 'history': history})
    
    except Exception as e:
        return jsonify({'status': 'error', 'message': str(e)}), 500

@app.route('/api/search', methods=['GET'])
def search_documents():
    """Basic search functionality"""
    try:
        query = request.args.get('q', '')
        country = request.args.get('country')
        doc_type = request.args.get('document_type')
        
        search_query = {}
        
        if query:
            search_query['$text'] = {'$search': query}
        
        if country:
            search_query['country'] = country
        
        if doc_type:
            search_query['document_type'] = doc_type
        
        results = list(db.documents.find(search_query).limit(50))
        
        for doc in results:
            doc['_id'] = str(doc['_id'])
            if 'upload_time' in doc:
                doc['upload_time'] = doc['upload_time'].isoformat()
        
        return jsonify({'status': 'success', 'results': results})
    
    except Exception as e:
        return jsonify({'status': 'error', 'message': str(e)}), 500

@app.route('/api/documents/<doc_id>', methods=['GET'])
def get_document(doc_id):
    """Get a single document by ID"""
    try:
        document = db.documents.find_one({'_id': ObjectId(doc_id)})
        
        if not document:
            return jsonify({'status': 'error', 'message': 'Document not found'}), 404
        
        document['_id'] = str(document['_id'])
        if 'upload_time' in document:
            document['upload_time'] = document['upload_time'].isoformat()
        if 'update_time' in document:
            document['update_time'] = document['update_time'].isoformat()
        if 'effective_date' in document and document['effective_date']:
            document['effective_date'] = document['effective_date'].isoformat()
        
        return jsonify({'status': 'success', 'document': document})
    
    except Exception as e:
        return jsonify({'status': 'error', 'message': str(e)}), 500

@app.route('/api/documents/<doc_id>', methods=['PUT'])
def update_document(doc_id):
    """Update document metadata"""
    try:
        from datetime import datetime
        
        data = request.get_json()
        
        # Prepare update data
        update_data = {
            'country': data.get('country', '').strip(),
            'document_type': data.get('document_type', '').strip(),
            'regulation_id': data.get('regulation_id', '').strip(),
            'issuing_authority': data.get('issuing_authority', '').strip(),
            'effective_date': data.get('effective_date', '').strip(),
            'version': data.get('version', '').strip(),
            'collection': data.get('collection', '').strip(),
            'file_name': data.get('file_name', '').strip(),
            'status': data.get('status', '').strip(),
            'update_time': datetime.now()
        }
        
        # Parse tags
        if 'tags' in data:
            if isinstance(data['tags'], str):
                tags_list = [tag.strip() for tag in data['tags'].split(',') if tag.strip()]
            else:
                tags_list = data['tags']
            update_data['tags'] = tags_list
        
        # Validate fields (create a mock file object for validation)
        class MockFile:
            def __init__(self):
                self.filename = 'mock.pdf'
        
        is_valid, errors = DocumentValidator.validate_all(MockFile(), update_data)
        
        if not is_valid:
            return jsonify({
                'status': 'error',
                'message': 'Validation failed',
                'errors': errors
            }), 400
        
        # Update document in database
        result = db.documents.update_one(
            {'_id': ObjectId(doc_id)},
            {'$set': update_data}
        )
        
        if result.modified_count > 0:
            # Add new tags to tag list
            if 'tags' in update_data:
                for tag in update_data['tags']:
                    data_fetcher.add_tag_to_list(tag)
            
            return jsonify({'status': 'success', 'message': 'Document updated successfully'})
        else:
            return jsonify({'status': 'error', 'message': 'No changes made'}), 400
    
    except Exception as e:
        return jsonify({'status': 'error', 'message': str(e)}), 500

@app.route('/api/documents/<doc_id>', methods=['DELETE'])
def delete_document(doc_id):
    """Delete a document"""
    try:
        # Delete document from database
        result = db.documents.delete_one({'_id': ObjectId(doc_id)})
        
        if result.deleted_count > 0:
            # Also delete associated chunks
            db.document_chunks.delete_many({'document_id': ObjectId(doc_id)})
            
            return jsonify({'status': 'success', 'message': 'Document deleted successfully'})
        else:
            return jsonify({'status': 'error', 'message': 'Document not found'}), 404
    
    except Exception as e:
        return jsonify({'status': 'error', 'message': str(e)}), 500

@app.route('/static/pdfs/<filename>')
def serve_pdf(filename):
    """Serve PDF files"""
    return send_from_directory(app.config['PDF_FOLDER'], filename)

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5000, debug=True)