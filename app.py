import sys
import os
from datetime import datetime

project_root = os.path.dirname(os.path.abspath(__file__))
sys.path.append(project_root)

from flask import Flask, request, jsonify, render_template, send_from_directory
from pymongo import MongoClient
from bson import ObjectId
from config.config import Config
from backend.document_management.uploader import DocumentUploader
from backend.document_management.embedding_processor import EmbeddingProcessor
from backend.qa.qa_system import QASystem
from utils.validators import DocumentValidator
from utils.data_fetchers import DataFetcher

app = Flask(__name__)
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
    return render_template('index.html')

@app.route('/upload')
def upload_page():
    return render_template('upload.html')

@app.route('/documents')
def documents_page():
    return render_template('documents.html')

@app.route('/chat')
def qa_page():
    return render_template('chat.html')

@app.route('/collections')
def collection_page():
    return render_template('collection.html')

@app.route('/edit/<doc_id>')
def edit_page(doc_id):
    return render_template('edit.html', doc_id=doc_id)

@app.route('/view/<doc_id>')
def view_page(doc_id):
    return render_template('view.html', doc_id=doc_id)

# API Endpoints

@app.route('/api/documents/upload', methods=['POST'])
def upload_document():
    try:
        if 'file' not in request.files:
            return jsonify({'status': 'error', 'message': 'No file provided', 'errors': {'file': 'No file provided'}}), 400
        
        file = request.files['file']
        if file.filename == '':
            return jsonify({'status': 'error', 'message': 'No file selected', 'errors': {'file': 'No file selected'}}), 400
        
        metadata = {
            'country': request.form.get('country', '').strip(),
            'document_type': request.form.get('document_type', '').strip(),
            'regulation_id': request.form.get('regulation_id', '').strip(),
            'issuing_authority': request.form.get('issuing_authority', '').strip(),
            'effective_date': request.form.get('effective_date', '').strip(),
            'version': request.form.get('version', '').strip(),
            'collection': request.form.get('collection', '').strip(),
            'tags': request.form.get('tags', '').strip(),
            'file_name': request.form.get('file_name', '').strip(),
            'status': request.form.get('status', 'Draft').strip(),
            'display_name': request.form.get('file_name', file.filename).strip(),
            'update_time': datetime.now(),
            'upload_time': datetime.now(),
            'filename': file.filename
        }
        
        if metadata['tags']:
            metadata['tags'] = [tag.strip() for tag in metadata['tags'].split(',') if tag.strip()]
        else:
            metadata['tags'] = []
        
        is_valid, errors = DocumentValidator.validate_all(file, metadata)
        
        if not is_valid:
            return jsonify({'status': 'error', 'message': 'Validation failed', 'errors': errors}), 400
        
        file.seek(0, os.SEEK_END)
        file_size = file.tell()
        file.seek(0)
        
        is_valid, error = DocumentValidator.validate_file_size(file_size)
        if not is_valid:
            return jsonify({'status': 'error', 'message': error, 'errors': {'file': error}}), 400
        
        result = uploader.upload_document(file, metadata)
        
        if result['status'] == 'success':
            for tag in metadata['tags']:
                data_fetcher.add_tag_to_list(tag)
            
            doc_id = ObjectId(result['doc_id'])
            embedding_processor.process_document(doc_id)
        
        return jsonify(result)
    
    except Exception as e:
        return jsonify({'status': 'error', 'message': f'Upload failed: {str(e)}'}), 500

@app.route('/api/documents', methods=['GET'])
def list_documents():
    try:
        country = request.args.get('country')
        doc_type = request.args.get('document_type')
        collection = request.args.get('collection')
        status = request.args.get('status')
        search = request.args.get('search')
        page = int(request.args.get('page', 1))
        limit = int(request.args.get('limit', 20))
        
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
        
        skip = (page - 1) * limit
        total = db.documents.count_documents(query)
        
        documents = list(db.documents.find(query)
                         .sort('update_time', -1)
                         .skip(skip)
                         .limit(limit))
        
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

@app.route('/api/countries', methods=['GET'])
def get_countries():
    try:
        countries = data_fetcher.get_all_countries()
        return jsonify({'status': 'success', 'countries': countries})
    except Exception as e:
        return jsonify({'status': 'error', 'message': str(e)}), 500

