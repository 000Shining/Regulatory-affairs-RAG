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


app = Flask(__name__)

"""
Routes
"""

app.config.from_object(Config)

# Initialize components
uploader = DocumentUploader()
embedding_processor = EmbeddingProcessor()
qa_system = QASystem()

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
    """Handle document upload"""
    if 'file' not in request.files:
        return jsonify({'status': 'error', 'message': 'No file provided'}), 400
    
    file = request.files['file']
    if file.filename == '':
        return jsonify({'status': 'error', 'message': 'No file selected'}), 400
    
    metadata = {
        'country': request.form.get('country'),
        'document_type': request.form.get('document_type'),
        'regulation_id': request.form.get('regulation_id'),
        'issuing_authority': request.form.get('issuing_authority'),
        'effective_date': request.form.get('effective_date'),
        'version': request.form.get('version', ''),
        'collection': request.form.get('collection'),  # 新增：集合字段
        'tags': request.form.get('tags', ''),  # 新增：标签字段
        'display_name': request.form.get('display_name', file.filename)  # 新增：显示名称
    }
    
    result = uploader.upload_document(file, metadata)
    
    if result['status'] == 'success':
        # Process embeddings in background
        doc_id = ObjectId(result['doc_id'])
        embedding_processor.process_document(doc_id)
    
    return jsonify(result)

@app.route('/api/documents', methods=['GET'])
def list_documents():
    """Get list of all documents"""
    try:
        # Get filter parameters
        country = request.args.get('country')
        doc_type = request.args.get('document_type')
        language = request.args.get('language')
        collection = request.args.get('collection') 
        search = request.args.get('search')  
        
        # Build query
        query = {}
        if country:
            query['country'] = country
        if doc_type:
            query['document_type'] = doc_type
        if language:
            query['language'] = language
        if collection:
            query['collection'] = collection
        if search:
            query['$text'] = {'$search': search}
        
        # Get documents
        documents = list(db.documents.find(query).sort('upload_time', -1))
        
        # Convert ObjectId to string and format dates
        for doc in documents:
            doc['_id'] = str(doc['_id'])
            if 'upload_time' in doc:
                doc['upload_time'] = doc['upload_time'].isoformat()
            if 'effective_date' in doc and doc['effective_date']:
                doc['effective_date'] = doc['effective_date'].isoformat()
        
        return jsonify({'status': 'success', 'documents': documents})
    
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

@app.route('/api/chat/history/', methods=['GET'])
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

@app.route('/static/pdfs/')
def serve_pdf(filename):
    """Serve PDF files"""
    return send_from_directory(app.config['PDF_FOLDER'], filename)

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5000, debug=True)