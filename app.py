from flask import Flask, request, jsonify, render_template, send_from_directory
from pymongo import MongoClient
from bson import ObjectId
from config.config import Config
from utils.validators import DocumentValidator
from utils.data_fetchers import DataFetcher
from datetime import datetime
import os
import logging

# Configure logging
logging.basicConfig(level=logging.DEBUG)
logger = logging.getLogger(__name__)

app = Flask(__name__)
app.config.from_object(Config)

# MongoDB client
client = MongoClient(app.config['MONGODB_URI'])
db = client[app.config['DB_NAME']]

# Initialize components
data_fetcher = DataFetcher()

# Import after app initialization to avoid circular imports
from backend.document_management.uploader import DocumentUploader
from backend.document_management.embedding_processor import EmbeddingProcessor

uploader = DocumentUploader()
embedding_processor = EmbeddingProcessor()

# Routes
@app.route('/')
def index():
    """Homepage with dynamic statistics"""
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
def chat_page():
    """Chat interface page"""
    return render_template('chat.html')

@app.route('/edit/<doc_id>')
def edit_page(doc_id):
    """Edit document page"""
    return render_template('edit.html', doc_id=doc_id)

@app.route('/view/<doc_id>')
def view_page(doc_id):
    """View document page"""
    return render_template('view.html', doc_id=doc_id)

@app.route('/collections')
def collections_page():
    """Collections page"""
    return render_template('collections.html')

# API Endpoints

@app.route('/api/countries', methods=['GET'])
def get_countries():
    """Get list of all countries"""
    try:
        countries = data_fetcher.get_all_countries()
        return jsonify({'status': 'success', 'countries': countries})
    except Exception as e:
        logger.error(f"Error getting countries: {str(e)}")
        return jsonify({'status': 'error', 'message': str(e)}), 500

@app.route('/api/collections/list', methods=['GET'])
def get_collections():
    """Get list of all collections"""
    try:
        collections = data_fetcher.get_collection_list()
        return jsonify({'status': 'success', 'collections': collections})
    except Exception as e:
        logger.error(f"Error getting collections: {str(e)}")
        return jsonify({'status': 'error', 'message': str(e)}), 500

@app.route('/api/collections/stats', methods=['GET'])
def get_collection_stats():
    """Get statistics for all collections"""
    try:
        collections = db.collections.find()
        stats = []
        
        for collection in collections:
            doc_count = db.documents.count_documents({'collection': collection['name']})
            stats.append({
                'name': collection['name'],
                'display_name': collection.get('display_name', collection['name']),
                'description': collection.get('description', ''),
                'document_count': doc_count,
                'color': collection.get('color', 'blue')
            })
        
        return jsonify({'status': 'success', 'collections': stats})
    except Exception as e:
        logger.error(f"Error getting collection stats: {str(e)}")
        return jsonify({'status': 'error', 'message': str(e)}), 500

@app.route('/api/tags', methods=['GET'])
def get_tags():
    """Get list of tags"""
    try:
        search = request.args.get('search', '')
        tags = data_fetcher.get_tag_list(search)
        return jsonify({'status': 'success', 'tags': tags})
    except Exception as e:
        logger.error(f"Error getting tags: {str(e)}")
        return jsonify({'status': 'error', 'message': str(e)}), 500

@app.route('/api/documents/upload', methods=['POST'])
def upload_document():
    """Handle document upload"""
    try:
        logger.debug("Upload request received")
        
        # Check if file is present
        if 'file' not in request.files:
            logger.error("No file in request")
            return jsonify({'status': 'error', 'message': 'No file provided', 'errors': {'file': 'No file provided'}}), 400
        
        file = request.files['file']
        if file.filename == '':
            logger.error("Empty filename")
            return jsonify({'status': 'error', 'message': 'No file selected', 'errors': {'file': 'No file selected'}}), 400
        
        # Get form data
        form_data = {
            'file_name': request.form.get('file_name', '').strip(),
            'country': request.form.get('country', '').strip(),
            'document_type': request.form.get('document_type', '').strip(),
            'regulation_id': request.form.get('regulation_id', '').strip(),
            'issuing_authority': request.form.get('issuing_authority', '').strip(),
            'collection': request.form.get('collection', '').strip(),
            'status': request.form.get('status', '').strip(),
            'effective_date': request.form.get('effective_date', '').strip(),
            'version': request.form.get('version', '').strip(),
            'tags': request.form.get('tags', '').strip()
        }
        
        logger.debug(f"Form data: {form_data}")
        
        # Validate all fields
        is_valid, errors = DocumentValidator.validate_all(file, form_data)
        
        if not is_valid:
            logger.error(f"Validation errors: {errors}")
            return jsonify({
                'status': 'error',
                'message': 'Validation failed',
                'errors': errors
            }), 400
        
        # Upload document
        result = uploader.upload_document(file, form_data)
        
        if result['status'] == 'success':
            logger.info(f"Document uploaded successfully: {result.get('doc_id')}")
            
            # Process embeddings in background (in production, use Celery)
            try:
                doc_id = ObjectId(result['doc_id'])
                embedding_result = embedding_processor.process_document(doc_id)
                logger.debug(f"Embedding processing result: {embedding_result}")
            except Exception as e:
                logger.error(f"Error processing embeddings: {str(e)}")
                # Don't fail the upload if embedding processing fails
            
            return jsonify(result), 200
        else:
            logger.error(f"Upload failed: {result.get('message')}")
            return jsonify(result), 400
            
    except Exception as e:
        logger.error(f"Unexpected error in upload: {str(e)}", exc_info=True)
        return jsonify({
            'status': 'error',
            'message': f'Server error: {str(e)}'
        }), 500