@app.route('/api/collections/list', methods=['GET'])
def get_collections_list():
    try:
        collections = data_fetcher.get_collection_list()
        return jsonify({'status': 'success', 'collections': collections})
    except Exception as e:
        return jsonify({'status': 'error', 'message': str(e)}), 500

@app.route('/api/tags', methods=['GET'])
def get_tags():
    try:
        search_term = request.args.get('search', '')
        if search_term:
            tags = data_fetcher.search_similar_tags(search_term)
        else:
            tags = data_fetcher.get_tag_list()
        return jsonify({'status': 'success', 'tags': tags})
    except Exception as e:
        return jsonify({'status': 'error', 'message': str(e)}), 500

@app.route('/api/documents/<doc_id>/metadata', methods=['GET'])
def get_document_metadata(doc_id):
    try:
        document = db.documents.find_one(
            {'_id': ObjectId(doc_id)},
            {
                'file_name': 1, 'display_name': 1, 'country': 1, 'document_type': 1,
                'regulation_id': 1, 'issuing_authority': 1, 'effective_date': 1,
                'version': 1, 'collection': 1, 'tags': 1, 'status': 1,
                'filename': 1, 'upload_time': 1, 'update_time': 1
            }
        )
        
        if not document:
            return jsonify({'status': 'error', 'message': 'Document not found'}), 404
        
        effective_date = document.get('effective_date')
        formatted_date = ''
        if effective_date:
            if isinstance(effective_date, datetime):
                formatted_date = effective_date.strftime('%Y/%m/%d')
            elif isinstance(effective_date, str):
                formatted_date = effective_date
        
        document_data = {
            '_id': str(document['_id']),
            'file_name': document.get('file_name', ''),
            'display_name': document.get('display_name', ''),
            'country': document.get('country', ''),
            'document_type': document.get('document_type', ''),
            'regulation_id': document.get('regulation_id', ''),
            'issuing_authority': document.get('issuing_authority', ''),
            'effective_date': formatted_date,
            'version': document.get('version', ''),
            'collection': document.get('collection', ''),
            'tags': document.get('tags', []),
            'status': document.get('status', 'Draft'),
            'filename': document.get('filename', '')
        }
        
        return jsonify({'status': 'success', 'document': document_data})
    
    except Exception as e:
        return jsonify({'status': 'error', 'message': f'Failed to load document metadata: {str(e)}'}), 500

@app.route('/api/documents/<doc_id>', methods=['GET'])
def get_document(doc_id):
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
    try:
        data = request.get_json()
        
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
        
        if 'tags' in data:
            if isinstance(data['tags'], str):
                tags_list = [tag.strip() for tag in data['tags'].split(',') if tag.strip()]
            else:
                tags_list = data['tags']
            update_data['tags'] = tags_list
        
        class MockFile:
            def __init__(self):
                self.filename = 'mock.pdf'
        
        is_valid, errors = DocumentValidator.validate_all(MockFile(), update_data)
        
        if not is_valid:
            return jsonify({'status': 'error', 'message': 'Validation failed', 'errors': errors}), 400
        
        result = db.documents.update_one(
            {'_id': ObjectId(doc_id)},
            {'$set': update_data}
        )
        
        if result.modified_count > 0:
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
    try:
        result = db.documents.delete_one({'_id': ObjectId(doc_id)})
        
        if result.deleted_count > 0:
            db.document_chunks.delete_many({'document_id': ObjectId(doc_id)})
            return jsonify({'status': 'success', 'message': 'Document deleted successfully'})
        else:
            return jsonify({'status': 'error', 'message': 'Document not found'}), 404
    
    except Exception as e:
        return jsonify({'status': 'error', 'message': str(e)}), 500

@app.route('/api/chat/ask', methods=['POST'])
def ask_question():
    try:
        data = request.get_json()
        question = data.get('question')
        session_id = data.get('session_id')
        collection_filter = data.get('collection_filter')
        
        if not question:
            return jsonify({'status': 'error', 'message': 'No question provided'}), 400
        
        result = qa_system.ask_question(question, session_id, collection_filter=collection_filter)
        return jsonify({'status': 'success', 'result': result})
    
    except Exception as e:
        return jsonify({'status': 'error', 'message': str(e)}), 500

@app.route('/api/chat/continue', methods=['POST'])
def continue_conversation():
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

@app.route('/static/pdfs/<filename>')
def serve_pdf(filename):
    return send_from_directory(app.config['PDF_FOLDER'], filename)

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5000, debug=True)