@app.route('/api/documents', methods=['GET'])
def list_documents():
    """Get list of documents with filters and pagination"""
    try:
        # Get filter parameters
        search = request.args.get('search', '')
        collection = request.args.get('collection', '')
        status = request.args.get('status', '')
        page = int(request.args.get('page', 1))
        limit = int(request.args.get('limit', 20))
        
        # Build query
        query = {}
        if search:
            query['file_name'] = {'$regex': search, '$options': 'i'}
        if collection:
            query['collection'] = collection
        if status:
            query['status'] = status
        
        # Get total count
        total = db.documents.count_documents(query)
        
        # Get documents with pagination
        skip = (page - 1) * limit
        documents = list(db.documents.find(query)
                        .sort('update_time', -1)
                        .skip(skip)
                        .limit(limit))
        
        # Convert ObjectId to string and format dates
        for doc in documents:
            doc['_id'] = str(doc['_id'])
            if 'upload_time' in doc and isinstance(doc['upload_time'], datetime):
                doc['upload_time'] = doc['upload_time'].isoformat()
            if 'update_time' in doc and isinstance(doc['update_time'], datetime):
                doc['update_time'] = doc['update_time'].isoformat()
            if 'effective_date' in doc:
                if isinstance(doc['effective_date'], datetime):
                    doc['effective_date'] = doc['effective_date'].strftime('%Y/%m/%d')
                elif isinstance(doc['effective_date'], str):
                    # Already in string format
                    pass
        
        return jsonify({
            'status': 'success',
            'documents': documents,
            'total': total,
            'page': page,
            'limit': limit
        })
        
    except Exception as e:
        logger.error(f"Error listing documents: {str(e)}", exc_info=True)
        return jsonify({'status': 'error', 'message': str(e)}), 500

@app.route('/api/documents/<doc_id>/metadata', methods=['GET'])
def get_document_metadata(doc_id):
    """Get document metadata for editing"""
    try:
        document = db.documents.find_one({'_id': ObjectId(doc_id)})
        
        if not document:
            return jsonify({'status': 'error', 'message': 'Document not found'}), 404
        
        # Convert ObjectId to string
        document['_id'] = str(document['_id'])
        
        # Format dates
        if 'upload_time' in document and isinstance(document['upload_time'], datetime):
            document['upload_time'] = document['upload_time'].isoformat()
        if 'update_time' in document and isinstance(document['update_time'], datetime):
            document['update_time'] = document['update_time'].isoformat()
        if 'effective_date' in document:
            if isinstance(document['effective_date'], datetime):
                document['effective_date'] = document['effective_date'].strftime('%Y-%m-%d')
            elif isinstance(document['effective_date'], str) and '/' in document['effective_date']:
                # Convert yyyy/mm/dd to yyyy-mm-dd
                document['effective_date'] = document['effective_date'].replace('/', '-')
        
        return jsonify({
            'status': 'success',
            'document': document
        })
        
    except Exception as e:
        logger.error(f"Error getting document metadata: {str(e)}", exc_info=True)
        return jsonify({'status': 'error', 'message': str(e)}), 500

@app.route('/api/documents/<doc_id>', methods=['PUT'])
def update_document(doc_id):
    """Update document metadata"""
    try:
        data = request.get_json()
        logger.debug(f"Update request for {doc_id}: {data}")
        
        # Validate the update data
        form_data = {
            'file_name': data.get('file_name', '').strip(),
            'country': data.get('country', '').strip(),
            'document_type': data.get('document_type', '').strip(),
            'regulation_id': data.get('regulation_id', '').strip(),
            'issuing_authority': data.get('issuing_authority', '').strip(),
            'collection': data.get('collection', '').strip(),
            'status': data.get('status', '').strip(),
            'effective_date': data.get('effective_date', '').strip(),
            'version': data.get('version', '').strip(),
            'tags': data.get('tags', [])
        }
        
        # Parse effective_date if provided
        effective_date = None
        if form_data['effective_date']:
            try:
                if '/' in form_data['effective_date']:
                    effective_date = datetime.strptime(form_data['effective_date'], '%Y/%m/%d')
                else:
                    effective_date = datetime.strptime(form_data['effective_date'], '%Y-%m-%d')
            except ValueError as e:
                logger.error(f"Date parsing error: {e}")
                return jsonify({'status': 'error', 'message': 'Invalid date format'}), 400
        
        # Build update document
        update_data = {
            'file_name': form_data['file_name'],
            'country': form_data['country'],
            'document_type': form_data['document_type'],
            'regulation_id': form_data['regulation_id'],
            'issuing_authority': form_data['issuing_authority'],
            'collection': form_data['collection'],
            'status': form_data['status'],
            'version': form_data['version'],
            'tags': form_data['tags'] if isinstance(form_data['tags'], list) else [],
            'update_time': datetime.now()
        }
        
        if effective_date:
            update_data['effective_date'] = effective_date
        
        # Update document
        result = db.documents.update_one(
            {'_id': ObjectId(doc_id)},
            {'$set': update_data}
        )
        
        if result.modified_count > 0:
            logger.info(f"Document {doc_id} updated successfully")
            return jsonify({'status': 'success', 'message': 'Document updated successfully'})
        else:
            logger.warning(f"No changes made to document {doc_id}")
            return jsonify({'status': 'success', 'message': 'No changes made'})
            
    except Exception as e:
        logger.error(f"Error updating document: {str(e)}", exc_info=True)
        return jsonify({'status': 'error', 'message': str(e)}), 500

@app.route('/api/documents/<doc_id>', methods=['DELETE'])
def delete_document(doc_id):
    """Delete a document"""
    try:
        # Get document to find file path
        document = db.documents.find_one({'_id': ObjectId(doc_id)})
        
        if not document:
            return jsonify({'status': 'error', 'message': 'Document not found'}), 404
        
        # Delete file if it exists
        if 'file_path' in document and os.path.exists(document['file_path']):
            os.remove(document['file_path'])
        
        # Delete from database
        db.documents.delete_one({'_id': ObjectId(doc_id)})
        
        # Delete associated chunks
        db.document_chunks.delete_many({'document_id': ObjectId(doc_id)})
        
        logger.info(f"Document {doc_id} deleted successfully")
        return jsonify({'status': 'success', 'message': 'Document deleted successfully'})
        
    except Exception as e:
        logger.error(f"Error deleting document: {str(e)}", exc_info=True)
        return jsonify({'status': 'error', 'message': str(e)}), 500

@app.route('/api/chat/ask', methods=['POST'])
def chat_ask():
    """Handle chat questions"""
    try:
        data = request.get_json()
        question = data.get('question', '').strip()
        session_id = data.get('session_id')
        collection_filter = data.get('collection_filter')
        
        if not question:
            return jsonify({'status': 'error', 'message': 'Question is required'}), 400
        
        # Get query embedding
        query_embedding = embedding_processor.generate_embedding(question)
        
        # Get similar chunks
        similar_chunks = embedding_processor.get_similar_chunks(
            query_embedding, 
            collection_filter=collection_filter,
            top_k=5
        )
        
        # Format answer
        if not similar_chunks:
            answer = {
                'regulatory_basis': 'No relevant regulation found',
                'detailed_analysis': 'No relevant information found in the knowledge base for this question.',
                'citations': []
            }
        else:
            # Get the most relevant chunks
            citations = []
            context_text = ""
            
            for i, item in enumerate(similar_chunks[:3]):
                chunk = item['chunk']
                doc_id = chunk['document_id']
                
                # Get document info
                doc = db.documents.find_one({'_id': doc_id})
                if doc:
                    citations.append({
                        'document_id': str(doc_id),
                        'text': f"{doc.get('file_name', doc.get('filename', 'Unknown'))} - Page {chunk.get('page_number', 1)}",
                        'excerpt': chunk['chunk_text'][:200] + "..."
                    })
                    context_text += chunk['chunk_text'] + "\n\n"
            
            # For now, use simple response
            # In production, integrate with DeepSeek API
            answer = {
                'regulatory_basis': f"Based on {len(citations)} relevant document(s)",
                'detailed_analysis': f"Based on the regulatory documents in the knowledge base:\n\n{context_text[:500]}...",
                'citations': citations
            }
        
        # Save to session
        if not session_id:
            session_id = str(ObjectId())
        
        qa_record = {
            'session_id': session_id,
            'question': question,
            'answer': answer,
            'timestamp': datetime.now()
        }
        
        db.qa_sessions.insert_one(qa_record)
        
        return jsonify({
            'status': 'success',
            'result': {
                'session_id': session_id,
                'answer': answer
            }
        })
        
    except Exception as e:
        logger.error(f"Error in chat: {str(e)}", exc_info=True)
        return jsonify({'status': 'error', 'message': str(e)}), 500

if __name__ == '__main__':
    app.run(debug=True, host='0.0.0.0', port=5000)